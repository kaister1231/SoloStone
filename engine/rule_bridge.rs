// Compiled into the private provider only. Keep the provider's own hooks,
// item bindings, caps, position logic, downstream triggers and observation.
use super::{Ctx, EntityId, Me, cid, db, gem_bonus, spell_buff, summon_n};
use crate::types::{Kw, Races};
use std::sync::OnceLock;
use tavern_core::rule::{
    Action, CombatBuff, ConsumeEater, DrawFilter, Gold, Hand, RaceKeyword, Rule, RuleRace,
    ShopMode, ShopRace, ShopStats, SpellCost, SpellcraftKeyword, TargetStep,
};

// Select the fixture inside the catalog crate. The private flag is
// independent of the localized card name.
#[cfg(feature = "rule-checks")]
pub fn whelp_fixture() -> Option<&'static crate::cards::CardDef> {
    db().iter().find(|d| d.is_minion() && d.facts.whelp)
}

// One opaque binding per rule. The provider alone knows its contents.
// Preserve order and repeated entries in both pools and ordered grants.
type Keys = &'static [&'static str];
pub(super) type Row = (&'static str, Option<Keys>);
type Bound = Rule<Keys>;

fn provider_race(race: RuleRace) -> Races {
    match race {
        RuleRace::Beast => Races::BEAST,
        RuleRace::Demon => Races::DEMON,
        RuleRace::Dragon => Races::DRAGON,
        RuleRace::Elemental => Races::ELEMENTAL,
        RuleRace::Mech => Races::MECH,
        RuleRace::Murloc => Races::MURLOC,
        RuleRace::Pirate => Races::PIRATE,
        RuleRace::Quilboar => Races::QUILBOAR,
        RuleRace::Undead => Races::UNDEAD,
        RuleRace::Aberration => Races::ABERRATION,
        RuleRace::Naga => Races::NAGA,
    }
}

const GROUPS: &[&[Row]] = &[
    /*ROWS*/
];

pub(super) fn table() -> &'static [Bound] {
    static TABLE: OnceLock<Vec<Bound>> = OnceLock::new();
    TABLE.get_or_init(|| {
        GROUPS
            .iter()
            .flat_map(|group| group.iter().copied())
            .enumerate()
            .map(|(slot, (row, key))| {
                let rule = Rule::parse_v1(row, key)
                    .unwrap_or_else(|e| panic!("invalid rule {slot}: {e:?}"));
                if let Some(keys) = key {
                    assert!(
                        !keys.is_empty() && keys.iter().all(|k| db().find(k).is_some()),
                        "missing item for rule {slot}"
                    );
                    match rule.resolve(false) {
                        Action::RandomGive { .. } => {}
                        Action::GiveSet { count, .. } => assert_eq!(keys.len(), usize::from(count)),
                        _ => assert_eq!(keys.len(), 1),
                    }
                }
                rule
            })
            .collect()
    })
}

// Creation hooks run before zone insertion and receive the unit directly.
pub(super) fn initialize(m: &mut crate::state::Minion, slot: usize) {
    match table()[slot].resolve(m.golden) {
        Action::SetCounter(n) => m.counter = n.into(),
        Action::CounterFromId => m.counter = m.eid as i32,
        Action::AllTribes => m.races = crate::types::Races::ALL,
        Action::AttackShield { attack, counter } => {
            if m.atk >= i32::from(attack) {
                m.counter = counter.into();
                m.give(Kw::DIVINE_SHIELD);
            }
        }
        Action::InitialShieldHits(hits) => {
            m.shield_max = hits;
            m.shield_hits = hits;
        }
        Action::GoldenWithoutReward => {
            super::make_golden(m);
            m.triple_reward = false;
        }
        _ => unreachable!("non-creation action at initialization"),
    }
}

#[cfg(feature = "rule-checks")]
pub(super) fn probe_golden_creation(c: &mut Ctx, me: Me, init: fn(&mut crate::state::Minion)) {
    init(c.minion_mut(me.eid).expect("creation probe needs a source"));
}

#[cfg(feature = "rule-checks")]
pub fn golden_creation_card(golden: bool) -> crate::cards::CardId {
    let (normal, upgraded) = db()
        .iter()
        .filter(|d| d.is_minion() && d.normal.is_none())
        .filter_map(|d| Some((d.cid, d.golden?)))
        .find(|&(base, gold)| {
            crate::script::script(base).is_none()
                && crate::script::script(gold).is_none()
                && db().get(base).atk < db().get(gold).atk
        })
        .expect("golden creation needs a real pair with an attack increase");
    if golden { upgraded } else { normal }
}

#[cfg(feature = "rule-checks")]
pub(super) fn probe_creation(c: &mut Ctx, me: Me, init: fn(&mut crate::state::Minion)) {
    let m = c.minion_mut(me.eid).expect("creation probe needs a source");
    let saved = m.golden;
    m.golden = me.golden;
    init(m);
    assert_eq!(m.golden, me.golden);
    m.golden = saved;
}

