//! Shared C ABI v1. All raw buffer handling stays on this side of the provider.
use crate::provider;
use tavern_core::{Command, Mode, SHOP_STRIDE};

pub(super) struct Records {
    pub history: String,
    pub replay: String,
    pub end: String,
    pub timing: [u64; 7],
}

/// Only the implementation of this interface varies by build. The synchronous
/// publish callback must succeed before an action is committed.
pub(super) trait Provider: std::panic::RefUnwindSafe {
    fn submit(
        &self,
        mode: Mode,
        command: Option<Command>,
        publish: &dyn Fn(&str) -> Option<i32>,
    ) -> Option<i32>;
    fn pool(&self) -> Option<String>;
    fn targets(&self, action: usize) -> Option<String>;
    fn with_records(&self, read: &mut dyn FnMut(&Records));
    fn activation_cost(&self, name: &str) -> i32;
}

pub(super) const SHOP_DROP: i32 = -100;
fn decode(seed: u64, action: i32) -> Option<Command> {
    Some(match action {
        -1 | -4 => Command::Start {
            seed,
            four: action == -4,
            flags: 0,
        },
        -2 => Command::Read,
        -3 => Command::Policy,
        -13..=-10 => Command::Reroll((-10 - action) as usize),
        ..=SHOP_DROP => {
            let code = SHOP_DROP.checked_sub(action)? as usize;
            Command::MoveOffer {
                from: code / SHOP_STRIDE,
                to: code % SHOP_STRIDE,
            }
        }
        0.. => Command::Play(action as usize),
        _ => return None,
    })
}

// The caller supplies a writable buffer of cap bytes. Write all or nothing.
unsafe fn write(text: &str, out: *mut u8, cap: usize) -> Option<i32> {
    if out.is_null() || text.len() > cap {
        return None;
    }
    unsafe { std::ptr::copy_nonoverlapping(text.as_ptr(), out, text.len()) };
    Some(text.len() as i32)
}

unsafe fn step(mode: Mode, command: Option<Command>, out: *mut u8, cap: usize) -> i32 {
    if out.is_null() || cap == 0 {
        return -1;
    }
    let Some(engine) = provider() else {
        return -2;
    };
    std::panic::catch_unwind(|| {
        engine.submit(mode, command, &|text| unsafe { write(text, out, cap) })
    })
    .unwrap_or(Some(-2))
    .unwrap_or(-1)
}

// -1 starts a session, -2 reads it, -3 asks the practice policy to act once.
// Only commit a move after generating its complete display state.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn board_step(seed: u64, action: i32, out: *mut u8, cap: usize) -> i32 {
    unsafe { step(Mode::Table, decode(seed, action), out, cap) }
}

// Separate native session. Starting or resuming one view must not reset the other.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_step(seed: u64, action: i32, out: *mut u8, cap: usize) -> i32 {
    unsafe { step(Mode::Lobby, decode(seed, action), out, cap) }
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_custom(seed: u64, flags: u32, out: *mut u8, cap: usize) -> i32 {
    let Some(flags) = tavern_core::practice::start_flags(true, flags) else {
        return -1;
    };
    let command = Command::Start {
        seed,
        four: true,
        flags,
    };
    unsafe { step(Mode::Lobby, Some(command), out, cap) }
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_pool(out: *mut u8, cap: usize) -> i32 {
    std::panic::catch_unwind(|| unsafe { write(&provider()?.pool()?, out, cap) })
        .unwrap_or(Some(-2))
        .unwrap_or(-1)
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_grant(dbid: u32, out: *mut u8, cap: usize) -> i32 {
    unsafe { step(Mode::Lobby, Some(Command::Grant(dbid)), out, cap) }
}
// Preview the first target prompt using the same legal move and RNG state.
// Positions refer to the current view (before insertion of a battlecry minion).
// No mutation, auto-advance or choice commitment during option construction.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_targets(action: i32, out: *mut u8, cap: usize) -> i32 {
    if out.is_null() || cap == 0 || action < 0 {
        return -1;
    }
    std::panic::catch_unwind(|| unsafe { write(&provider()?.targets(action as usize)?, out, cap) })
        .unwrap_or(Some(-2))
        .unwrap_or(-1)
}

fn last<T: Default>(read: impl Fn(&Records) -> T) -> T {
    let mut value = T::default();
    if let Some(engine) = provider() {
        engine.with_records(&mut |records| value = read(records));
    }
    value
}

// If the buffer is absent or short the three record APIs only return the size.
unsafe fn read_record(field: fn(&Records) -> &str, out: *mut u8, cap: usize) -> i32 {
    std::panic::catch_unwind(|| {
        last(|r| {
            let text = field(r);
            unsafe { write(text, out, cap) }.unwrap_or(text.len() as i32)
        })
    })
    .unwrap_or(-1)
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_history(out: *mut u8, cap: usize) -> i32 {
    unsafe { read_record(|r| &r.history, out, cap) }
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_replay(out: *mut u8, cap: usize) -> i32 {
    unsafe { read_record(|r| &r.replay, out, cap) }
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_end_steps(out: *mut u8, cap: usize) -> i32 {
    unsafe { read_record(|r| &r.end, out, cap) }
}
// Read synchronously on the thread that committed the last native step.
// Times in ns: combat (inclusive), frame copies, closing snapshots, replay, view,
// game construction/clone and automatic moves (may include combat).
#[unsafe(no_mangle)]
pub extern "C" fn lobby_time_ns(index: u32) -> u64 {
    last(|r| r.timing.get(index as usize).copied().unwrap_or(0))
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_activation_cost(name: *const std::ffi::c_char) -> i32 {
    let Some(engine) = provider() else {
        return -2;
    };
    if name.is_null() {
        return -2;
    }
    let Ok(name) = (unsafe { std::ffi::CStr::from_ptr(name) }).to_str() else {
        return -2;
    };
    engine.activation_cost(name)
}

#[cfg(test)]
mod tests {
    use super::*;
    use tavern_core::Session;

    #[test]
    fn v1_action_ranges_are_disjoint() {
        assert_eq!(decode(8, -2), Some(Command::Read));
        assert_eq!(decode(8, -3), Some(Command::Policy));
        assert_eq!(decode(8, -13), Some(Command::Reroll(3)));
        assert_eq!(decode(8, -117), Some(Command::MoveOffer { from: 1, to: 1 }));
        assert_eq!(decode(8, 0), Some(Command::Play(0)));
        for invalid in [-5, -9, -14, -99] {
            assert_eq!(decode(8, invalid), None);
        }
    }

    #[test]
    fn failed_buffer_write_cannot_commit_a_restart() {
        let mut session = Session::new(Mode::Lobby);
        let mut out = [0xa5; 4];
        for (seed, cap, expected) in [(11, 4, Some(4)), (22, 3, None)] {
            out.fill(0xa5);
            let result = session.transact(
                decode(seed, -4).unwrap(),
                |n, four, _| four.then_some(n),
                |n, _| {
                    let len = unsafe { write("test", out.as_mut_ptr(), cap) }?;
                    Some((len, *n))
                },
            );
            assert_eq!(result, expected);
            assert_eq!(
                out,
                if result.is_some() {
                    *b"test"
                } else {
                    [0xa5; 4]
                }
            );
            assert_eq!(session.current(), Some(&11));
            assert_eq!(session.last(), Some(&11));
        }
    }
}
