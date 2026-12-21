//! Exercise the same encoder, publish callback and per-thread sessions as v1.
//! Encoded bytes stay inside this test process.
use super::*;
use tavern_session::{Revision, TraceEvent};

fn start(seed: u64, four: bool) -> Command {
    Command::Start {
        seed,
        four,
        flags: 0,
    }
}

fn submit(command: Command) -> String {
    let out = RefCell::new(String::new());
    let n = Historical
        .submit(Mode::Lobby, Some(command), &|text| {
            out.borrow_mut().push_str(text);
            Some(text.len() as i32)
        })
        .unwrap();
    let view = out.into_inner();
    assert!(n > 0 && n as usize == view.len());
    view
}

fn revision() -> Revision {
    LOBBY.with(|slot| slot.borrow().snapshot().unwrap().revision)
}

#[test]
fn delivered_view_can_be_read_again_after_its_transient_rows_disappear() {
    // Both fixtures play a minion that emits a transient Deity bonus.
    let expanded = taverngym::cards::db().find("BG37_052").is_some();
    let open = start(if expanded { 36 } else { 3169066071 }, true);
    submit(open);
    submit(Command::Play(30));
    submit(Command::Play(9));
    let sent = submit(Command::Play(46));
    let action = revision();
    let sigil = |s: &str| s.lines().any(|row| row.starts_with("SIGIL|"));
    assert!(sigil(&sent));
    let failed = Historical.submit(Mode::Lobby, Some(Command::Play(0)), &|_| None);
    assert!(failed.is_none());
    assert_eq!(revision(), action);
    assert!(
        Historical
            .submit(Mode::Lobby, Some(open), &|_| None)
            .is_none()
    );
    assert_eq!(revision(), action);
    assert!(!sigil(&submit(Command::Read)));
    let after = revision();
    assert_ne!(after, action);
    assert!(
        Historical
            .submit(Mode::Table, Some(start(780, false)), &|_| Some(1))
            .is_some()
    );
    for _ in 0..2 {
        LOBBY.with(|slot| {
            let table = slot.borrow();
            let original = table.published_at(action).unwrap();
            assert!(original.records.0 == sent);
            assert_eq!(original.events().unwrap()[0], TraceEvent::Play);
            assert!(table.published_at(after).is_none());
            assert_eq!(table.snapshot().unwrap().revision, after);
        });
    }
    submit(open);
    assert_eq!(revision().game(), action.game() + 1);
    LOBBY.with(|slot| assert!(slot.borrow().published_at(action).is_none()));
}

#[test]
fn tracing_does_not_change_emitted_bytes_or_the_next_combat() {
    fn run(enabled: bool) -> Vec<(String, String, String, String)> {
        LOBBY.with(|slot| slot.borrow_mut().set_tracing(enabled));
        let mut results = Vec::new();
        for command in [
            start(780, false),
            Command::Play(30),
            Command::Play(10),
            Command::Play(46),
            Command::Play(0),
            Command::Play(1),
            Command::Play(0),
        ] {
            let sent = submit(command);
            let id = revision();
            let result = LOBBY.with(|slot| {
                let table = slot.borrow();
                let batch = table.published_at(id).unwrap();
                let (view, side) = &batch.records;
                assert!(sent == *view);
                assert_eq!(batch.events().is_some(), enabled);
                if enabled && command == Command::Play(0) {
                    let events = batch.events().unwrap();
                    assert_eq!(events.last(), Some(&TraceEvent::ReplayReady));
                    assert!(events.iter().any(|e| matches!(e, TraceEvent::Bot(_))));
                }
                (
                    sent,
                    side.history.clone(),
                    side.end.clone(),
                    side.replay.clone(),
                )
            });
            results.push(result);
        }
        let (_, history, end, replay) = &results[4];
        assert!(!history.is_empty() && !end.is_empty() && !replay.is_empty());
        results
    }
    assert!(run(false) == run(true));
}