fn shop_race(c: &Ctx, me: Me, race: ShopRace) -> Races {
    match race {
        ShopRace::Any => Races::NONE,
        ShopRace::Chosen => Races(c.card_data(me.side, me.card) as u16),
        ShopRace::Dragon => Races::DRAGON,
        ShopRace::Demon => Races::DEMON,
        ShopRace::Elemental => Races::ELEMENTAL,
        ShopRace::Pirate => Races::PIRATE,
    }
}

fn fill_shop(c: &mut Ctx, me: Me, count: u8, race: ShopRace, mode: ShopMode) {
    let race = shop_race(c, me, race);
    let top = if mode == ShopMode::Capped && c.player_ref(me.side).is_some_and(|p| p.tier7) {
        7
    } else {
        6
    };
    let bonus = if mode == ShopMode::Bonus {
        let n = c.minion(me.eid).map_or(0, |m| m.counter);
        7i32.saturating_mul(me.g().saturating_add(n))
    } else {
        0
    };
    let tier = c.tier(me.side);
    let (min, max) = match mode {
        ShopMode::Next if tier >= 6 => return,
        ShopMode::Next => (tier + 1, tier + 1),
        ShopMode::Capped => {
            let tier = (tier + 1).min(top);
            (tier, tier)
        }
        _ => (1, tier),
    };
    for _ in 0..count {
        let Some(sid) = c.add_shop_minion(me.side, min, max, race) else {
            continue;
        };
        match mode {
            ShopMode::Frozen => {
                if let Some(p) = c.owner[me.side]
                    && let Some(slot) = c.g.players[p].shop.iter_mut().find(|slot| slot.sid == sid)
                {
                    slot.frozen = true;
                }
            }
            ShopMode::Bonus => {
                c.buff(sid, bonus, bonus);
                if let Some(slot) = c
                    .player(me.side)
                    .and_then(|p| p.shop.iter_mut().find(|slot| slot.sid == sid))
                {
                    slot.kiljaeden_bonus = bonus;
                }
            }
            _ => {}
        }
    }
}

// The core owns draw order, guards, and write sequencing. The provider owns
// concrete IDs, candidate enumeration, pool accounting and nested triggers.
struct SourceHand<'a, 'g> {
    c: &'a mut Ctx<'g>,
    me: Me,
}
impl Hand<&'static str> for SourceHand<'_, '_> {
    type Card = crate::cards::CardId;
    fn lookup(&self, key: &'static str) -> Self::Card {
        cid(key)
    }
    fn give(&mut self, card: Self::Card) {
        self.c.give_card(self.me.side, card);
    }
    fn temporary(&mut self, card: Self::Card) {
        self.c.give_temp_spell(self.me.side, card, 0);
    }
    fn below(&mut self, upper: usize) -> usize {
        self.c.g.rng.below(upper)
    }
    fn tier(&self) -> u8 {
        self.c.tier(self.me.side)
    }
    fn draw_minion(&mut self, filter: DrawFilter) -> Option<Self::Card> {
        self.c
            .random_minion(|d| filter.accepts(d.tier, |r| d.races.intersects(provider_race(r))))
    }
    fn draw_spell(&mut self, max_tier: u8, cost: SpellCost) -> Option<Self::Card> {
        self.c
            .random_spell(|d| d.tier <= max_tier && cost.accepts(d.cost))
    }
    fn reward(&self) -> Option<Self::Card> {
        db().get(self.me.card).reward_card
    }
    fn spell(&self) -> Option<Self::Card> {
        db().get(self.me.card).spellcraft
    }
    fn in_combat(&self) -> bool {
        self.c.combat
    }
    fn due(&mut self, every: u8) -> bool {
        self.c
            .tick_counter(self.me.side, self.me.card, every.into())
    }
    fn stack(&mut self) {
        self.c.add_player_effect(self.me.side, self.me.card, 1);
    }
}

fn buff_at_combat_start(c: &mut Ctx, me: Me, buff: CombatBuff) {
    match buff {
        CombatBuff::SelfAttackWithAura => {
            let attack = c
                .minion(me.eid)
                .map_or(0, |m| m.atk.saturating_add(m.pbonus_atk));
            c.buff(me.eid, attack, 0);
        }
        CombatBuff::SelfHealth => {
            let health = c.minion(me.eid).map_or(0, |m| m.hp);
            c.buff(me.eid, 0, health);
        }
        CombatBuff::SelfStats { multiplier } => {
            if let Some(m) = c.minion(me.eid) {
                c.buff(
                    me.eid,
                    m.atk.saturating_mul(multiplier.into()),
                    m.hp.saturating_mul(multiplier.into()),
                );
            }
        }
        CombatBuff::Neighbors {
            multiplier,
            saturating,
        } => {
            let (mut attack, mut health) = (0i32, 0i32);
            for eid in c.neighbors(me.eid) {
                if let Some(m) = c.minion(eid) {
                    if saturating {
                        attack = attack.saturating_add(m.atk);
                        health = health.saturating_add(m.hp);
                    } else {
                        attack += m.atk;
                        health += m.hp;
                    }
                }
            }
            c.buff(
                me.eid,
                attack.saturating_mul(multiplier.into()),
                health.saturating_mul(multiplier.into()),
            );
        }
        CombatBuff::Edges { repeats } => {
            for _ in 0..repeats {
                let attack = c
                    .leftmost(me.side)
                    .and_then(|eid| c.minion(eid))
                    .map_or(0, |m| m.atk);
                let health = c
                    .rightmost(me.side)
                    .and_then(|eid| c.minion(eid))
                    .map_or(0, |m| m.hp);
                c.buff(me.eid, attack, health);
            }
        }
        CombatBuff::FriendlyByCounter {
            grade,
            attack,
            health,
            other_race,
        } => {
            let scale = i32::from(grade).saturating_add(c.minion(me.eid).map_or(0, |m| m.counter));
            let targets = if let Some(race) = other_race {
                c.friendly_where(me.side, |m| m.is(provider_race(race)) && m.eid != me.eid)
            } else {
                c.friendly(me.side)
            };
            for eid in targets {
                c.buff(
                    eid,
                    scale.saturating_mul(attack.into()),
                    scale.saturating_mul(health.into()),
                );
            }
        }
    }
}

