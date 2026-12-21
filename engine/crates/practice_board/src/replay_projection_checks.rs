//! Match committed frame indices and the encoded player-facing replay. A
//! matching packet says nothing about later client tasks or visible playback.
use super::{combat_view, db};
use tavern_core::effect::{Battle, Effect, LifeOp, MinionOp, Phase};
use tavern_session::{Command, Mode, Observer, Session, TraceEvent, Watch};
use taverngym::{Action, Game};

#[derive(Debug, PartialEq)]
struct Unit<'a> {
    eid: u32,
    card: &'a str,
    tier: u8,
    stats: [i32; 3],
}

#[derive(Default, Debug, PartialEq)]
struct Frame<'a> {
    sides: [Vec<Unit<'a>>; 2],
    attacks: Vec<(u32, u32)>,
}

// Decode ordered positions independently. U slots are one-based, while the
// embedded keyword row uses a zero-based slot and repeats the entity id.
fn decode(rows: &str) -> Option<Vec<Frame<'_>>> {
    let mut frames = Vec::new();
    for row in rows.lines() {
        if row == "F" {
            frames.push(Frame::default());
            continue;
        }
        let frame = frames.last_mut()?;
        let fields: Vec<_> = row.split('|').collect();
        match fields.as_slice() {
            [
                "U",
                id,
                side,
                slot,
                card,
                tier,
                atk,
                hp,
                cap,
                "K",
                "X",
                pos,
                _,
                echoed,
                _,
                _,
                _,
            ] => {
                let side = side.parse::<usize>().ok()?.checked_sub(1)?;
                let board = frame.sides.get_mut(side)?;
                if slot.parse::<usize>().ok()? != board.len() + 1
                    || pos.parse::<usize>().ok()? != board.len()
                    || id != echoed
                {
                    return None;
                }
                board.push(Unit {
                    eid: id.parse().ok()?,
                    card,
                    tier: tier.parse().ok()?,
                    stats: [atk.parse().ok()?, hp.parse().ok()?, cap.parse().ok()?],
                });
            }
            ["A", a, b] => frame.attacks.push((a.parse().ok()?, b.parse().ok()?)),
            [
                "ATT" | "MOD" | "DEITY_IN" | "AWAKEN" | "RALLY" | "SIGIL" | "GAIN",
                ..,
            ] => {}
            _ => return None,
        }
    }
    (!frames.is_empty()).then_some(frames)
}

#[test]
fn reject_displaced_units_and_broken_frame_boundaries() {
    let unit = "U|9|1|1|token|2|3|4|5|K|X|0||9||0|0\n";
    let valid = format!("F\n{unit}F\nA|9|10\n");
    let frames = decode(&valid).unwrap();
    assert_eq!(frames[0].sides[0][0].stats, [3, 4, 5]);
    assert_eq!(frames[1].attacks, [(9, 10)]);
    assert!(decode(unit).is_none());
    assert!(decode(&format!("F\n{unit}{unit}")).is_none());
    for (before, after) in [
        ("|1|1|", "|0|1|"),
        ("|1|1|", "|1|2|"),
        ("|X|0|", "|X|1|"),
        ("||9|", "||10|"),
        ("|3|4|", "|3|?|"),
        ("A|9|10", "A|9"),
    ] {
        assert!(decode(&valid.replace(before, after)).is_none(), "{after}");
    }
}

#[derive(Default)]
struct Probe {
    battle: Option<Battle>,
    ids: Vec<Vec<u32>>,
}

impl Observer<Game, Action> for Probe {
    type Guard = ();
    type Decision = ();
    fn watch(&self, _: Watch) {}
    fn begin_bot(&self, _: &Game, _: usize) {}
    fn selected(&self, _: &Game, _: &mut (), _: Action) {}
    fn end_bot(&mut self, _: &Game, _: ()) -> Option<()> {
        Some(())
    }
    fn capture_policy_replay(&self) -> bool {
        true
    }

