use super::{Action, CombatBuff, DrawTier, Gold, Rule, RuleRace, TargetStep};

// The legacy recorder never uses this projection. Keep timing, destination,
// item identity, number of copies and copy grade observable separately.
fn card_data_observation(evaluate: impl Fn(i32) -> i32) -> (Option<u16>, String) {
    let mut observation = String::from("card_data");
    for before in [-2, 0, 1, 7, 257, 1_500_000_000] {
        observation.push_str(&format!(" {before} {}", evaluate(before)));
    }
    (None, observation)
}

fn observed(action: Action<u16>, form: i32) -> (Option<u16>, String) {
    match action {
        Action::ShopStats {
            attack,
            health,
            mode,
        } => {
            use super::ShopStats;
            let (attack, health) = (i32::from(attack), i32::from(health));
            let (a, h, ea, eh, race, atk, hp) = match mode {
                ShopStats::Game => (attack, health, 0, 0, "any", attack, health),
                ShopStats::Elemental => (0, 0, attack, health, "elemental", attack, health),
                ShopStats::SpellGame => {
                    (attack + 5, health + 9, 0, 0, "any", attack + 5, health + 9)
                }
                ShopStats::SpellCurrent => (0, 0, 0, 0, "any", attack + 5, health + 9),
            };
            (
                None,
                format!("shop_stats {a} {h} {ea} {eh} {race} {atk} {hp}"),
            )
        }
        Action::CombatBuff(buff) => {
            let recorded = match buff {
                CombatBuff::SelfAttackWithAura => " source 10 0".to_owned(),
                CombatBuff::SelfHealth => " source 0 11".to_owned(),
                CombatBuff::SelfStats { multiplier } => {
                    format!(
                        " source {} {}",
                        7 * i32::from(multiplier),
                        11 * i32::from(multiplier)
                    )
                }
                CombatBuff::Neighbors { multiplier, .. } => {
                    format!(
                        " source {} {}",
                        15 * i32::from(multiplier),
                        22 * i32::from(multiplier)
                    )
                }
                CombatBuff::Edges { repeats } => " source 2 17".repeat(repeats.into()),
                CombatBuff::FriendlyByCounter {
                    grade,
                    attack,
                    health,
                    other_race,
                } => {
                    let counter = 4 + i32::from(grade);
                    let attack = i32::from(attack) * counter;
                    let health = i32::from(health) * counter;
                    match other_race {
                        Some(RuleRace::Elemental) => format!(" chosen {attack} {health}"),
                        Some(RuleRace::Beast) => format!(" right {attack} {health}"),
                        Some(_) => String::new(),
                        None => format!(
                            " chosen {attack} {health} source {attack} {health} right {attack} {health}"
                        ),
                    }
                }
            };
            (None, format!("combat{recorded}"))
        }
        Action::Consume {
            count,
            multiplier,
            eater,
        } => {
            use super::ConsumeEater;
            let call = match eater {
                ConsumeEater::Source => format!(" source {multiplier}"),
                ConsumeEater::Chosen | ConsumeEater::ChosenIfSet | ConsumeEater::OtherDemons => {
                    format!(" chosen {multiplier}")
                }
                ConsumeEater::ChosenKeywords => format!(" chosen {multiplier} chosen taunt"),
                ConsumeEater::Demons | ConsumeEater::Edges => {
                    format!(" source {multiplier} chosen {multiplier}")
                }
            };
            (None, "consume".to_string() + &call.repeat(count.into()))
        }
        Action::GoldenPlayed { attack, health } => (
            None,
            format!(
                "board source {} {} chosen {} {}",
                i32::from(attack) * 4,
                i32::from(health) * 4,
                i32::from(attack) * 4,
                i32::from(health) * 4,
            ),
        ),
        Action::OtherTribe { attack, health, .. } => {
            (None, format!("board chosen {attack} {health}"))
        }
        Action::ShopMinion { count, race, mode } => {
            use super::{ShopMode, ShopRace};
            let race = match race {
                ShopRace::Any => "any",
                ShopRace::Chosen | ShopRace::Pirate => "pirate",
                ShopRace::Dragon => "dragon",
                ShopRace::Elemental => "elemental",
                ShopRace::Demon => "demon",
            };
            let (min, max) = match mode {
                ShopMode::Next | ShopMode::Capped => (4, 4),
                _ => (1, 3),
            };
            let frozen = u8::from(mode == ShopMode::Frozen);
            let buff = if mode == ShopMode::Bonus {
                7 * (3 + form)
            } else {
                0
            };
            (
                None,
                "shop_minion".to_string()
                    + &format!(" {min} {max} {race} {frozen} {buff} {buff}").repeat(count.into()),
            )
        }
        Action::Gold(Gold::Now, n) => (None, format!("now {n}")),
        Action::Gold(Gold::NextTurn, n) => (None, format!("next {n}")),
        Action::Gold(Gold::Capacity, n) => (None, format!("capacity {n}")),
        Action::Give { item, count } => (Some(item), format!("hand {count}")),
        Action::Summon {
            item,
            count,
            golden,
        } => (Some(item), format!("board {count} {}", u8::from(golden))),
        Action::BuffSelf { attack, health } => (None, format!("source {attack} {health}")),
        Action::BuffTarget { attack, health } => (None, format!("chosen {attack} {health}")),
        Action::Spellcraft {
            attack,
            health,
            keyword,
        } => {
            let tag = match keyword {
                super::SpellcraftKeyword::None => "none",
                super::SpellcraftKeyword::Taunt => "taunt",
                super::SpellcraftKeyword::Stealth => "stealth",
                super::SpellcraftKeyword::Shield => "shield",
            };
            (None, format!("craft {attack} {health} {tag}"))
        }
        Action::RaceSpellcraft {
            attack,
            health,
            race,
            keyword,
        } => (
            None,
            format!("chosen {attack} {health} then {race:?} {keyword:?}").to_ascii_lowercase(),
        ),
        Action::GemBonus { attack, health } => (None, format!("gems {attack} {health}")),
        Action::PlayerEffect(n) => (None, format!("stacks {n}")),
        Action::SetData(n) => (None, format!("counter {n}")),
        Action::DrawChooseOne(count) => (None, format!("choose_one {count}")),
        Action::DrawSpell { count, cost } => {
            let mut draw = String::from("spell");
            for price in -1..=10 {
                let mask = if cost.accepts(price) { 31 } else { 0 };
                draw.push_str(&format!("_{mask}"));
            }
            draw.push_str(" give");
            (None, vec![draw; usize::from(count)].join(" "))
        }
        Action::DrawMinion { count, tier, race } => {
            let bits = match tier {
                DrawTier::Exact(n) => 1 << n,
                DrawTier::Own => 16,
                DrawTier::UpToOwn => 31,
            };
            let mask = |r| if race.is_none() || race == r { bits } else { 0 };
            let draw = format!(
                "draw_{}_{}_{}_{}_{bits} give",
                mask(None),
                mask(Some(RuleRace::Beast)),
                mask(Some(RuleRace::Demon)),
                mask(Some(RuleRace::Mech)),
            );
            (None, vec![draw; usize::from(count)].join(" "))
        }
        Action::RandomGive { pool, count } => (Some(pool), format!("random {count}")),
        Action::GiveSet { items, count } => (Some(items), format!("bundle {count}")),
        Action::Temporary { item } => (Some(item), "temporary 1".to_owned()),
        Action::AddBoardCounter(n) => (None, format!("increment board {n}")),
        Action::AddAnyCounter(n) => (None, format!("increment any {n}")),
        Action::TickGive { every, count, item } => {
            (Some(item), format!("tick {every} hand {count}"))
        }
        Action::SetCounter(n) => (None, format!("sourcecounter {n}")),
        Action::LinkedReward => (None, "grant hand hand".into()),
        Action::LinkedSpell { recruit_only } => (
            None,
            if recruit_only {
                "grant temp skip"
            } else {
                "grant temp temp"
            }
            .into(),
        ),
        Action::TargetSequence { steps, last } => {
            let operations = steps
                .into_iter()
                .chain(last)
                .map(|step| match step {
                    TargetStep::Buff { attack, health } => format!("buff_{attack}_{health}"),
                    TargetStep::Taunt => "taunt".into(),
                    TargetStep::DivineShield => "divine_shield".into(),
                    TargetStep::Windfury => "windfury".into(),
                    TargetStep::Reborn => "reborn".into(),
                })
                .collect::<Vec<_>>();
            (None, format!("target stages {}", operations.join(" ")))
        }
        Action::TierSpellcraft => {
            let stats = 5 * form;
            (None, format!("craft {stats} {stats} none"))
        }
        Action::TauntTarget { attack, health } => {
            (None, format!("chosen {attack} {health} then taunt"))
        }
        Action::SetTargetStats {
            attack,
            health,
            spell_bonus,
        } => {
            let (extra_attack, extra_health) = if spell_bonus { (3, 7) } else { (0, 0) };
            (
                None,
                format!(
                    "set chosen {} {}",
                    i32::from(attack) + extra_attack,
                    i32::from(health) + extra_health
                ),
            )
        }
        Action::ToggleTaunt { attack, health } => (
            None,
            format!(
                "edit buff_{attack}_{health} give_taunt / buff_{attack}_{health} remove_taunt strip_keywords / buff_{attack}_{health} give_taunt"
            ),
        ),
        Action::GoldenTarget => (None, "edit golden / golden / none".into()),
        Action::TriggerDeathrattle => (None, "deathrattle chosen".into()),
        Action::SummonTaunt { item, count } => (Some(item), format!("append {count} taunt")),
        Action::CounterFromId => (None, "sourcecounter id".into()),
        Action::AllTribes => (None, "tribes all".into()),
        Action::AttackShield { attack, counter } => (
            None,
            format!("attack {attack} keep / counter {counter} shield / counter {counter} shield"),
        ),
        Action::InitialShieldHits(hits) => (None, format!("shield hits {hits} of {hits}")),
        Action::GoldenWithoutReward => (
            None,
            format!(
                "golden {} no reward",
                if form == 1 { "upgraded" } else { "retained" }
            ),
        ),
        Action::AddPowerCounter(n) => (None, format!("power_counter_add {n}")),
        Action::SetPowerCounter(n) => (None, format!("power_counter_set {n}")),
        Action::PowerCounterFromTarget => (None, "power_counter target".into()),
        Action::ClearPowerMemory => (None, "power_memory_clear".into()),
        Action::NextPower(item) => (Some(item), "next_power source_slot".into()),
        Action::UpgradeDiscount(n) => (None, format!("discount {n}")),
        Action::FreeRefresh(n) => (None, format!("free {n}")),
        Action::TurnData(n) => (None, format!("turnadd {n}")),
        Action::FlipCardData(n) => card_data_observation(|before| i32::from(n) - before),
        Action::ScaleCardData { floor, multiplier } => card_data_observation(|before| {
            before.max(floor.into()).saturating_mul(multiplier.into())
        }),
        Action::UndeadAttack { attack, combat, .. } => (None, format!("undead {attack} {combat}")),
        Action::BeetleBonus {
            attack,
            health,
            summon,
        } => match summon {
            Some((item, count)) => (
                Some(item),
                format!("beetles {attack} {health} then board {count} 0"),
            ),
            None => (None, format!("beetles {attack} {health}")),
        },
        Action::TavernBonus { attack, health } => (None, format!("tavern {attack} {health}")),
        Action::SpellBonus { attack, health } => (None, format!("boost {attack} {health}")),
        Action::SpellAll {
            times,
            attack,
            health,
        } => (None, format!("repeat {times} {attack} {health}")),
        Action::SpellRandom {
            count,
            attack,
            health,
        } => (None, format!("sample {count} {attack} {health}")),
        Action::BuffAll { attack, health } => (None, format!("friends {attack} {health}")),
        Action::BuffLeft { attack, health } => (None, format!("first {attack} {health}")),
        Action::BuffRight { attack, health } => (None, format!("last {attack} {health}")),
        Action::DirectBuff { attack, health } => (None, format!("raw {attack} {health}")),
        Action::BuffPermanent { attack, health } => (None, format!("permanent {attack} {health}")),
        Action::DiscoverMinion {
            count,
            tier,
            tribal,
        } => {
            let bit = 1u16 << tier;
            (
                None,
                format!("minions {count} {} {bit}", if tribal { 0 } else { bit }),
            )
        }
        Action::OfferQuests(n) => (None, format!("quests {n}")),
        Action::OfferPowers { count, slot } => (None, format!("powers {count} {slot}")),
        Action::OfferPowersAtSource(count) => (None, format!("powers {count} 1")),
        Action::OfferPowersAndGold { count, slot, gold } => {
            (None, format!("powers {count} {slot} now {gold}"))
        }
        Action::OfferEclipse { greater } => (
            None,
            format!("eclipse {}", if greater { "greater" } else { "lesser" }),
        ),
        Action::DiscoverOwnMinion(count) => (None, format!("minions {count} 32 32")),
        Action::DiscoverOwnSpell {
            times,
            count,
            exact,
        } => (
            None,
            "spells".to_owned()
                + &format!(" {count} {}", if exact { 16 } else { 31 }).repeat(times.into()),
        ),
        Action::DiscoverSeven(n) => (None, format!("sevens {n}")),
        Action::DiscoverTimewarp { major } => {
            (None, format!("timewarp {}", if major { 5 } else { 3 }))
        }
        Action::DiscoverSpells(times) => (None, format!("spells{}", " 3 31".repeat(times.into()))),
        Action::CopyLastTavernSpell(n) => (None, format!("last spell {n}")),
        Action::Lockbox(n) => (None, format!("lockbox {n}")),
        Action::Flow(_) => unreachable!("programs use separate provider checks"),
        Action::CopyHandSource => (None, "copy hand source".into()),
        Action::CopyLeftHand { interval } => (None, format!("copy left {interval}")),
        Action::ShieldSelf => (None, "shield source".to_owned()),
        Action::ShieldTarget => (None, "shield chosen".to_owned()),
        Action::Fodder { count, refreshes } => (None, format!("fodder {count} {refreshes}")),
        Action::GiveAndStack { item } => (Some(item), "recurring 1".to_owned()),
        Action::StartWith { item } => (Some(item), "append 1".to_owned()),
    }
}

