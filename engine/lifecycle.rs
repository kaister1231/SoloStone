// Compiled alongside observation.rs in the private QA provider only.
use tavern_core::effect::{Body, LifeOp, LifeWrite};

fn body(m: &Minion) -> Body {
    Body {
        id: m.eid,
        card: m.card.0,
        state: state(m),
        ta: m.temp_atk,
        th: m.temp_hp,
        links: m.attached.len(),
    }
}

impl Journal {
    pub(crate) fn expire(
        &mut self,
        turn: u32,
        owner: usize,
        zone: Zone,
        handle: u32,
        m: &mut Minion,
        apply: fn(&mut Minion),
    ) {
        if self.entries.is_none() {
            return apply(m);
        }
        let before = body(m);
        apply(m);
        let after = body(m);
        if before != after {
            self.push(Effect::Life(LifeWrite {
                turn,
                phase: Phase::Recruit,
                op: LifeOp::Expire,
                seat: Some(owner),
                zone,
                target: handle,
                source: None,
                actor: 0,
                position: None,
                before: Some(before),
                after: Some(after),
            }));
        }
    }
}

impl Ctx<'_> {
    pub(crate) fn observed_frame(&mut self) {
        if self.combat
            && self.g.observed_effects.entries.is_some()
            && let Some(left) = self.owner[0]
        {
            let battle = Battle {
                turn: self.g.turn,
                left,
                right: self.owner[1],
            };
            self.g.observed_effects.push(Effect::Frame {
                battle,
                index: self.frames.len() - 1,
            });
        }
    }

    // Read the slot before a removal or immediately after a successful insert.
    // Use the exact parent and child IDs, even for two copies of the same card.
    pub(crate) fn observed_slot(&mut self, side: usize, position: usize, entering: bool) {
        if self.g.observed_effects.entries.is_none() {
            return;
        }
        let m = &self.boards[side][position];
        let (seat, zone) = match self.observed_tavern {
            Some((shop, owner)) if shop == side => (Some(owner), Zone::Shop),
            _ => (self.owner[side], Zone::Board),
        };
        let (op, actor) = if !entering {
            (LifeOp::Death, m.killed_by)
        } else if let Some((old, child)) = self.observed_reborn
            && child == m.eid
        {
            (LifeOp::Reborn, old)
        } else {
            (LifeOp::Summon, 0)
        };
        let snapshot = body(m);
        let event = LifeWrite {
            turn: self.g.turn,
            phase: self.observed_phase(),
            op,
            seat,
            zone,
            target: m.eid,
            source: self.src.map(|c| c.0),
            actor,
            position: Some(position),
            before: (!entering).then_some(snapshot),
            after: entering.then_some(snapshot),
        };
        self.g.observed_effects.push(Effect::Life(event));
    }

    pub(crate) fn observe_form(&self, target: u32) -> Option<LifeWrite> {
        self.g.observed_effects.entries.as_ref()?;
        let (seat, zone) = self.observed_zone(target)?;
        let m = self.find_any(target)?;
        let position = self.locate(target).map(|(_, i)| i).or_else(|| {
            let p = &self.g.players[seat?];
            match zone {
                Zone::Shop => p.shop.iter().position(|x| x.sid == target),
                Zone::Hand => p.hand.iter().position(|x| x.hid == target),
                _ => None,
            }
        });
        Some(LifeWrite {
            turn: self.g.turn,
            phase: self.observed_phase(),
            op: LifeOp::Transform,
            seat,
            zone,
            target,
            source: self.src.map(|c| c.0),
            actor: 0,
            position,
            before: Some(body(m)),
            after: None,
        })
    }

    pub(crate) fn finish_form(&mut self, entry: Option<LifeWrite>) {
        let Some(mut row) = entry else { return };
        let next = self.find_any(row.target).or_else(|| {
            // A replacement may change its entity ID in place. Resolve the
            // original slot before any callbacks can move unrelated minions.
            if row.zone != Zone::Board {
                return None;
            }
            let side = self.owner.iter().position(|s| *s == row.seat)?;
            self.boards[side].get(row.position?)
        });
        let Some(m) = next else { return };
        row.after = Some(body(m));
        if row.before != row.after {
            self.g.observed_effects.push(Effect::Life(row));
        }
    }

    pub(crate) fn finish_change(&mut self, entry: Option<LifeWrite>, op: LifeOp) {
        if let Some(mut row) = entry {
            row.op = op;
            self.finish_form(Some(row));
        }
    }

    pub(crate) fn finish_merge(&mut self, entry: Option<LifeWrite>, component: &Minion) {
        if let Some(mut row) = entry {
            row.op = LifeOp::Magnetic;
            row.actor = component.eid;
            row.source = Some(component.card.0);
            self.finish_form(Some(row));
        }
    }
}
