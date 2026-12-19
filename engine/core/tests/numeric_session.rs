//! The numeric fixture provides the inputs and settlement rule. The real driver
//! schedules the opposing seat and publishes the response and replay together.
use tavern_core::{TraceEvent, query::Target};
include!("support/numeric_fixture.rs");

#[test]
fn changing_only_a_row_changes_the_outcome_and_bad_tables_are_rejected() {
    let text = OFFERS;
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
