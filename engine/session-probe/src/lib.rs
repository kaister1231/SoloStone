//! Optional synthetic session for exercising the shared v1 calling convention.
//! Its compact ASCII rows are probe-specific. No executable uses this provider
//! by default. Each calling thread owns a lobby and a separate table.
#[path = "../../src/exports.rs"]
mod exports;

use exports::{Provider, Records};
use std::{cell::RefCell, fmt::Write};
use tavern_core::{TraceEvent, query::Target};

include!("../../core/tests/support/numeric_fixture.rs");

thread_local! {
    static TABLE: RefCell<Lobby> = RefCell::new(Lobby::new(Mode::Table));
    static LOBBY: RefCell<Lobby> = RefCell::new({
        let mut lobby = Lobby::new(Mode::Lobby);
        lobby.set_tracing(true);
        lobby
    });
}

struct Probe;

fn provider() -> Option<&'static dyn Provider> {
    Some(&Probe)
}

fn state_row(view: &Fixture) -> String {
    let [left, right] = view.strengths;
    let [place, other] = view.places.unwrap_or_default();
    format!(
        "S|{:?}|{}|{left}|{right}|{place}|{other}\n",
        view.phase, view.credits
    )
}

impl Provider for Probe {
    fn submit(
        &self,
        mode: Mode,
        command: Option<Command>,
        publish: &dyn Fn(&str) -> Option<i32>,
    ) -> Option<i32> {
        let command = command?;
        // The fixture has an opponent policy only. Do not ask it to play
        // for the user or silently accept unsupported custom flags.
        match command {
            Command::Start { flags: 0, .. } | Command::Read | Play(_) => {}
            _ => return None,
        }
        let slot = match mode {
            Mode::Table => &TABLE,
            Mode::Lobby => &LOBBY,
        };
        slot.with(|session| {
            session.try_borrow_mut().ok()?.dispatch(
                command,
                Record::default(),
                |view, record, _| Some((publish(&state_row(view))?, record)),
            )
        })
    }

    fn pool(&self) -> Option<String> {
        LOBBY.with(|session| {
            let session = session.try_borrow().ok()?;
            let mut rows = String::new();
            for (index, (cost, power)) in session.current()?.offers.iter().enumerate() {
                writeln!(rows, "P|{index}|{cost}|{power}").ok()?;
            }
            Some(rows)
        })
    }

    fn targets(&self, action: usize) -> Option<String> {
        LOBBY.with(|session| {
            let session = session.try_borrow().ok()?;
            let mut rows = String::new();
            for (ordinal, target) in session.target_slots(action)? {
                let Target::Shop(index) = target else {
                    return None;
                };
                writeln!(rows, "T|{}|{index}", Fixture::choice_index(ordinal)).ok()?;
            }
            Some(rows)
        })
    }

    fn with_records(&self, read: &mut dyn FnMut(&Records)) {
        LOBBY.with(|session| {
            let session = session.try_borrow().ok()?;
            let snapshot = session.snapshot()?;
            // A read can replace the current trace. Use the retained publication.
            let [left, right] = snapshot.published.records.replay?;
            let [place, other] = snapshot.position.places?;
            let mut end = String::new();
            for event in snapshot.published.events()? {
                match event {
                    TraceEvent::Play => end.push_str("E|Play\n"),
                    TraceEvent::Bot(seat) => writeln!(end, "E|Bot|{seat}").ok()?,
                    TraceEvent::Settled { advanced } => {
                        writeln!(end, "E|Settled|{}", u8::from(*advanced)).ok()?
                    }
                    TraceEvent::ReplayReady => end.push_str("E|ReplayReady\n"),
                    _ => return None,
                }
            }
            read(&Records {
                history: format!("H|{place}|{other}\n"),
                replay: format!("R|{left}|{right}\n"),
                end,
                timing: [0; 7],
            });
            Some(())
        });
    }

    fn activation_cost(&self, _: &str) -> i32 {
        -2
    }
}

#[cfg(test)]
mod tests;
