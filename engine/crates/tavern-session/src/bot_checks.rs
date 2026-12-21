//! Local paired rollouts. Each policy starts from the same lobby, not the same
//! subsequent shops. The original policy always plays the reference seat (0).
use super::*;
use crate::position::Position;
use std::collections::BTreeSet;

fn seeds(input: &str) -> Vec<u32> {
    let mut seen = BTreeSet::new();
    input
        .trim_start_matches('\u{feff}')
        .lines()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(|s| {
            assert!(
                s.bytes().all(|c| c.is_ascii_digit()),
                "expected one decimal seed per line"
            );
            s.parse::<u32>().expect("seed must fit uint32")
        })
        .filter(|&seed| seen.insert(seed))
        .collect()
}

#[test]
fn shared_seed_list_is_deduplicated() {
    assert_eq!(
        seeds("\u{feff}0\r\n 722 \n000722\n\n4294967295"),
        [0, 722, u32::MAX]
    );
}

#[derive(Default, Clone, Debug, PartialEq)]
struct Round {
    rivals: u32,
    tier_one: u32,
    tier_sum: u32,
    stats: i64,
    home_life: i32,
}

// Match the driver's first-ready order including free automatic decisions.
fn run(seed: u32, flags: u8, candidate: bool) -> (Vec<Round>, u8) {
    let mut g = Position::<false>::start(seed.into(), true, flags)
        .unwrap()
        .game;
    let mut rounds = vec![Round::default()];
    let mut plan = Plan::default();
    for _ in 0..20000 {
        assert!(
            g.stopped_reason.is_none() && !g.turn_limit_end && g.truncated_combats == 0,
            "incomplete game for seed {seed}"
        );
        if g.is_over() {
            return (rounds, g.players[0].placement);
        }
        let p = (0..g.players.len())
            .find(|&i| g.needs_action(i))
            .expect("no ready seat");
        if g.auto_claim_buddy(p) {
            continue;
        }
        let a = if candidate && p != 0 {
            ai(&mut g, p, &mut plan)
        } else {
            legacy(&mut g, p)
        };
        assert!(
            g.legal_mask(p)[a.encode()],
            "illegal {a:?} seed {seed} turn {} seat {p}",
            g.turn
        );
        let turn = g.turn as usize;
        if rounds.len() <= turn {
            rounds.resize_with(turn + 1, Round::default);
        }
        if a == Action::EndTurn {
            let t = g.turn as usize;
            let r = &mut rounds[t];
            let pl = &g.players[p];
            if p != 0 {
                r.rivals += 1;
                r.tier_one += u32::from(pl.tier == 1);
                r.tier_sum += pl.tier as u32;
                r.stats += pl
                    .board
                    .iter()
                    .map(|m| i64::from(m.atk) + i64::from(m.hp))
                    .sum::<i64>();
            }
        }
        g.apply(p, a).unwrap();
        if turn > 0 && (turn != g.turn as usize || g.is_over()) {
            rounds[turn].home_life = (g.players[0].health + g.players[0].armor).max(0);
        }
    }
    panic!("rollout limit exceeded for seed {seed}")
}

#[test]
fn second_turn_curve_is_repeatable_and_preserves_the_first_turn() {
    let baseline = run(31, 0, false);
    let candidate = run(31, 0, true);
    assert_eq!(baseline.0[1], candidate.0[1]);
    assert_eq!(baseline.0[2].tier_one, 7);
    if cfg!(feature = "classic-replay") {
        assert_eq!(candidate, baseline);
    } else {
        assert!(candidate.0[2].tier_one < baseline.0[2].tier_one);
    }
    assert_eq!(candidate, run(31, 0, true));
}

#[test]
#[ignore = "explicit paired evaluation with a local seed file"]
fn compare_seeds() {
    let path = std::env::var_os("TAVERN_BOT_SEEDS").expect("set TAVERN_BOT_SEEDS to a local list");
    let list = seeds(&std::fs::read_to_string(path).unwrap());
    assert!(!list.is_empty());
    let flags = u8::from(std::env::var_os("TAVERN_BOT_SEVEN").is_some());
    println!(
        "BOT,seed,seven,policy,turn,rivals,tier_one,tier_sum,board_stats,reference_life,reference_place"
    );
    for seed in list {
        for (mode, candidate) in [("baseline", false), ("candidate", true)] {
            let (rounds, place) = run(seed, flags, candidate);
            for (t, r) in rounds.iter().enumerate().skip(1) {
                println!(
                    "BOT,{seed},{flags},{mode},{t},{},{},{},{},{},{place}",
                    r.rivals, r.tier_one, r.tier_sum, r.stats, r.home_life
                );
            }
        }
    }
}

#[test]
fn insertion_only_moves_an_improvement_and_terminates() {
    for mut scores in [
        vec![],
        vec![2, 2],
        vec![2, 6, 6, 1, -4, 8, 5],
        vec![-1, 0, 1, 2, 3, 4, 5],
    ] {
        for _ in 1..scores.len() {
            let Some(Action::Move { from, to }) = next_move(&scores) else {
                break;
            };
            assert!(from > to && scores[from] > scores[to]);
            let m = scores.remove(from);
            scores.insert(to, m);
        }
        assert!(next_move(&scores).is_none());
        assert!(scores.windows(2).all(|w| w[0] >= w[1]));
    }
}

