//! Local QA trace, numeric identifiers only. The ABI and client remain untouched.
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::io::{self, Write};
use tavern_core::effect::{Body, Effect, MinionState};
use tavern_session::{Command, Mode, Observer, Session, TraceEvent, Watch};
use taverngym::{Action, Game};

#[derive(Clone, Copy, PartialEq, Eq)]
enum Output {
    Csv,
    Effects,
    Lifecycle,
}

impl Output {
    // Offsets in both older formats include driver events. Filter new records
    // before assigning offsets, even when a driver event has no output row.
    fn includes(self, event: &TraceEvent) -> bool {
        match self {
            Self::Csv => !matches!(event, TraceEvent::Effect(_)),
            Self::Effects => !matches!(
                event,
                TraceEvent::Effect(Effect::Life(_) | Effect::Frame { .. })
            ),
            Self::Lifecycle => true,
        }
    }
}

type FrameKey = (u32, usize, Option<usize>, usize);
type Frames = BTreeMap<FrameKey, Frame>;

struct Frame {
    boards: [Vec<(u32, u16)>; 2],
    states: [Vec<[i64; 6]>; 2],
}

struct Capture {
    lifecycle: bool,
    frames: Frames,
}

impl Observer<Game, Action> for Capture {
    type Guard = ();
    type Decision = ();

    fn watch(&self, _: Watch) {}
    fn begin_bot(&self, _: &Game, _: usize) {}
    fn selected(&self, _: &Game, _: &mut (), _: Action) {}
    fn end_bot(&mut self, _: &Game, _: ()) -> Option<()> {
        Some(())
    }
    fn capture_policy_replay(&self) -> bool {
        self.lifecycle
    }
    fn replay(&mut self, game: &Game) -> Option<()> {
        if !self.lifecycle {
            return Some(());
        }
        // The driver releases these frames before publication. Keep only
        // numeric identities and states in the same left/right and slot order.
        for fight in &game.last_combats {
            for (index, frame) in fight.frames.iter().enumerate() {
                let key = (fight.turn, fight.a, fight.b, index);
                let [(left, left_states), (right, right_states)] =
                    frame.boards.each_ref().map(|side| {
                        side.iter()
                            .map(|m| {
                                let state: [i64; 6] = [
                                    m.atk.into(),
                                    m.hp.into(),
                                    m.max_hp.into(),
                                    m.kw.0.into(),
                                    m.shield_hits.into(),
                                    u8::from(m.destroyed).into(),
                                ];
                                ((m.eid, m.card.0), state)
                            })
                            .unzip()
                    });
                let snapshot = Frame {
                    boards: [left, right],
                    states: [left_states, right_states],
                };
                if self.frames.insert(key, snapshot).is_some() {
                    eprintln!("duplicate replay frame (turn, left, right, index) {key:?}");
                    return None;
                }
            }
        }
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

fn body(b: Body) -> Value {
    json!({
        "id": b.id, "card": b.card, "state": minion_state(b.state),
        "bonus": b.state.bonus, "temp": b.state.temporary,
        "ta": b.ta, "th": b.th, "links": b.links,
    })
}

fn effect_row(
    seed: u64,
    step: u64,
    event: usize,
    effect: Effect,
    frames: &mut Frames,
) -> Result<Value, String> {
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
        Effect::Life(life) => json!({
            "turn": life.turn, "phase": format!("{:?}", life.phase), "kind": format!("{:?}", life.op),
            "seat": life.seat, "zone": format!("{:?}", life.zone), "source": life.source,
            "actor": life.actor, "target": life.target, "position": life.position,
            "before": life.before.map(body), "after": life.after.map(body),
        }),
        Effect::Frame { battle, index } => {
            let key = (battle.turn, battle.left, battle.right, index);
            let frame = frames.remove(&key).ok_or_else(|| format!(
                "seed={seed} step={step} event={event}: missing replay frame (turn, left, right, index) {key:?}"
            ))?;
            json!({
                "turn": battle.turn, "phase": "Combat", "kind": "Frame",
                "index": index, "boards": frame.boards, "states": frame.states,
            })
        }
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
    Ok(row)
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut args = std::env::args().skip(1);
    let seed = args.next().ok_or("seed required")?.parse::<u64>()?;
    let output = match (args.next().as_deref(), args.next()) {
        (None, None) => Output::Csv,
        (Some("--effects"), None) => Output::Effects,
        (Some("--lifecycle"), None) => Output::Lifecycle,
        _ => return Err("usage: trace_buffs SEED [--effects | --lifecycle]".into()),
    };
    let mut session = Session::new(Mode::Lobby);
    session.set_tracing(true);
    let mut out = io::BufWriter::new(io::stdout().lock());
    if output == Output::Csv {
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
        let capture = Capture {
            lifecycle: output == Output::Lifecycle,
            frames: Frames::new(),
        };
        let mut frames = session
            .transact(command, capture, |_, observer, _| {
                Some((observer.frames, ()))
            })
            .ok_or("uncommitted policy step")?;
        let state = session.snapshot().ok_or("missing snapshot")?;
        let step = state.revision.step();
        let events = state
            .events
            .ok_or("tracing disabled")?
            .iter()
            .filter(|e| output.includes(e));
        for (offset, event) in events.enumerate() {
            if output != Output::Csv {
                let Some(effect) = event.effect() else {
                    continue;
                };
                let row = effect_row(seed, step, offset, effect, &mut frames)?;
                serde_json::to_writer(&mut out, &row)?;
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
        if let Some(key) = frames.keys().next() {
            return Err(format!(
                "seed={seed} step={step}: missing event for replay frame (turn, left, right, index) {key:?}"
            ).into());
        }
        if state.position.is_over() || !state.position.players[0].alive {
            out.flush()?;
            return Ok(());
        }
        command = Command::Policy;
    }
    Err("policy run reached its step limit".into())
}
