use super::*;

#[path = "effect_tests.rs"]
mod effects;

#[derive(Default, Debug, PartialEq, Clone)]
struct Probe {
    choices: Vec<(usize, Option<usize>)>,
    replay: bool,
    reject_replay: bool,
    reject_bot: bool,
}

impl Observer<Game, Action> for Probe {
    type Guard = ();
    type Decision = (usize, Option<usize>);

    fn watch(&self, _: Watch) {}
    fn begin_bot(&self, _: &Game, seat: usize) -> Self::Decision {
        (seat, None)
    }
    fn selected(&self, _: &Game, d: &mut Self::Decision, a: Action) {
        d.1 = Some(a.encode());
    }
    fn end_bot(&mut self, _: &Game, d: Self::Decision) -> Option<()> {
        self.choices.push(d);
        (!self.reject_bot).then_some(())
    }
    fn replay(&mut self, _: &Game) -> Option<()> {
        self.replay = true;
        (!self.reject_replay).then_some(())
    }
}

fn submit(session: &mut Session<Probe>, command: Command) -> Option<()> {
    session.transact(command, Probe::default(), |_, probe, _| Some(((), probe)))
}

fn open(seed: u64) -> Session<Probe> {
    let mut session = Session::new(Mode::Lobby);
    submit(
        &mut session,
        Command::Start {
            seed,
            four: true,
            flags: 0,
        },
    )
    .unwrap();
    session
}

fn play(session: &mut Session<Probe>, action: Action) {
    submit(session, Command::Play(action.encode())).unwrap();
}

fn same(a: &Session<Probe>, b: &Session<Probe>) {
    a.state
        .current()
        .unwrap()
        .assert_same_state(b.state.current().unwrap());
    assert_eq!(a.last(), b.last());
}

#[test]
fn real_writes_keep_zone_identity_order_and_cancelling_gains() {
    use tavern_core::Rules;
    use taverngym::state::Item;

    let mut table = open(722);
    play(&mut table, Action::Choose(0));
    let mut p = table.state.current().unwrap().clone();
    let (shop, card) = p.game.players[0]
        .shop
        .iter()
        .find_map(|s| Some((s.sid, s.item.as_minion()?.card)))
        .unwrap();
    let (board, hand) = p.game.with_recruit(0, |ctx| {
        let a = ctx.new_minion(0, card);
        let b = ctx.new_minion(0, card);
        (
            ctx.summon(0, 0, a).unwrap(),
            ctx.add_to_hand(0, Item::Minion(b)).unwrap(),
        )
    });
    let targets = [
        (board, BuffZone::Board),
        (hand, BuffZone::Hand),
        (shop, BuffZone::Shop),
    ];
    p.begin_effects();
    let mut preview = p.clone();
    preview.game.with_recruit(0, |ctx| ctx.buff(board, 10, 10));
    preview.finish_effects(&mut |_| panic!("speculative writes escaped"));
    p.game.with_recruit(0, |ctx| {
        ctx.src = Some(card);
        ctx.buff(0, 1, 1);
        for (id, _) in targets {
            ctx.buff(id, 0, 0);
            ctx.buff(id, 2, 3);
            ctx.buff(id, -2, -3);
        }
    });
    let mut rows = vec![];
    p.finish_effects(&mut |event| {
        if let tavern_core::effect::Effect::Buff(row) = event {
            rows.push(row);
        }
    });
    assert_eq!(rows.len(), 6);
    for (pair, (target, zone)) in rows.chunks_exact(2).zip(targets) {
        let [a, h, max] = pair[0].before;
        assert_eq!(pair[0].after, [a + 2, h + 3, max + 3]);
        assert_eq!(pair[0].entity, pair[1].entity);
        assert_eq!(pair[0].after, pair[1].before);
        assert_eq!(pair[0].before, pair[1].after);
        for row in pair {
            assert_eq!((row.target, row.zone, row.seat), (target, zone, 0));
            assert_eq!(row.source, Some(card.0));
        }
    }
    p.finish_effects(&mut |_| panic!("stale entries"));
}

