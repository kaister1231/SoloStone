//! Local QA trace, numeric identifiers only. The ABI and client remain untouched.
use std::io::{self, Write};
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

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let seed = std::env::args()
        .nth(1)
        .ok_or("seed required")?
        .parse::<u64>()?;
    let mut session = Session::new(Mode::Lobby);
    session.set_tracing(true);
    let mut out = io::BufWriter::new(io::stdout().lock());
    writeln!(
        out,
        "seed,step,event,turn,owner,zone,source,target,entity,attack0,hp0,max0,attack1,hp1,max1"
    )?;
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
        for (offset, event) in state.events.ok_or("tracing disabled")?.iter().enumerate() {
            if let TraceEvent::Buff(row) = event {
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
