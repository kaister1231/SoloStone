//! Provider-independent command and commit protocol shared by both builds.
mod commit;
mod driver;
pub mod effect;
pub mod lobby;
pub mod placement;
pub mod practice;
pub mod query;
pub mod rule;
pub mod resolution;

pub use commit::{BuffZone, Publication, RecruitBuff, Revision, Snapshot, TraceEvent};
use commit::{Head, Trace};
pub use driver::{Observer, Rules, Status, Watch};
use std::time::Instant;

pub const SHOP_STRIDE: usize = 16;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    Table,
    Lobby,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Command {
    Start { seed: u64, four: bool, flags: u8 },
    Read,
    Policy,
    Play(usize),
    Reroll(usize),
    Grant(u32),
    MoveOffer { from: usize, to: usize },
}

#[derive(Default)]
pub struct Step {
    pub setup_ns: u64,
    pub advance_ns: u64,
    pub combat_ns: u64,
    pub frames_ns: u64,
    pub replay_ns: u64,
}

/// The position and its published side records have a single owner.
/// P must clone all mutable state, including hidden reserves and randomness.
pub struct Session<P, R> {
    mode: Mode,
    live: Option<Head<P, R>>,
    tracing: bool,
}

impl<P: Clone, R> Session<P, R> {
    pub const fn new(mode: Mode) -> Self {
        Self {
            mode,
            live: None,
            tracing: false,
        }
    }

    pub fn mode(&self) -> Mode {
        self.mode
    }

    pub fn current(&self) -> Option<&P> {
        Some(&self.live.as_ref()?.position)
    }

    pub fn last(&self) -> Option<&R> {
        Some(&self.live.as_ref()?.published.records)
    }

    /// Changes only future commits. Disabled traces allocate no event buffer.
    pub const fn set_tracing(&mut self, enabled: bool) {
        self.tracing = enabled;
    }

    pub fn snapshot(&self) -> Option<Snapshot<'_, P, R>> {
        Some(self.live.as_ref()?.snapshot())
    }

    /// Reuse an accepted result after a delivery failure without replaying it.
    pub fn published_at(&self, revision: Revision) -> Option<&Publication<R>> {
        let last = &self.live.as_ref()?.published;
        (last.revision == revision).then_some(last)
    }

    /// Execute and publish against a private position. A failed start, rejected
    /// command or failed encoding leaves both committed values untouched.
    pub fn transact<T>(
        &mut self,
        command: Command,
        start: impl FnOnce(u64, bool, u8) -> Option<P>,
        execute_and_publish: impl FnOnce(&mut P, Step) -> Option<(T, R)>,
    ) -> Option<T> {
        self.commit(command, start, |next, step, _| {
            execute_and_publish(next, step)
        })
    }

    fn commit<T>(
        &mut self,
        command: Command,
        start: impl FnOnce(u64, bool, u8) -> Option<P>,
        execute_and_publish: impl FnOnce(&mut P, Step, &mut Trace) -> Option<(T, R)>,
    ) -> Option<T> {
        if self.mode == Mode::Table
            && matches!(
                command,
                Command::Start { four: true, .. }
                    | Command::MoveOffer { .. }
                    | Command::Grant(_)
                    | Command::Reroll(_)
            )
        {
            return None;
        }
        let started = Instant::now();
        let mut next = match command {
            Command::Start { seed, four, flags } => {
                let flags = practice::start_flags(four, flags.into())?;
                start(seed, four, flags)?
            }
            _ => self.current()?.clone(),
        };
        let step = Step {
            setup_ns: started.elapsed().as_nanos() as u64,
            ..Step::default()
        };
        // Check the revision budget before exposing even one byte to the caller.
        let revision = Revision::next(
            self.snapshot().map(|s| s.revision),
            matches!(command, Command::Start { .. }),
        )?;
        let mut trace = Trace::begin(self.tracing, command);
        let (reply, records) = execute_and_publish(&mut next, step, &mut trace)?;
        if command == Command::Read {
            // Read could only have reached this point by cloning a live position.
            let head = self.live.as_mut().expect("read without position");
            head.advance_read(next, revision, trace);
        } else {
            self.live = Some(Head::publish(next, revision, records, trace));
        }
        Some(reply)
    }
}

#[cfg(test)]
mod tests;