#[test]
fn traced_policy_matches_untraced_after_reject_retry_and_read() {
    let mut logged = open(722);
    let mut plain = open(722);
    logged.set_tracing(true);
    let mut writes = [0; 2];
    for _ in 0..400 {
        let g = plain.game().unwrap();
        if g.is_over() || !g.players[0].alive {
            break;
        }
        let before = logged.snapshot().unwrap();
        let revision = before.revision;
        let previous = before.events.map(|e| e.to_vec());
        let result: Option<()> = logged.transact(Command::Policy, Probe::default(), |_, _, _| None);
        assert!(result.is_none());
        let unchanged = logged.snapshot().unwrap();
        assert_eq!(unchanged.revision, revision);
        assert_eq!(unchanged.events, previous.as_deref());
        same(&logged, &plain);
        for table in [&mut logged, &mut plain] {
            submit(table, Command::Policy).unwrap();
        }
        same(&logged, &plain);
        assert!(plain.snapshot().unwrap().events.is_none());
        let events = logged.snapshot().unwrap().events.unwrap();
        for event in events {
            if let TraceEvent::Buff(row) = event {
                assert_ne!(row.before, row.after);
                assert!(row.seat < 8);
                writes[usize::from(row.seat != 0)] += 1;
            }
        }
        if writes.iter().all(|n| *n > 0) {
            let published = logged.snapshot().unwrap().revision;
            let original = events.to_vec();
            for table in [&mut logged, &mut plain] {
                submit(table, Command::Read).unwrap();
            }
            same(&logged, &plain);
            assert_eq!(
                logged.published_at(published).unwrap().events(),
                Some(original.as_slice())
            );
            assert!(
                !logged
                    .snapshot()
                    .unwrap()
                    .events
                    .unwrap()
                    .iter()
                    .any(|e| matches!(e, TraceEvent::Buff(_)))
            );
            break;
        }
    }
    assert!(
        writes.iter().all(|n| *n > 0),
        "writes by seat class: {writes:?}"
    );
}

#[test]
fn rejected_publication_does_not_consume_a_reserve() {
    let mut a = open(851);
    let mut b = open(851);
    a.set_tracing(true);
    let first = a.snapshot().unwrap().revision;
    let reroll = Command::Reroll(2);
    let rejected: Option<()> = a.transact_at(first, reroll, Probe::default(), |_, _, _| None);
    assert!(rejected.is_none());
    assert_eq!(a.snapshot().unwrap().revision, first);
    same(&a, &b);
    a.transact_at(first, reroll, Probe::default(), |_, probe, _| {
        Some(((), probe))
    })
    .unwrap();
    let after = a.snapshot().unwrap().revision;
    assert_eq!(after.step(), first.step() + 1);
    assert_eq!(
        a.published_at(after).unwrap().events().unwrap()[0],
        TraceEvent::Reroll
    );
    // A different slot would otherwise be legal, but the menu is stale.
    assert!(
        a.transact_at::<(), _>(
            first,
            Command::Reroll(0),
            Probe::default(),
            |_, _, _| unreachable!()
        )
        .is_none()
    );
    assert!(submit(&mut a, reroll).is_none());
    assert_eq!(a.snapshot().unwrap().revision, after);
    submit(&mut b, reroll).unwrap();
    same(&a, &b);
}

#[test]
fn shop_move_is_retryable_and_does_not_consume_randomness() {
    let mut a = open(722);
    let mut b = open(722);
    let forward = Command::MoveOffer { from: 0, to: 2 };
    assert!(submit(&mut a, forward).is_none());
    same(&a, &b);
    for s in [&mut a, &mut b] {
        play(s, Action::Choose(0));
    }
    let rejected: Option<()> = a.transact(forward, Probe::default(), |_, _, _| None);
    assert!(rejected.is_none());
    same(&a, &b);
    submit(&mut a, forward).unwrap();
    assert!(a.last().unwrap().choices.is_empty());
    submit(&mut a, Command::MoveOffer { from: 2, to: 0 }).unwrap();
    a.state
        .current()
        .unwrap()
        .assert_same_state(b.state.current().unwrap());
    for s in [&mut a, &mut b] {
        play(s, Action::Refresh);
    }
    same(&a, &b);
}

#[test]
fn rejected_bot_record_rolls_back_and_can_be_retried() {
    let mut a = open(722);
    let mut b = open(722);
    for s in [&mut a, &mut b] {
        play(s, Action::Choose(0));
    }
    let end = Command::Play(Action::EndTurn.encode());
    let fail = Probe {
        reject_bot: true,
        ..Probe::default()
    };
    let result: Option<()> =
        a.transact(end, fail, |_, _, _| panic!("published rejected bot record"));
    assert!(result.is_none());
    same(&a, &b);
    submit(&mut a, end).unwrap();
    submit(&mut b, end).unwrap();
    assert!(!a.last().unwrap().choices.is_empty());
    same(&a, &b);
}