#[test]
fn frozen_0626_primitives() {
    let cases = include_str!("../tests/reference.rules");
    assert_eq!(cases.lines().count(), 437);
    for (slot, row) in cases.lines().enumerate() {
        let mut fields = row.split('|');
        let alias = fields.next().unwrap().parse::<u16>().unwrap();
        let key = (alias != 0).then_some(alias);
        let input = fields.next().unwrap();
        let rule = Rule::parse_v1(input, key).unwrap();
        for golden in [false, true] {
            let expected = fields.next().unwrap();
            let (item, actual) = observed(rule.resolve(golden), if golden { 2 } else { 1 });
            assert_eq!(item, key, "item at slot {slot}, golden {golden}");
            assert_eq!(actual, expected, "slot {slot}, golden {golden}, {input}");
        }
        assert!(fields.next().is_none(), "trailing fields at slot {slot}");
    }
}

// Actual delivery against numeric storage, independent of content or the ABI.
// Simulate a full hand separately from the requested writes and RNG calls.
#[derive(Clone, Debug, PartialEq, Eq)]
enum Write {
    Roll(usize),
    Add(u16),
    Temporary(u16),
    Stack,
    Tick(u8),
    Draw([u16; 5]),
    SpellDraw([u16; 12]),
}

#[derive(Default)]
struct Pocket {
    combat: bool,
    missing: bool,
    full: bool,
    miss_once: bool,
    bad_roll: bool,
    ticks: u8,
    next: usize,
    accepted: Vec<u16>,
    writes: Vec<Write>,
}

