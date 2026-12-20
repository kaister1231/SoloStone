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
    let mut g = Position::start(seed.into(), true, flags).unwrap().game;
    let mut rounds = vec![Round::default()];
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
            ai(&mut g, p)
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
    assert!(candidate.0[2].tier_one < baseline.0[2].tier_one);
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
