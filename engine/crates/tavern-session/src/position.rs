use tavern_core::lobby::{DEALT, Reserves, SHOWN};
use tavern_core::practice;
use taverngym::{
    Game, RulesConfig,
    cards::{CardId, db},
    state::{Item, Pending},
};

pub const PRESET: &str = include_str!("../../../../policies/presets/separate.json");

#[derive(Clone)]
pub(crate) struct Position<const CLASSIC: bool = false> {
    pub game: Game,
    reserves: Reserves<CardId>,
    pub(crate) plan: crate::policy::Plan,
}

impl<const CLASSIC: bool> Position<CLASSIC> {
    pub(crate) fn start(seed: u64, four: bool, flags: u8) -> Option<Self> {
        // Session validates the mode and flag combination before constructing a position.
        let mut reserves = Reserves::empty();
        let mut cfg = RulesConfig::from_json(PRESET).ok()?;
        // Reserve from the very same shuffled and lobby-filtered pool.
        // All eight seats keep four offers. Hidden replacements can never
        // overlap another player's offered cards or a previous selection.
        if four {
            cfg.hero_choices = DEALT;
        }
        let mut game = Game::new(seed, cfg);
        if flags != 0 {
            // Seven is a table rule. The three testing aids are private.
            if practice::tier_seven(flags) {
                for p in &mut game.players {
                    p.tier7 = true;
                }
            }
            game.players[0].practice_flags = flags;
        }
        if four {
            let mut rows = Vec::with_capacity(game.players.len());
            for player in &mut game.players {
                let Some(Pending::HeroSelect { options }) = player.pending.last_mut() else {
                    return None;
                };
                rows.push(options);
            }
            reserves = Reserves::deal(&mut rows)?;
            game.cfg.hero_choices = SHOWN;
        }
        Some(Self {
            game,
            reserves,
            plan: Default::default(),
        })
    }

    pub(crate) fn reroll(&mut self, index: usize) -> Option<()> {
        let g = &mut self.game;
        if g.cfg.hero_choices != SHOWN {
            return None;
        }
        let (home, others) = g.players.split_first_mut()?;
        let Some(Pending::HeroSelect { options }) = home.pending.last_mut() else {
            return None;
        };
        let rivals = others.iter().filter_map(|p| match p.pending.last()? {
            Pending::HeroSelect { options } => Some(options.as_slice()),
            _ => None,
        });
        self.reserves.reroll(index, options, rivals)
    }

    #[cfg(test)]
    pub(crate) fn assert_same_state(&self, other: &Self) {
        assert_eq!(self.reserves, other.reserves);
        assert_eq!(self.plan, other.plan);
        assert_eq!(self.game.turn, other.game.turn);
        assert_eq!(self.game.rng, other.game.rng);
        assert_eq!(self.game.pool, other.game.pool);
        assert_eq!(self.game.players, other.game.players);
    }
}

pub(crate) fn recruit(g: &Game) -> practice::Recruit {
    let p = &g.players[0];
    practice::Recruit {
        needs_action: g.needs_action(0),
        hero_selected: p.hero.is_some(),
        pending: !p.pending.is_empty(),
    }
}

pub fn gallery(g: &Game) -> impl Iterator<Item = CardId> + '_ {
    practice::gallery(
        g.universe.iter().copied(),
        g.spell_universe.iter().copied(),
        g.players[0].tier7,
        |id| {
            let d = db().get(id);
            (d.dbf, d.tier)
        },
    )
}

pub(crate) fn grant(g: &mut Game, dbid: u32) -> Option<()> {
    let p = &g.players[0];
    if !recruit(g).can_grant(p.practice_flags, dbid, p.hand.len(), g.cfg.hand_size) {
        return None;
    }
    let card = gallery(g).find(|&id| db().get(id).dbf == dbid)?;
    g.with_recruit(0, |ctx| {
        // A generated minion has no pool copies. Selling it cannot inflate
        // or drain another player's supply. Normal hand triggers still run.
        if db().get(card).kind == taverngym::cards::CardKind::Minion {
            let m = ctx.new_minion(0, card);
            ctx.add_to_hand(0, Item::Minion(m))?;
        } else {
            ctx.give_card(0, card)?;
        }
        ctx.check_triples(0);
        ctx.resolve_deaths();
        Some(())
    })
}
