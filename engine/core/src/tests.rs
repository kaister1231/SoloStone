use super::*;

type State = Session<Vec<u64>, &'static str>;

fn open(session: &mut State, seed: u64) -> Option<()> {
    session.transact(
        Command::Start {
            seed,
            four: true,
            flags: 9,
        },
        |n, four, flags| {
            assert!(four);
            assert_eq!(flags, 9);
            Some(vec![n])
        },
        |_, _| Some(((), "start")),
    )
}

#[test]
fn mode_and_initial_state_guard_the_provider() {
    let mut table = State::new(Mode::Table);
    assert_eq!(open(&mut table, 1), None);
    assert_eq!(
        table.transact::<()>(
            Command::Read,
            |_, _, _| unreachable!(),
            |_, _| unreachable!()
        ),
        None
    );
    assert_eq!((table.current(), table.last()), (None, None));
}

#[test]
fn rejection_and_failed_restart_leave_both_values_intact() {
    let mut lobby = State::new(Mode::Lobby);
    open(&mut lobby, 7).unwrap();
    let restart = Command::Start {
        seed: 9,
        four: false,
        flags: 0,
    };
    assert!(
        lobby
            .transact::<()>(restart, |_, _, _| None, |_, _| unreachable!())
            .is_none()
    );
    for cmd in [Command::Play(3), Command::Read, restart] {
        let result = lobby.transact::<()>(
            cmd,
            |n, _, _| Some(vec![n]),
            |next, _| {
                next.push(99);
                None
            },
        );
        assert!(result.is_none());
        assert_eq!(lobby.current().unwrap(), &[7]);
        assert_eq!(lobby.last(), Some(&"start"));
    }
}

#[test]
fn read_preserves_records_and_restart_replaces_the_position() {
    let mut lobby = State::new(Mode::Lobby);
    open(&mut lobby, 7).unwrap();
    for (cmd, record) in [(Command::Policy, "move"), (Command::Read, "read")] {
        let value = lobby.transact(
            cmd,
            |_, _, _| unreachable!(),
            |next, _| {
                next.push(5);
                Some((123, record))
            },
        );
        assert_eq!(value, Some(123));
        assert_eq!(lobby.last(), Some(&"move"));
    }
    assert_eq!(lobby.current().unwrap(), &[7, 5, 5]);
    open(&mut lobby, 11).unwrap();
    assert_eq!(lobby.current().unwrap(), &[11]);
    assert_eq!(lobby.last(), Some(&"start"));
}

#[test]
fn successful_reads_age_the_position_but_preserve_the_action() {
    let mut lobby = State::new(Mode::Lobby);
    lobby.set_tracing(true);
    assert!(lobby.snapshot().is_none());
    open(&mut lobby, 9).unwrap();
    let first = lobby.snapshot().unwrap().revision;
    assert_eq!((first.game(), first.step()), (1, 1));
    for step in [2, 3] {
        lobby
            .transact(
                Command::Read,
                |_, _, _| unreachable!(),
                |state, _| {
                    state.push(step);
                    Some(((), "discarded"))
                },
            )
            .unwrap();
        let snapshot = lobby.snapshot().unwrap();
        assert_eq!(snapshot.position.last(), Some(&step));
        assert_eq!(snapshot.revision.step(), step);
        assert_eq!(snapshot.events.unwrap(), [TraceEvent::Read]);
        assert_eq!(snapshot.published.revision, first);
        assert!(lobby.published_at(snapshot.revision).is_none());
        let publication = lobby.published_at(first).unwrap();
        assert_eq!(publication.events().unwrap(), [TraceEvent::Start]);
        assert_eq!(publication.records, "start");
    }
    lobby.set_tracing(false);
    open(&mut lobby, 9).unwrap();
    let second = lobby.snapshot().unwrap();
    assert_eq!((second.revision.game(), second.revision.step()), (2, 1));
    assert_eq!(second.published.revision, second.revision);
    assert!(second.events.is_none() && second.published.events().is_none());
    assert!(lobby.published_at(first).is_none());
}

#[test]
fn failed_start_or_publication_keeps_the_same_revision_and_events() {
    let mut a = State::new(Mode::Lobby);
    let mut b = State::new(Mode::Lobby);
    a.set_tracing(true);
    open(&mut a, 13).unwrap();
    open(&mut b, 13).unwrap();
    let id = a.snapshot().unwrap().revision;
    assert!(b.published_at(id).is_none());
    let restart = Command::Start {
        seed: 13,
        four: true,
        flags: 0,
    };
    for cmd in [restart, Command::Play(1), Command::Read] {
        let rejected = a.transact::<()>(cmd, |_, _, _| Some(vec![]), |_, _| None);
        assert!(rejected.is_none());
        let current = a.snapshot().unwrap();
        assert_eq!(current.revision, id);
        assert_eq!(current.position, &[13]);
        assert_eq!(current.events.unwrap(), [TraceEvent::Start]);
        assert_eq!(current.published.revision, id);
    }
    open(&mut a, 13).unwrap();
    assert_eq!(a.snapshot().unwrap().revision.game(), 2);
}