impl super::Hand<u16> for Pocket {
    type Card = u16;
    fn lookup(&self, key: u16) -> u16 {
        key + 1000
    }
    fn give(&mut self, card: u16) {
        self.writes.push(Write::Add(card));
        if !self.full {
            self.accepted.push(card);
        }
    }
    fn temporary(&mut self, card: u16) {
        self.writes.push(Write::Temporary(card));
    }
    fn below(&mut self, n: usize) -> usize {
        self.writes.push(Write::Roll(n));
        if self.bad_roll {
            return n;
        }
        self.next += 1;
        self.next % n
    }
    fn tier(&self) -> u8 {
        4
    }
    fn draw_minion(&mut self, f: super::DrawFilter) -> Option<u16> {
        use super::RuleRace::{Beast, Demon, Mech};
        let masks = [None, Some(Beast), Some(Demon), Some(Mech), None]
            .into_iter()
            .enumerate()
            .map(|(i, race)| {
                (0..=7)
                    .filter(|&tier| f.accepts(tier, |r| i == 4 || Some(r) == race))
                    .fold(0u16, |n, t| n | (1 << t))
            })
            .collect::<Vec<_>>();
        self.writes.push(Write::Draw(masks.try_into().unwrap()));
        if std::mem::take(&mut self.miss_once) {
            return None;
        }
        (!self.missing).then_some(42)
    }
    fn draw_spell(&mut self, max_tier: u8, cost: super::SpellCost) -> Option<u16> {
        let masks = [-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(|price| {
            (0..=7)
                .filter(|&tier| tier <= max_tier && cost.accepts(price))
                .fold(0u16, |bits, tier| bits | (1 << tier))
        });
        self.writes.push(Write::SpellDraw(masks));
        (!self.missing).then_some(43)
    }
    fn reward(&self) -> Option<u16> {
        (!self.missing).then_some(51)
    }
    fn spell(&self) -> Option<u16> {
        (!self.missing).then_some(52)
    }
    fn in_combat(&self) -> bool {
        self.combat
    }
    fn due(&mut self, every: u8) -> bool {
        self.writes.push(Write::Tick(every));
        self.ticks += 1;
        self.ticks.is_multiple_of(every)
    }
    fn stack(&mut self) {
        self.writes.push(Write::Stack);
    }
}

#[test]
fn hand_executes_frozen_rows_against_old_writes() {
    use Write::*;
    let mut tested = 0;
    for (slot, line) in include_str!("../tests/reference.rules").lines().enumerate() {
        let [id, input, normal, gold]: [&str; 4] =
            line.split('|').collect::<Vec<_>>().try_into().unwrap();
        let family = input.split_ascii_whitespace().next().unwrap();
        if !matches!(
            family,
            "give"
                | "random"
                | "bundle"
                | "temporary"
                | "recurring"
                | "linked"
                | "tick_give"
                | "draw_minion"
                | "draw_spell"
        ) {
            continue;
        }
        tested += 1;
        // Aliases have no content. Give each synthetic pool a nontrivial order.
        let id = id.parse::<u16>().unwrap();
        let keys = match family {
            "bundle" => (0..normal
                .split_whitespace()
                .nth(1)
                .unwrap()
                .parse::<u16>()
                .unwrap())
                .map(|i| id + i)
                .collect::<Vec<_>>(),
            "random" => vec![id, id + 7, id + 7, id + 2],
            _ if id != 0 => vec![id],
            _ => Vec::new(),
        };
        let rule = Rule::parse_v1(input, (id != 0).then_some(keys.as_slice())).unwrap();
        for (graded, prior) in [(false, normal), (true, gold)] {
            let atoms = prior.split_whitespace().collect::<Vec<_>>();
            let n = || atoms[1].parse::<usize>().unwrap();
            let mut hand = Pocket::default();
            let mut expected = Vec::new();
            match atoms[0] {
                "hand" => expected.resize(n(), Add(id + 1000)),
                "bundle" => expected.extend((0..n()).map(|i| Add(id + i as u16 + 1000))),
                "random" => {
                    for i in 1..=n() {
                        expected.extend([Roll(4), Add(keys[i % 4] + 1000)]);
                    }
                }
                "recurring" => expected.extend([Add(id + 1000), Stack]),
                "temporary" => expected.push(Temporary(id + 1000)),
                "grant" => expected.push(match atoms[1] {
                    "hand" => Add(51),
                    "temp" => Temporary(52),
                    _ => panic!(),
                }),
                "tick" => {
                    hand.ticks = n() as u8 - 1;
                    expected.push(Tick(n() as u8));
                    expected.extend(vec![Add(id + 1000); atoms[3].parse().unwrap()]);
                }
                draw if draw.starts_with("draw_") => {
                    for pair in atoms.chunks(2) {
                        assert_eq!(pair[1], "give");
                        let masks = pair[0]
                            .split('_')
                            .skip(1)
                            .map(|x| x.parse::<u16>().unwrap())
                            .collect::<Vec<_>>();
                        expected.extend([Draw(masks.try_into().unwrap()), Add(42)]);
                    }
                }
                draw if draw.starts_with("spell_") => {
                    for pair in atoms.chunks_exact(2) {
                        assert_eq!(pair[1], "give");
                        let masks = pair[0]
                            .split('_')
                            .skip(1)
                            .map(|mask| mask.parse::<u16>().unwrap())
                            .collect::<Vec<_>>();
                        expected.extend([SpellDraw(masks.try_into().unwrap()), Add(43)]);
                    }
                }
                _ => panic!("unexpected frozen grant at {slot}"),
            }
            rule.resolve(graded).deliver(&mut hand).unwrap();
            assert_eq!(hand.writes, expected, "slot {slot}, golden {graded}");
        }
    }
    assert_eq!(tested, 165);
}

#[test]
fn hand_observes_order_capacity_and_guards() {
    use Write::*;
    let mut hand = Pocket {
        full: true,
        ..Default::default()
    };
    let mut run = |row: &str, keys: Option<&[u16]>| {
        Rule::parse_v1(row, keys)
            .unwrap()
            .resolve(false)
            .deliver(&mut hand)
    };
    run("random 3", Some(&[4, 2, 2])).unwrap();
    run("recurring 1", Some(&[8])).unwrap();
    run("tick_give 2 1", Some(&[5])).unwrap();
    run("tick_give 2 1", Some(&[5])).unwrap();
    assert!(hand.accepted.is_empty());
    assert_eq!(
        hand.writes,
        [
            Roll(3),
            Add(1002),
            Roll(3),
            Add(1002),
            Roll(3),
            Add(1004),
            Add(1008),
            Stack,
            Tick(2),
            Tick(2),
            Add(1005)
        ]
    );
    let mut hand = Pocket {
        combat: true,
        ..Default::default()
    };
    for row in ["linked recruit", "linked reward", "linked temporary"] {
        Rule::<&[u16]>::parse_v1(row, None)
            .unwrap()
            .resolve(true)
            .deliver(&mut hand)
            .unwrap();
    }
    assert_eq!(hand.writes, [Add(51), Temporary(52)]);
    hand.writes.clear();
    hand.missing = true;
    hand.combat = false;
    for row in ["linked recruit", "linked reward", "linked temporary"] {
        Rule::<&[u16]>::parse_v1(row, None)
            .unwrap()
            .resolve(false)
            .deliver(&mut hand)
            .unwrap();
    }
    for (row, keys) in [
        ("gold 1", None),
        ("random 1", Some(&[][..])),
        ("bundle 2", Some(&[9][..])),
        ("tick_give 1 1", Some(&[7, 8][..])),
    ] {
        let action = Rule::<&[u16]>::parse_v1(row, keys).unwrap().resolve(false);
        assert!(action.deliver(&mut hand).is_err());
    }
    assert!(hand.writes.is_empty());
    Rule::<&[u16]>::parse_v1("draw_minion 2 own any", None)
        .unwrap()
        .resolve(false)
        .deliver(&mut hand)
        .unwrap();
    assert_eq!(hand.writes, [Draw([16; 5]), Draw([16; 5])]);
    let mut hand = Pocket {
        miss_once: true,
        ..Default::default()
    };
    Rule::<&[u16]>::parse_v1("draw_minion 2 own any", None)
        .unwrap()
        .resolve(false)
        .deliver(&mut hand)
        .unwrap();
    assert_eq!(hand.writes, [Draw([16; 5]), Draw([16; 5]), Add(42)]);
    let mut bad = Pocket {
        bad_roll: true,
        ..Default::default()
    };
    assert_eq!(
        Rule::<&[u16]>::parse_v1("random 1", Some(&[4]))
            .unwrap()
            .resolve(false)
            .deliver(&mut bad),
        Err(super::Error::Quantity)
    );
    assert_eq!(bad.writes, [Roll(1)]);
}

#[test]
fn repeated_spell_draws_keep_order_when_grants_are_rejected_or_unavailable() {
    use Write::{Add, SpellDraw};
    let gold = Rule::<&[u16]>::parse_v1("draw_spell 1/2 at_least_2", None)
        .unwrap()
        .resolve(true);
    let draw = SpellDraw([0, 0, 0, 31, 31, 31, 31, 31, 31, 31, 31, 31]);
    let mut hand = Pocket {
        full: true,
        ..Default::default()
    };
    gold.deliver(&mut hand).unwrap();
    assert!(hand.accepted.is_empty());
    assert_eq!(hand.writes, [draw.clone(), Add(43), draw.clone(), Add(43)]);
    hand.writes.clear();
    hand.missing = true;
    gold.deliver(&mut hand).unwrap();
    assert_eq!(hand.writes, [draw.clone(), draw]);
    for text in [
        "draw_spell 0 any",
        "draw_spell 1 exact_1/2",
        "draw_spell 1 cost_1",
    ] {
        assert!(Rule::<&[u16]>::parse_v1(text, None).is_err(), "{text}");
    }
    assert!(Rule::parse_v1("draw_spell 1 any", Some(&[1u16][..])).is_err());
}
