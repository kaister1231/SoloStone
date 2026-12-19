//! Only this test provides the numbers and settlement rule. The real driver
//! schedules the opposing seat and publishes the response and replay together.
use tavern_core::{
    Command::{self, Play},
    Mode, Observer, Rules, Session, Status, Step, TraceEvent, Watch,
    query::{Target, TargetQuery},
    rule::{Action, Rule},
};

const END: usize = 0;
const RECRUIT: usize = 1;
const FIRST_PICK: usize = 2;
const IDS: [u32; 3] = [61, 73, 85];
// This small provider supports only a self-strength change. Validate the
// complete table before starting, then freeze its values for the session.
fn offers(rows: &str) -> Option<[(u8, u8); 3]> {
    let mut fields = rows.lines();
    let mut result = [(0, 0); 3];
    for offer in &mut result {
        let (cost, row) = fields.next()?.split_once(' ')?;
        let rule = Rule::<u32>::parse_v1(row, None).ok()?;
        let Action::BuffSelf { attack, health: 0 } = rule.resolve(false) else {
            return None;
        };
        *offer = (cost.parse().ok()?, attack);
    }
    fields.next().is_none().then_some(result)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum Phase {
    Open,
    Selecting,
    Recruited,
    Opponent,
    Finished,
}

#[derive(Clone, Debug, Eq, PartialEq)]
struct Fixture {
    phase: Phase,
    offers: [(u8, u8); 3],
    credits: u8,
    strengths: [u8; 2],
    places: Option<[u8; 2]>,
}

impl Rules for Fixture {
    type View = Self;
    type Action = usize;
    type Capture = ();
    const SEATS: usize = 2;

    fn start(seed: u64, _: bool, _: u8) -> Option<Self> {
        Some(Self {
            phase: Phase::Open,
            offers: offers(&std::fs::read_to_string("tests/offers.rules").ok()?)?,
            credits: 2,
            strengths: [0, u8::try_from(seed).ok()?],
            places: None,
        })
    }
    fn view(&self) -> &Self {
        self
    }
    fn status(&self) -> Status {
        if self.phase == Phase::Finished {
            Status::Finished
        } else {
            Status::Active
        }
    }
    fn ready(&self, seat: usize) -> bool {
        match self.phase {
            Phase::Finished => false,
            Phase::Opponent => seat == 1,
            _ => seat == 0,
        }
    }
    fn automatic(&mut self, _: usize) -> bool {
        false
    }
    fn choose(&mut self, seat: usize) -> usize {
        assert_eq!(seat, 1);
        END
    }
    fn index(action: usize) -> usize {
        action
    }
    fn legal(&mut self, seat: usize, action: usize) -> bool {
        if !self.ready(seat) {
            return false;
        }
        match self.phase {
            Phase::Open => action == RECRUIT,
            Phase::Selecting => action
                .checked_sub(FIRST_PICK)
                .and_then(|i| self.offers.get(i))
                .is_some_and(|&(cost, _)| cost <= self.credits),
            Phase::Recruited | Phase::Opponent => action == END,
            Phase::Finished => false,
        }
    }
    fn play(&mut self, action: usize) -> Option<()> {
        self.phase = match action {
            RECRUIT => Phase::Selecting,
            END => Phase::Opponent,
            pick => {
                let (cost, strength) = self.offers[pick - FIRST_PICK];
                self.credits -= cost;
                self.strengths[0] = strength;
                Phase::Recruited
            }
        };
        Some(())
    }
    fn apply_bot(&mut self, seat: usize, action: usize) -> Option<()> {
        assert_eq!((seat, action), (1, END));
        let [left, right] = self.strengths;
        self.places = Some(if left >= right { [1, 2] } else { [2, 1] });
        self.phase = Phase::Finished;
        Some(())
    }
    fn move_offer(&mut self, _: usize, _: usize) -> Option<()> {
        None
    }
    fn grant(&mut self, _: u32) -> Option<()> {
        None
    }
    fn reroll(&mut self, _: usize) -> Option<()> {
        None
    }
    fn end_index() -> usize {
        END
    }
    fn prepare(&mut self, _: Mode, _: bool) {}
    fn settle(&mut self, _: &(), _: bool, _: &mut Step) {}
    fn release_replay(&mut self, _: ()) {}
}

impl TargetQuery for Fixture {
    fn target_prompt(&self) -> Option<(&[u32], Vec<bool>)> {
        if self.phase != Phase::Selecting {
            return None;
        }
        let mut mask = vec![false; FIRST_PICK];
        mask.extend(self.offers.map(|(cost, _)| cost <= self.credits));
        Some((&IDS, mask))
    }
    fn choice_index(ordinal: usize) -> usize {
        FIRST_PICK + ordinal
    }
    fn board_ids(&self) -> impl Iterator<Item = u32> {
        std::iter::empty()
    }
    fn hand_ids(&self) -> impl Iterator<Item = u32> {
        std::iter::empty()
    }
    fn shop_ids(&self) -> impl Iterator<Item = (u32, Option<u32>)> {
        IDS.into_iter().map(|id| (id, None))
    }
}

#[derive(Debug, Default, PartialEq)]
struct Record {
    replay: Option<[u8; 2]>,
}

impl Observer<Fixture, usize> for Record {
    type Guard = ();
    type Decision = ();
    fn watch(&self, _: Watch) {}
    fn begin_bot(&self, _: &Fixture, _: usize) {}
    fn selected(&self, _: &Fixture, _: &mut (), _: usize) {}
    fn end_bot(&mut self, _: &Fixture, _: ()) -> Option<()> {
        Some(())
    }
    fn replay(&mut self, view: &Fixture) -> Option<()> {
        assert_eq!(view.status(), Status::Finished);
        self.replay = Some(view.strengths);
        Some(())
    }
}

type Lobby = Session<Fixture, Record>;

fn submit(lobby: &mut Lobby, command: Command) -> Option<()> {
    lobby.dispatch(command, Record::default(), |_, record, _| {
        Some(((), record))
    })
}

#[test]
fn changing_only_a_row_changes_the_outcome_and_bad_tables_are_rejected() {
    let text = std::fs::read_to_string("tests/offers.rules").unwrap();
    let mut initial = Fixture::start(6, true, 0).unwrap();
    let mut edited = initial.clone();
    edited.offers = offers(&text.replacen("self 3 0", "self 8 0", 1)).unwrap();
    for state in [&mut initial, &mut edited] {
        for action in [RECRUIT, FIRST_PICK, END] {
            assert!(state.legal(0, action));
            state.play(action).unwrap();
        }
        state.apply_bot(1, END).unwrap();
    }
    assert_eq!(initial.places, Some([2, 1]));
    assert_eq!(edited.places, Some([1, 2]));
    assert!(offers(&text.replace("self 12 0", "gold 12")).is_none());
    assert!(offers(&text.replace("self 12 0", "self 500 0")).is_none());
    assert!(offers(&format!("{}\n1 self 1 0", text.trim_end())).is_none());
    assert!(offers("1 self 1 0").is_none());
}

#[test]
fn same_opening_different_recruits_reverse_places_and_replace_replay() {
    let mut lobby = Lobby::new(Mode::Lobby);
    lobby.set_tracing(true);
    let start = Command::Start {
        seed: 6,
        four: true,
        flags: 0,
    };
    let mut previous = None;
    for (game, slot, cost, strength, places) in [(1, 0, 1, 3, [2, 1]), (2, 2, 2, 9, [1, 2])] {
        submit(&mut lobby, start).unwrap();
        let opening = lobby.snapshot().unwrap();
        let revision = opening.revision;
        assert_eq!((revision.game(), revision.step()), (game, 1));
        assert_eq!(opening.position.credits, 2);
        assert_eq!(opening.position.strengths, [0, 6]);
        assert_eq!(opening.position.places, None);
        assert_eq!(opening.published.records.replay, None);
        if let Some(stale) = previous {
            assert!(lobby.published_at(stale).is_none());
            let rejected = lobby.dispatch_at::<(), _>(
                stale,
                Play(RECRUIT),
                Record::default(),
                |_, _, _| unreachable!(),
            );
            assert!(rejected.is_none());
        }
        previous = Some(revision);
        let picks = lobby.target_slots(RECRUIT).unwrap();
        assert_eq!(picks, [(0, Target::Shop(0)), (2, Target::Shop(2))]);
        assert_eq!(lobby.snapshot().unwrap().revision, revision);
        assert_eq!(lobby.current().unwrap().phase, Phase::Open);

        submit(&mut lobby, Play(RECRUIT)).unwrap();
        let selection = lobby.snapshot().unwrap().revision;
        for invalid in [END, FIRST_PICK + 1, usize::MAX] {
            assert_eq!(submit(&mut lobby, Play(invalid)), None);
            assert_eq!(lobby.snapshot().unwrap().revision, selection);
        }
        submit(&mut lobby, Play(Fixture::choice_index(slot))).unwrap();
        assert_eq!(lobby.current().unwrap().credits, 2 - cost);
        assert_eq!(lobby.last().unwrap().replay, None);
        submit(&mut lobby, Play(END)).unwrap();
        let result = lobby.snapshot().unwrap();
        assert_eq!(result.position.places, Some(places));
        assert_eq!(result.published.records.replay, Some([strength, 6]));
        assert_eq!(
            result.events.unwrap(),
            [
                TraceEvent::Play,
                TraceEvent::Bot(1),
                TraceEvent::Settled { advanced: true },
                TraceEvent::ReplayReady,
            ]
        );
        let terminal = result.revision;
        assert_eq!(submit(&mut lobby, Play(END)), None);
        submit(&mut lobby, Command::Read).unwrap();
        assert_eq!(
            lobby.published_at(terminal).unwrap().records.replay,
            Some([strength, 6])
        );
    }
}
