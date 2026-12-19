//! A three-seat counter with no catalog, client or external dependencies.
//! Use the production dispatcher so the tests also work in a clean build.
use super::*;
use crate::query::{Target, TargetQuery};
use std::{
    cell::{Cell, RefCell},
    rc::Rc,
};

#[derive(Clone, Debug, PartialEq)]
struct Counter {
    pending: u8,
    auto: u8,
    value: u64,
    recording: bool,
    frames: bool,
    status: Status,
    settled: usize,
    collecting: bool,
    pending_buff: Option<crate::RecruitBuff>,
}

impl Rules for Counter {
    type View = Self;
    type Action = usize;
    type Capture = bool;
    const SEATS: usize = 3;

    fn start(seed: u64, _: bool, flags: u8) -> Option<Self> {
        Some(Self {
            pending: 1,
            auto: flags,
            value: seed,
            recording: false,
            frames: false,
            status: Status::Active,
            settled: 0,
            collecting: false,
            pending_buff: None,
        })
    }
    fn view(&self) -> &Self {
        self
    }
    fn status(&self) -> Status {
        self.status
    }
    fn ready(&self, seat: usize) -> bool {
        self.pending & (1 << seat) != 0
    }
    fn automatic(&mut self, seat: usize) -> bool {
        if self.auto & (1 << seat) == 0 {
            return false;
        }
        self.auto &= !(1 << seat);
        self.value += 100;
        if seat != 0 {
            self.pending &= !(1 << seat);
        }
        true
    }
    fn choose(&mut self, seat: usize) -> usize {
        if seat == 0 { Self::end_index() } else { seat }
    }
    fn index(action: usize) -> usize {
        action
    }
    fn legal(&mut self, _: usize, index: usize) -> bool {
        index < 4
    }
    fn play(&mut self, index: usize) -> Option<()> {
        self.frames = self.recording;
        self.value += 1;
        if index == Self::end_index() {
            self.pending = 0b110;
        }
        Some(())
    }
    fn apply_bot(&mut self, seat: usize, action: usize) -> Option<()> {
        self.value += action as u64;
        self.pending &= !(1 << seat);
        if self.pending == 0 {
            self.pending = 1;
        }
        Some(())
    }
    fn move_offer(&mut self, _: usize, _: usize) -> Option<()> {
        self.auto |= 1;
        Some(())
    }
    fn begin_effects(&mut self) {
        assert!(!self.collecting);
        self.collecting = true;
    }
    fn finish_effects(&mut self, emit: &mut dyn FnMut(crate::effect::Effect)) {
        assert!(self.collecting);
        self.collecting = false;
        if let Some(row) = self.pending_buff.take() {
            emit(crate::effect::Effect::Buff(row));
            if row.target == 36 {
                emit(crate::effect::Effect::Hero(crate::effect::HeroWrite {
                    turn: row.turn,
                    phase: crate::effect::Phase::Recruit,
                    op: crate::effect::HeroOp::HeroDamage,
                    seat: row.seat,
                    source: None,
                    before: [30, 1],
                    after: [30, 0],
                }));
            }
        }
    }
    fn grant(&mut self, id: u32) -> Option<()> {
        if self.collecting {
            self.pending_buff = Some(crate::RecruitBuff {
                turn: 1,
                seat: 0,
                zone: crate::BuffZone::Hand,
                source: None,
                target: id,
                entity: 9,
                before: [1, 1, 1],
                after: [2, 1, 1],
            });
        }
        self.value += u64::from(id);
        Some(())
    }
    fn reroll(&mut self, _: usize) -> Option<()> {
        None
    }
    fn end_index() -> usize {
        3
    }
    fn prepare(&mut self, _: Mode, record: bool) -> bool {
        let previous = self.recording;
        self.recording |= record;
        previous
    }
    fn settle(&mut self, previous: &bool, advanced: bool, _: &mut Step) {
        self.recording = *previous;
        if advanced {
            self.settled += 1;
        }
    }
    fn release_replay(&mut self, previous: bool) {
        assert!(self.frames);
        if !previous {
            self.frames = false;
        }
    }
}

// Simulate an insertion, a blocked choice and a prompt whose final ID
// lies outside the mask. Only the trial copy has the extra board slot.
impl TargetQuery for Counter {
    fn target_prompt(&self) -> Option<(&[u32], Vec<bool>)> {
        if self.pending != 0b110 {
            return None;
        }
        let ids: &[u32] = match self.value {
            1 => &[90, 40, 22, 20, 22, 81, 91, 92],
            2 => &[90, 40, 999],
            _ => return Some((&[90], Vec::new())),
        };
        Some((
            ids,
            vec![false, false, true, false, true, true, true, true, true],
        ))
    }

    fn choice_index(ordinal: usize) -> usize {
        ordinal + 2
    }