pub(super) fn fire(c: &mut Ctx, me: Me, target: EntityId, slot: usize) {
    let rule = &table()[slot];
    // A keyword-only cast has no card-form lookup in its prior expression.
    let golden = if rule.uses_spell_card_form() && rule.resolve(false) != rule.resolve(true) {
        super::sc_g(me) == 2
    } else {
        me.golden
    };
    match rule.resolve(golden) {
        Action::CombatBuff(buff) => buff_at_combat_start(c, me, buff),
        Action::Consume {
            count,
            multiplier,
            eater,
        } => {
            consume(c, me, target, count, multiplier.into(), eater);
        }
        Action::GoldenPlayed { attack, health } => {
            let k = 1 + c.player_ref(me.side).map_or(0, |p| p.stats.golden_played);
            for eid in c.friendly(me.side) {
                c.buff(
                    eid,
                    i32::from(attack).saturating_mul(k),
                    i32::from(health).saturating_mul(k),
                );
            }
        }
        Action::OtherTribe {
            attack,
            health,
            race,
        } => {
            let race = shop_race(c, me, race);
            for eid in c.friendly_where(me.side, |m| m.is(race) && m.eid != me.eid) {
                c.buff(eid, attack.into(), health.into());
            }
        }
        Action::ShopMinion { count, race, mode } => fill_shop(c, me, count, race, mode),
        Action::Gold(Gold::Now, n) => c.gain_gold(me.side, n.into()),
        Action::Gold(Gold::NextTurn, n) => c.gold_next_turn(me.side, n.into()),
        Action::Gold(Gold::Capacity, n) => c.add_max_gold(me.side, n.into()),
        delivery @ (Action::Give { .. }
        | Action::TickGive { .. }
        | Action::RandomGive { .. }
        | Action::GiveSet { .. }
        | Action::Temporary { .. }
        | Action::GiveAndStack { .. }
        | Action::DrawMinion { .. }
        | Action::DrawSpell { .. }
        | Action::LinkedReward
        | Action::LinkedSpell { .. }) => {
            delivery
                .deliver(&mut SourceHand { c, me })
                .expect("checked hand binding");
        }
        Action::DrawChooseOne(count) => {
            super::trinkets_p2::get_choose_one(c, me.side, count.into());
        }
        Action::PlayerEffect(n) => c.add_player_effect(me.side, me.card, n.into()),
        Action::SetData(n) => c.set_card_data(me.side, me.card, n.into()),
        Action::CounterFromId
        | Action::AllTribes
        | Action::AttackShield { .. }
        | Action::InitialShieldHits(_)
        | Action::GoldenWithoutReward => {
            unreachable!("creation-only action")
        }
        Action::AddBoardCounter(n) => {
            if let Some(m) = c.minion_mut(me.eid) {
                m.counter = m.counter.saturating_add(n.into());
            }
        }
        Action::AddAnyCounter(n) => {
            if let Some(m) = c.find_any_mut(me.eid) {
                m.counter = m.counter.saturating_add(n.into());
            }
        }
        Action::SetCounter(n) => {
            if let Some(m) = c.minion_mut(me.eid) {
                m.counter = n.into();
            }
        }
        Action::AddPowerCounter(n) => {
            if let Some(power) = c.power_mut(me.side, me.card) {
                power.counter += i32::from(n);
            }
        }
        Action::SetPowerCounter(n) => {
            if let Some(power) = c.power_mut(me.side, me.card) {
                power.counter = n.into();
            }
        }
        Action::PowerCounterFromTarget => {
            if let Some(power) = c.power_mut(me.side, me.card) {
                power.counter = target as i32;
            }
        }
        Action::ClearPowerMemory => {
            if let Some(power) = c.power_mut(me.side, me.card) {
                power.memory.clear();
            }
        }
        Action::NextPower(item) => {
            let slot = c
                .player_ref(me.side)
                .and_then(|p| p.powers.iter().position(|power| power.card == me.card))
                .unwrap_or(0);
            c.set_hero_power(me.side, slot, cid(item[0]));
        }
        Action::UpgradeDiscount(n) => {
            if let Some(p) = c.player(me.side) {
                p.upgrade_cost = (p.upgrade_cost - i32::from(n)).max(0);
            }
        }
        Action::FreeRefresh(n) => {
            if let Some(p) = c.player(me.side) {
                p.free_refreshes += i32::from(n);
            }
        }
        Action::UndeadAttack {
            attack,
            combat,
            saturating,
        } => {
            let attack = i32::from(if c.combat { combat } else { attack });
            c.bump_player_stat(me.side, |stats| {
                if saturating {
                    stats.undead_atk = stats.undead_atk.saturating_add(attack);
                } else {
                    stats.undead_atk += attack;
                }
            });
        }
        Action::BeetleBonus {
            attack,
            health,
            summon,
        } => {
            c.bump_player_stat(me.side, |stats| {
                stats.beetle_atk = stats.beetle_atk.saturating_add(attack.into());
                stats.beetle_hp = stats.beetle_hp.saturating_add(health.into());
            });
            if let Some((keys, count)) = summon {
                summon_n(c, me, keys[0], count.into(), false);
            }
        }
        Action::ShopStats {
            attack,
            health,
            mode,
        } => {
            let (extra_atk, extra_hp) = match mode {
                ShopStats::SpellGame | ShopStats::SpellCurrent => c.spell_extra(me.side),
                _ => (0, 0),
            };
            let attack = extra_atk.saturating_add(attack.into());
            let health = extra_hp.saturating_add(health.into());
            if let Some(p) = c.player(me.side) {
                match mode {
                    ShopStats::Elemental => {
                        p.stats.tavern_elemental_atk =
                            p.stats.tavern_elemental_atk.saturating_add(attack);
                        p.stats.tavern_elemental_hp =
                            p.stats.tavern_elemental_hp.saturating_add(health);
                    }
                    ShopStats::Game | ShopStats::SpellGame => {
                        p.stats.tavern_atk = p.stats.tavern_atk.saturating_add(attack);
                        p.stats.tavern_hp = p.stats.tavern_hp.saturating_add(health);
                    }
                    ShopStats::SpellCurrent => {}
                }
            }
            let race = if mode == ShopStats::Elemental {
                Races::ELEMENTAL
            } else {
                Races::NONE
            };
            c.buff_tavern(me.side, attack, health, race);
        }
        Action::TavernBonus { attack, health } => {
            let (attack, health) = (i32::from(attack), i32::from(health));
            if let Some(p) = c.player(me.side) {
                p.stats.tavern_atk = p.stats.tavern_atk.saturating_add(attack);
                p.stats.tavern_hp = p.stats.tavern_hp.saturating_add(health);
            }
            c.buff_tavern(me.side, attack, health, crate::types::Races::NONE);
        }
        Action::SpellBonus { attack, health } => {
            if let Some(p) = c.player(me.side) {
                p.stats.spell_atk = p.stats.spell_atk.saturating_add(attack.into());
                p.stats.spell_hp = p.stats.spell_hp.saturating_add(health.into());
            }
        }
        Action::TurnData(n) => {
            c.add_turn_data(me.side, me.card, n.into());
        }
        Action::FlipCardData(base) => {
            let current = c.card_data(me.side, me.card);
            c.set_card_data(me.side, me.card, i32::from(base) - current);
        }
        Action::ScaleCardData { floor, multiplier } => {
            let current = c.card_data(me.side, me.card);
            c.set_card_data(
                me.side,
                me.card,
                current.max(floor.into()).saturating_mul(multiplier.into()),
            );
        }
        Action::StartWith { item } => {
            let m = c.new_minion(me.side, cid(item[0]));
            c.summon(me.side, c.boards[me.side].len(), m);
        }
        Action::Fodder { count, refreshes } => c.add_fodder(me.side, count, refreshes.into()),
        Action::DiscoverMinion {
            count,
            tier,
            tribal,
        } => {
            c.discover_minion(me.side, me.card, count.into(), |d| {
                d.tier == tier && (!tribal || !d.races.is_none())
            });
        }
        Action::DiscoverSeven(n) => c.discover_tier7(me.side, me.card, n.into()),
        Action::DiscoverOwnMinion(count) => {
            let tier = c.tier(me.side);
            c.discover_minion(me.side, me.card, count.into(), |d| d.tier == tier);
        }
        Action::DiscoverOwnSpell {
            times,
            count,
            exact,
        } => {
            let tier = c.tier(me.side);
            for _ in 0..times {
                c.discover_spell(me.side, me.card, count.into(), |d| {
                    if exact {
                        d.tier == tier
                    } else {
                        d.tier <= tier
                    }
                });
            }
        }
        Action::OfferEclipse { greater } => {
            use crate::cards::CardKind;
            let kind = if greater {
                CardKind::TrinketGreater
            } else {
                CardKind::TrinketLesser
            };
            super::trinkets_p6::eclipse_offer(c, me, kind);
        }
        Action::DiscoverTimewarp { major } => {
            let selected = super::timewarp::discover_minions(c, me.side, major, 2, 3);
            let options = selected
                .into_iter()
                .map(|card| crate::state::Item::Minion(c.new_minion(me.side, card)))
                .collect();
            c.offer_discover(me.side, me.card, options);
        }
        Action::OfferQuests(n) => c.offer_quests(me.side, n.into()),
        Action::OfferPowers { count, slot } => {
            c.offer_hero_powers(me.side, count.into(), slot.into(), &[]);
        }
        Action::OfferPowersAtSource(count) => {
            let slot = super::hero_powers::slot_of(c, me.side, me.card);
            c.offer_hero_powers(me.side, count.into(), slot, &[]);
        }
        Action::OfferPowersAndGold { count, slot, gold } => {
            c.offer_hero_powers(me.side, count.into(), slot.into(), &[]);
            c.gain_gold(me.side, gold.into());
        }
        Action::DiscoverSpells(times) => {
            let tier = c.tier(me.side);
            for _ in 0..times {
                c.discover_spell(me.side, me.card, 3, |d| d.tier <= tier);
            }
        }
        Action::CopyLastTavernSpell(count) => {
            let Some((card, data)) = c
                .player_ref(me.side)
                .and_then(|p| Some((p.stats.last_spell_cast?, p.stats.last_spell_cast_data)))
            else {
                return;
            };
            if super::is_tavern_spell_instance(card, data) {
                for _ in 0..count {
                    c.add_to_hand(me.side, crate::state::Item::Spell { card, data });
                }
            }
        }
        Action::Lockbox(sooner) => update_lockbox(c, me, sooner.into()),
        Action::Flow(_) => unreachable!("expected a primitive"),
        Action::CopyHandSource => {
            c.give_copy_of_hand(me.side, me.eid);
        }
        Action::CopyLeftHand { interval } => {
            if c.minion_turn_cycle(me.eid, interval.into()) {
                copy_first_plain(c, me);
            }
        }
        Action::ShieldSelf => c.give_kw(me.eid, Kw::DIVINE_SHIELD),
        Action::ShieldTarget => c.give_kw(target, Kw::DIVINE_SHIELD),
        Action::BuffPermanent { attack, health } => {
            c.buff_perm(me.side, me.eid, attack.into(), health.into())
        }
        Action::DirectBuff { attack, health } => c.buff(target, attack.into(), health.into()),
        Action::Spellcraft {
            attack,
            health,
            keyword,
        } => {
            let kw = match keyword {
                SpellcraftKeyword::None => Kw::NONE,
                SpellcraftKeyword::Taunt => Kw::TAUNT,
                SpellcraftKeyword::Stealth => Kw::STEALTH,
                SpellcraftKeyword::Shield => Kw::DIVINE_SHIELD,
            };
            super::sc_buff(c, me, target, attack.into(), health.into(), kw);
        }
        Action::TierSpellcraft => {
            let stats = i32::from(c.tier(me.side)) * super::sc_g(me);
            super::sc_buff(c, me, target, stats, stats, Kw::NONE);
        }
        Action::RaceSpellcraft {
            attack,
            health,
            race,
            keyword,
        } => {
            c.buff(target, attack.into(), health.into());
            let race = provider_race(race);
            if c.find_any(target).is_some_and(|m| m.is(race)) {
                let keyword = match keyword {
                    RaceKeyword::Reborn => Kw::REBORN,
                    RaceKeyword::Windfury => Kw::WINDFURY,
                };
                super::sc_buff(c, me, target, 0, 0, keyword);
            }
        }
        Action::BuffLeft { attack, health } => {
            if let Some(id) = c.leftmost(me.side) {
                c.buff(id, attack.into(), health.into());
            }
        }
        Action::BuffRight { attack, health } => {
            if let Some(id) = c.rightmost(me.side) {
                c.buff(id, attack.into(), health.into());
            }
        }
        Action::BuffAll { attack, health } => {
            for id in c.friendly(me.side) {
                c.buff(id, attack.into(), health.into());
            }
        }
        Action::SpellAll {
            times,
            attack,
            health,
        } => {
            // Re-evaluate membership on each pass, including triggered changes.
            for _ in 0..times {
                for id in c.friendly(me.side) {
                    spell_buff(c, me, id, attack.into(), health.into());
                }
            }
        }
        Action::SpellRandom {
            count,
            attack,
            health,
        } => {
            let mut ids = c.friendly(me.side);
            c.g.rng.shuffle(&mut ids);
            for id in ids.into_iter().take(count.into()) {
                spell_buff(c, me, id, attack.into(), health.into());
            }
        }
        Action::Summon {
            item,
            count,
            golden,
        } => summon_n(c, me, item[0], count.into(), golden),
        Action::BuffSelf { attack, health } => c.buff(me.eid, attack.into(), health.into()),
        Action::SummonTaunt { item, count } => {
            for _ in 0..count {
                let mut b = c.new_minion(me.side, cid(item[0]));
                b.give(Kw::TAUNT);
                let pos = c.boards[me.side].len();
                c.summon(me.side, pos, b);
            }
        }
        Action::TargetSequence { steps, last } => {
            for step in steps.into_iter().chain(last) {
                match step {
                    TargetStep::Buff { attack, health } => {
                        c.buff(target, attack.into(), health.into());
                    }
                    TargetStep::Taunt => c.give_kw(target, Kw::TAUNT),
                    TargetStep::DivineShield => c.give_kw(target, Kw::DIVINE_SHIELD),
                    TargetStep::Windfury => c.give_kw(target, Kw::WINDFURY),
                    TargetStep::Reborn => c.give_kw(target, Kw::REBORN),
                }
            }
        }
        Action::TauntTarget { attack, health } => {
            spell_buff(c, me, target, attack.into(), health.into());
            c.give_kw(target, Kw::TAUNT);
        }
        Action::SetTargetStats {
            attack,
            health,
            spell_bonus,
        } => {
            let (extra_attack, extra_health) = if spell_bonus {
                c.spell_extra(me.side)
            } else {
                (0, 0)
            };
            c.set_stats(
                target,
                extra_attack.saturating_add(attack.into()),
                extra_health.saturating_add(health.into()),
            );
        }
        Action::ToggleTaunt { attack, health } => {
            let has_taunt = c.find_any(target).is_some_and(|m| m.has(Kw::TAUNT));
            spell_buff(c, me, target, attack.into(), health.into());
            if has_taunt {
                let stripped = c.observe_form(target);
                if let Some(minion) = c.find_any_mut(target) {
                    minion.remove(Kw::TAUNT);
                }
                c.finish_change(stripped, tavern_core::effect::LifeOp::StripKeywords);
            } else {
                c.give_kw(target, Kw::TAUNT);
            }
        }
        Action::GoldenTarget => {
            if let Some(minion) = c.minion_mut(target) {
                super::spells::make_golden(minion);
            }
        }
        Action::TriggerDeathrattle => c.trigger_deathrattles(me.side, target),
        Action::BuffTarget { attack, health } => {
            spell_buff(c, me, target, attack.into(), health.into())
        }
        Action::GemBonus { attack, health } => gem_bonus(c, me.side, attack.into(), health.into()),
    }
}

