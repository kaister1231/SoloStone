//! Transactional, in-process table. The ABI adapter owns the encoding and observer callbacks.
mod backend;
mod policy;
mod position;
mod query;
#[cfg(test)]
mod tests;

use position::Position;
use taverngym::{Action, Game};

pub use policy::placements;
pub use position::{PRESET, gallery};

pub use tavern_core::{
    BuffZone, Command, Mode, Observer, Publication, RecruitBuff, Revision, SHOP_STRIDE, Snapshot,
    Step, TraceEvent, Watch,
};

/// Historical rules adapter. The common core owns the transaction.
pub struct Session<R, const CLASSIC: bool = false> {
    state: tavern_core::Session<Position<CLASSIC>, R>,
}

impl<R> Session<R> {
    pub const fn new(mode: Mode) -> Self {
        Self {
            state: tavern_core::Session::new(mode),
        }
    }

    /// Reproduce pre-difficulty game traces without changing another table's bots.
    pub const fn classic(mode: Mode) -> Session<R, true> {
        Session {
            state: tavern_core::Session::new(mode),
        }
    }
}

impl<R, const CLASSIC: bool> Session<R, CLASSIC> {
    pub fn game(&self) -> Option<&Game> {
        self.state.current().map(|s| &s.game)
    }

    pub fn last(&self) -> Option<&R> {
        self.state.last()
    }

    pub const fn set_tracing(&mut self, enabled: bool) {
        self.state.set_tracing(enabled);
    }

    pub fn snapshot(&self) -> Option<Snapshot<'_, Game, R>> {
        let snapshot = self.state.snapshot()?;
        Some(Snapshot {
            revision: snapshot.revision,
            position: &snapshot.position.game,
            events: snapshot.events,
            published: snapshot.published,
        })
    }

    pub fn published_at(&self, revision: Revision) -> Option<&Publication<R>> {
        self.state.published_at(revision)
    }

    pub fn transact_at<T, O: Observer<Game, Action>>(
        &mut self,
        expected: Revision,
        command: Command,
        observer: O,
        publish: impl FnOnce(&Game, O, Step) -> Option<(T, R)>,
    ) -> Option<T> {
        self.state.dispatch_at(expected, command, observer, publish)
    }

    /// Run the entire command on a private copy. Encoding or capacity failure
    /// in publish must leave the previous position and all records intact.
    pub fn transact<T, O: Observer<Game, Action>>(
        &mut self,
        command: Command,
        observer: O,
        publish: impl FnOnce(&Game, O, Step) -> Option<(T, R)>,
    ) -> Option<T> {
        self.state.dispatch(command, observer, publish)
    }
}