    fn board_ids(&self) -> impl Iterator<Item = u32> {
        (self.pending == 0b110)
            .then_some(99)
            .into_iter()
            .chain([90, 91])
    }

    fn shop_ids(&self) -> impl Iterator<Item = (u32, Option<u32>)> {
        [(20, Some(22)), (22, None), (90, None)].into_iter()
    }

    fn hand_ids(&self) -> impl Iterator<Item = u32> {
        [22, 81].into_iter()
    }
}

#[derive(Debug, PartialEq)]
enum Event {
    Watch(Watch),
    Begin(usize),
    Selected(usize),
    End(usize),
    Replay(u64),
}
use Event::{Begin, End, Replay, Selected};

#[derive(Default)]
struct Probe {
    events: RefCell<Vec<Event>>,
    capture_policy: bool,
    reject: Option<usize>,
    watching: Rc<Cell<bool>>,
}

struct Guard(Rc<Cell<bool>>);

impl Drop for Guard {
    fn drop(&mut self) {
        assert!(self.0.replace(false));
    }
}

impl Observer<Counter, usize> for Probe {
    type Guard = Guard;
    type Decision = usize;
    fn watch(&self, kind: Watch) -> Guard {
        assert!(!self.watching.replace(true));
        self.events.borrow_mut().push(Event::Watch(kind));
        Guard(self.watching.clone())
    }
    fn begin_bot(&self, _: &Counter, seat: usize) -> usize {
        assert!(!self.watching.get());
        self.events.borrow_mut().push(Begin(seat));
        seat
    }
    fn selected(&self, _: &Counter, _: &mut usize, action: usize) {
        self.events.borrow_mut().push(Selected(action));
    }
    fn end_bot(&mut self, _: &Counter, seat: usize) -> Option<()> {
        self.events.get_mut().push(End(seat));
        (self.reject != Some(seat)).then_some(())
    }
    fn capture_policy_replay(&self) -> bool {
        self.capture_policy
    }
    fn replay(&mut self, view: &Counter) -> Option<()> {
        assert!(!self.watching.get());
        assert!(!view.recording && view.frames);
        self.events.get_mut().push(Replay(view.value));
        Some(())
    }
}

type Table = Session<Counter, Vec<Event>>;

fn submit(table: &mut Table, command: Command) -> Option<u64> {
    table.dispatch(command, Probe::default(), |state, observer, _| {
        assert!(!state.recording && !state.frames);
        assert!(!observer.watching.get());
        Some((state.value, observer.events.into_inner()))
    })
}

fn open(mode: Mode, flags: u8) -> Table {
    let mut table = Table::new(mode);
    let cmd = Command::Start {
        seed: 0,
        four: mode == Mode::Lobby,
        flags,
    };
    submit(&mut table, cmd).unwrap();
    table
}

#[test]
fn policy_capture_is_transactional_and_opt_in() {
    for (tracing, capture, expected) in [
        (false, true, false),
        (true, false, false),
        (true, true, true),
    ] {
        let mut table = open(Mode::Lobby, 0);
        table.set_tracing(tracing);
        let before = table.snapshot().unwrap().revision;
        let probe = || Probe {
            capture_policy: capture,
            ..Probe::default()
        };
        let failed: Option<()> = table.dispatch(Command::Policy, probe(), |_, _, _| None);
        assert_eq!(failed, None);
        assert_eq!(table.snapshot().unwrap().revision, before);
        assert_eq!(table.current().unwrap().value, 0);
        table
            .dispatch(Command::Policy, probe(), |state, observer, _| {
                assert!(!state.recording && !state.frames);
                Some(((), observer.events.into_inner()))
            })
            .unwrap();
        let mut control = open(Mode::Lobby, 0);
        submit(&mut control, Command::Policy).unwrap();
        assert_eq!(table.current(), control.current());
        let snapshots = table
            .last()
            .unwrap()
            .iter()
            .filter(|e| matches!(e, Replay(_)))
            .count();
        assert_eq!(snapshots, usize::from(expected));
        let result = table.snapshot().unwrap();
        assert_eq!(result.revision.step(), before.step() + 1);
        assert_eq!(
            result
                .events
                .unwrap_or_default()
                .contains(&TraceEvent::ReplayReady),
            expected
        );
    }
}

#[test]
fn preview_uses_original_slots_and_unfiltered_choice_indexes() {
    let empty = Table::new(Mode::Lobby);
    assert_eq!(empty.target_slots(0), None);
    let table = open(Mode::Lobby, 0);
    let before = table.current().unwrap().clone();
    for _ in 0..2 {
        assert_eq!(
            table.target_slots(3).unwrap(),
            [
                (0, Target::Board(0)),
                (2, Target::Shop(0)),
                (3, Target::Shop(0)),
                (4, Target::Shop(0)),
                (5, Target::Hand(1)),
                (6, Target::Board(1)),
            ]
        );
        assert_eq!(table.target_slots(0), Some(vec![]));
        assert_eq!(table.target_slots(usize::MAX), None);
    }
    assert_eq!(table.current(), Some(&before));
    assert!(table.last().unwrap().is_empty());
}