fn update_lockbox(c: &mut Ctx, me: Me, sooner: i32) {
    use super::{ESCAPEE_PORTRAIT, LOCKBOX, LOCKBOX_TURNS};
    use crate::state::Item;

    let Some(owner) = c.owner[me.side] else {
        return;
    };
    let card = cid(LOCKBOX);
    let player = &mut c.g.players[owner];
    if let Some(index) = player
        .hand
        .iter()
        .position(|entry| entry.item.card() == card)
    {
        if let Item::Spell { data, .. } = &mut player.hand[index].item {
            *data -= sooner;
            if *data <= 0 {
                player.hand.remove(index);
                super::open_lockbox(c, me.side);
            }
        }
    } else {
        let portraits = player.trinket_count(cid(ESCAPEE_PORTRAIT)) as i32;
        c.add_to_hand(
            me.side,
            Item::Spell {
                card,
                data: LOCKBOX_TURNS - portraits,
            },
        );
    }
}

fn copy_first_plain(c: &mut Ctx, me: Me) {
    use crate::state::Item;

    let first = c
        .player_ref(me.side)
        .and_then(|p| p.hand.first())
        .map(|entry| entry.item.clone());
    match first {
        Some(Item::Spell { card, data }) if card == cid(crate::recruit::TRIPLE_REWARD) => {
            c.add_to_hand(me.side, Item::Spell { card, data });
        }
        Some(item) => {
            c.give_card(me.side, db().normal_of(item.card()));
        }
        None => {}
    }
}

