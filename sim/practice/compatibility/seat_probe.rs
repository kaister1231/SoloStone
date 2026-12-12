use taverngym::{Action, Game, RulesConfig, SoloEnv};
fn main() {
    println!(
        "seed,seat,turn,placement,steps,buys,upgrades,refreshes,own_combats,frames,attacks,truncated,turn_limit"
    );
    for seed in 721..771 {
        let p = (seed % 8) as usize;
        let cfg = RulesConfig {
            record_log: true,
            ..Default::default()
        };
        let mut e = SoloEnv::new(seed, cfg.clone(), p);
        assert_eq!(e.game.players.len(), 8);
        let before = serde_json::to_vec(&e.game).unwrap();
        assert!(e.step(usize::MAX).illegal.is_some());
        assert_eq!(before, serde_json::to_vec(&e.game).unwrap());
        let mut actions = vec![];
        let mut checkpoint = None;
        let (mut buys, mut ups, mut rolls, mut fights, mut frames, mut attacks) =
            (0, 0, 0, 0, 0, 0);
        let mut last_turn = None;
        while !e.done() {
            if e.game.turn >= 4 && checkpoint.is_none() {
                checkpoint = Some((actions.len(), serde_json::to_vec(&e.game).unwrap()));
            }
            let mut copy = e.game.clone();
            let a = taverngym::bot::choose_action(&mut copy, p).encode();
            assert!(e.legal_mask()[a], "seed {seed} action {a}");
            match Action::decode(a).unwrap() {
                Action::Buy(_) => buys += 1,
                Action::Refresh => rolls += 1,
                Action::Upgrade => ups += 1,
                _ => (),
            }
            actions.push(a);
            let r = e.step(a);
            assert!(r.illegal.is_none() && actions.len() < 10000);
            for c in &e.game.last_combats {
                if (c.a == p || c.b == Some(p)) && last_turn != Some(c.turn) {
                    last_turn = Some(c.turn);
                    fights += 1;
                    frames += c.frames.len();
                    attacks += c.frames.iter().map(|f| f.attacks.len()).sum::<usize>();
                }
            }
        }
        assert!(e.game.stopped_reason.is_none() && e.placement() > 0);
        let mut replay = SoloEnv::new(seed, cfg, p);
        replay.game = serde_json::from_slice::<Game>(&before).unwrap();
        for &a in &actions {
            assert!(replay.step(a).illegal.is_none());
        }
        assert_eq!(
            serde_json::to_vec(&e.game).unwrap(),
            serde_json::to_vec(&replay.game).unwrap(),
            "seed {seed}"
        );
        let (offset, snapshot) = checkpoint.unwrap();
        assert!(offset > 0 && offset < actions.len());
        replay.game = serde_json::from_slice::<Game>(&snapshot).unwrap();
        for &a in &actions[offset..] {
            assert!(replay.step(a).illegal.is_none());
        }
        assert_eq!(
            serde_json::to_vec(&e.game).unwrap(),
            serde_json::to_vec(&replay.game).unwrap(),
            "checkpoint {seed}"
        );
        println!(
            "{seed},{p},{},{},{},{buys},{ups},{rolls},{fights},{frames},{attacks},{},{}",
            e.game.turn,
            e.placement(),
            actions.len(),
            e.game.truncated_combats,
            e.game.turn_limit_end
        );
    }
}
