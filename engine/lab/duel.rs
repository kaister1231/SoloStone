//! Linked only by the offline lab builder. All eight seats are bots here.
use super::Plan;
use crate::position::Position;
use std::{fmt::Write, time::Instant};
use taverngym::Action;

#[derive(Default)]
struct Seat {
    tier: [u8; 10],
    life: [i32; 2],
    stats: i64,
    decisions: usize,
    reordered: usize,
    samples: Vec<u128>,
}

fn game(seed: u32, flags: u8, mode: u8, mask: u8) -> String {
    let start = Instant::now();
    let mut g = Position::<false>::start(seed.into(), true, flags)
        .unwrap()
        .game;
    let mut plan = Plan::default();
    let mut rows: [Seat; 8] = Default::default();
    for step in 0..20_000 {
        assert!(
            g.stopped_reason.is_none() && !g.turn_limit_end && g.truncated_combats == 0,
            "invalid seed={seed} mask={mask} mode={mode} flags={flags} turn={}",
            g.turn
        );
        if g.is_over() {
            let mut ranks = g.players.iter().map(|pl| pl.placement).collect::<Vec<_>>();
            ranks.sort_unstable();
            assert_eq!(ranks, [1, 2, 3, 4, 5, 6, 7, 8]);
            let elapsed = start.elapsed().as_micros();
            let mut csv = String::new();
            for (seat, s) in rows.iter().enumerate() {
                let rank = g.players[seat].placement;
                let scans = s
                    .samples
                    .iter()
                    .map(ToString::to_string)
                    .collect::<Vec<_>>()
                    .join(" ");
                writeln!(&mut csv,"{seed},{flags},{mode},{mask},{seat},{rank},{},{},{},{},{},{},{},{},{},{},{},{elapsed},{scans}",
                    s.tier[2],s.tier[3],s.tier[5],s.tier[7],s.tier[9],s.life[0],s.life[1],s.stats,s.decisions,s.reordered,step).unwrap();
            }
            return csv;
        }
        let p = (0..8).find(|&i| g.needs_action(i)).expect("ready seat");
        if g.auto_claim_buddy(p) {
            continue;
        }
        let active = mask & (1 << p) != 0;
        let turn = g.turn as usize;
        let timer = Instant::now();
        let (a, search) = plan.choose(&mut g, p, active && mode & 1 != 0, active && mode & 2 != 0);
        if search {
            rows[p].samples.push(timer.elapsed().as_micros());
            rows[p].reordered += usize::from(matches!(a, Action::Move { .. }));
        }
        rows[p].decisions += 1;
        assert!(
            g.legal_mask(p)[a.encode()],
            "illegal {a:?} seed {seed} seat {p} turn {turn}"
        );
        if a == Action::EndTurn && turn < 10 {
            rows[p].tier[turn] = g.players[p].tier;
            if turn == 9 {
                rows[p].stats = g.players[p]
                    .board
                    .iter()
                    .map(|m| i64::from(m.atk) + i64::from(m.hp))
                    .sum();
            }
        }
        g.apply(p, a).unwrap();
        if (turn == 4 || turn == 8) && (turn != g.turn as usize || g.is_over()) {
            for (s, pl) in rows.iter_mut().zip(&g.players) {
                s.life[turn / 4 - 1] = if pl.alive {
                    (pl.health + pl.armor).max(0)
                } else {
                    0
                };
            }
        }
    }
    panic!("step limit seed {seed} mode {mode} flags {flags} mask {mask}");
}

pub fn run() {
    let args: Vec<u32> = std::env::args()
        .skip(2)
        .map(|v| v.parse().unwrap())
        .collect();
    let [start, count, jobs, flags, mode]: [u32; 5] = args.try_into().unwrap();
    assert!(count > 0 && count <= 5000 && start.checked_add(count - 1).is_some());
    assert!((1..=32).contains(&jobs) && flags <= 1 && (1..=3).contains(&mode));
    let workers = (0..jobs)
        .map(|i| {
            std::thread::Builder::new()
                .stack_size(16 * 1024 * 1024)
                .spawn(move || {
                    let mut results = Vec::new();
                    for k in (i..count).step_by(jobs as usize) {
                        let mut both = String::new();
                        for mask in [85, 170] {
                            both.push_str(&game(start + k, flags as u8, mode as u8, mask));
                        }
                        results.push((k, both));
                    }
                    results
                })
                .unwrap()
        })
        .collect::<Vec<_>>();
    let mut records = Vec::new();
    for worker in workers {
        records.extend(worker.join().unwrap());
    }
    records.sort_by_key(|p| p.0);
    println!(
        "seed,seven,mode,mask,seat,rank,t2,t3,t5,t7,t9,hp4,hp8,stats9,decisions,changed,steps,lobby_us,search_us"
    );
    for (_, text) in records {
        print!("{text}");
    }
}