#[test]
fn unmapped_or_fully_masked_targets_produce_no_partial_list() {
    let mut table = open(Mode::Lobby, 0);
    submit(&mut table, Command::Play(0)).unwrap();
    assert_eq!(table.preview_targets(3).unwrap(), [(0, 90), (2, 999)]);
    assert_eq!(table.target_slots(3), Some(vec![]));
    submit(&mut table, Command::Play(0)).unwrap();
    assert_eq!(table.preview_targets(3), Some(vec![]));
    assert_eq!(table.target_slots(3), Some(vec![]));
}

#[test]
fn invalid_commands_never_reach_the_backend_or_replace_records() {
    let mut table = open(Mode::Table, 0);
    let before = table.current().unwrap().clone();
    for command in [
        Command::Grant(9),
        Command::MoveOffer { from: 0, to: 1 },
        Command::Reroll(0),
        Command::Start {
            seed: 4,
            four: false,
            flags: 1,
        },
    ] {
        assert_eq!(
            table.transact::<()>(command, |_, _, _| unreachable!(), |_, _| unreachable!()),
            None
        );
    }
    assert_eq!(submit(&mut table, Command::Play(4)), None);
    assert_eq!(table.current(), Some(&before));
    assert!(table.last().unwrap().is_empty());
}

#[test]
fn mixed_effects_preserve_order_even_when_reply_is_unchanged() {
    use crate::effect::{Effect, HeroOp, HeroWrite};
    let mut table = open(Mode::Lobby, 4);
    table.set_tracing(true);
    assert_eq!(submit(&mut table, Command::Grant(36)), Some(36));
    let rows: Vec<_> = table
        .snapshot()
        .unwrap()
        .events
        .unwrap()
        .iter()
        .filter_map(TraceEvent::effect)
        .collect();
    assert!(matches!(
        rows.as_slice(),
        [
            Effect::Buff(_),
            Effect::Hero(HeroWrite {
                op: HeroOp::HeroDamage,
                ..
            })
        ]
    ));
}

#[test]
fn buff_writes_publish_only_with_their_transaction() {
    let mut table = open(Mode::Lobby, 4);
    table.set_tracing(true);
    let revision = table.snapshot().unwrap().revision;
    let grant = Command::Grant(35);
    let rejected: Option<()> = table.dispatch(grant, Probe::default(), |_, _, _| None);
    assert!(rejected.is_none());
    assert_eq!(table.snapshot().unwrap().revision, revision);
    assert!(table.snapshot().unwrap().events.is_none());
    assert_eq!(submit(&mut table, grant), Some(35));
    assert!(matches!(
        table.snapshot().unwrap().events.unwrap(),
        [
            TraceEvent::Grant,
            TraceEvent::Buff(crate::RecruitBuff { target: 35, .. }),
            TraceEvent::Settled { advanced: true }
        ]
    ));
    table.set_tracing(false);
    assert_eq!(submit(&mut table, grant), Some(70));
    assert!(table.snapshot().unwrap().events.is_none());
    assert!(!table.current().unwrap().collecting);
}

#[test]
fn automatic_seat_is_observed_without_an_explicit_choice() {
    let mut table = open(Mode::Lobby, 2);
    assert_eq!(submit(&mut table, Command::Play(3)), Some(103));
    assert_eq!(
        table.last().unwrap(),
        &[
            Event::Watch(Watch::End),
            Begin(1),
            End(1),
            Begin(2),
            Selected(2),
            End(2),
            Replay(103),
        ]
    );
}

#[test]
fn policy_and_plain_table_do_not_record_explicit_replays() {
    let mut lobby = open(Mode::Lobby, 0);
    let mut plain = open(Mode::Table, 0);
    assert_eq!(submit(&mut lobby, Command::Policy), Some(4));
    assert_eq!(submit(&mut plain, Command::Play(3)), Some(4));
    let bots = [Begin(1), Selected(1), End(1), Begin(2), Selected(2), End(2)];
    assert_eq!(plain.last().unwrap(), &bots);
    let events = lobby.last().unwrap();
    assert_eq!(events[0], Event::Watch(Watch::Recruit));
    assert_eq!(&events[1..], &bots);
}