#[test]
fn failed_combat_can_be_retried_without_losing_records_or_rng() {
    let mut a = open(722);
    let mut b = open(722);
    for s in [&mut a, &mut b] {
        play(s, Action::Choose(0));
        play(s, Action::Buy(0));
        play(s, Action::Play { hand: 0, pos: 0 });
    }
    let fail = Probe {
        reject_replay: true,
        ..Probe::default()
    };
    let end = Command::Play(Action::EndTurn.encode());
    let result: Option<()> = a.transact(end, fail, |_, _, _| panic!("published rejected replay"));
    assert!(result.is_none());
    same(&a, &b);
    submit(&mut a, end).unwrap();
    submit(&mut b, end).unwrap();
    assert!(a.last().unwrap().replay);
    assert!(!a.last().unwrap().choices.is_empty());
    submit(&mut a, Command::Read).unwrap();
    assert!(submit(&mut a, Command::Play(99999)).is_none());
    same(&a, &b);
}

#[test]
fn inspecting_targets_and_pool_preserves_hidden_state_and_published_records() {
    use tavern_core::query::Target::{Board, Shop};

    let mut inspected = Session::<Probe>::new(Mode::Lobby);
    let mut control = Session::<Probe>::new(Mode::Lobby);
    inspected.set_tracing(true);
    assert!(inspected.target_slots(46).is_none());
    assert!(inspected.pool().is_none());
    // Same four legal targets after the pool changes. See engine/host/test_host.py.
    let expanded = taverngym::cards::db().find("BG37_052").is_some();
    for s in [&mut inspected, &mut control] {
        submit(
            s,
            Command::Start {
                seed: if expanded { 791 } else { 780 },
                four: false,
                flags: 0,
            },
        )
        .unwrap();
        for index in [30, 10, 46, 0] {
            submit(s, Command::Play(index)).unwrap();
        }
    }
    assert!(control.last().unwrap().replay);
    let revision = inspected.snapshot().unwrap().revision;
    let events = inspected
        .published_at(revision)
        .unwrap()
        .events()
        .unwrap()
        .to_vec();
    assert_eq!(events.last(), Some(&TraceEvent::ReplayReady));
    for _ in 0..2 {
        assert_eq!(
            inspected.target_slots(46).unwrap(),
            [(0, Board(0)), (1, Shop(0)), (2, Shop(1)), (3, Shop(2))]
        );
        assert!(inspected.target_slots(usize::MAX).is_none());
        assert_eq!(
            inspected.target_slots(Action::Refresh.encode()),
            Some(vec![])
        );
        let (_, items) = inspected.pool().unwrap();
        assert!(items.count() > 0);
        let snapshot = inspected.snapshot().unwrap();
        assert_eq!(snapshot.revision, revision);
        assert_eq!(snapshot.events.unwrap(), events);
        same(&inspected, &control);
    }
    for action in [Action::Refresh, Action::EndTurn] {
        play(&mut inspected, action);
        play(&mut control, action);
        same(&inspected, &control);
    }
}

#[test]
fn independent_sessions_on_one_thread_survive_restarts_and_previews() {
    let mut home = open(383063730);
    let mut other = open(851);
    let mut untouched = open(383063730);
    for code in [30, 8, 46, 0, 11] {
        submit(&mut home, Command::Play(code)).unwrap();
        submit(&mut other, Command::Policy).unwrap();
        submit(&mut untouched, Command::Play(code)).unwrap();
    }
    for _ in 0..2 {
        let targets = home.preview_targets(4).unwrap();
        assert_eq!(targets, [(0, home.game().unwrap().players[0].hand[0].hid)]);
        assert!(home.preview_targets(99999).is_none());
    }
    submit(
        &mut other,
        Command::Start {
            seed: 722,
            four: true,
            flags: 15,
        },
    )
    .unwrap();
    same(&home, &untouched);
    for s in [&mut home, &mut untouched] {
        play(s, Action::HeroPower(0));
        play(s, Action::Choose(0));
    }
    same(&home, &untouched);
}

#[test]
fn table_cannot_accept_lobby_commands() {
    let mut table = Session::<Probe>::new(Mode::Table);
    assert!(
        submit(
            &mut table,
            Command::Start {
                seed: 722,
                four: true,
                flags: 0
            }
        )
        .is_none()
    );
    assert!(table.game().is_none());
    submit(
        &mut table,
        Command::Start {
            seed: 722,
            four: false,
            flags: 0,
        },
    )
    .unwrap();
    play(&mut table, Action::Choose(0));
    let state = table.state.current().cloned().unwrap();
    for cmd in [
        Command::MoveOffer { from: 1, to: 0 },
        Command::Grant(1),
        Command::Reroll(0),
    ] {
        assert!(submit(&mut table, cmd).is_none());
        state.assert_same_state(table.state.current().unwrap());
    }
}