fn consume(c: &mut Ctx, me: Me, target: EntityId, count: u8, multiplier: i32, eater: ConsumeEater) {
    let side = me.side;
    match eater {
        ConsumeEater::Source | ConsumeEater::Chosen | ConsumeEater::ChosenIfSet => {
            if eater == ConsumeEater::ChosenIfSet && target == 0 {
                return;
            }
            let eid = if eater == ConsumeEater::Source {
                me.eid
            } else {
                target
            };
            for _ in 0..count {
                c.consume_random(side, eid, multiplier);
            }
        }
        ConsumeEater::ChosenKeywords => {
            for _ in 0..count {
                if let Some(kw) = c.consume_random(side, target, multiplier) {
                    c.give_kw(target, super::demons::bonus_keywords(kw));
                }
            }
        }
        ConsumeEater::Demons | ConsumeEater::OtherDemons => {
            let except = if eater == ConsumeEater::OtherDemons {
                me.eid
            } else {
                0
            };
            for eid in c.friendly_where(side, |m| m.is(Races::DEMON) && m.eid != except) {
                c.consume_random(side, eid, multiplier);
            }
        }
        ConsumeEater::Edges => {
            let (left, right) = (c.leftmost(side), c.rightmost(side));
            for eid in left.into_iter().chain(right.filter(|_| right != left)) {
                c.consume_random(side, eid, multiplier);
            }
        }
    }
}