#[test]
fn moving_skips_automatic_work_then_read_advances_without_replacing_records() {
    let mut table = open(Mode::Lobby, 0);
    table.set_tracing(true);
    let command = Command::MoveOffer { from: 0, to: 1 };
    assert_eq!(submit(&mut table, command), Some(0));
    let moved = table.snapshot().unwrap().revision;
    assert_eq!(table.current().unwrap().settled, 1);
    assert_eq!(submit(&mut table, Command::Read), Some(100));
    let read = table.snapshot().unwrap();
    assert_eq!(read.revision.step(), moved.step() + 1);
    assert_eq!(read.published.revision, moved);
    assert_eq!(
        read.published.events().unwrap(),
        [
            TraceEvent::MoveOffer,
            TraceEvent::Settled { advanced: false }
        ]
    );
    assert_eq!(
        read.events.unwrap(),
        [
            TraceEvent::Read,
            TraceEvent::Automatic(0),
            TraceEvent::Settled { advanced: true }
        ]
    );
    assert!(
        table
            .dispatch_at::<(), _>(
                moved,
                Command::Grant(5),
                Probe::default(),
                |_, _, _| panic!("accepted a pre-read action")
            )
            .is_none()
    );
    assert_eq!(table.current().unwrap().settled, 2);
    assert_eq!(submit(&mut table, Command::Grant(5)), Some(105));
    assert_eq!(submit(&mut table, Command::Read), Some(105));
    assert_eq!(table.last().unwrap(), &[Event::Watch(Watch::Grant)]);
}

#[test]
fn failed_second_bot_record_leaves_the_entire_turn_retryable() {
    let mut table = open(Mode::Lobby, 0);
    let mut control = open(Mode::Lobby, 0);
    let prior = table.snapshot().unwrap().revision;
    table.set_tracing(true);
    let cmd = Command::Play(3);
    let probe = Probe {
        reject: Some(2),
        ..Probe::default()
    };
    assert_eq!(
        table.dispatch::<(), _>(cmd, probe, |_, _, _| unreachable!()),
        None
    );
    assert_eq!(table.current(), control.current());
    assert_eq!(table.last(), control.last());
    assert_eq!(table.snapshot().unwrap().revision, prior);
    assert!(table.snapshot().unwrap().events.is_none());
    assert_eq!(submit(&mut table, cmd), submit(&mut control, cmd));
    assert_eq!(table.current(), control.current());
    assert_eq!(table.last(), control.last());
    let snapshot = table.snapshot().unwrap();
    assert_eq!(snapshot.revision.step(), prior.step() + 1);
    assert_eq!(
        snapshot.events.unwrap(),
        [
            TraceEvent::Play,
            TraceEvent::Bot(1),
            TraceEvent::Bot(2),
            TraceEvent::Settled { advanced: true },
            TraceEvent::ReplayReady
        ]
    );
    assert!(control.snapshot().unwrap().events.is_none());
}

#[test]
fn checked_actions_reject_other_sessions_and_duplicate_requests() {
    let mut table = open(Mode::Lobby, 2);
    let other = open(Mode::Lobby, 2);
    table.set_tracing(true);
    let rev = table.snapshot().unwrap().revision;
    let foreign = other.snapshot().unwrap().revision;
    let act = |table: &mut Table, version| {
        table.dispatch_at(
            version,
            Command::Play(3),
            Probe::default(),
            |state, probe, _| Some((state.value, probe.events.into_inner())),
        )
    };
    assert_eq!(act(&mut table, foreign), None);
    assert_eq!(act(&mut table, rev), Some(103));
    assert_eq!(act(&mut table, rev), None);
    let snapshot = table.snapshot().unwrap();
    assert_eq!(snapshot.position.value, 103);
    assert_eq!(
        snapshot.events.unwrap(),
        [
            TraceEvent::Play,
            TraceEvent::Automatic(1),
            TraceEvent::Bot(2),
            TraceEvent::Settled { advanced: true },
            TraceEvent::ReplayReady
        ]
    );
    assert_eq!(snapshot.published.events(), snapshot.events);
    assert!(table.published_at(rev).is_none());
}

#[test]
fn scheduler_stops_before_extra_work_and_rechecks_only_within_budget() {
    let advance = |next: &mut Counter, observer: &mut Probe, limit| {
        super::advance(next, observer, limit, &mut Trace::default())
    };
    let mut state = Counter::start(0, false, 0).unwrap();
    let mut probe = Probe::default();
    state.pending = 0b111;
    assert_eq!(advance(&mut state, &mut probe, 1), Some(()));
    assert_eq!(state.pending, 0b111);
    state.pending = 0b100;
    assert_eq!(advance(&mut state, &mut probe, 1), None);
    assert_eq!(state.pending, 1);
    assert_eq!(advance(&mut state, &mut probe, 1), Some(()));
    state.pending = 0;
    assert_eq!(advance(&mut state, &mut probe, 1), None);
    state.status = Status::Finished;
    assert_eq!(advance(&mut state, &mut probe, 1), Some(()));
    state.status = Status::Invalid;
    assert_eq!(advance(&mut state, &mut probe, 1), None);
}
