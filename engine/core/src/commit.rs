//! In-process revision tokens and the last successful publication.
//! No clock, seed, card definition or serialized state enters a trace.
use crate::Command;
use std::sync::atomic::{AtomicU64, Ordering};

static NEXT_SESSION: AtomicU64 = AtomicU64::new(1);

/// Only compare tokens within the same engine process. The private owner
/// separates independent sessions even when they start with the same seed.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Revision {
    owner: u64,
    game: u64,
    step: u64,
}

impl Revision {
    pub fn game(self) -> u64 {
        self.game
    }

    pub fn step(self) -> u64 {
        self.step
    }

    pub(crate) fn next(previous: Option<Self>, restart: bool) -> Option<Self> {
        match previous {
            None if restart => {
                let owner = NEXT_SESSION
                    .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| n.checked_add(1))
                    .ok()?;
                Some(Self {
                    owner,
                    game: 1,
                    step: 1,
                })
            }
            None => None,
            Some(old) if restart => Some(Self {
                game: old.game.checked_add(1)?,
                step: 1,
                ..old
            }),
            Some(old) => Some(Self {
                step: old.step.checked_add(1)?,
                ..old
            }),
        }
    }
}

/// Identifiers are local to a rules provider and a single game.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum BuffZone {
    Board,
    Hand,
    Shop,
    /// Persistent copy, distinct from a temporary combat board.
    Reserve,
}

/// An effective write, recorded before nested listeners run. The target is
/// the zone handle. Its underlying entity can have a different identity.
/// Stats use [attack, current health, maximum health] in both snapshots.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RecruitBuff {
    pub turn: u32,
    pub seat: usize,
    pub zone: BuffZone,
    pub source: Option<u16>,
    pub target: u32,
    pub entity: u32,
    pub before: [i32; 3],
    pub after: [i32; 3],
}

/// Events are ordered by offset within a revision, not by rendered frame.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum TraceEvent {
    Start,
    Read,
    Policy,
    Play,
    Reroll,
    Grant,
    MoveOffer,
    Automatic(usize),
    Bot(usize),
    Buff(RecruitBuff),
    Effect(crate::effect::Effect),
    Settled { advanced: bool },
    ReplayReady,
}

impl TraceEvent {
    /// Unified effect view, including the original M4 recruit event variant.
    pub fn effect(&self) -> Option<crate::effect::Effect> {
        match *self {
            Self::Buff(row) => Some(crate::effect::Effect::Buff(row)),
            Self::Effect(effect) => Some(effect),
            _ => None,
        }
    }
}

impl From<Command> for TraceEvent {
    fn from(command: Command) -> Self {
        match command {
            Command::Start { .. } => Self::Start,
            Command::Read => Self::Read,
            Command::Policy => Self::Policy,
            Command::Play(_) => Self::Play,
            Command::Reroll(_) => Self::Reroll,
            Command::Grant(_) => Self::Grant,
            Command::MoveOffer { .. } => Self::MoveOffer,
        }
    }
}

#[derive(Default)]
pub(crate) struct Trace(Option<Vec<TraceEvent>>);

impl Trace {
    pub fn begin(enabled: bool, command: Command) -> Self {
        Self(enabled.then(|| vec![command.into()]))
    }

    pub fn push(&mut self, event: TraceEvent) {
        if let Some(items) = &mut self.0 {
            items.push(event);
        }
    }

    pub fn enabled(&self) -> bool {
        self.0.is_some()
    }

    fn events(&self) -> Option<&[TraceEvent]> {
        self.0.as_deref()
    }
}

/// One accepted non-Read result. No growing per-game action log.
pub struct Publication<R> {
    pub revision: Revision,
    pub records: R,
    trace: Trace,
}

impl<R> Publication<R> {
    pub fn events(&self) -> Option<&[TraceEvent]> {
        self.trace.events()
    }
}

/// A legacy Read can advance the position without replacing the publication.
/// The current events and publication events then belong to different steps.
pub struct Snapshot<'a, V, R> {
    pub revision: Revision,
    pub position: &'a V,
    pub events: Option<&'a [TraceEvent]>,
    pub published: &'a Publication<R>,
}

pub(crate) struct Head<P, R> {
    pub position: P,
    pub published: Publication<R>,
    read: Option<(Revision, Trace)>,
}

impl<P, R> Head<P, R> {
    pub fn publish(position: P, revision: Revision, records: R, trace: Trace) -> Self {
        Self {
            position,
            published: Publication {
                revision,
                records,
                trace,
            },
            read: None,
        }
    }

    pub fn advance_read(&mut self, position: P, revision: Revision, trace: Trace) {
        self.position = position;
        self.read = Some((revision, trace));
    }

    pub fn snapshot(&self) -> Snapshot<'_, P, R> {
        let (revision, events) = match &self.read {
            Some((revision, trace)) => (*revision, trace.events()),
            None => (self.published.revision, self.published.events()),
        };
        Snapshot {
            revision,
            position: &self.position,
            events,
            published: &self.published,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn revisions_never_wrap_or_alias_a_previous_game() {
        let last = Revision {
            owner: 7,
            game: u64::MAX,
            step: u64::MAX,
        };
        assert_eq!(Revision::next(Some(last), false), None);
        assert_eq!(Revision::next(Some(last), true), None);
        assert_eq!(Revision::next(None, false), None);
        let final_step = Revision { game: 1, ..last };
        let next = Revision::next(Some(final_step), true).unwrap();
        assert_eq!((next.game(), next.step()), (2, 1));
    }
}
