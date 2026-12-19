// Compiled only in the pinned QA provider. This module observes committed writes,
// without retaining references to the engine, catalog or client.
use crate::{engine::Ctx, state::Minion};
use tavern_core::{
    BuffZone as Zone, RecruitBuff,
    effect::{Battle, Effect, HeroOp, HeroWrite, MinionOp, MinionState, MinionWrite, Phase},
};

#[derive(Default, Debug)]
pub struct Journal {
    entries: Option<Vec<Effect>>,
    settling: bool,
}

// Simulated alternatives never inherit live or pending writes.
impl Clone for Journal {
    fn clone(&self) -> Self {
        Self::default()
    }
}

impl Journal {
    pub fn begin(&mut self) {
        self.entries = Some(Vec::new());
        self.settling = false;
    }

    pub fn drain(&mut self, emit: &mut dyn FnMut(Effect)) {
        if let Some(entries) = self.entries.take() {
            entries.into_iter().for_each(emit);
        }
        self.settling = false;
    }

    fn push(&mut self, event: Effect) {
        if let Some(log) = &mut self.entries {
            log.push(event);
        }
    }

    pub(crate) fn battle(
        &mut self,
        turn: u32,
        left: usize,
        right: Option<usize>,
        outcome: Option<(u8, i32)>,
    ) {
        let battle = Battle { turn, left, right };
        if let Some((winner, damage)) = outcome {
            self.push(Effect::BattleEnd {
                battle,
                winner: winner.into(),
                damage,
            });
            self.settling = false;
        } else {
            self.push(Effect::BattleStart(battle));
        }
    }

    pub(crate) fn result(&mut self) {
        self.settling = self.entries.is_some();
    }
}

fn state(m: &Minion) -> MinionState {
    MinionState {
        attack: m.atk,
        health: m.hp,
        maximum: m.max_hp,
        keywords: m.kw.0,
        bonus: m.bonus_kw.0,
        temporary: m.temp_kw.0,
        shields: m.shield_hits,
        destroyed: m.destroyed,
    }
}

fn stats(s: MinionState) -> [i32; 3] {
    [s.attack, s.health, s.maximum]
}

