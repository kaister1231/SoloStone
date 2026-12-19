//! Local QA trace, numeric identifiers only. The ABI and client remain untouched.
use serde_json::{Value, json};
use std::io::{self, Write};
use tavern_core::effect::{Effect, MinionState};
use tavern_session::{Command, Mode, Observer, Session, TraceEvent, Watch};
use taverngym::{Action, Game};

struct NoFrames;

impl Observer<Game, Action> for NoFrames {
    type Guard = ();
    type Decision = ();

    fn watch(&self, _: Watch) {}
    fn begin_bot(&self, _: &Game, _: usize) {}
    fn selected(&self, _: &Game, _: &mut (), _: Action) {}
    fn end_bot(&mut self, _: &Game, _: ()) -> Option<()> {
        Some(())
    }
    fn replay(&mut self, _: &Game) -> Option<()> {
        Some(())
    }
}

fn minion_state(m: MinionState) -> [i64; 6] {
    [
        m.attack.into(),
        m.health.into(),
        m.maximum.into(),
        m.keywords.into(),
        m.shields.into(),
        u8::from(m.destroyed).into(),
    ]
}

fn effect_row(seed: u64, step: u64, event: usize, effect: Effect) -> Value {
    let mut row = match effect {
        Effect::Buff(b) => json!({
            "turn": b.turn, "phase": "Recruit", "kind": "Buff",
            "seat": b.seat, "zone": format!("{:?}", b.zone), "source": b.source,
            "actor": 0, "target": b.target, "entity": b.entity,
            "before": b.before, "after": b.after,
        }),
        Effect::Minion(m) => json!({
            "turn": m.turn, "phase": format!("{:?}", m.phase), "kind": format!("{:?}", m.op),
            "seat": m.seat, "zone": format!("{:?}", m.zone), "source": m.source,
            "actor": m.actor, "target": m.target, "entity": m.entity,
            "before": minion_state(m.before), "after": minion_state(m.after),
            "bonus0": m.before.bonus, "bonus1": m.after.bonus,
            "temp0": m.before.temporary, "temp1": m.after.temporary,
        }),
        Effect::Hero(h) => json!({
            "turn": h.turn, "phase": format!("{:?}", h.phase), "kind": format!("{:?}", h.op),
            "seat": h.seat, "source": h.source, "before": h.before, "after": h.after,
        }),
        Effect::BattleStart(b) => json!({
            "turn": b.turn, "phase": "Combat", "kind": "BattleStart",
            "left": b.left, "right": b.right,
        }),
        Effect::BattleEnd {
            battle,
            winner,
            damage,
        } => json!({
            "turn": battle.turn, "phase": "Result", "kind": "BattleEnd",
            "left": battle.left, "right": battle.right, "winner": winner, "damage": damage,
        }),
    };
    row["seed"] = seed.into();
    row["step"] = step.into();
    row["event"] = event.into();
    row
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let seed = args.next().ok_or("seed required")?.parse::<u64>()?;
    let effects = match (args.next().as_deref(), args.next()) {
        (None, None) => false,
        (Some("--effects"), None) => true,
        _ => return Err("usage: trace_buffs SEED [--effects]".into()),
    };
    let mut session = Session::new(Mode::Lobby);
    session.set_tracing(true);
    let mut out = io::BufWriter::new(io::stdout().lock());
    if !effects {
        writeln!(
            out,
            "seed,step,event,turn,owner,zone,source,target,entity,attack0,hp0,max0,attack1,hp1,max1"
        )?;
    }
    let mut command = Command::Start {
        seed,
        four: true,
        flags: 0,
    };
    for _ in 0..4096 {
        session
            .transact(command, NoFrames, |_, _, _| Some(((), ())))
            .ok_or("uncommitted policy step")?;
        let state = session.snapshot().ok_or("missing snapshot")?;
        let step = state.revision.step();
        // Legacy CSV offsets count driver and buff entries, but predate other effects.
        let events = state
            .events
            .ok_or("tracing disabled")?
            .iter()
            .filter(|e| effects || !matches!(e, TraceEvent::Effect(_)));
        for (offset, event) in events.enumerate() {
            if effects {
                let Some(effect) = event.effect() else {
                    continue;
                };
                serde_json::to_writer(&mut out, &effect_row(seed, step, offset, effect))?;
                writeln!(out)?;
            } else if let TraceEvent::Buff(row) = event {
                let [a, h, m] = row.before;
                let [b, k, n] = row.after;
                let source = row.source.map(|c| c.to_string()).unwrap_or_default();
                writeln!(
                    out,
                    "{seed},{step},{offset},{},{},{:?},{source},{},{},{a},{h},{m},{b},{k},{n}",
                    row.turn, row.seat, row.zone, row.target, row.entity
                )?;
            }
        }
        if state.position.is_over() || !state.position.players[0].alive {
            out.flush()?;
            return Ok(());
        }
        command = Command::Policy;
    }
    Err("policy run reached its step limit".into())
}
