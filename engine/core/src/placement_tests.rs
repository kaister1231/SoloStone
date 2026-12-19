use super::*;

#[derive(Clone, Copy)]
enum Case {
    Finish,
    Stopped,
    Idle,
    Reject,
    Loop,
}

#[derive(Clone)]
struct Table {
    case: Case,
    recording: bool,
    steps: usize,
}

impl Table {
    fn new(case: Case) -> Self {
        Self {
            case,
            recording: true,
            steps: 0,
        }
    }
}

impl Playout for Table {
    type State = Self;
    const SEATS: usize = 4;

    fn unrecorded(mut state: Self) -> Self {
        state.recording = false;
        state
    }

    fn is_over(&self) -> bool {
        matches!(self.case, Case::Finish) && self.steps == 2
    }

    fn stopped(&self) -> bool {
        matches!(self.case, Case::Stopped)
    }

    fn ready(&self, seat: usize) -> bool {
        assert!(!self.recording && !self.stopped() && !self.is_over());
        assert!((1..4).contains(&seat));
        match self.case {
            Case::Idle => false,
            Case::Finish if self.steps > 0 => seat == 3,
            _ => true,
        }
    }

    fn automatic(&mut self, seat: usize) -> bool {
        if matches!(self.case, Case::Loop) || (matches!(self.case, Case::Finish) && self.steps == 0)
        {
            assert_eq!(seat, 1);
            self.steps += 1;
            return true;
        }
        false
    }

    fn play_bot(&mut self, seat: usize) -> Option<()> {
        if matches!(self.case, Case::Reject) {
            assert_eq!((self.steps, seat), (0, 1));
            self.steps += 1;
            return None;
        }
        assert_eq!((self.steps, seat), (1, 3));
        self.steps += 1;
        Some(())
    }

    fn standings(&self) -> impl Iterator<Item = (bool, u8)> {
        let expected = match self.case {
            Case::Finish => 2,
            Case::Stopped | Case::Idle => 0,
            Case::Reject => 1,
            Case::Loop => 24_000,
        };
        assert_eq!(self.steps, expected);
        [(false, 4), (true, 0), (false, 0), (true, 2)].into_iter()
    }
}

#[test]
fn first_ready_opponent_then_rescan_after_automatic_work() {
    let live = Table::new(Case::Finish);
    assert_eq!(project::<Table>(&live), [4, 1, 0, 2]);
    assert!(live.recording);
    assert_eq!(live.steps, 0);
}

#[test]
fn incomplete_tables_keep_known_ranks_and_never_guess_a_winner() {
    for case in [Case::Stopped, Case::Idle, Case::Reject] {
        assert_eq!(project::<Table>(&Table::new(case)), [4, 0, 0, 2]);
    }
}

#[test]
fn automatic_work_also_consumes_the_bounded_simulation_budget() {
    assert_eq!(project::<Table>(&Table::new(Case::Loop)), [4, 0, 0, 2]);
}