// All eight seats are automated here, including the usual reference seat.
// Swap the groups on the second run to balance first-player and offer effects.
fn mirrored(seed: u32, flags: u8, reverse: bool, curve: bool) -> [u32; 3] {
    let mut g = Position::<false>::start(seed.into(), true, flags)
        .unwrap()
        .game;
    let ordered = |p: usize| (p % 2 == 0) != reverse;
    for _ in 0..20000 {
        assert!(g.stopped_reason.is_none() && !g.turn_limit_end && g.truncated_combats == 0);
        if g.is_over() {
            let mut scores = [0; 3];
            let mut ranks = BTreeSet::new();
            for (p, pl) in g.players.iter().enumerate() {
                let rank = u32::from(pl.placement);
                assert!((1..=8).contains(&rank) && ranks.insert(rank));
                if ordered(p) {
                    scores[0] += rank;
                    scores[1] += u32::from(rank <= 4);
                    scores[2] += u32::from(rank == 1);
                }
            }
            assert_eq!(ranks.len(), 8);
            return scores;
        }
        let p = (0..8).find(|&i| g.needs_action(i)).expect("ready seat");
        if g.auto_claim_buddy(p) {
            continue;
        }
        let mut base = legacy(&mut g, p);
        if curve {
            base = opening_curve(&g, p, base);
        }
        let action = if ordered(p) {
            formation(&g, p, base)
        } else {
            base
        };
        assert!(
            g.legal_mask(p)[action.encode()],
            "illegal action {action:?}"
        );
        g.apply(p, action).unwrap();
    }
    panic!("incomplete seed {seed}")
}

#[test]
#[ignore = "explicit mixed lobbies with a local seed file"]
fn compare_formation() {
    let path = std::env::var_os("TAVERN_BOT_SEEDS").unwrap();
    let flags = u8::from(std::env::var_os("TAVERN_BOT_SEVEN").is_some());
    let list = seeds(&std::fs::read_to_string(path).unwrap());
    assert!(!list.is_empty());
    println!("BOT,seed,seven,curve,swap,rank_sum,top4,wins");
    for seed in list {
        for curve in [false, true] {
            for swap in [false, true] {
                let [rank, top, wins] = mirrored(seed, flags, swap, curve);
                println!("BOT,{seed},{flags},{curve},{swap},{rank},{top},{wins}");
            }
        }
    }
}

#[test]
fn sampler_isolated_from_hidden_shops_boards_and_live_rng() {
    use taverngym::{COMBAT_NS, FRAME_NS, rng::Rng};
    let mut g = Position::<false>::start(91000, true, 0).unwrap().game;
    let mut plan = Plan::default();
    let mut inspected = 0;
    for _ in 0..20_000 {
        if g.is_over() {
            break;
        }
        let p = (0..8).find(|&i| g.needs_action(i)).unwrap();
        if g.auto_claim_buddy(p) {
            continue;
        }
        let mut isolated = plan.clone();
        let before = (g.rng.clone(), COMBAT_NS.get(), FRAME_NS.get());
        let (action, sampled) = plan.choose(&mut g, p, true, true);
        if sampled {
            assert_eq!(before, (g.rng.clone(), COMBAT_NS.get(), FRAME_NS.get()));
            let mut other = g.clone();
            other.rng = Rng::new(123456);
            for (i, pl) in other.players.iter_mut().enumerate() {
                if i != p {
                    pl.board.clear();
                    pl.shop.clear();
                    pl.hand.clear();
                }
            }
            assert_eq!(isolated.choose(&mut other, p, true, true), (action, true));
            assert_eq!(isolated, plan);
            other.players[p]
                .scouted
                .iter_mut()
                .for_each(|s| s.turn = other.turn);
            assert!(!Plan::default().choose(&mut other, p, true, true).1);
            inspected += 1;
        }
        assert!(g.legal_mask(p)[action.encode()]);
        g.apply(p, action).unwrap();
        if sampled && matches!(action, Action::Move { .. }) {
            assert_eq!(plan.choose(&mut g, p, true, true), (Action::EndTurn, false));
            return;
        }
    }
    panic!("expected a legal reposition, inspected {inspected} decisions");
}

#[test]
fn both_switches_off_reproduce_the_existing_opponent_policy() {
    let mut g = Position::<false>::start(722, true, 1).unwrap().game;
    let mut plan = Plan::default();
    for _ in 0..20_000 {
        if g.is_over() {
            return;
        }
        let p = (0..8).find(|&i| g.needs_action(i)).unwrap();
        if g.auto_claim_buddy(p) {
            continue;
        }
        let mut reference = g.clone();
        let base = legacy(&mut reference, p);
        let expected = formation(&reference, p, opening_curve(&reference, p, base));
        assert_eq!(plan.choose(&mut g, p, false, false), (expected, false));
        assert_eq!(g.rng, reference.rng);
        g.apply(p, expected).unwrap();
    }
    panic!("control lobby stalled");
}