impl Ctx<'_> {
    fn observed_phase(&self) -> Phase {
        if self.g.observed_effects.settling {
            Phase::Result
        } else if self.combat {
            Phase::Combat
        } else {
            Phase::Recruit
        }
    }

    fn observed_zone(&self, id: u32) -> Option<(Option<usize>, Zone)> {
        if let Some((side, _)) = self.locate(id) {
            // Tavern attacks temporarily stage a shop offer on the other
            // board. Its logical zone and owner must survive the attack.
            if let Some((shop_side, seat)) = self.observed_tavern
                && side == shop_side
            {
                return Some((Some(seat), Zone::Shop));
            }
            return Some((self.owner[side], Zone::Board));
        }
        for seat in self.owner.iter().copied().flatten() {
            let player = &self.g.players[seat];
            if player.hand.iter().any(|h| h.hid == id) {
                return Some((Some(seat), Zone::Hand));
            }
            if !self.combat && player.shop.iter().any(|s| s.sid == id) {
                return Some((Some(seat), Zone::Shop));
            }
        }
        None
    }

    fn snapshot_write(
        &self,
        seat: Option<usize>,
        zone: Zone,
        target: u32,
        m: &Minion,
    ) -> MinionWrite {
        let before = state(m);
        MinionWrite {
            turn: self.g.turn,
            phase: self.observed_phase(),
            op: MinionOp::Aura,
            seat,
            zone,
            source: self.src.map(|c| c.0),
            actor: 0,
            target,
            entity: m.eid,
            before,
            after: before,
        }
    }

    pub(crate) fn observe_target(&self, id: u32) -> Option<MinionWrite> {
        self.g.observed_effects.entries.as_ref()?;
        let (seat, zone) = self.observed_zone(id)?;
        Some(self.snapshot_write(seat, zone, id, self.find_any(id)?))
    }

    pub(crate) fn finish_target(&mut self, entry: Option<MinionWrite>, op: MinionOp, actor: u32) {
        let Some(mut row) = entry else { return };
        let Some(m) = self.find_any(row.target) else {
            return;
        };
        if row.entity != m.eid {
            return;
        }
        row.after = state(m);
        if row.before == row.after {
            return;
        }
        row.op = op;
        row.actor = actor;
        self.g.observed_effects.push(Effect::Minion(row));
    }

    pub(crate) fn finish_buff(&mut self, entry: Option<MinionWrite>) {
        if self.combat {
            self.finish_target(entry, MinionOp::CombatBuff, 0);
            return;
        }
        let Some(row) = entry else { return };
        let Some(seat) = row.seat else { return };
        let Some(m) = self.find_any(row.target) else {
            return;
        };
        let before = stats(row.before);
        let after = stats(state(m));
        if row.entity == m.eid && before != after {
            self.g.observed_effects.push(Effect::Buff(RecruitBuff {
                turn: row.turn,
                seat,
                zone: row.zone,
                source: row.source,
                target: row.target,
                entity: row.entity,
                before,
                after,
            }));
        }
    }

    // Only the contiguous bonus loops use this batch. They never call listeners
    // or change containers. Preserve board, reserve, hand and shop write order.
    pub(crate) fn observe_batch(&self, side: usize, shop_only: bool) -> Vec<MinionWrite> {
        let mut rows = Vec::new();
        if self.g.observed_effects.entries.is_none() {
            return rows;
        }
        let Some(p) = self.owner[side] else {
            return rows;
        };
        let player = &self.g.players[p];
        let mut take =
            |zone, target, m: &Minion| rows.push(self.snapshot_write(Some(p), zone, target, m));
        if !shop_only {
            for m in &self.boards[side] {
                take(Zone::Board, m.eid, m);
            }
            if self.combat {
                for m in &player.board {
                    take(Zone::Reserve, m.eid, m);
                }
            }
            for h in &player.hand {
                if let Some(m) = h.item.as_minion() {
                    take(Zone::Hand, h.hid, m);
                }
            }
        }
        for s in &player.shop {
            if let Some(m) = s.item.as_minion() {
                take(Zone::Shop, s.sid, m);
            }
        }
        rows
    }

    pub(crate) fn finish_batch(&mut self, side: usize, rows: Vec<MinionWrite>, op: MinionOp) {
        if rows.is_empty() {
            return;
        }
        let Some(p) = self.owner[side] else { return };
        let player = &self.g.players[p];
        for mut row in rows {
            let m = match row.zone {
                Zone::Board => self.boards[side].iter().find(|m| m.eid == row.target),
                Zone::Reserve => player.board.iter().find(|m| m.eid == row.target),
                Zone::Hand => player
                    .hand
                    .iter()
                    .find(|h| h.hid == row.target)
                    .and_then(|h| h.item.as_minion()),
                Zone::Shop => player
                    .shop
                    .iter()
                    .find(|s| s.sid == row.target)
                    .and_then(|s| s.item.as_minion()),
            };
            if let Some(m) = m
                && row.entity == m.eid
            {
                row.after = state(m);
                row.op = op;
                if row.after != row.before {
                    self.g.observed_effects.push(Effect::Minion(row));
                }
            }
        }
    }

    pub(crate) fn observe_hero(&self, side: usize, op: HeroOp) -> Option<HeroWrite> {
        self.g.observed_effects.entries.as_ref()?;
        let seat = self.owner[side]?;
        let player = &self.g.players[seat];
        let before = [player.health, player.armor];
        Some(HeroWrite {
            turn: self.g.turn,
            phase: self.observed_phase(),
            op,
            seat,
            source: self.src.map(|c| c.0),
            before,
            after: before,
        })
    }

    pub(crate) fn finish_hero(&mut self, entry: Option<HeroWrite>) {
        if let Some(mut row) = entry {
            let p = &self.g.players[row.seat];
            row.after = [p.health, p.armor];
            if row.before != row.after {
                self.g.observed_effects.push(Effect::Hero(row));
            }
        }
    }
}
