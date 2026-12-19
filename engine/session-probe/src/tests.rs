use super::exports::*;

type StepFn = unsafe extern "C" fn(u64, i32, *mut u8, usize) -> i32;
type RecordFn = unsafe extern "C" fn(*mut u8, usize) -> i32;

const OPEN: &str = "S|Open|2|0|6|0|0\n";
const SELECT: &str = "S|Selecting|2|0|6|0|0\n";
const LOW: &str = "S|Recruited|1|3|6|0|0\n";
const HIGH: &str = "S|Recruited|0|9|6|0|0\n";
const LOST: &str = "S|Finished|1|3|6|2|1\n";
const WON: &str = "S|Finished|0|9|6|1|2\n";
const EVENTS: &str = "E|Play\nE|Bot|1\nE|Settled|1\nE|ReplayReady\n";

fn output(expected: &str, call: impl FnOnce(*mut u8, usize) -> i32) {
    let mut bytes = [0xa5; 96];
    assert_eq!(
        call(bytes.as_mut_ptr(), expected.len()),
        expected.len() as i32
    );
    assert_eq!(&bytes[..expected.len()], expected.as_bytes());
    assert!(bytes[expected.len()..].iter().all(|&b| b == 0xa5));
}

fn rejects(cap: usize, call: impl FnOnce(*mut u8, usize) -> i32) {
    let mut bytes = [0xa5; 96];
    assert!(cap <= bytes.len());
    assert_eq!(call(bytes.as_mut_ptr(), cap), -1);
    assert_eq!(bytes, [0xa5; 96]);
}

fn step(f: StepFn, seed: u64, action: i32, expected: &str) {
    output(expected, |out, cap| unsafe { f(seed, action, out, cap) });
}

fn record(f: RecordFn, expected: &str) {
    let mut bytes = [0xa5; 96];
    let len = expected.len();
    assert_eq!(unsafe { f(std::ptr::null_mut(), 0) }, len as i32);
    if len > 0 {
        assert!(len <= bytes.len());
        assert_eq!(unsafe { f(bytes.as_mut_ptr(), len - 1) }, len as i32);
        assert_eq!(bytes, [0xa5; 96]);
    }
    output(expected, |out, cap| unsafe { f(out, cap) });
}

fn records(history: &str, replay: &str, end: &str) {
    record(lobby_history, history);
    record(lobby_replay, replay);
    record(lobby_end_steps, end);
}

#[test]
fn consecutive_games_use_real_credits_placement_and_replay() {
    for (start, pick, choice, result, history, replay) in [
        (-1, 2, LOW, LOST, "H|2|1\n", "R|3|6\n"),
        (-4, 4, HIGH, WON, "H|1|2\n", "R|9|6\n"),
    ] {
        step(lobby_step, 6, start, OPEN);
        records("", "", "");
        output("P|0|1|3\nP|1|5|12\nP|2|2|9\n", |out, cap| unsafe {
            lobby_pool(out, cap)
        });
        output("T|2|0\nT|4|2\n", |out, cap| unsafe {
            lobby_targets(1, out, cap)
        });
        step(lobby_step, 0, -2, OPEN);
        step(lobby_step, 0, 1, SELECT);
        for invalid in [3, 0, -3, i32::MAX] {
            rejects(96, |out, cap| unsafe { lobby_step(0, invalid, out, cap) });
        }
        step(lobby_step, 0, -2, SELECT);
        step(lobby_step, 0, pick, choice);
        records("", "", "");
        step(lobby_step, 0, 0, result);
        records(history, replay, EVENTS);
        rejects(96, |out, cap| unsafe { lobby_step(0, 0, out, cap) });
        step(lobby_step, 0, -2, result);
        records(history, replay, EVENTS);
    }
}

#[test]
fn short_output_rolls_back_every_mutation_including_restart() {
    step(lobby_step, 6, -1, OPEN);
    for (action, before, after) in [(1, OPEN, SELECT), (4, SELECT, HIGH), (0, HIGH, WON)] {
        rejects(after.len() - 1, |out, cap| unsafe {
            lobby_step(6, action, out, cap)
        });
        step(lobby_step, 6, -2, before);
        records("", "", "");
        step(lobby_step, 6, action, after);
    }
    rejects(OPEN.len() - 1, |out, cap| unsafe {
        lobby_step(6, -4, out, cap)
    });
    rejects(96, |out, cap| unsafe { lobby_step(256, -1, out, cap) });
    rejects(96, |out, cap| unsafe { lobby_custom(6, 1, out, cap) });
    rejects(96, |out, cap| unsafe { lobby_grant(1, out, cap) });
    step(lobby_step, 6, -2, WON);
    records("H|1|2\n", "R|9|6\n", EVENTS);
}

#[test]
fn table_and_other_threads_cannot_change_a_lobby_publication() {
    step(board_step, 5, -1, "S|Open|2|0|5|0|0\n");
    step(lobby_step, 6, -1, OPEN);
    step(lobby_step, 6, 1, SELECT);
    step(lobby_step, 6, 2, LOW);
    step(lobby_step, 6, 0, LOST);
    step(board_step, 0, -2, "S|Open|2|0|5|0|0\n");
    step(board_step, 0, 1, "S|Selecting|2|0|5|0|0\n");
    step(board_step, 0, 4, "S|Recruited|0|9|5|0|0\n");
    step(board_step, 0, 0, "S|Finished|0|9|5|1|2\n");
    std::thread::spawn(|| {
        rejects(96, |out, cap| unsafe { lobby_step(6, -2, out, cap) });
        records("", "", "");
        output(OPEN, |out, cap| unsafe { lobby_custom(6, 0, out, cap) });
    })
    .join()
    .unwrap();
    step(lobby_step, 6, -2, LOST);
    records("H|2|1\n", "R|3|6\n", EVENTS);
}
