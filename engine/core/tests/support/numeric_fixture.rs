// Shared only by the numeric tests, example and opt-in ABI probe.
// Keep all inputs local to this fixture, never the library.
use tavern_core::{
    Command::{self, Play},
    Mode, Observer, Rules, Session, Status, Step, Watch,
    query::TargetQuery,
    rule::{Action, Rule},
};

const OFFERS: &str = include_str!("../offers.rules");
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
            offers: offers(OFFERS)?,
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

#[allow(dead_code)] // The ABI probe supplies a fallible publication callback instead.
fn submit(lobby: &mut Lobby, command: Command) -> Option<()> {
    lobby.dispatch(command, Record::default(), |_, record, _| {
        Some(((), record))
    })
}
