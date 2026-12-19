//! Private historical comparison provider. The standard build never resolves this crate.
#[path = "../../../src/exports.rs"]
mod exports;
mod history;
mod projection;

use exports::{Provider, Records};
use projection::{Wire, tribes};
use std::{cell::RefCell, fmt::Write};
use tavern_catalog::HAS_PROVIDER;
use tavern_core::query::Target;
use tavern_session::{Command, Mode, Session};
use taverngym::cards::try_db;

// Move the final encoded view into the publication alongside its side
// records. Transient rows cannot be reconstructed from a later Game.
type Slot = RefCell<Session<(String, Records)>>;
thread_local! {
    static TABLE: Slot = const { RefCell::new(Session::new(Mode::Table)) };
    static LOBBY: Slot = const {
        let mut session = Session::new(Mode::Lobby);
        session.set_tracing(true);
        RefCell::new(session)
    };
}

struct Historical;

fn provider() -> Option<&'static dyn Provider> {
    HAS_PROVIDER.then_some(&Historical)
}

impl Provider for Historical {
    fn submit(
        &self,
        mode: Mode,
        command: Option<Command>,
        publish: &dyn Fn(&str) -> Option<i32>,
    ) -> Option<i32> {
        let slot = match mode {
            Mode::Table => &TABLE,
            Mode::Lobby => &LOBBY,
        };
        if try_db().is_none() {
            return Some(-2);
        }
        slot.with(|cell| {
            let mut session = cell.borrow_mut();
            let wire = Wire::begin();
            session.transact(command?, wire, |game, wire, step| {
                let encoded = wire.encode(game, step)?;
                Some((publish(&encoded.0)?, encoded))
            })
        })
    }

    fn pool(&self) -> Option<String> {
        LOBBY.with(|slot| {
            let state = slot.borrow();
            let (races, cards) = state.pool()?;
            let mut s = format!("T|{}\n", tribes(races));
            for d in cards {
                let kind = if d.kind == taverngym::cards::CardKind::Minion {
                    "M"
                } else {
                    "S"
                };
                writeln!(
                    s,
                    "{kind}|{}|{}|{}|{}",
                    d.dbf,
                    d.id,
                    d.tier,
                    tribes(d.races)
                )
                .ok()?;
            }
            Some(s)
        })
    }

    fn targets(&self, action: usize) -> Option<String> {
        LOBBY.with(|cell| {
            let table = cell.borrow();
            let mut s = String::new();
            for (i, target) in table.target_slots(action)? {
                let (zone, index) = match target {
                    Target::Board(j) => ("B", j),
                    Target::Shop(j) => ("S", j),
                    Target::Hand(j) => ("H", j),
                };
                writeln!(s, "{zone}|{index}|{i}").ok()?;
            }
            Some(s)
        })
    }

    fn with_records(&self, read: &mut dyn FnMut(&Records)) {
        LOBBY.with(|slot| {
            if let Some((_, records)) = slot.borrow().last() {
                read(records);
            }
        })
    }

    fn activation_cost(&self, name: &str) -> i32 {
        let Some(id) = try_db().and_then(|cards| cards.find(name)) else {
            return -2;
        };
        taverngym::script::script(id)
            .and_then(|s| s.activate)
            .map_or(-1, |a| a.0 as i32)
    }
}

#[cfg(test)]
mod tests;
#[cfg(test)]
mod catalog_checks;