    // The driver releases the raw frames after this callback.
    fn replay(&mut self, game: &Game) -> Option<()> {
        let mut local = game
            .last_combats
            .iter()
            .filter(|r| r.a == 0 || r.b == Some(0));
        let fight = local.next()?;
        assert!(local.next().is_none());
        self.battle = Some(Battle {
            turn: fight.turn,
            left: fight.a,
            right: fight.b,
        });
        let wire = combat_view(game)?;
        let (header, rows) = wire.split_once('\n')?;
        let fields: Vec<_> = header.split('|').collect();
        let ["R", turn, _, _, _, result, damage] = fields.as_slice() else {
            return None;
        };
        assert_eq!(turn.parse::<u32>().ok()?, fight.turn);
        assert_eq!(damage.parse::<i32>().ok()?, fight.damage);
        let ours = match fight.winner {
            0 => fight.a == 0,
            1 => fight.b == Some(0),
            2 => false,
            _ => return None,
        };
        assert_eq!(
            *result,
            if fight.winner == 2 {
                "0"
            } else if ours {
                "1"
            } else {
                "2"
            }
        );

        let projected = decode(rows)?;
        assert_eq!(projected.len(), fight.frames.len());
        for (index, (frame, raw)) in projected.iter().zip(&fight.frames).enumerate() {
            assert_eq!(frame.attacks, raw.attacks);
            let [left, right] = &raw.boards;
            let expected = if fight.a == 0 {
                [left, right]
            } else {
                [right, left]
            };
            for (side, board) in expected.into_iter().enumerate() {
                let units: Vec<_> = board
                    .iter()
                    .map(|m| {
                        let def = db().get(m.card);
                        Unit {
                            eid: m.eid,
                            card: &def.id,
                            tier: def.tier,
                            stats: [m.atk, m.hp, m.max_hp],
                        }
                    })
                    .collect();
                assert_eq!(
                    frame.sides[side], units,
                    "turn {} frame {index} side {side}",
                    fight.turn
                );
            }
            self.ids
                .push(frame.sides.iter().flatten().map(|u| u.eid).collect());
        }
        Some(())
    }
}

#[test]
fn seed_30_short_lived_summon_has_no_projected_unit() {
    // All fixtures use the original bots. Changing the bonus pool changes
    // subsequent draws. Each trace contains a unit born and killed between frames.
    use taverngym::types::Kw;
    let (seed, last, turn, left, right, seat, eid, frames, [born, damaged, died]) =
        if taverngym::cards::db().find("BG37_052").is_some() {
            (422, 90, 10, 2, 0, 2, 986, [(353, 0), (384, 1)], [368, 374, 382])
        } else if Kw::from_name("RESILIENT") == Kw::NONE {
            (30, 99, 8, 3, 0, 3, 844, [(428, 0), (450, 1)], [429, 436, 446])
        } else {
            (852, 139, 10, 0, 2, 0, 1106, [(425, 0), (457, 1)], [441, 448, 455])
        };
    let mut session = Session::classic(Mode::Lobby);
    session.set_tracing(true);
    let mut cmd = Command::Start {
        seed,
        four: true,
        flags: 0,
    };
    let mut turns = Vec::new();
    for step in 1..=last {
        session
            .transact(cmd, Probe::default(), |_, probe, _| Some(((), probe)))
            .unwrap();
        cmd = Command::Policy;
        let committed = session.snapshot().unwrap();
        assert_eq!(committed.revision.step(), step);
        let probe = &committed.published.records;
        let events = committed.events.unwrap();
        let offsets: Vec<_> = events
            .iter()
            .enumerate()
            .filter_map(|(offset, event)| match event.effect()? {
                Effect::Frame { battle, index } if battle.left == 0 || battle.right == Some(0) => {
                    assert_eq!(Some(battle), probe.battle);
                    Some((offset, index))
                }
                _ => None,
            })
            .collect();
        assert_eq!(
            offsets.iter().map(|&(_, i)| i).collect::<Vec<_>>(),
            (0..probe.ids.len()).collect::<Vec<_>>()
        );
        if let Some(battle) = probe.battle {
            turns.push(battle.turn);
            assert_eq!(events.last(), Some(&TraceEvent::ReplayReady));
        }
        if step == last {
            assert_eq!(
                probe.battle,
                Some(Battle {
                    turn,
                    left,
                    right: Some(right)
                })
            );
            assert_eq!(&offsets[..2], &frames);
            assert!(probe.ids.iter().all(|frame| !frame.contains(&eid)));
            let Some(Effect::Life(birth)) = events[born].effect() else {
                panic!("missing summon")
            };
            let Some(Effect::Minion(hit)) = events[damaged].effect() else {
                panic!("missing hit")
            };
            let Some(Effect::Life(death)) = events[died].effect() else {
                panic!("missing death")
            };
            assert_eq!(
                (birth.op, hit.op, death.op),
                (LifeOp::Summon, MinionOp::Damage, LifeOp::Death)
            );
            for key in [
                (birth.turn, birth.phase, birth.seat, birth.target),
                (hit.turn, hit.phase, hit.seat, hit.entity),
                (death.turn, death.phase, death.seat, death.target),
            ] {
                assert_eq!(key, (turn, Phase::Combat, Some(seat), eid));
            }
            assert_eq!(birth.after.unwrap().state, hit.before);
            assert_eq!(hit.after, death.before.unwrap().state);
            assert_eq!((hit.before.health, hit.after.health), (2, -1));
            assert_eq!(hit.actor, death.actor);
        }
    }
    assert_eq!(turns, (1..=turn).collect::<Vec<_>>());
}