#[cfg(feature = "rule-checks")]
pub fn consume_slots() -> Vec<(usize, ConsumeEater)> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| match rule.resolve(false) {
            Action::Consume { eater, .. } => Some((slot, eater)),
            _ => None,
        })
        .collect()
}

pub(super) enum Preview {
    Attack,
    Health,
    Both,
}

pub(super) fn shown(c: &Ctx, sh: &crate::script::Shown, slot: usize, mode: Preview) -> Vec<i32> {
    let (Action::BuffTarget { attack, health } | Action::TauntTarget { attack, health }) =
        table()[slot].resolve(sh.golden)
    else {
        unreachable!("preview linked to a non-target rule");
    };
    match mode {
        Preview::Attack => vec![c.spell_extra(sh.side).0.saturating_add(attack.into())],
        Preview::Health => vec![c.spell_extra(sh.side).1.saturating_add(health.into())],
        Preview::Both => super::shown_spell_stats(c, sh, attack.into(), health.into()),
    }
}

#[cfg(feature = "rule-checks")]
pub fn linked_sources() -> &'static [(usize, &'static [&'static str])] {
    &[
        /*LINKED_SOURCES*/
    ]
}

#[cfg(feature = "rule-checks")]
pub fn previews() -> Vec<(&'static str, crate::script::FxShown)> {
    use super::shown_spell_stats;
    vec![
        /*PREVIEWS*/
    ]
}

