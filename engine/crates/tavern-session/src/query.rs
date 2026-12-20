//! Translate provider-specific identities and the top prompt for the shared query.
use crate::{Session, gallery, position::Position};
use tavern_core::query::{Target, TargetQuery};
use taverngym::{
    Action,
    cards::{CardDef, db},
    state::Pending,
    types::Races,
};

impl<const CLASSIC: bool> TargetQuery for Position<CLASSIC> {
    fn target_prompt(&self) -> Option<(&[u32], Vec<bool>)> {
        let Pending::Target { options, .. } = self.game.players[0].pending.last()? else {
            return None;
        };
        Some((options, self.game.legal_mask(0)))
    }

    fn choice_index(ordinal: usize) -> usize {
        Action::Choose(ordinal).encode()
    }

    fn board_ids(&self) -> impl Iterator<Item = u32> {
        self.game.players[0].board.iter().map(|m| m.eid)
    }

    fn shop_ids(&self) -> impl Iterator<Item = (u32, Option<u32>)> {
        self.game.players[0]
            .shop
            .iter()
            .map(|v| (v.sid, v.item.as_minion().map(|m| m.eid)))
    }

    fn hand_ids(&self) -> impl Iterator<Item = u32> {
        self.game.players[0].hand.iter().map(|v| v.hid)
    }
}

impl<R, const CLASSIC: bool> Session<R, CLASSIC> {
    pub fn preview_targets(&self, action: usize) -> Option<Vec<(usize, u32)>> {
        self.state.preview_targets(action)
    }

    pub fn target_slots(&self, action: usize) -> Option<Vec<(usize, Target)>> {
        self.state.target_slots(action)
    }

    pub fn pool(&self) -> Option<(Races, impl Iterator<Item = &'static CardDef> + '_)> {
        let game = self.game()?;
        Some((game.lobby_races, gallery(game).map(|id| db().get(id))))
    }
}
