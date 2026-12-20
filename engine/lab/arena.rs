//! Research only. Keep the same legal formation pass for both sides.
use super::{formation, legacy, opening_curve};
use crate::position::Position;
use std::io::{self, BufRead, Write};
use taverngym::{Action, Game, cards::db, obs2};

fn send(out: &mut impl Write, bytes: &[u8]) {
    out.write_all(bytes).unwrap();
}

fn recommend(
    g: &Game,
    p: usize,
    forced: Option<Action>,
    input: &mut impl BufRead,
    out: &mut impl Write,
) -> Action {
    let obs = obs2::observe2(g, p);
    let mask = g.legal_mask(p);
    assert_eq!((obs.floats.len(), obs.cards.len()), (4017, 447));
    let mut frame = Vec::with_capacity(18054);
    frame.push(p as u8);
    frame.push(forced.map_or(255, |a| u8::try_from(a.encode()).unwrap()));
    for x in obs.floats {
        frame.extend(x.to_le_bytes());
    }
    for c in obs.cards {
        frame.extend(c.to_le_bytes());
    }
    frame.extend(mask[..196].iter().map(|&ok| ok as u8));
    send(out, &frame);
    out.flush().unwrap();
    let mut reply = String::new();
    input.read_line(&mut reply).unwrap();
    let action: usize = reply.trim().parse().expect("missing model reply");
    assert!(
        action < 196 && mask[action],
        "illegal recommendation {action}"
    );
    if let Some(a) = forced {
        assert_eq!(a.encode(), action);
    }
    Action::decode(action).unwrap()
}

pub fn run() {
    let (mut input, mut out) = (io::stdin().lock(), io::stdout().lock());
    assert_eq!((db().len(), taverngym::actions::A_MOVE), (3983, 196));
    let (columns, values) = table();
    for pairs in [
        layout(),
        obs2::FLOAT_BLOCKS.to_vec(),
        obs2::CARD_BLOCKS.to_vec(),
    ] {
        for (name, size) in pairs {
            write!(out, "{name}={size} ").unwrap();
        }
        writeln!(out).unwrap();
    }
    writeln!(out, "{columns}").unwrap();
    let mut bytes = Vec::with_capacity(values.len() * 4);
    for v in values {
        bytes.extend(v.to_le_bytes());
    }
    send(&mut out, &bytes);
    out.flush().unwrap();
    let mut command = String::new();
    while input.read_line(&mut command).unwrap() > 0 {
        let args: Vec<u32> = command
            .split_whitespace()
            .map(|s| s.parse().unwrap())
            .collect();
        command.clear();
        let [seed, flags, seats, opening]: [u32; 4] = args.try_into().unwrap();
        assert!(flags <= 1 && seats <= 255);
        let mut g = Position::<false>::start(seed.into(), true, flags as u8)
            .unwrap()
            .game;
        let mut steps = 0;
        // EndTurn may take several legal insertions. Keep the one decision
        // until committed so the LSTM never consumes fictitious end turns.
        let mut finishing = [false; 8];
        while !g.is_over() {
            steps += 1;
            assert!(steps < 20000, "stuck seed {seed}");
            let p = (0..8).find(|&i| g.needs_action(i)).expect("ready seat");
            if g.auto_claim_buddy(p) {
                continue;
            }
            let base = if finishing[p] {
                Action::EndTurn
            } else if seats & (1 << p) != 0 {
                if g.players[p].actions_this_turn >= 36 && g.legal_mask(p)[Action::EndTurn.encode()]
                {
                    Action::EndTurn
                } else {
                    let forced = (opening > 0 && u32::from(g.turn) <= opening).then(|| {
                        let action = legacy(&mut g, p);
                        opening_curve(&g, p, action)
                    });
                    recommend(&g, p, forced, &mut input, &mut out)
                }
            } else {
                let action = legacy(&mut g, p);
                opening_curve(&g, p, action)
            };
            let action = formation(&g, p, base);
            finishing[p] = matches!(base, Action::EndTurn) && matches!(action, Action::Move { .. });
            assert!(g.legal_mask(p)[action.encode()]);
            g.apply(p, action).unwrap();
        }
        assert!(g.stopped_reason.is_none() && !g.turn_limit_end && g.truncated_combats == 0);
        send(&mut out, &[255]);
        for player in &g.players {
            send(&mut out, &[player.placement]);
        }
        out.flush().unwrap();
    }
}