#[cfg(feature = "rule-checks")]
pub fn power_slots() -> Vec<(usize, &'static str)> {
    GROUPS
        .iter()
        .flat_map(|group| group.iter())
        .enumerate()
        .filter_map(|(slot, (row, _))| {
            let action = row.split_ascii_whitespace().next().unwrap();
            (action.starts_with("power_counter_")
                || matches!(action, "power_memory_clear" | "next_power"))
            .then_some((slot, action))
        })
        .collect()
}

// Only the Rust test build retains the old expressions. The probe invokes the
// same replacement at the same slot, without calling the text converter again.
#[cfg(feature = "rule-checks")]
pub fn probes() -> Vec<(crate::script::FxT, crate::script::FxT)> {
    let groups: &[&[(crate::script::FxT, crate::script::FxT)]] = &[
        /*PROBES*/
    ];
    let result: Vec<_> = groups
        .iter()
        .flat_map(|group| group.iter().copied())
        .collect();
    assert_eq!(table().len(), result.len());
    result
}

#[cfg(feature = "rule-checks")]
pub fn attack_shield_slots() -> Vec<(usize, i32)> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| match rule.resolve(false) {
            Action::AttackShield { attack, .. } => Some((slot, i32::from(attack))),
            _ => None,
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn golden_creation_slots() -> Vec<usize> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| {
            matches!(rule.resolve(false), Action::GoldenWithoutReward).then_some(slot)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn spellcraft_probes() -> Vec<(crate::script::FxT, crate::script::FxT)> {
    probes()
        .into_iter()
        .zip(table())
        .filter_map(|(pair, rule)| {
            matches!(rule.resolve(false), Action::Spellcraft { .. }).then_some(pair)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn target_edit_slots() -> Vec<(usize, bool)> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| match rule.resolve(false) {
            Action::SetTargetStats { .. } | Action::ToggleTaunt { .. } | Action::GoldenTarget => {
                Some((slot, false))
            }
            Action::TriggerDeathrattle => Some((slot, true)),
            _ => None,
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn target_sequence_slots() -> Vec<usize> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| {
            matches!(rule.resolve(false), Action::TargetSequence { .. }).then_some(slot)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn tier_spellcraft_probes() -> Vec<(crate::script::FxT, crate::script::FxT)> {
    probes()
        .into_iter()
        .zip(table())
        .filter_map(|(pair, rule)| {
            matches!(rule.resolve(false), Action::TierSpellcraft).then_some(pair)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn race_spellcraft_probes() -> Vec<(crate::script::FxT, crate::script::FxT)> {
    probes()
        .into_iter()
        .zip(table())
        .filter_map(|(pair, rule)| {
            matches!(rule.resolve(false), Action::RaceSpellcraft { .. }).then_some(pair)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn tavern_bonus_probes() -> Vec<(crate::script::FxT, crate::script::FxT)> {
    probes()
        .into_iter()
        .zip(table())
        .filter_map(|(pair, rule)| {
            matches!(rule.resolve(false), Action::TavernBonus { .. }).then_some(pair)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn player_stat_slots() -> Vec<(usize, bool)> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| match rule.resolve(false) {
            Action::UndeadAttack { saturating, .. } => Some((slot, saturating)),
            Action::BeetleBonus { .. } => Some((slot, true)),
            _ => None,
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn counter_probes() -> Vec<(&'static str, crate::script::FxT, crate::script::FxT)> {
    GROUPS
        .iter()
        .flat_map(|group| group.iter())
        .zip(probes())
        .filter_map(|(&(row, _), (old, new))| {
            let op = row.split_once(' ')?.0;
            matches!(op, "board_counter_add" | "any_counter_add" | "tick_give")
                .then_some((op, old, new))
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn discount_probes() -> Vec<(crate::script::FxT, crate::script::FxT)> {
    probes()
        .into_iter()
        .zip(table())
        .filter_map(|(pair, rule)| {
            matches!(rule.resolve(false), Action::UpgradeDiscount(_)).then_some(pair)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn card_data_slots() -> Vec<(usize, bool)> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| match rule.resolve(false) {
            Action::FlipCardData(_) => Some((slot, false)),
            Action::ScaleCardData { .. } => Some((slot, true)),
            _ => None,
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn timewarp_slots() -> Vec<usize> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, row)| {
            matches!(row.resolve(false), Action::DiscoverTimewarp { .. }).then_some(slot)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub enum OfferFixture {
    Eclipse { greater: bool },
    Discover,
    SourcePower,
    FixedPower { slot: u8 },
}

#[cfg(feature = "rule-checks")]
pub fn offer_fixture(slot: usize) -> Option<OfferFixture> {
    match table()[slot].resolve(false) {
        Action::OfferEclipse { greater } => Some(OfferFixture::Eclipse { greater }),
        Action::DiscoverOwnMinion(_) | Action::DiscoverOwnSpell { .. } => {
            Some(OfferFixture::Discover)
        }
        Action::OfferPowersAtSource(_) => Some(OfferFixture::SourcePower),
        Action::OfferPowers { slot, .. } | Action::OfferPowersAndGold { slot, .. } => {
            Some(OfferFixture::FixedPower { slot })
        }
        _ => None,
    }
}

#[cfg(feature = "rule-checks")]
pub fn hand_copy_kind(slot: usize) -> Option<&'static str> {
    match table()[slot].resolve(false) {
        Action::CopyLastTavernSpell(_) => Some("last_tavern_spell"),
        Action::CopyHandSource => Some("copy_hand"),
        Action::CopyLeftHand { .. } => Some("copy_left_hand"),
        Action::Lockbox(_) => Some("lockbox"),
        _ => None,
    }
}

#[cfg(feature = "rule-checks")]
pub fn hand_copy_probes() -> Vec<(&'static str, crate::script::FxT, crate::script::FxT)> {
    probes()
        .into_iter()
        .enumerate()
        .filter_map(|(slot, (old, new))| hand_copy_kind(slot).map(|op| (op, old, new)))
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn draw_slots() -> Vec<usize> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| {
            matches!(
                rule.resolve(false),
                Action::DrawMinion { .. } | Action::DrawSpell { .. } | Action::DrawChooseOne(_)
            )
            .then_some(slot)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn shop_probe_slots() -> Vec<usize> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| {
            matches!(rule.resolve(false), Action::ShopMinion { .. }).then_some(slot)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn board_probe_slots() -> Vec<(usize, bool)> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| match rule.resolve(false) {
            Action::GoldenPlayed { .. } => Some((slot, false)),
            Action::OtherTribe { .. } => Some((slot, true)),
            _ => None,
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn shop_stats_slots() -> Vec<usize> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| {
            matches!(rule.resolve(false), Action::ShopStats { .. }).then_some(slot)
        })
        .collect()
}

#[cfg(feature = "rule-checks")]
pub fn combat_buff_probe_slots() -> Vec<usize> {
    table()
        .iter()
        .enumerate()
        .filter_map(|(slot, rule)| {
            matches!(rule.resolve(false), Action::CombatBuff(_)).then_some(slot)
        })
        .collect()
}

// The program has no captured provider state. Only the ports touch a game.
pub(super) type Port =
    fn(&mut Ctx, Me, EntityId, Option<&crate::event::Event>, tavern_core::rule::Program, u8);

const FLOW_GROUPS: &[&[(&str, Port)]] = &[
    /*FLOW_ROWS*/
];

/*EVENT_KEY*/

pub(super) fn flow_table() -> &'static [(Bound, Port)] {
    static PLANS: OnceLock<Vec<(Bound, Port)>> = OnceLock::new();
    PLANS.get_or_init(|| {
        FLOW_GROUPS
            .iter()
            .flat_map(|g| g.iter().copied())
            .enumerate()
            .map(|(i, (row, port))| {
                let rule = Rule::parse_v1(row, None)
                    .unwrap_or_else(|e| panic!("invalid program {i}: {e:?}"));
                assert!(matches!(rule.resolve(false), Action::Flow(_)));
                (rule, port)
            })
            .collect()
    })
}

pub(super) fn run_flow(
    c: &mut Ctx,
    me: Me,
    target: EntityId,
    event: Option<&crate::event::Event>,
    slot: usize,
) {
    let (rule, port) = &flow_table()[slot - table().len()];
    let Action::Flow(plan) = rule.resolve(me.golden) else {
        unreachable!()
    };
    port(c, me, target, event, plan, event.map_or(0, event_key));
}

pub(super) fn flow_plan(slot: usize, golden: bool) -> tavern_core::rule::Program {
    let Action::Flow(plan) = flow_table()[slot - table().len()].0.resolve(golden) else {
        unreachable!()
    };
    plan
}

#[cfg(feature = "rule-checks")]
pub type ScheduledFlow = fn(&mut Ctx, Me, &crate::state::Scheduled);

#[cfg(feature = "rule-checks")]
#[derive(Clone, Copy)]
pub enum FlowCheck {
    Event(crate::script::FxE, crate::script::FxE),
    Simple(crate::script::FxT, crate::script::FxT),
    HostSpell(crate::script::FxT, crate::script::FxT, fn() -> crate::cards::CardId),
    Scheduled(ScheduledFlow, ScheduledFlow),
    Plain(crate::script::FxT, crate::script::Fx, crate::script::FxT),
}

#[cfg(feature = "rule-checks")]
pub fn flow_checks() -> Vec<(&'static str, FlowCheck)> {
    let groups: &[&[(&str, FlowCheck)]] = &[
        /*FLOW_TESTS*/
    ];
    let all: Vec<_> = groups.iter().flat_map(|g| g.iter().copied()).collect();
    assert_eq!(all.len(), flow_table().len());
    all
}
