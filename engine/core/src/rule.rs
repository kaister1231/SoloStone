//! Small effect descriptions. Providers bind hooks, items and ordered pools.
//! Resolving a grade never draws randomness, parses text or allocates.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ShopStats {
    Game,
    Elemental,
    SpellGame,
    SpellCurrent,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Gold {
    Now,
    NextTurn,
    Capacity,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SpellcraftKeyword {
    None,
    Taunt,
    Stealth,
    Shield,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RuleRace {
    Beast,
    Demon,
    Dragon,
    Elemental,
    Mech,
    Murloc,
    Pirate,
    Quilboar,
    Undead,
    Aberration,
    Naga,
}

impl RuleRace {
    fn parse(word: &str) -> Result<Self, Error> {
        Ok(match word {
            "beast" => RuleRace::Beast,
            "demon" => RuleRace::Demon,
            "dragon" => RuleRace::Dragon,
            "elemental" => RuleRace::Elemental,
            "mech" => RuleRace::Mech,
            "murloc" => RuleRace::Murloc,
            "pirate" => RuleRace::Pirate,
            "quilboar" => RuleRace::Quilboar,
            "undead" => RuleRace::Undead,
            "aberration" => RuleRace::Aberration,
            "naga" => RuleRace::Naga,
            _ => return Err(Error::Syntax),
        })
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum DrawTier {
    Exact(u8),
    Own,
    UpToOwn,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum SpellCost {
    Any,
    Exact(u8),
    AtLeast(u8),
}

impl SpellCost {
    fn parse(field: &str) -> Result<Self, Error> {
        if field == "any" {
            return Ok(Self::Any);
        }
        let parse_cost = |raw: &str| {
            if raw.contains('/') {
                return Err(Error::Quantity);
            }
            Ok(quantity(raw)?[0])
        };
        if let Some(raw) = field.strip_prefix("exact_") {
            Ok(Self::Exact(parse_cost(raw)?))
        } else if let Some(raw) = field.strip_prefix("at_least_") {
            Ok(Self::AtLeast(parse_cost(raw)?))
        } else {
            Err(Error::Syntax)
        }
    }

    pub fn accepts(self, cost: i32) -> bool {
        match self {
            Self::Any => true,
            Self::Exact(n) => cost == i32::from(n),
            Self::AtLeast(n) => cost >= i32::from(n),
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RaceKeyword {
    Reborn,
    Windfury,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ShopRace {
    Any,
    Chosen,
    Dragon,
    Demon,
    Elemental,
    Pirate,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ShopMode {
    Tier,
    Next,
    Capped,
    Frozen,
    Bonus,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ConsumeEater {
    Source,
    Chosen,
    ChosenIfSet,
    ChosenKeywords,
    Demons,
    OtherDemons,
    Edges,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum TargetStep {
    Buff { attack: u8, health: u8 },
    Taunt,
    DivineShield,
    Windfury,
    Reborn,
}

impl TargetStep {
    fn parse(field: &str) -> Result<Self, Error> {
        match field {
            "taunt" => Ok(Self::Taunt),
            "divine_shield" => Ok(Self::DivineShield),
            "windfury" => Ok(Self::Windfury),
            "reborn" => Ok(Self::Reborn),
            _ => {
                let mut parts = field.split('_');
                let (Some("buff"), Some(attack), Some(health), None) =
                    (parts.next(), parts.next(), parts.next(), parts.next())
                else {
                    return Err(Error::Syntax);
                };
                Ok(Self::Buff {
                    attack: number(attack)?,
                    health: number(health)?,
                })
            }
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum CombatBuff {
    SelfAttackWithAura,
    SelfHealth,
    SelfStats {
        multiplier: u8,
    },
    Neighbors {
        multiplier: u8,
        saturating: bool,
    },
    Edges {
        repeats: u8,
    },
    FriendlyByCounter {
        grade: u8,
        attack: u8,
        health: u8,
        other_race: Option<RuleRace>,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Action<K> {
    Flow(Program),
    CombatBuff(CombatBuff),
    TierSpellcraft,
    Consume {
        count: u8,
        multiplier: u8,
        eater: ConsumeEater,
    },
    SetTargetStats {
        attack: u8,
        health: u8,
        spell_bonus: bool,
    },
    ToggleTaunt {
        attack: u8,
        health: u8,
    },
    GoldenTarget,
    TriggerDeathrattle,
    TargetSequence {
        steps: [TargetStep; 2],
        last: Option<TargetStep>,
    },
    GoldenPlayed {
        attack: u8,
        health: u8,
    },
    OtherTribe {
        attack: u8,
        health: u8,
        race: ShopRace,
    },
    ShopMinion {
        count: u8,
        race: ShopRace,
        mode: ShopMode,
    },
    Gold(Gold, u8),
    Give {
        item: K,
        count: u8,
    },
    Summon {
        item: K,
        count: u8,
        golden: bool,
    },
    BuffSelf {
        attack: u8,
        health: u8,
    },
    BuffTarget {
        attack: u8,
        health: u8,
    },
    Spellcraft {
        attack: u8,
        health: u8,
        keyword: SpellcraftKeyword,
    },
    RaceSpellcraft {
        attack: u8,
        health: u8,
        race: RuleRace,
        keyword: RaceKeyword,
    },
    GemBonus {
        attack: u8,
        health: u8,
    },
    PlayerEffect(u8),
    SetData(u8),
    DrawChooseOne(u8),
    DrawSpell {
        count: u8,
        cost: SpellCost,
    },
    DrawMinion {
        count: u8,
        tier: DrawTier,
        race: Option<RuleRace>,
    },
    RandomGive {
        pool: K,
        count: u8,
    },
    GiveSet {
        items: K,
        count: u8,
    },
    Temporary {
        item: K,
    },
    SetCounter(u8),
    LinkedReward,
    LinkedSpell {
        recruit_only: bool,
    },
    TauntTarget {
        attack: u8,
        health: u8,
    },
    SummonTaunt {
        item: K,
        count: u8,
    },
    CounterFromId,
    AllTribes,
    AttackShield {
        attack: u8,
        counter: u8,
    },
    InitialShieldHits(u8),
    GoldenWithoutReward,
    AddBoardCounter(u8),
    AddAnyCounter(u8),
    TickGive {
        every: u8,
        count: u8,
        item: K,
    },
    FreeRefresh(u8),
    UpgradeDiscount(u8),
    AddPowerCounter(u8),
    SetPowerCounter(u8),
    PowerCounterFromTarget,
    ClearPowerMemory,
    NextPower(K),
    TurnData(u8),
    FlipCardData(u8),
    ScaleCardData {
        floor: u8,
        multiplier: u8,
    },
    ShopStats {
        attack: u8,
        health: u8,
        mode: ShopStats,
    },
    UndeadAttack {
        attack: u8,
        combat: u8,
        saturating: bool,
    },
    BeetleBonus {
        attack: u8,
        health: u8,
        summon: Option<(K, u8)>,
    },
    TavernBonus {
        attack: u8,
        health: u8,
    },
    SpellBonus {
        attack: u8,
        health: u8,
    },
    SpellAll {
        times: u8,
        attack: u8,
        health: u8,
    },
    SpellRandom {
        count: u8,
        attack: u8,
        health: u8,
    },
    BuffAll {
        attack: u8,
        health: u8,
    },
    BuffLeft {
        attack: u8,
        health: u8,
    },
    BuffRight {
        attack: u8,
        health: u8,
    },
    DirectBuff {
        attack: u8,
        health: u8,
    },
    BuffPermanent {
        attack: u8,
        health: u8,
    },
    DiscoverMinion {
        count: u8,
        tier: u8,
        tribal: bool,
    },
    DiscoverSeven(u8),
    DiscoverTimewarp {
        major: bool,
    },
    OfferEclipse {
        greater: bool,
    },
    DiscoverOwnMinion(u8),
    DiscoverOwnSpell {
        times: u8,
        count: u8,
        exact: bool,
    },
    OfferQuests(u8),
    OfferPowers {
        count: u8,
        slot: u8,
    },
    OfferPowersAtSource(u8),
    OfferPowersAndGold {
        count: u8,
        slot: u8,
        gold: u8,
    },
    DiscoverSpells(u8),
    CopyLastTavernSpell(u8),
    Lockbox(u8),
    CopyHandSource,
    CopyLeftHand {
        interval: u8,
    },
    ShieldSelf,
    ShieldTarget,
    Fodder {
        count: u8,
        refreshes: u8,
    },
    GiveAndStack {
        item: K,
    },
    StartWith {
        item: K,
    },
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Rule<K> {
    normal: Action<K>,
    golden: Action<K>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Syntax,
    Quantity,
    MissingItem,
    UnexpectedItem,
    SummonQuality,
}

fn number(s: &str) -> Result<u8, Error> {
    if !s.bytes().all(|b| b.is_ascii_digit()) {
        return Err(Error::Quantity);
    }
    s.parse().map_err(|_| Error::Quantity)
}

fn quantity(field: &str) -> Result<[u8; 2], Error> {
    match field.split_once('/') {
        Some((normal, golden)) => Ok([number(normal)?, number(golden)?]),
        None => Ok([number(field)?; 2]),
    }
}

fn positive(field: &str) -> Result<[u8; 2], Error> {
    let pair = quantity(field)?;
    if pair.contains(&0) {
        return Err(Error::Quantity);
    }
    Ok(pair)
}

impl<K: Copy> Rule<K> {
    /// A v1 row uses one number for both grades, or normal/golden.
    /// A bundle declares the exact length of its provider-bound list.
    /// Temporary, recurring and start grants bind one item. Pool validation,
    /// randomness, targets, bonuses, limits and events stay with the provider.
    pub fn parse_v1(row: &str, item: Option<K>) -> Result<Self, Error> {
        let mut fields = row.split_ascii_whitespace();
        let op = fields.next().ok_or(Error::Syntax)?;
        let first = fields.next().ok_or(Error::Syntax)?;
        let second = fields.next();
        let third = fields.next();
        let fourth = fields.next();
        if fields.next().is_some() || (fourth.is_some() && op != "craft_race") {
            return Err(Error::Syntax);
        }
        if item.is_some()
            && !matches!(
                op,
                "give"
                    | "summon"
                    | "beetle_bonus"
                    | "summon_taunt"
                    | "random"
                    | "bundle"
                    | "tick_give"
                    | "next_power"
                    | "temporary"
                    | "recurring"
                    | "start"
            )
        {
            return Err(Error::UnexpectedItem);
        }
        let [normal, golden] = match (op, second, third) {
            ("flow", Some(ops), values) => Program::parse(first, ops, values)?.map(Action::Flow),
            ("combat_self", None, None) => match first {
                "attack_aura" => [CombatBuff::SelfAttackWithAura; 2],
                "health" => [CombatBuff::SelfHealth; 2],
                "both" => [1, 2].map(|multiplier| CombatBuff::SelfStats { multiplier }),
                _ => return Err(Error::Syntax),
            }
            .map(Action::CombatBuff),
            ("combat_neighbors", None, None) => {
                let saturating = match first {
                    "saturating" => true,
                    "add" => false,
                    _ => return Err(Error::Syntax),
                };
                [1, 2].map(|multiplier| {
                    Action::CombatBuff(CombatBuff::Neighbors {
                        multiplier,
                        saturating,
                    })
                })
            }
            ("combat_edges", None, None) => {
                positive(first)?.map(|repeats| Action::CombatBuff(CombatBuff::Edges { repeats }))
            }
            ("combat_counter", Some(health), Some(race)) => {
                let attack = number(first)?;
                let health = number(health)?;
                let other_race = if race == "any" {
                    None
                } else {
                    Some(RuleRace::parse(race)?)
                };
                [1, 2].map(|grade| {
                    Action::CombatBuff(CombatBuff::FriendlyByCounter {
                        grade,
                        attack,
                        health,
                        other_race,
                    })
                })
            }
            ("consume", Some(multiplier), Some(eater)) => {
                let eater = match eater {
                    "source" => ConsumeEater::Source,
                    "chosen" => ConsumeEater::Chosen,
                    "chosen_if_set" => ConsumeEater::ChosenIfSet,
                    "chosen_keywords" => ConsumeEater::ChosenKeywords,
                    "demons" => ConsumeEater::Demons,
                    "other_demons" => ConsumeEater::OtherDemons,
                    "edges" => ConsumeEater::Edges,
                    _ => return Err(Error::Syntax),
                };
                let count = positive(first)?;
                if matches!(
                    eater,
                    ConsumeEater::Demons | ConsumeEater::OtherDemons | ConsumeEater::Edges
                ) && count != [1; 2]
                {
                    return Err(Error::Quantity);
                }
                let multiplier = positive(multiplier)?;
                [0, 1].map(|i| Action::Consume {
                    count: count[i],
                    multiplier: multiplier[i],
                    eater,
                })
            }
            ("undead_attack", mode, None) => {
                let attack = positive(first)?;
                let combat = match mode {
                    None | Some("plain") => attack,
                    Some(amount) => positive(amount)?,
                };
                [0, 1].map(|grade| Action::UndeadAttack {
                    attack: attack[grade],
                    combat: combat[grade],
                    saturating: mode != Some("plain"),
                })
            }
            ("beetle_bonus", Some(health), count) => {
                let attack = positive(first)?;
                let health = positive(health)?;
                let summon = match (count, item) {
                    (None, None) => [None; 2],
                    (Some(n), Some(item)) => positive(n)?.map(|n| Some((item, n))),
                    (None, Some(_)) => return Err(Error::UnexpectedItem),
                    (Some(_), None) => return Err(Error::MissingItem),
                };
                [0, 1].map(|grade| Action::BeetleBonus {
                    attack: attack[grade],
                    health: health[grade],
                    summon: summon[grade],
                })
            }
            ("set_spell_stats", Some(health), None) => {
                [Action::SetTargetStats {
                    attack: number(first)?,
                    health: number(health)?,
                    spell_bonus: true,
                }; 2]
            }
            ("set_target_stats", None, None) => {
                quantity(first)?.map(|value| Action::SetTargetStats {
                    attack: value,
                    health: value,
                    spell_bonus: false,
                })
            }
            ("toggle_taunt", Some(health), None) => {
                [Action::ToggleTaunt {
                    attack: number(first)?,
                    health: number(health)?,
                }; 2]
            }
            ("golden_target", None, None) if first == "board" => [Action::GoldenTarget; 2],
            ("trigger_deathrattle", None, None) if first == "target" => {
                [Action::TriggerDeathrattle; 2]
            }
            ("target_sequence", Some(second), third) => {
                [Action::TargetSequence {
                    steps: [TargetStep::parse(first)?, TargetStep::parse(second)?],
                    last: third.map(TargetStep::parse).transpose()?,
                }; 2]
            }
            ("tier_craft", None, None) if first == "both" => [Action::TierSpellcraft; 2],
            ("draw_choose_one", None, None) => positive(first)?.map(Action::DrawChooseOne),
            ("draw_spell", Some(cost), None) => {
                let cost = SpellCost::parse(cost)?;
                positive(first)?.map(|count| Action::DrawSpell { count, cost })
            }
            ("draw_minion", Some(tier), Some(race)) => {
                let tier = match tier {
                    "own" => DrawTier::Own,
                    "up_to_own" => DrawTier::UpToOwn,
                    raw => match raw.parse::<u8>() {
                        Ok(t @ 1..=7) => DrawTier::Exact(t),
                        _ => return Err(Error::Quantity),
                    },
                };
                let race = if race == "any" {
                    None
                } else {
                    Some(RuleRace::parse(race)?)
                };
                positive(first)?.map(|count| Action::DrawMinion { count, tier, race })
            }
            ("shop_stats", Some(hp), Some(scope)) => {
                let attack = quantity(first)?;
                let health = quantity(hp)?;
                let mode = match scope {
                    "game" => ShopStats::Game,
                    "elemental" => ShopStats::Elemental,
                    "spell_game" => ShopStats::SpellGame,
                    "spell_current" => ShopStats::SpellCurrent,
                    _ => return Err(Error::Quantity),
                };
                [0, 1].map(|i| Action::ShopStats {
                    attack: attack[i],
                    health: health[i],
                    mode,
                })
            }
            ("golden_played", Some(hp), None) => {
                let attack = quantity(first)?;
                let health = quantity(hp)?;
                [0, 1].map(|i| Action::GoldenPlayed {
                    attack: attack[i],
                    health: health[i],
                })
            }
            ("other_tribe", Some(hp), Some("dragon")) => {
                let attack = quantity(first)?;
                let health = quantity(hp)?;
                [0, 1].map(|i| Action::OtherTribe {
                    attack: attack[i],
                    health: health[i],
                    race: ShopRace::Dragon,
                })
            }
            ("shop_minion", Some(race), Some(mode)) => {
                let race = match race {
                    "any" => ShopRace::Any,
                    "chosen" => ShopRace::Chosen,
                    "dragon" => ShopRace::Dragon,
                    "demon" => ShopRace::Demon,
                    "elemental" => ShopRace::Elemental,
                    "pirate" => ShopRace::Pirate,
                    _ => return Err(Error::Syntax),
                };
                let mode = match mode {
                    "tier" => ShopMode::Tier,
                    "next" => ShopMode::Next,
                    "capped" => ShopMode::Capped,
                    "frozen" => ShopMode::Frozen,
                    "bonus" => ShopMode::Bonus,
                    _ => return Err(Error::Syntax),
                };
                positive(first)?.map(|count| Action::ShopMinion { count, race, mode })
            }
            ("discover_minion", Some(tier), Some(kind)) => {
                let tier = match tier.parse::<u8>() {
                    Ok(t @ 1..=7) => t,
                    _ => return Err(Error::Quantity),
                };
                let tribal = match kind {
                    "any" => false,
                    "tribal" => true,
                    _ => return Err(Error::Syntax),
                };
                positive(first)?.map(|count| Action::DiscoverMinion {
                    count,
                    tier,
                    tribal,
                })
            }
            ("discover_own_minion", None, None) => positive(first)?.map(Action::DiscoverOwnMinion),
            ("discover_own_spell", Some(count), Some(kind)) => {
                let count = positive(count)?;
                let times = positive(first)?;
                let exact = match kind {
                    "exact" => true,
                    "at_most" => false,
                    _ => return Err(Error::Syntax),
                };
                [0, 1].map(|i| Action::DiscoverOwnSpell {
                    times: times[i],
                    count: count[i],
                    exact,
                })
            }
            ("power_options", Some(slot), None) => {
                let slot = match slot {
                    "0" => 0,
                    "1" => 1,
                    _ => return Err(Error::Quantity),
                };
                positive(first)?.map(|count| Action::OfferPowers { count, slot })
            }
            ("power_options_source", None, None) => {
                positive(first)?.map(Action::OfferPowersAtSource)
            }
            ("power_options_gold", Some(slot), Some(gold)) => {
                let slot = match slot {
                    "0" => 0,
                    "1" => 1,
                    _ => return Err(Error::Quantity),
                };
                let count = positive(first)?;
                let gold = positive(gold)?;
                [0, 1].map(|i| Action::OfferPowersAndGold {
                    count: count[i],
                    slot,
                    gold: gold[i],
                })
            }
            ("quest_options", None, None) => positive(first)?.map(Action::OfferQuests),
            ("discover_seven", None, None) => positive(first)?.map(Action::DiscoverSeven),
            ("discover_timewarp", None, None) => {
                let major = match first {
                    "minor" => false,
                    "major" => true,
                    _ => return Err(Error::Quantity),
                };
                [
                    Action::DiscoverTimewarp { major },
                    Action::DiscoverTimewarp { major },
                ]
            }
            ("offer_eclipse", None, None) => {
                let greater = match first {
                    "lesser" => false,
                    "greater" => true,
                    _ => return Err(Error::Syntax),
                };
                [Action::OfferEclipse { greater }; 2]
            }
            ("discover_spells", None, None) => positive(first)?.map(Action::DiscoverSpells),
            ("last_tavern_spell", None, None) => positive(first)?.map(Action::CopyLastTavernSpell),
            ("lockbox", None, None) => positive(first)?.map(Action::Lockbox),
            ("copy_hand", None, None) if first == "source" => [Action::CopyHandSource; 2],
            ("copy_left_hand", None, None) => {
                positive(first)?.map(|interval| Action::CopyLeftHand { interval })
            }
            ("gold" | "next_gold" | "max_gold", None, None) => {
                let kind = match op {
                    "gold" => Gold::Now,
                    "next_gold" => Gold::NextTurn,
                    _ => Gold::Capacity,
                };
                positive(first)?.map(|n| Action::Gold(kind, n))
            }
            ("give", None, None) => {
                let item = item.ok_or(Error::MissingItem)?;
                positive(first)?.map(|count| Action::Give { item, count })
            }
            ("effect", None, None) => positive(first)?.map(Action::PlayerEffect),
            ("data", None, None) => quantity(first)?.map(Action::SetData),
            ("counter", None, None) => quantity(first)?.map(Action::SetCounter),
            ("linked", None, None) => match first {
                "reward" => [Action::LinkedReward; 2],
                "temporary" | "recruit" => {
                    [Action::LinkedSpell {
                        recruit_only: first == "recruit",
                    }; 2]
                }
                _ => return Err(Error::Syntax),
            },
            ("summon_taunt", None, None) => {
                let item = item.ok_or(Error::MissingItem)?;
                positive(first)?.map(|count| Action::SummonTaunt { item, count })
            }
            ("create", None, None) => match first {
                "source_id" => [Action::CounterFromId; 2],
                "all_tribes" => [Action::AllTribes; 2],
                "golden_without_reward" => [Action::GoldenWithoutReward; 2],
                _ => return Err(Error::Syntax),
            },
            ("create", Some(hits), None) if first == "shield_hits" => {
                positive(hits)?.map(Action::InitialShieldHits)
            }
            ("create", Some(attack), Some(counter)) if first == "attack_shield" => {
                let attack = number(attack)?;
                let counter = number(counter)?;
                if attack == 0 || counter == 0 {
                    return Err(Error::Quantity);
                }
                [Action::AttackShield { attack, counter }; 2]
            }
            ("board_counter_add", None, None) => positive(first)?.map(Action::AddBoardCounter),
            ("any_counter_add", None, None) => positive(first)?.map(Action::AddAnyCounter),
            ("tick_give", Some(count), None) => {
                let item = item.ok_or(Error::MissingItem)?;
                let every = positive(first)?;
                let counts = positive(count)?;
                [0, 1].map(|i| Action::TickGive {
                    every: every[i],
                    count: counts[i],
                    item,
                })
            }
            ("refresh", None, None) => positive(first)?.map(Action::FreeRefresh),
            ("power_counter_add", None, None) => positive(first)?.map(Action::AddPowerCounter),
            ("power_counter_set", None, None) => quantity(first)?.map(Action::SetPowerCounter),
            ("power_counter_target", None, None) if first == "target" => {
                [Action::PowerCounterFromTarget; 2]
            }
            ("power_memory_clear", None, None) if first == "memory" => {
                [Action::ClearPowerMemory; 2]
            }
            ("next_power", None, None) if first == "source_slot" => {
                let item = item.ok_or(Error::MissingItem)?;
                [Action::NextPower(item); 2]
            }
            ("discount", None, None) => positive(first)?.map(Action::UpgradeDiscount),
            ("turn", None, None) => positive(first)?.map(Action::TurnData),
            ("card_data_flip", None, None) if !first.contains('/') => {
                let [n, _] = positive(first)?;
                [Action::FlipCardData(n); 2]
            }
            ("card_data_scale", Some(multiplier), None)
                if !first.contains('/') && !multiplier.contains('/') =>
            {
                let [floor, _] = positive(first)?;
                let [multiplier, _] = positive(multiplier)?;
                [Action::ScaleCardData { floor, multiplier }; 2]
            }
            ("spell_all" | "spell_random", Some(atk), Some(hp)) => {
                let counts = positive(first)?;
                let atk = quantity(atk)?;
                let hp = quantity(hp)?;
                [0, 1].map(|idx| {
                    let (count, attack, health) = (counts[idx], atk[idx], hp[idx]);
                    if op == "spell_all" {
                        Action::SpellAll {
                            times: count,
                            attack,
                            health,
                        }
                    } else {
                        Action::SpellRandom {
                            count,
                            attack,
                            health,
                        }
                    }
                })
            }
            ("craft_race", Some(hp), Some(race)) => {
                let race = RuleRace::parse(race)?;
                let keyword = match fourth {
                    Some("reborn") => RaceKeyword::Reborn,
                    Some("windfury") => RaceKeyword::Windfury,
                    _ => return Err(Error::Syntax),
                };
                let attack = quantity(first)?;
                let health = quantity(hp)?;
                [0, 1].map(|i| Action::RaceSpellcraft {
                    attack: attack[i],
                    health: health[i],
                    race,
                    keyword,
                })
            }
            ("spellcraft", Some(hp), Some(tag)) => {
                let keyword = match tag {
                    "none" => SpellcraftKeyword::None,
                    "taunt" => SpellcraftKeyword::Taunt,
                    "stealth" => SpellcraftKeyword::Stealth,
                    "shield" => SpellcraftKeyword::Shield,
                    _ => return Err(Error::Syntax),
                };
                let attack = quantity(first)?;
                let health = quantity(hp)?;
                [0, 1].map(|i| Action::Spellcraft {
                    attack: attack[i],
                    health: health[i],
                    keyword,
                })
            }
            ("fodder", Some(times), None) => {
                let counts = positive(first)?;
                let refreshes = positive(times)?;
                [0, 1].map(|idx| Action::Fodder {
                    count: counts[idx],
                    refreshes: refreshes[idx],
                })
            }
            ("random", None, None) => {
                let pool = item.ok_or(Error::MissingItem)?;
                positive(first)?.map(|count| Action::RandomGive { pool, count })
            }
            ("bundle", None, None) => {
                let items = item.ok_or(Error::MissingItem)?;
                if first.contains('/') {
                    return Err(Error::Quantity);
                }
                let count = positive(first)?[0];
                [Action::GiveSet { items, count }; 2]
            }
            ("temporary" | "recurring" | "start", None, None) => {
                let item = item.ok_or(Error::MissingItem)?;
                if first != "1" {
                    return Err(Error::Quantity);
                }
                let action = match op {
                    "temporary" => Action::Temporary { item },
                    "recurring" => Action::GiveAndStack { item },
                    _ => Action::StartWith { item },
                };
                [action; 2]
            }
            ("shield_self" | "shield_target", None, None) => {
                if first != "1" {
                    return Err(Error::Quantity);
                }
                let action = if op == "shield_self" {
                    Action::ShieldSelf
                } else {
                    Action::ShieldTarget
                };
                [action; 2]
            }
            ("summon", Some(mode), None) => {
                let item = item.ok_or(Error::MissingItem)?;
                let [n, g] = positive(first)?;
                let copy = match mode {
                    "normal" => false,
                    "match" => true,
                    _ => return Err(Error::SummonQuality),
                };
                [
                    Action::Summon {
                        item,
                        count: n,
                        golden: false,
                    },
                    Action::Summon {
                        item,
                        count: g,
                        golden: copy,
                    },
                ]
            }
            (
                "self" | "target" | "gem" | "spell_bonus" | "all" | "left" | "right" | "direct"
                | "perm" | "tavern_bonus" | "target_taunt",
                Some(hp),
                None,
            ) => {
                let atk = quantity(first)?;
                let health = quantity(hp)?;
                [0, 1].map(|idx| {
                    let (attack, health) = (atk[idx], health[idx]);
                    match op {
                        "self" => Action::BuffSelf { attack, health },
                        "target" => Action::BuffTarget { attack, health },
                        "target_taunt" => Action::TauntTarget { attack, health },
                        "tavern_bonus" => Action::TavernBonus { attack, health },
                        "spell_bonus" => Action::SpellBonus { attack, health },
                        "all" => Action::BuffAll { attack, health },
                        "left" => Action::BuffLeft { attack, health },
                        "right" => Action::BuffRight { attack, health },
                        "direct" => Action::DirectBuff { attack, health },
                        "perm" => Action::BuffPermanent { attack, health },
                        _ => Action::GemBonus { attack, health },
                    }
                })
            }
            _ => return Err(Error::Syntax),
        };
        Ok(Self { normal, golden })
    }

    pub fn resolve(&self, golden: bool) -> Action<K> {
        if golden { self.golden } else { self.normal }
    }

    pub fn uses_spell_card_form(&self) -> bool {
        matches!(
            self.normal,
            Action::Spellcraft { .. } | Action::RaceSpellcraft { .. } | Action::TierSpellcraft
        )
    }
}

/// The backend supplies card identity, mutable storage, and the random stream.
/// One binding represents one source and one side for the duration of a callback.
/// Writes are synchronous: a grant may change the next available draw. A full
/// hand can reject a write but must not suppress later draws or stack updates.
pub trait Hand<K> {
    type Card: Copy;

    fn lookup(&self, key: K) -> Self::Card;
    fn give(&mut self, card: Self::Card);
    fn temporary(&mut self, card: Self::Card);
    /// Choose an index in 0..upper. The upper bound is always positive.
    fn below(&mut self, upper: usize) -> usize;
    fn tier(&self) -> u8;
    fn draw_minion(&mut self, filter: DrawFilter) -> Option<Self::Card>;
    fn draw_spell(&mut self, max_tier: u8, cost: SpellCost) -> Option<Self::Card>;
    fn reward(&self) -> Option<Self::Card>;
    fn spell(&self) -> Option<Self::Card>;
    fn in_combat(&self) -> bool;
    fn due(&mut self, every: u8) -> bool;
    fn stack(&mut self);
}

/// Resolve the tier once, but evaluate candidates on every draw using the
/// backend's own race membership (including multi-race units).
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct DrawFilter {
    tier: u8,
    exact: bool,
    race: Option<RuleRace>,
}

impl DrawFilter {
    pub fn accepts(self, tier: u8, belongs: impl FnOnce(RuleRace) -> bool) -> bool {
        (if self.exact {
            tier == self.tier
        } else {
            tier <= self.tier
        }) && self.race.is_none_or(belongs)
    }
}

impl<K: Copy> Action<&[K]> {
    /// Execute an ordered delivery. Unsupported actions return an error before
    /// touching the backend. Validate the whole binding before the first write.
    /// An invalid backend roll stops delivery without undoing prior writes.
    pub fn deliver(self, hand: &mut impl Hand<K>) -> Result<(), Error> {
        fn single<T: Copy>(keys: &[T]) -> Result<T, Error> {
            match keys {
                [key] => Ok(*key),
                [] => Err(Error::MissingItem),
                _ => Err(Error::UnexpectedItem),
            }
        }
        match self {
            Self::Give { item, count } | Self::TickGive { item, count, .. } => {
                let key = single(item)?;
                if let Self::TickGive { every, .. } = self {
                    if !hand.due(every) {
                        return Ok(());
                    }
                }
                let card = hand.lookup(key);
                for _ in 0..count {
                    hand.give(card);
                }
            }
            Self::RandomGive { pool, count } => {
                if pool.is_empty() {
                    return Err(Error::MissingItem);
                }
                for _ in 0..count {
                    let index = hand.below(pool.len());
                    let key = *pool.get(index).ok_or(Error::Quantity)?;
                    let card = hand.lookup(key);
                    hand.give(card);
                }
            }
            Self::GiveSet { items, count } => {
                if items.len() != usize::from(count) {
                    return Err(Error::Quantity);
                }
                for &key in items {
                    let card = hand.lookup(key);
                    hand.give(card);
                }
            }
            Self::Temporary { item } => {
                let card = hand.lookup(single(item)?);
                hand.temporary(card);
            }
            Self::GiveAndStack { item } => {
                let card = hand.lookup(single(item)?);
                hand.give(card);
                hand.stack();
            }
            Self::DrawMinion { count, tier, race } => {
                let filter = DrawFilter {
                    tier: match tier {
                        DrawTier::Exact(n) => n,
                        DrawTier::Own | DrawTier::UpToOwn => hand.tier(),
                    },
                    exact: tier != DrawTier::UpToOwn,
                    race,
                };
                for _ in 0..count {
                    if let Some(card) = hand.draw_minion(filter) {
                        hand.give(card);
                    }
                }
            }
            Self::DrawSpell { count, cost } => {
                let tier = hand.tier();
                for _ in 0..count {
                    if let Some(card) = hand.draw_spell(tier, cost) {
                        hand.give(card);
                    }
                }
            }
            Self::LinkedReward => {
                if let Some(card) = hand.reward() {
                    hand.give(card);
                }
            }
            Self::LinkedSpell { recruit_only } => {
                if (!recruit_only || !hand.in_combat())
                    && let Some(card) = hand.spell()
                {
                    hand.temporary(card);
                }
            }
            _ => return Err(Error::Syntax),
        }
        Ok(())
    }
}

#[cfg(test)]
#[path = "rule_tests.rs"]
mod tests;

/// Finite effect programs. A row owns order, branching, repetition, grade and
/// amounts. A port supplies one typed query, pattern binding or effect. A
/// provider never has to erase references to a selected unit or collection.
/// Each instruction stores a typed operation and its bounded child span.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Program {
    instructions: [(Operation, u8); 15],
    values: [u8; 8],
    value_count: u8,
    event: u8,
    size: u8,
    golden: bool,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
#[repr(u8)]
pub enum Operation {
    When,
    Unless,
    Require,
    With,
    Read,
    Each,
    Repeat,
    Once,
    Twice,
    Choice,
    Select,
    Switch,
    MatchValue,
    Case,
    Resume,
    While,
    RequireBreak,
    RequireContinue,
    WhileSuccessful,
    Buff,
    Grant,
    Summon,
    State,
    Effect,
    Stop,
    Break,
    Reset,
    Cast,
}

impl Operation {
    fn parse(token: &str) -> Result<(Self, u8), Error> {
        let bound = token
            .find(|ch: char| ch.is_ascii_digit())
            .unwrap_or(token.len());
        let (op, n) = token.split_at(bound);
        let kind = match op {
            "if" => Self::When,
            "unless" => Self::Unless,
            "require" => Self::Require,
            "requirebreak" => Self::RequireBreak,
            "requirecontinue" => Self::RequireContinue,
            "whileok" => Self::WhileSuccessful,
            "with" => Self::With,
            "read" => Self::Read,
            "each" => Self::Each,
            "grade" => Self::Repeat,
            "once" => Self::Once,
            "twice" => Self::Twice,
            "choice" => Self::Choice,
            "select" => Self::Select,
            "switch" => Self::Switch,
            "matchval" => Self::MatchValue,
            "case" => Self::Case,
            "resume" => Self::Resume,
            "while" => Self::While,
            "buff" => Self::Buff,
            "give" => Self::Grant,
            "summon" => Self::Summon,
            "set" => Self::State,
            "call" => Self::Effect,
            "stop" => Self::Stop,
            "break" => Self::Break,
            "reset" => Self::Reset,
            "cast" => Self::Cast,
            _ => return Err(Error::Syntax),
        };
        let span = if kind == Self::Case && n.is_empty() {
            0
        } else if (kind as u8) < Self::Buff as u8 {
            number(n)?
        } else if n.is_empty() {
            0
        } else {
            return Err(Error::Syntax);
        };
        if span > 14 || (span == 0 && (kind as u8) < Self::Buff as u8 && kind != Self::Case) {
            return Err(Error::Syntax);
        }
        Ok((kind, span))
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum LoopExit {
    Break,
    Continue,
}

impl Program {
    fn parse(event: &str, ops: &str, args: Option<&str>) -> Result<[Self; 2], Error> {
        let mut plan = Self {
            instructions: [(Operation::Stop, 0); 15],
            values: [0; 8],
            value_count: 0,
            event: number(event)?,
            size: 0,
            golden: false,
        };
        let mut effects = 0;
        for word in ops.split('_') {
            let (kind, span) = Operation::parse(word)?;
            if (Operation::Buff as u8..Operation::Stop as u8).contains(&(kind as u8)) {
                effects += 1;
            }
            let dst = plan
                .instructions
                .get_mut(plan.size as usize)
                .ok_or(Error::Quantity)?;
            *dst = (kind, span);
            plan.size += 1;
        }
        let reset = plan.size == 1 && plan.instructions[0].0 == Operation::Reset;
        let cast = plan.size == 1 && plan.instructions[0].0 == Operation::Cast;
        if reset && args.is_some()
            || !reset && !cast && (plan.size < 2 || effects == 0
                || plan.instructions[..plan.size as usize].iter().any(|&(op, _)|
                    matches!(op, Operation::Reset | Operation::Cast)))
        {
            return Err(Error::Syntax);
        }
        plan.validate(0, plan.size, None, false)?;
        let mut pair = [
            plan,
            Self {
                golden: true,
                ..plan
            },
        ];
        if let Some(args) = args {
            for (i, value) in args.split('_').enumerate() {
                let amounts = quantity(value)?;
                for side in 0..2 {
                    *pair[side].values.get_mut(i).ok_or(Error::Quantity)? = amounts[side];
                    pair[side].value_count += 1;
                }
            }
        }
        if cast && pair.iter().any(|plan| plan.value_count != 3 || plan.value(1) > 1 || plan.value(2) > 2) {
            return Err(Error::Syntax);
        }
        Ok(pair)
    }

    fn validate(&self, mut at: u8, end: u8, parent: Option<Operation>, in_loop: bool) -> Result<(), Error> {
        while at < end {
            let (op, span) = self.instructions[at as usize];
            let next = at + 1 + span;
            if next > end {
                return Err(Error::Syntax);
            }
            if (op == Operation::Case
                && !matches!(parent, Some(Operation::Switch | Operation::MatchValue)))
                || (op == Operation::Resume && parent != Some(Operation::MatchValue))
            {
                return Err(Error::Syntax);
            }
            if matches!(op, Operation::RequireBreak | Operation::RequireContinue | Operation::Break)
                && !in_loop
            {
                return Err(Error::Syntax);
            }
            if op == Operation::WhileSuccessful
                && (span != 1 || self.instructions[at as usize + 1].0 != Operation::Effect)
            {
                return Err(Error::Syntax);
            }
            let nested = in_loop || matches!(op, Operation::Each | Operation::Repeat | Operation::Once | Operation::Twice | Operation::While);
            self.validate(at + 1, next, Some(op), nested)?;
            if op == Operation::Choice {
                // Check the two immediate children after validating their
                // bounds. Nested instructions do not count as extra arms.
                let mut arms = Block {
                    plan: self,
                    at: at + 1,
                    end: next,
                };
                if arms.next().map(Instruction::operation) != Some(Operation::When)
                    || arms.next().map(Instruction::operation) != Some(Operation::Unless)
                    || arms.next().is_some()
                {
                    return Err(Error::Syntax);
                }
            }
            if matches!(op, Operation::Switch | Operation::MatchValue) {
                let mut arms = Block { plan: self, at: at + 1, end: next };
                let mut cases = 0;
                let mut resume = false;
                while let Some(arm) = arms.next() {
                    match arm.operation() {
                        Operation::Case if !resume => {
                            if op == Operation::MatchValue {
                                let mut values = arm.body();
                                if values.next().is_some_and(|step| step.operation() != Operation::Stop)
                                    || values.next().is_some()
                                {
                                    return Err(Error::Syntax);
                                }
                            }
                            cases += 1;
                        }
                        Operation::Resume if op == Operation::MatchValue && !resume => resume = true,
                        _ => return Err(Error::Syntax),
                    }
                }
                if cases < 2 || resume != (op == Operation::MatchValue) {
                    return Err(Error::Syntax);
                }
            }
            at = next;
        }
        Ok(())
    }

    pub fn start(&self, event: u8) -> Block<'_> {
        Block {
            plan: self,
            at: 0,
            end: if self.event == 0 || self.event == event {
                self.size
            } else {
                0
            },
        }
    }

    /// Route an ordered list of leaf effects. Reject a nested plan before any
    /// write so a provider cannot accidentally skip a predicate or a binding.
    pub fn sequence(&self, event: u8) -> Block<'_> {
        assert!(
            self.instructions[..self.size as usize]
                .iter()
                .all(|&(op, span)| {
                    span == 0
                        && matches!(
                            op,
                            Operation::Buff
                                | Operation::Grant
                                | Operation::Summon
                                | Operation::State
                                | Operation::Effect
                        )
                })
        );
        self.start(event)
    }

    pub fn golden(&self) -> bool {
        self.golden
    }
    pub fn grade(&self) -> i32 {
        1 + i32::from(self.golden)
    }
    /// Scale an observed quantity plus its constant offset by the source grade.
    pub fn scale_grade(&self, observed: i32, offset: i32) -> i32 {
        self.grade() * (offset + observed)
    }

    /// Scale an observed count using a factor and offset from the program row.
    pub fn scale_value(&self, factor: usize, offset: usize, observed: i32) -> i32 {
        i32::from(self.value(factor)) * (i32::from(self.value(offset)) + observed)
    }

    pub fn payload_value(&self, index: usize, values: [i32; 2]) -> i32 {
        values[usize::from(self.value(index))]
    }

    pub fn add_payload_value(&self, index: usize, values: [i32; 2], extra: i32) -> i32 {
        self.payload_value(index, values).saturating_add(extra)
    }

    pub fn staged_pair(&self, stage: i32) -> (i32, i32) {
        let count = usize::from(self.value_count);
        assert!(count >= 2 && count % 2 == 0);
        let index = 2 * stage.clamp(0, (count / 2) as i32 - 1) as usize;
        (i32::from(self.value(index)), i32::from(self.value(index + 1)))
    }

    pub fn deferred_payload(&self) -> (u32, i32, i32, bool) {
        let guard = self.value(3);
        assert!(guard <= 1);
        (
            u32::from(self.value(0)),
            i32::from(self.value(1)),
            i32::from(self.value(2)),
            guard == 1,
        )
    }

    pub fn weight_total(&self, count: usize) -> usize {
        (0..count).map(|index| usize::from(self.value(index))).sum()
    }

    pub fn weight_bucket(&self, count: usize, mut roll: usize) -> usize {
        for index in 0..count {
            let weight = usize::from(self.value(index));
            if roll < weight {
                return index;
            }
            roll -= weight;
        }
        unreachable!("weight roll outside its plan")
    }

    pub fn configured_grade(&self, index: usize) -> i32 {
        match self.value(index) {
            0 => 1,
            1 => self.grade(),
            _ => unreachable!("invalid grade policy"),
        }
    }

    pub fn uniform_value<T: Copy>(
        &self,
        count: usize,
        candidates: &[T],
        draw: impl FnOnce(usize) -> usize,
    ) -> T {
        let count = usize::from(self.value(count));
        assert!(count > 0 && count == candidates.len());
        candidates[draw(count)]
    }

    pub fn value(&self, index: usize) -> u8 {
        self.values[..usize::from(self.value_count)][index]
    }
}

#[derive(Clone, Copy)]
pub struct Block<'a> {
    plan: &'a Program,
    at: u8,
    end: u8,
}

#[derive(Clone, Copy)]
pub struct Instruction<'a> {
    port: u8,
    op: Operation,
    body: Block<'a>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct ScriptedCast<K> {
    pub spell: K,
    pub data: i32,
    pub target: u32,
    pub option: u8,
}

/// A two-way test evaluates its condition once. The unselected block
/// never visits its ports, even when the first arm changes the condition.
pub enum Branch<'a> {
    Then(Block<'a>),
    Else(Block<'a>),
}

impl<'a> Iterator for Block<'a> {
    type Item = Instruction<'a>;
    fn next(&mut self) -> Option<Self::Item> {
        if self.at >= self.end {
            return None;
        }
        let port = self.at;
        let (op, span) = self.plan.instructions[port as usize];
        self.at += 1 + span;
        Some(Instruction {
            port,
            op,
            body: Block {
                plan: self.plan,
                at: port + 1,
                end: self.at,
            },
        })
    }
}

impl<'a> Instruction<'a> {
    /// Evaluate just the selected input, then continue with its bound value.
    pub fn select<T>(
        self,
        condition: bool,
        yes: impl FnOnce() -> T,
        no: impl FnOnce() -> T,
    ) -> (T, Block<'a>) {
        assert_eq!(self.op, Operation::Select);
        (if condition { yes() } else { no() }, self.body)
    }

    /// A reset writes zero to the current registration's counter.
    pub fn reset_value(self) -> i32 {
        assert_eq!(self.op, Operation::Reset);
        0
    }

    pub fn port(self) -> u8 {
        self.port
    }
    pub fn operation(self) -> Operation {
        self.op
    }
    pub fn body(self) -> Block<'a> {
        self.body
    }
    pub fn branch(self, value: bool) -> Block<'a> {
        let mut block = self.body;
        let take = match self.op {
            Operation::When => value,
            Operation::Unless => !value,
            _ => unreachable!("expected a test"),
        };
        if !take {
            block.at = block.end;
        }
        block
    }
    pub fn choose(self, condition: bool) -> Branch<'a> {
        assert_eq!(self.op, Operation::Choice);
        let mut arms = self.body;
        let yes = arms.next().expect("validated then arm");
        if condition {
            Branch::Then(yes.body)
        } else {
            Branch::Else(arms.next().expect("validated else arm").body)
        }
    }
    /// Return the bounded subtree for the first provider pattern that matched.
    pub fn match_arm(mut self, arm: usize) -> Block<'a> {
        assert!(matches!(self.op, Operation::Switch | Operation::MatchValue));
        let selected = self.body.nth(arm).expect("validated match arm");
        assert_eq!(selected.operation(), Operation::Case);
        selected.body()
    }

    pub fn match_value<T>(self, arm: usize, value: impl FnOnce() -> T) -> T {
        assert_eq!(self.op, Operation::MatchValue);
        assert!(self.match_arm(arm).next().is_none(), "expected value arm");
        value()
    }

    pub fn match_stop(self, arm: usize) {
        assert_eq!(self.op, Operation::MatchValue);
        let mut steps = self.match_arm(arm);
        assert_eq!(steps.next().map(Instruction::operation), Some(Operation::Stop));
    }

    pub fn match_resume(self) -> Block<'a> {
        assert_eq!(self.op, Operation::MatchValue);
        let resume = self.body.last().expect("validated match continuation");
        assert_eq!(resume.operation(), Operation::Resume);
        resume.body()
    }

    /// Evaluate a provider condition before every iteration. A false
    /// condition skips the subtree without visiting any of its instructions.
    pub fn while_step(self, condition: bool) -> Option<Block<'a>> {
        assert_eq!(self.op, Operation::While);
        condition.then_some(self.body)
    }
    pub fn required(self) -> bool {
        self.op == Operation::Require
    }
    pub fn loop_exit(self) -> LoopExit {
        match self.op {
            Operation::RequireBreak | Operation::Break => LoopExit::Break,
            Operation::RequireContinue => LoopExit::Continue,
            _ => unreachable!("expected a missing loop input"),
        }
    }
    pub fn cast_linked<K>(self, spell: K, source: u32) -> ScriptedCast<K> {
        assert_eq!(self.op, Operation::Cast);
        let plan = self.body.plan;
        ScriptedCast {
            spell,
            data: i32::from(plan.value(0)),
            target: if plan.value(1) == 0 { 0 } else { source },
            option: plan.value(2),
        }
    }

    pub fn while_success<T>(
        self,
        state: &mut T,
        ready: impl Fn(&T) -> bool,
        mut attempt: impl FnMut(&mut T, Instruction<'a>) -> bool,
    ) {
        assert_eq!(self.op, Operation::WhileSuccessful);
        let action = self.body.into_iter().next().expect("validated loop effect");
        while ready(state) && attempt(state, action) {}
    }
    pub fn repeat(self) -> impl Iterator<Item = Block<'a>> {
        let times = match self.op {
            Operation::Repeat => self.body.plan.grade(),
            Operation::Once => 1,
            Operation::Twice => 2,
            _ => unreachable!("expected a repetition"),
        };
        (0..times).map(move |_| self.body)
    }
    pub fn each<T: IntoIterator>(self, targets: T) -> impl Iterator<Item = (T::Item, Block<'a>)> {
        // A provider supplies the candidates. A With node may enter its
        // subtree once at most. An Each node visits every item in order.
        let limit = match self.op {
            Operation::With => 1,
            Operation::Each => usize::MAX,
            _ => unreachable!("expected a selection"),
        };
        targets
            .into_iter()
            .take(limit)
            .map(move |target| (target, self.body))
    }

    pub fn first<T>(self, choice: Option<T>) -> Option<(T, Block<'a>)> {
        // Consume the selector before entering a subtree that may mutate
        // the same collection the selected item was borrowed from.
        self.each(choice).next()
    }

    pub fn pair<A, B>(self, choices: (Option<A>, Option<B>)) -> Option<((A, B), Block<'a>)> {
        self.first(choices.0.zip(choices.1))
    }
}

impl Program {
    /// Add a signed payment and retain the remainder before running rewards.
    pub fn counter(&self, threshold: usize, previous: i32, payment: i32) -> (i32, i32) {
        let every = i32::from(self.value(threshold));
        assert!(every > 0);
        let total = previous + payment;
        (total % every, total / every)
    }
}
