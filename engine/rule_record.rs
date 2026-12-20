// Private Rust tests only. Evaluate the old expression with its real Me and
// module constants. No parser, recipe expansion, or gameplay helpers here.
// Record returned primitives and observable writes from complete guarded blocks.
use super::{EntityId, Me};
use crate::cards::{CardId, CardKind};
use crate::types::{Kw, Races};

pub struct Recorder {
    side: usize,
    source: EntityId,
    target: EntityId,
    card: CardId,
    spell_form: i32,
    race_target: Option<Races>,
}

pub struct ConsumeFields {
    source: Recorder,
    calls: String,
}

pub struct RecordedEater {
    pub eid: EntityId,
    race: Races,
}

impl RecordedEater {
    pub fn is(&self, race: Races) -> bool {
        self.race.intersects(race)
    }
}

impl Recorder {
    pub fn consume_fields(self) -> ConsumeFields {
        ConsumeFields {
            source: self,
            calls: String::from("consume"),
        }
    }
}

impl ConsumeFields {
    pub fn friendly_where(
        &self,
        side: usize,
        predicate: impl Fn(&RecordedEater) -> bool,
    ) -> Vec<EntityId> {
        assert_eq!(side, self.source.side);
        [
            RecordedEater {
                eid: self.source.source,
                race: Races::DEMON,
            },
            RecordedEater {
                eid: self.source.target + 1,
                race: Races::BEAST,
            },
            RecordedEater {
                eid: self.source.target,
                race: Races::DEMON,
            },
        ]
        .into_iter()
        .filter(predicate)
        .map(|eater| eater.eid)
        .collect()
    }

    pub fn leftmost(&self, side: usize) -> Option<EntityId> {
        assert_eq!(side, self.source.side);
        Some(self.source.source)
    }

    pub fn rightmost(&self, side: usize) -> Option<EntityId> {
        assert_eq!(side, self.source.side);
        Some(self.source.target)
    }

    fn recipient(&self, eid: EntityId) -> &'static str {
        if eid == self.source.source {
            "source"
        } else if eid == self.source.target {
            "chosen"
        } else {
            panic!("unexpected consume recipient")
        }
    }

    pub fn consume_random(&mut self, side: usize, eid: EntityId, multiplier: i32) -> Option<Kw> {
        assert_eq!(side, self.source.side);
        let recipient = self.recipient(eid);
        self.calls.push_str(&format!(" {recipient} {multiplier}"));
        Some(Kw::TAUNT)
    }

    pub fn give_kw(&mut self, eid: EntityId, keyword: Kw) {
        assert_eq!(keyword, Kw::TAUNT);
        let recipient = self.recipient(eid);
        self.calls.push_str(&format!(" {recipient} taunt"));
    }

    pub fn finish(self) -> Call {
        (None, self.calls)
    }
}

pub struct BoardFields {
    source: Recorder,
    writes: Vec<(&'static str, i32, i32)>,
    stats: RecordedPlayer,
}

pub struct RecordedPlayer {
    pub stats: RecordedStats,
}

pub struct RecordedStats {
    pub golden_played: i32,
}

pub struct RecordedMinion {
    pub eid: EntityId,
}

impl RecordedMinion {
    pub fn is(&self, race: Races) -> bool {
        race == Races::DRAGON
    }
}

impl Recorder {
    pub fn board_fields(self) -> BoardFields {
        BoardFields {
            source: self,
            writes: Vec::new(),
            stats: RecordedPlayer {
                stats: RecordedStats { golden_played: 3 },
            },
        }
    }
}

impl BoardFields {
    pub fn player_ref(&self, side: usize) -> Option<&RecordedPlayer> {
        assert_eq!(side, self.source.side);
        Some(&self.stats)
    }

    pub fn friendly(&self, side: usize) -> [EntityId; 2] {
        assert_eq!(side, self.source.side);
        [self.source.source, self.source.target]
    }

    pub fn friendly_where(
        &self,
        side: usize,
        pred: impl Fn(&RecordedMinion) -> bool,
    ) -> Vec<EntityId> {
        self.friendly(side)
            .into_iter()
            .filter(|&eid| pred(&RecordedMinion { eid }))
            .collect()
    }

    pub fn buff(&mut self, eid: EntityId, attack: i32, health: i32) {
        let label = if eid == self.source.source {
            "source"
        } else {
            assert_eq!(eid, self.source.target);
            "chosen"
        };
        self.writes.push((label, attack, health));
    }

    pub fn finish(self) -> Call {
        let mut result = String::from("board");
        for (label, attack, health) in self.writes {
            result.push_str(&format!(" {label} {attack} {health}"));
        }
        (None, result)
    }
}

pub struct CombatFields {
    side: usize,
    board: [CombatMinion; 3],
    writes: Vec<(&'static str, i32, i32)>,
}

pub struct CombatMinion {
    pub eid: EntityId,
    pub atk: i32,
    pub hp: i32,
    pub pbonus_atk: i32,
    pub counter: i32,
    race: Races,
}

impl CombatMinion {
    pub fn is(&self, race: Races) -> bool {
        self.race == race
    }
}

impl Recorder {
    pub fn combat_fields(self) -> CombatFields {
        let minion = |eid, atk, hp, race| CombatMinion {
            eid,
            atk,
            hp,
            pbonus_atk: 3,
            counter: 4,
            race,
        };
        CombatFields {
            side: self.side,
            board: [
                minion(self.target, 2, 5, Races::ELEMENTAL),
                minion(self.source, 7, 11, Races::ELEMENTAL),
                minion(self.target + 1, 13, 17, Races::BEAST),
            ],
            writes: Vec::new(),
        }
    }
}

impl CombatFields {
    pub fn minion(&self, eid: EntityId) -> Option<&CombatMinion> {
        self.board.iter().find(|minion| minion.eid == eid)
    }

    pub fn neighbors(&self, eid: EntityId) -> [EntityId; 2] {
        assert_eq!(eid, self.board[1].eid);
        [self.board[0].eid, self.board[2].eid]
    }

    pub fn leftmost(&self, side: usize) -> Option<EntityId> {
        assert_eq!(side, self.side);
        Some(self.board[0].eid)
    }

    pub fn rightmost(&self, side: usize) -> Option<EntityId> {
        assert_eq!(side, self.side);
        Some(self.board[2].eid)
    }

    pub fn friendly(&self, side: usize) -> Vec<EntityId> {
        self.friendly_where(side, |_| true)
    }

    pub fn friendly_where(
        &self,
        side: usize,
        predicate: impl Fn(&CombatMinion) -> bool,
    ) -> Vec<EntityId> {
        assert_eq!(side, self.side);
        self.board
            .iter()
            .filter(|m| predicate(m))
            .map(|m| m.eid)
            .collect()
    }

    pub fn buff(&mut self, eid: EntityId, attack: i32, health: i32) {
        let index = self.board.iter().position(|m| m.eid == eid).unwrap();
        let label = ["chosen", "source", "right"][index];
        self.writes.push((label, attack, health));
    }

    pub fn finish(self) -> Call {
        let mut result = String::from("combat");
        for (label, attack, health) in self.writes {
            result.push_str(&format!(" {label} {attack} {health}"));
        }
        (None, result)
    }
}

pub struct ShopStatsFields {
    side: usize,
    player: ShopStatsPlayer,
    buff: Option<(i32, i32, Races)>,
}

#[derive(Default)]
pub struct ShopStatsPlayer {
    pub stats: ShopStatsValues,
}

#[derive(Default, PartialEq, Eq, Debug)]
pub struct ShopStatsValues {
    pub tavern_atk: i32,
    pub tavern_hp: i32,
    pub tavern_elemental_atk: i32,
    pub tavern_elemental_hp: i32,
}

impl Recorder {
    pub fn shop_stats(self) -> ShopStatsFields {
        ShopStatsFields {
            side: self.side,
            player: ShopStatsPlayer::default(),
            buff: None,
        }
    }
}

impl ShopStatsFields {
    pub fn player(&mut self, side: usize) -> Option<&mut ShopStatsPlayer> {
        assert_eq!(self.side, side);
        assert!(self.buff.is_none());
        Some(&mut self.player)
    }

    pub fn spell_extra(&self, side: usize) -> (i32, i32) {
        assert_eq!(self.side, side);
        assert!(self.buff.is_none());
        assert_eq!(self.player.stats, ShopStatsValues::default());
        (5, 9)
    }

    pub fn buff_tavern(&mut self, side: usize, attack: i32, health: i32, race: Races) {
        assert_eq!(self.side, side);
        assert!(self.buff.replace((attack, health, race)).is_none());
    }

    pub fn finish(self) -> Call {
        let (attack, health, race) = self.buff.expect("missing current shop buff");
        let race = if race == Races::ELEMENTAL {
            "elemental"
        } else {
            assert!(race.is_none());
            "any"
        };
        let s = self.player.stats;
        (
            None,
            format!(
                "shop_stats {} {} {} {} {race} {attack} {health}",
                s.tavern_atk, s.tavern_hp, s.tavern_elemental_atk, s.tavern_elemental_hp
            ),
        )
    }
}

pub struct ShopFields {
    source: Recorder,
    pub owner: [Option<usize>; 2],
    pub g: RecordedShops,
    calls: Vec<(u8, u8, Races)>,
    counter: RecordedCounter,
}

pub struct RecordedShops {
    pub players: [RecordedShop; 2],
}

#[derive(Default)]
pub struct RecordedShop {
    pub tier7: bool,
    pub shop: Vec<RecordedSlot>,
}

pub struct RecordedCounter {
    pub counter: i32,
}

pub struct RecordedSlot {
    pub sid: EntityId,
    pub frozen: bool,
    buff: i32,
    pub kiljaeden_bonus: i32,
}

impl Recorder {
    pub fn shop_fields(self) -> ShopFields {
        ShopFields {
            source: self,
            owner: [Some(0), Some(1)],
            g: RecordedShops {
                players: Default::default(),
            },
            calls: Vec::new(),
            counter: RecordedCounter { counter: 3 },
        }
    }
}

impl ShopFields {
    pub fn tier(&self, side: usize) -> u8 {
        assert_eq!(side, self.source.side);
        3
    }

    pub fn card_data(&self, side: usize, card: CardId) -> i32 {
        assert_eq!(side, self.source.side);
        assert_eq!(card, self.source.card);
        i32::from(Races::PIRATE.0)
    }

    pub fn player_ref(&self, side: usize) -> Option<&RecordedShop> {
        assert_eq!(side, self.source.side);
        self.owner[side].map(|p| &self.g.players[p])
    }

    pub fn player(&mut self, side: usize) -> Option<&mut RecordedShop> {
        assert_eq!(side, self.source.side);
        self.owner[side].map(|p| &mut self.g.players[p])
    }

    pub fn minion(&self, eid: EntityId) -> Option<&RecordedCounter> {
        assert_eq!(eid, self.source.source);
        Some(&self.counter)
    }

    pub fn add_shop_minion(
        &mut self,
        side: usize,
        min: u8,
        max: u8,
        race: Races,
    ) -> Option<EntityId> {
        assert_eq!(side, self.source.side);
        self.calls.push((min, max, race));
        let sid = self.calls.len() as EntityId;
        self.player(side)?.shop.push(RecordedSlot {
            sid,
            frozen: false,
            buff: 0,
            kiljaeden_bonus: 0,
        });
        Some(sid)
    }

    pub fn buff(&mut self, sid: EntityId, attack: i32, health: i32) {
        assert_eq!(attack, health);
        let slot = self
            .player(self.source.side)
            .unwrap()
            .shop
            .iter_mut()
            .find(|slot| slot.sid == sid)
            .unwrap();
        assert_eq!(slot.buff, 0);
        slot.buff = attack;
    }

    pub fn finish(self) -> Call {
        let shop = &self.player_ref(self.source.side).unwrap().shop;
        assert_eq!(self.calls.len(), shop.len());
        let mut output = String::from("shop_minion");
        for (&(min, max, race), slot) in self.calls.iter().zip(shop) {
            let race = match race {
                Races::NONE => "any",
                Races::PIRATE => "pirate",
                Races::DRAGON => "dragon",
                Races::ELEMENTAL => "elemental",
                Races::DEMON => "demon",
                _ => panic!("unexpected shop race"),
            };
            output.push_str(&format!(
                " {min} {max} {race} {} {} {}",
                u8::from(slot.frozen),
                slot.buff,
                slot.kiljaeden_bonus
            ));
        }
        (None, output)
    }
}

pub struct RaceFields {
    owner: Recorder,
    buff: Option<(i32, i32)>,
    keyword: Option<&'static str>,
}

impl Recorder {
    pub fn race_fields(self) -> RaceFields {
        RaceFields {
            owner: self,
            buff: None,
            keyword: None,
        }
    }
}

pub struct RaceTarget(Races);

impl RaceTarget {
    pub fn is(&self, race: Races) -> bool {
        self.0.0 & race.0 != 0
    }
}

impl RaceFields {
    pub fn buff(&mut self, target: EntityId, attack: i32, health: i32) {
        assert_eq!(target, self.owner.target);
        assert!(self.buff.replace((attack, health)).is_none());
    }

    pub fn find_any(&self, target: EntityId) -> Option<RaceTarget> {
        assert_eq!(target, self.owner.target);
        assert!(self.buff.is_some());
        self.owner.race_target.map(RaceTarget)
    }

    pub fn finish(self) -> Call {
        let (attack, health) = self.buff.expect("prior stat buff");
        let mut observed = format!("chosen {attack} {health}");
        if let Some(keyword) = self.keyword {
            observed.push_str(&format!(" then naga {keyword}"));
        }
        (None, observed)
    }
}

pub fn race_sc_buff(c: &mut RaceFields, me: Me, target: EntityId, a: i32, h: i32, kw: Kw) {
    assert_eq!(
        (me.side, me.card, me.eid, target),
        (c.owner.side, c.owner.card, c.owner.source, c.owner.target)
    );
    assert_eq!((a, h), (0, 0));
    let keyword = if kw == Kw::REBORN {
        "reborn"
    } else {
        assert!(kw == Kw::WINDFURY);
        "windfury"
    };
    assert!(c.keyword.replace(keyword).is_none());
}

pub type Probe = fn(Recorder, Me, EntityId) -> Call;
pub type Call = (Option<Vec<&'static str>>, String);

pub struct CardDataFields {
    side: usize,
    card: CardId,
    before: i32,
    after: Option<i32>,
}

impl CardDataFields {
    pub fn card_data(&self, side: usize, card: CardId) -> i32 {
        assert_eq!((side, card), (self.side, self.card));
        assert!(self.after.is_none());
        self.before
    }

    pub fn set_card_data(&mut self, side: usize, card: CardId, value: i32) {
        assert_eq!((side, card), (self.side, self.card));
        assert!(self.after.replace(value).is_none());
    }
}

impl Recorder {
    pub fn record_card_data(self, callback: impl Fn(&mut CardDataFields)) -> Call {
        let mut observation = String::from("card_data");
        for before in [-2, 0, 1, 7, 257, 1_500_000_000] {
            let mut fields = CardDataFields {
                side: self.side,
                card: self.card,
                before,
                after: None,
            };
            callback(&mut fields);
            observation.push_str(&format!(" {before} {}", fields.after.unwrap()));
        }
        (None, observation)
    }
}

// The old callbacks read optional links from the source. Use distinct
// sentinels so a reward and a temporary spell cannot be interchanged.
pub struct LinkCatalog {
    source: CardId,
    pub reward_card: Option<CardId>,
    pub spellcraft: Option<CardId>,
}
impl LinkCatalog {
    pub fn get(&self, card: CardId) -> &Self {
        assert_eq!(card, self.source);
        self
    }
}
pub struct LinkProbe {
    pub combat: bool,
    side: usize,
    output: Option<&'static str>,
}
impl LinkProbe {
    pub fn give_card(&mut self, side: usize, x: CardId) {
        assert_eq!((side, x), (self.side, CardId(1)));
        assert!(self.output.replace("hand").is_none());
    }
    pub fn give_temp_spell(&mut self, side: usize, x: CardId, source: EntityId) {
        assert_eq!((side, x, source), (self.side, CardId(2), 0));
        assert!(self.output.replace("temp").is_none());
    }
}
pub fn record_link(me: Me, f: impl Fn(&mut LinkProbe, &LinkCatalog)) -> Call {
    let mut writes = String::from("grant");
    for present in [false, true] {
        let catalog = LinkCatalog {
            source: me.card,
            reward_card: present.then_some(CardId(1)),
            spellcraft: present.then_some(CardId(2)),
        };
        for combat in [false, true] {
            let mut probe = LinkProbe {
                combat,
                side: me.side,
                output: None,
            };
            f(&mut probe, &catalog);
            if present {
                writes.push(' ');
                writes.push_str(probe.output.unwrap_or("skip"));
            } else {
                assert!(probe.output.is_none());
            }
        }
    }
    (None, writes)
}

pub struct TargetSteps {
    target: EntityId,
    steps: Vec<String>,
}

impl TargetSteps {
    pub fn new(owner: Recorder) -> Self {
        Self {
            target: owner.target,
            steps: Vec::new(),
        }
    }

    pub fn buff(&mut self, target: EntityId, attack: i32, health: i32) {
        assert_eq!(self.target, target);
        self.steps.push(format!("buff_{attack}_{health}"));
    }

    pub fn give_kw(&mut self, target: EntityId, keyword: Kw) {
        assert_eq!(self.target, target);
        self.steps.push(
            match keyword {
                Kw::TAUNT => "taunt",
                Kw::DIVINE_SHIELD => "divine_shield",
                Kw::WINDFURY => "windfury",
                Kw::REBORN => "reborn",
                _ => panic!("unsupported target keyword"),
            }
            .to_string(),
        );
    }

    pub fn finish(self) -> Call {
        (None, format!("target stages {}", self.steps.join(" ")))
    }
}

pub struct TargetEdits {
    target: EntityId,
    side: usize,
    minion: Option<EditableTarget>,
    operations: Vec<String>,
}

pub struct EditableTarget {
    taunt: bool,
    mutation: Option<&'static str>,
}

impl EditableTarget {
    pub fn has(&self, keyword: Kw) -> bool {
        assert_eq!(keyword, Kw::TAUNT);
        self.taunt
    }

    pub fn remove(&mut self, keyword: Kw) {
        assert_eq!(keyword, Kw::TAUNT);
        assert!(self.taunt);
        self.taunt = false;
        self.mutation = Some("remove_taunt");
    }
}

pub fn record_target_golden(minion: &mut EditableTarget) {
    minion.mutation = Some("golden");
}

impl TargetEdits {
    pub fn find_any(&self, target: EntityId) -> Option<&EditableTarget> {
        assert_eq!(target, self.target);
        self.minion.as_ref()
    }

    pub fn find_any_mut(&mut self, target: EntityId) -> Option<&mut EditableTarget> {
        assert_eq!(target, self.target);
        self.minion.as_mut()
    }

    pub fn minion_mut(&mut self, target: EntityId) -> Option<&mut EditableTarget> {
        self.find_any_mut(target)
    }

    pub fn give_kw(&mut self, target: EntityId, keyword: Kw) {
        assert_eq!(target, self.target);
        assert_eq!(keyword, Kw::TAUNT);
        self.operations.push("give_taunt".into());
    }

    pub fn observe_form(&self, target: EntityId) -> EntityId {
        assert_eq!(target, self.target);
        assert!(self.minion.as_ref().is_some_and(|m| m.taunt));
        target
    }

    pub fn finish_change(&mut self, target: EntityId, operation: tavern_core::effect::LifeOp) {
        assert_eq!(target, self.target);
        assert_eq!(operation, tavern_core::effect::LifeOp::StripKeywords);
        let mutation = self.minion.as_mut().and_then(|m| m.mutation.take());
        assert_eq!(mutation, Some("remove_taunt"));
        self.operations
            .extend(["remove_taunt".into(), "strip_keywords".into()]);
    }
}

pub fn toggle_spell_buff(c: &mut TargetEdits, me: Me, target: EntityId, a: i32, h: i32) {
    assert_eq!((me.side, target), (c.side, c.target));
    c.operations.push(format!("buff_{a}_{h}"));
}

impl Recorder {
    pub fn target_edits(self, execute: impl Fn(&mut TargetEdits)) -> Call {
        let mut cases = Vec::new();
        for taunt in [Some(false), Some(true), None] {
            let mut edits = TargetEdits {
                target: self.target,
                side: self.side,
                minion: taunt.map(|taunt| EditableTarget {
                    taunt,
                    mutation: None,
                }),
                operations: Vec::new(),
            };
            execute(&mut edits);
            if let Some(operation) = edits.minion.and_then(|m| m.mutation) {
                edits.operations.push(operation.into());
            }
            if edits.operations.is_empty() {
                edits.operations.push("none".into());
            }
            cases.push(edits.operations.join(" "));
        }
        (None, format!("edit {}", cases.join(" / ")))
    }

    pub fn spell_extra(&self, side: usize) -> (i32, i32) {
        assert_eq!(side, self.side);
        (3, 7)
    }

    pub fn set_stats(self, target: EntityId, attack: i32, health: i32) -> Call {
        assert_eq!(target, self.target);
        (None, format!("set chosen {attack} {health}"))
    }

    pub fn trigger_deathrattles(self, side: usize, target: EntityId) -> Call {
        assert_eq!((side, target), (self.side, self.target));
        (None, "deathrattle chosen".into())
    }
}

pub struct OrderedBuff {
    owner: Recorder,
    stats: Option<(i32, i32)>,
    taunt: bool,
}
impl OrderedBuff {
    pub fn new(owner: Recorder) -> Self {
        Self {
            owner,
            stats: None,
            taunt: false,
        }
    }
    pub fn give_kw(&mut self, target: EntityId, kw: Kw) {
        assert_eq!(self.owner.target, target);
        assert!(self.stats.is_some() && !self.taunt && kw == Kw::TAUNT);
        self.taunt = true;
    }
    pub fn finish(self) -> Call {
        let (attack, health) = self.stats.unwrap();
        assert!(self.taunt);
        (None, format!("chosen {attack} {health} then taunt"))
    }
}
pub fn ordered_buff(c: &mut OrderedBuff, me: Me, target: EntityId, a: i32, h: i32) {
    assert_eq!(
        (me.side, me.card, me.eid, target),
        (c.owner.side, c.owner.card, c.owner.source, c.owner.target)
    );
    assert!(c.stats.replace((a, h)).is_none());
}

pub struct Summons {
    side: usize,
    pub boards: [Vec<&'static str>; 2],
}
pub struct PendingSummon {
    key: &'static str,
    taunt: bool,
}
impl PendingSummon {
    pub fn give(&mut self, kw: Kw) {
        assert!(!self.taunt && kw == Kw::TAUNT);
        self.taunt = true;
    }
}
impl Summons {
    pub fn new(side: usize) -> Self {
        Self {
            side,
            boards: Default::default(),
        }
    }
    pub fn new_minion(&mut self, side: usize, key: &'static str) -> PendingSummon {
        assert_eq!(side, self.side);
        PendingSummon { key, taunt: false }
    }
    pub fn summon(&mut self, side: usize, pos: usize, b: PendingSummon) {
        assert_eq!((side, pos), (self.side, self.boards[self.side].len()));
        assert!(b.taunt);
        self.boards[side].push(b.key);
    }
    pub fn finish(self) -> Call {
        let keys = &self.boards[self.side];
        assert!(!keys.is_empty() && keys.iter().all(|k| *k == keys[0]));
        (Some(vec![keys[0]]), format!("append {} taunt", keys.len()))
    }
}

// Run the old assignment with an ID outside the byte-valued counter range.
pub struct Creation {
    pub golden: bool,
    pub counter: i32,
    pub eid: EntityId,
    pub races: crate::types::Races,
    pub atk: i32,
    pub shield_max: u8,
    pub shield_hits: u8,
    keyword: Kw,
}

impl Creation {
    pub fn new(me: Me) -> Self {
        Self {
            golden: me.golden,
            counter: -1,
            eid: me.eid,
            races: crate::types::Races::NONE,
            atk: 0,
            shield_max: 0,
            shield_hits: 0,
            keyword: Kw::NONE,
        }
    }
    pub fn finish(self) -> Call {
        use crate::types::Races;
        assert!(self.eid > 255);
        let write = if self.races == Races::ALL {
            assert_eq!(self.counter, -1);
            "tribes all".to_string()
        } else {
            assert!(self.races == Races::NONE);
            if self.counter == self.eid as i32 {
                "sourcecounter id".to_string()
            } else {
                assert!((1..=255).contains(&self.counter));
                format!("sourcecounter {}", self.counter)
            }
        };
        (None, write)
    }

    pub fn give(&mut self, keyword: Kw) {
        assert!(keyword == Kw::DIVINE_SHIELD);
        assert!(self.keyword == Kw::NONE);
        self.keyword = keyword;
    }
}

pub fn record_attack_shield(me: Me, threshold: i32, effect: impl Fn(&mut Creation)) -> Call {
    let outcomes = [threshold - 1, threshold, threshold + 1].map(|atk| {
        let mut m = Creation::new(me);
        m.atk = atk;
        effect(&mut m);
        if m.keyword == Kw::NONE && m.counter == -1 {
            "keep".to_owned()
        } else {
            assert!(m.keyword == Kw::DIVINE_SHIELD);
            format!("counter {} shield", m.counter)
        }
    });
    (None, format!("attack {threshold} {}", outcomes.join(" / ")))
}

pub fn record_shield_hits(me: Me, effect: impl FnOnce(&mut Creation)) -> Call {
    let mut m = Creation::new(me);
    effect(&mut m);
    assert!(m.shield_max > 0);
    (
        None,
        format!("shield hits {} of {}", m.shield_hits, m.shield_max),
    )
}

pub fn record_golden_creation(me: Me, effect: impl FnOnce(&mut crate::state::Minion)) -> Call {
    let card = super::golden_creation_card(me.golden);
    let mut m = crate::state::Minion::new(me.eid, card);
    m.triple_reward = true;
    effect(&mut m);
    assert!(m.golden && !m.triple_reward);
    let form = if m.card == card {
        "retained"
    } else {
        "upgraded"
    };
    (None, format!("golden {form} no reward"))
}

// A minimal write target for the original guard bodies. Deliberately keep
// source, player and ordered board writes independent of the row parser.
pub struct Fields {
    owner: Recorder,
    pub counter: i32,
    pub free_refreshes: i32,
    pub stats: Bonus,
    targets: Vec<(EntityId, i32, i32)>,
}

#[derive(Default)]
pub struct Bonus {
    pub spell_atk: i32,
    pub spell_hp: i32,
}

impl Fields {
    pub fn minion_mut(&mut self, eid: EntityId) -> Option<&mut Self> {
        assert_eq!(eid, self.owner.source);
        Some(self)
    }
    pub fn player(&mut self, side: usize) -> Option<&mut Self> {
        assert_eq!(side, self.owner.side);
        Some(self)
    }
    pub fn leftmost(&self, side: usize) -> Option<EntityId> {
        assert_eq!(side, self.owner.side);
        Some(self.owner.source)
    }
    pub fn rightmost(&self, side: usize) -> Option<EntityId> {
        assert_eq!(side, self.owner.side);
        Some(self.owner.target)
    }
    pub fn friendly(&self, side: usize) -> [EntityId; 2] {
        assert_eq!(side, self.owner.side);
        [self.owner.source, self.owner.target]
    }
    pub fn buff(&mut self, id: EntityId, attack: i32, health: i32) {
        self.targets.push((id, attack, health));
    }
    pub fn finish(self) -> Call {
        let mut writes = Vec::new();
        if self.counter != -1 {
            writes.push(format!("sourcecounter {}", self.counter));
        }
        if self.free_refreshes != 0 {
            writes.push(format!("free {}", self.free_refreshes));
        }
        if (self.stats.spell_atk, self.stats.spell_hp) != (0, 0) {
            writes.push(format!(
                "boost {} {}",
                self.stats.spell_atk, self.stats.spell_hp
            ));
        }
        if let Some(&(_, a, h)) = self.targets.first() {
            let ids: Vec<_> = self
                .targets
                .iter()
                .map(|&(id, x, y)| {
                    assert_eq!((x, y), (a, h));
                    id
                })
                .collect();
            let destination = if ids == [self.owner.source] {
                "first"
            } else if ids == [self.owner.target] {
                "last"
            } else {
                assert_eq!(ids, [self.owner.source, self.owner.target]);
                "friends"
            };
            writes.push(format!("{destination} {a} {h}"));
        }
        assert_eq!(writes.len(), 1);
        (None, writes.pop().unwrap())
    }
}

pub struct OfferCandidate {
    pub tier: u8,
    pub races: crate::types::Races,
}

fn tier_mask(races: crate::types::Races, f: &impl Fn(&OfferCandidate) -> bool) -> u16 {
    (0..=7)
        .filter(|&tier| f(&OfferCandidate { tier, races }))
        .fold(0, |bits, tier| bits | (1 << tier))
}

/// Observe each predicate over anonymous candidates and its following grant.
pub struct MinionDraws {
    owner: Recorder,
    observations: String,
    pending: bool,
}

impl Recorder {
    pub fn minion_draws(self) -> MinionDraws {
        MinionDraws {
            owner: self,
            observations: String::new(),
            pending: false,
        }
    }
}

impl MinionDraws {
    pub fn tier(&self, side: usize) -> u8 {
        assert_eq!(side, self.owner.side);
        4
    }

    pub fn random_minion(&mut self, f: impl Fn(&OfferCandidate) -> bool) -> Option<()> {
        assert!(!self.pending);
        self.pending = true;
        self.observations.push_str("draw");
        for race in [
            Races::NONE,
            Races::BEAST,
            Races::DEMON,
            Races::MECH,
            Races::ALL,
        ] {
            self.observations
                .push_str(&format!("_{}", tier_mask(race, &f)));
        }
        Some(())
    }

    pub fn give_card(&mut self, side: usize, _: ()) {
        assert_eq!(side, self.owner.side);
        assert!(self.pending);
        self.pending = false;
        self.observations.push_str(" give ");
    }

    pub fn finish(self) -> Call {
        assert!(!self.pending);
        (None, self.observations.trim_end().to_string())
    }
}

pub fn get_choose_one(c: Recorder, side: usize, count: usize) -> Call {
    assert_eq!(side, c.side);
    (None, format!("choose_one {count}"))
}

pub struct SpellCandidate {
    pub tier: u8,
    pub cost: i32,
}

/// Capture the original filter across tiers for each anonymous spell cost.
pub struct SpellDraws {
    owner: Recorder,
    observations: String,
    pending: bool,
}

impl Recorder {
    pub fn spell_draws(self) -> SpellDraws {
        SpellDraws {
            owner: self,
            observations: String::new(),
            pending: false,
        }
    }
}

impl SpellDraws {
    pub fn tier(&self, side: usize) -> u8 {
        assert_eq!(side, self.owner.side);
        4
    }

    pub fn random_spell(&mut self, filter: impl Fn(&SpellCandidate) -> bool) -> Option<()> {
        assert!(!self.pending);
        self.pending = true;
        self.observations.push_str("spell");
        for cost in [-1, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] {
            let mask = (0..=7)
                .filter(|&tier| filter(&SpellCandidate { tier, cost }))
                .fold(0u16, |bits, tier| bits | (1 << tier));
            self.observations.push_str(&format!("_{mask}"));
        }
        Some(())
    }

    pub fn give_card(&mut self, side: usize, _: ()) {
        assert_eq!(side, self.owner.side);
        assert!(self.pending);
        self.pending = false;
        self.observations.push_str(" give ");
    }

    pub fn finish(self) -> Call {
        assert!(!self.pending);
        (None, self.observations.trim_end().to_owned())
    }
}

pub struct SpellOffers {
    owner: Recorder,
    observations: String,
}

pub struct MinionOffers {
    owner: Recorder,
    observation: Option<Call>,
}

impl MinionOffers {
    pub fn tier(&self, side: usize) -> u8 {
        self.owner.tier(side)
    }

    pub fn discover_minion(
        &mut self,
        side: usize,
        source: CardId,
        count: usize,
        f: impl Fn(&OfferCandidate) -> bool,
    ) {
        assert!(self.observation.is_none());
        self.observation = Some(self.owner.discover_minion(side, source, count, f));
    }

    pub fn finish(self) -> Call {
        self.observation.expect("single minion offer")
    }
}

pub struct PowerOffers {
    owner: Recorder,
    player: OfferPlayer,
    observations: Vec<String>,
}

pub struct OfferPlayer {
    pub powers: [OfferPower; 2],
}

pub struct OfferPower {
    pub card: CardId,
}

impl PowerOffers {
    pub fn player_ref(&self, side: usize) -> Option<&OfferPlayer> {
        assert_eq!(side, self.owner.side);
        Some(&self.player)
    }

    pub fn offer_hero_powers(
        &mut self,
        side: usize,
        count: usize,
        slot: usize,
        excluded: &[CardId],
    ) -> Vec<CardId> {
        assert_eq!(side, self.owner.side);
        assert!(excluded.is_empty());
        self.observations.push(format!("powers {count} {slot}"));
        Vec::new()
    }

    pub fn gain_gold(&mut self, side: usize, count: i32) {
        assert_eq!(side, self.owner.side);
        self.observations.push(format!("now {count}"));
    }

    pub fn finish(self) -> Call {
        (None, self.observations.join(" "))
    }
}

impl SpellOffers {
    pub fn tier(&self, side: usize) -> u8 {
        assert_eq!(side, self.owner.side);
        4
    }

    pub fn discover_spell(
        &mut self,
        side: usize,
        source: CardId,
        n: usize,
        f: impl Fn(&OfferCandidate) -> bool,
    ) {
        assert_eq!((side, source), (self.owner.side, self.owner.card));
        let mask = tier_mask(crate::types::Races::NONE, &f);
        self.observations.push_str(&format!(" {n} {mask}"));
    }

    pub fn finish(self) -> Call {
        (None, self.observations)
    }
}

// Execute the original expressions against a nonzero counter. Observe the
// lookup as well as its delta, or the threshold and the grant on a due tick.
pub struct CounterFields {
    owner: Recorder,
    pub counter: i32,
    lookup: Option<&'static str>,
    every: Option<i32>,
    grant: Option<(&'static str, usize)>,
}

impl CounterFields {
    pub fn minion_mut(&mut self, eid: EntityId) -> Option<&mut Self> {
        assert_eq!(eid, self.owner.source);
        self.lookup = Some("board");
        Some(self)
    }

    pub fn find_any_mut(&mut self, eid: EntityId) -> Option<&mut Self> {
        assert_eq!(eid, self.owner.source);
        self.lookup = Some("any");
        Some(self)
    }

    pub fn tick_counter(&mut self, side: usize, card: CardId, every: i32) -> bool {
        assert_eq!((side, card), (self.owner.side, self.owner.card));
        assert!(self.every.replace(every).is_none());
        true
    }

    pub fn finish(self) -> Call {
        match (self.lookup, self.every, self.grant) {
            (Some(scope), None, None) => (None, format!("increment {scope} {}", self.counter - 43)),
            (None, Some(every), Some((item, count))) => {
                (Some(vec![item]), format!("tick {every} hand {count}"))
            }
            _ => panic!("incomplete counter observation"),
        }
    }
}

pub fn counter_give(c: &mut CounterFields, side: usize, key: &'static str, count: usize) {
    assert_eq!(side, c.owner.side);
    assert!(c.grant.replace((key, count)).is_none());
}

// Compile the checked original helper body against an observable player field.
pub struct PowerFields {
    recorder: Recorder,
    pub counter: i32,
    pub memory: Vec<CardId>,
}

impl PowerFields {
    pub fn power_mut(&mut self, side: usize, card: CardId) -> Option<&mut Self> {
        assert_eq!(side, self.recorder.side);
        assert_eq!(card, self.recorder.card);
        Some(self)
    }

    pub fn finish(self) -> Call {
        let recorded = if self.memory.is_empty() {
            assert_eq!(self.counter, -43);
            "power_memory_clear".to_string()
        } else if self.counter == self.recorder.target as i32 {
            "power_counter target".to_string()
        } else if self.counter > -43 && self.counter < 0 {
            format!("power_counter_add {}", self.counter + 43)
        } else {
            assert!((0..=255).contains(&self.counter));
            format!("power_counter_set {}", self.counter)
        };
        (None, recorded)
    }
}

impl Recorder {
    pub fn power_fields(self) -> PowerFields {
        PowerFields {
            counter: -43,
            memory: vec![self.card],
            recorder: self,
        }
    }
}

pub struct NextPowerFields {
    recorder: Recorder,
    player: RecordedPowerPlayer,
    replacement: Option<&'static str>,
}

pub struct RecordedPowerPlayer {
    pub powers: [RecordedPower; 2],
}

pub struct RecordedPower {
    pub card: CardId,
}

impl NextPowerFields {
    pub fn player_ref(&self, side: usize) -> Option<&RecordedPowerPlayer> {
        assert_eq!(side, self.recorder.side);
        Some(&self.player)
    }

    pub fn set_hero_power(&mut self, side: usize, slot: usize, card: &'static str) {
        assert_eq!(side, self.recorder.side);
        assert_eq!(slot, 1);
        assert!(self.replacement.replace(card).is_none());
    }

    pub fn finish(self) -> Call {
        (
            Some(vec![self.replacement.unwrap()]),
            "next_power source_slot".into(),
        )
    }
}

impl Recorder {
    pub fn next_power_fields(self) -> NextPowerFields {
        NextPowerFields {
            player: RecordedPowerPlayer {
                powers: [
                    RecordedPower {
                        card: CardId(self.card.0.wrapping_add(1)),
                    },
                    RecordedPower { card: self.card },
                ],
            },
            recorder: self,
            replacement: None,
        }
    }
}

pub struct DiscountFields {
    side: usize,
    pub upgrade_cost: i32,
}

impl DiscountFields {
    pub fn player(&mut self, side: usize) -> Option<&mut Self> {
        assert_eq!(side, self.side);
        Some(self)
    }

    pub fn finish(self) -> Call {
        let n = 256 - self.upgrade_cost;
        (None, format!("discount {n}"))
    }
}

impl Recorder {
    pub fn discount_fields(self) -> DiscountFields {
        DiscountFields {
            side: self.side,
            upgrade_cost: 256,
        }
    }

    pub fn tier(&self, side: usize) -> u8 {
        assert_eq!(side, self.side);
        5
    }

    pub fn spell_form_lookup(&self) -> impl Fn(Me) -> i32 + use<> {
        let card = self.card;
        let multiplier = self.spell_form;
        move |me| {
            assert_eq!(me.card, card);
            multiplier
        }
    }
    pub fn spell_offers(self) -> SpellOffers {
        SpellOffers {
            owner: self,
            observations: "spells".to_owned(),
        }
    }

    pub fn power_offers(self) -> PowerOffers {
        let powers = [
            OfferPower {
                card: CardId(self.card.0 ^ 1),
            },
            OfferPower { card: self.card },
        ];
        PowerOffers {
            owner: self,
            player: OfferPlayer { powers },
            observations: Vec::new(),
        }
    }

    pub fn minion_offers(self) -> MinionOffers {
        MinionOffers {
            owner: self,
            observation: None,
        }
    }

    pub fn discover_minion(
        &self,
        side: usize,
        source: CardId,
        n: usize,
        f: impl Fn(&OfferCandidate) -> bool,
    ) -> Call {
        use crate::types::Races;
        assert_eq!((side, source), (self.side, self.card));
        let plain = tier_mask(Races::NONE, &f);
        let tribal = tier_mask(Races::BEAST, &f);
        (None, format!("minions {n} {plain} {tribal}"))
    }

    pub fn discover_tier7(self, side: usize, source: CardId, n: usize) -> Call {
        assert_eq!((side, source), (self.side, self.card));
        (None, format!("sevens {n}"))
    }

    pub fn offer_quests(self, side: usize, n: usize) -> Call {
        assert_eq!(side, self.side);
        (None, format!("quests {n}"))
    }

    pub fn offer_hero_powers(
        self,
        side: usize,
        n: usize,
        slot: usize,
        excluded: &[CardId],
    ) -> Call {
        assert_eq!(side, self.side);
        assert!(excluded.is_empty());
        (None, format!("powers {n} {slot}"))
    }

    pub fn counters(self) -> CounterFields {
        CounterFields {
            owner: self,
            counter: 43,
            lookup: None,
            every: None,
            grant: None,
        }
    }

    pub fn track(self) -> Fields {
        Fields {
            owner: self,
            counter: -1,
            free_refreshes: 0,
            stats: Bonus::default(),
            targets: Vec::new(),
        }
    }
    pub fn add_turn_data(self, side: usize, card: CardId, n: i32) -> Call {
        assert_eq!((side, card), (self.side, self.card));
        (None, format!("turnadd {n}"))
    }
    pub fn give_kw(self, eid: EntityId, kw: Kw) -> Call {
        assert!(kw == Kw::DIVINE_SHIELD);
        let kind = if eid == self.source {
            "source"
        } else {
            assert_eq!(eid, self.target);
            "chosen"
        };
        (None, format!("shield {kind}"))
    }
    pub fn add_fodder(self, side: usize, n: u8, refreshes: usize) -> Call {
        assert_eq!(side, self.side);
        (None, format!("fodder {n} {refreshes}"))
    }
    pub fn buff_perm(self, side: usize, eid: EntityId, a: i32, h: i32) -> Call {
        assert_eq!((side, eid), (self.side, self.source));
        (None, format!("permanent {a} {h}"))
    }
    pub fn add_player_effect(self, side: usize, card: CardId, stacks: i32) -> Call {
        assert_eq!((side, card), (self.side, self.card));
        (None, format!("stacks {stacks}"))
    }

    pub fn set_card_data(self, side: usize, card: CardId, value: i32) -> Call {
        assert_eq!((side, card), (self.side, self.card));
        (None, format!("counter {value}"))
    }

    pub fn give_temp_spell(self, side: usize, key: &'static str, source: EntityId) -> Call {
        assert_eq!((side, source), (self.side, 0));
        (Some(vec![key]), "temporary 1".into())
    }

    pub fn gain_gold(self, side: usize, n: i32) -> Call {
        assert_eq!(side, self.side);
        (None, format!("now {n}"))
    }

    pub fn gold_next_turn(self, side: usize, n: i32) -> Call {
        assert_eq!(side, self.side);
        (None, format!("next {n}"))
    }

    pub fn add_max_gold(self, side: usize, n: i32) -> Call {
        assert_eq!(side, self.side);
        (None, format!("capacity {n}"))
    }

    pub fn buff(self, eid: EntityId, attack: i32, health: i32) -> Call {
        if eid == self.target {
            return (None, format!("raw {attack} {health}"));
        }
        assert_eq!(eid, self.source);
        (None, format!("source {attack} {health}"))
    }
}

pub fn discover_timewarp(c: Recorder, me: Me, tier: u8) -> Call {
    assert_eq!((me.side, me.card), (c.side, c.card));
    (None, format!("timewarp {tier}"))
}

pub fn eclipse_offer(c: Recorder, me: Me, kind: CardKind) -> Call {
    assert_eq!((me.side, me.card), (c.side, c.card));
    let kind = match kind {
        CardKind::TrinketLesser => "lesser",
        CardKind::TrinketGreater => "greater",
        _ => unreachable!("invalid Eclipse offer kind"),
    };
    (None, format!("eclipse {kind}"))
}

pub struct HandCopy {
    owner: Recorder,
    interval: Option<u32>,
    call: Option<String>,
}

impl Recorder {
    pub fn copy_fields(self) -> HandCopy {
        HandCopy {
            owner: self,
            interval: None,
            call: None,
        }
    }
}

impl HandCopy {
    fn write(&mut self, side: usize, call: String) {
        assert_eq!(side, self.owner.side);
        assert!(self.call.replace(call).is_none());
    }

    pub fn give_copy_of_hand(&mut self, side: usize, eid: EntityId) {
        assert_eq!(eid, self.owner.source);
        self.write(side, "copy hand source".into());
    }

    pub fn minion_turn_cycle(&mut self, eid: EntityId, n: u32) -> bool {
        assert_eq!(eid, self.owner.source);
        assert!(self.interval.replace(n).is_none());
        true
    }

    pub fn finish(self) -> Call {
        (
            None,
            self.call.expect("copy callback observed no hand operation"),
        )
    }
}

pub fn give_last_tavern_spell(c: &mut HandCopy, side: usize, n: i32) {
    c.write(side, format!("last spell {n}"));
}

pub fn lockbox_or_hasten(c: &mut HandCopy, side: usize, sooner: i32) {
    c.write(side, format!("lockbox {sooner}"));
}

pub fn copy_left_most_hand_card(c: &mut HandCopy, side: usize) {
    let turns = c.interval.take().expect("missing copy cycle");
    c.write(side, format!("copy left {turns}"));
}

pub fn fodder(c: Recorder, me: Me, refreshes: usize) -> Call {
    c.add_fodder(me.side, me.g() as u8, refreshes)
}

pub fn start_with(c: Recorder, side: usize, key: &'static str) -> Call {
    assert_eq!(side, c.side);
    (Some(vec![key]), "append 1".into())
}

pub fn cast_each_turn(c: Recorder, me: Me, key: &'static str) -> Call {
    assert_eq!((me.side, me.card), (c.side, c.card));
    (Some(vec![key]), "recurring 1".into())
}

pub fn all_friendly(c: Recorder, me: Me, a: i32, h: i32, times: u32) -> Call {
    assert_eq!((me.side, me.eid), (c.side, c.source));
    (None, format!("repeat {times} {a} {h}"))
}

pub fn random_friendly_n(c: Recorder, me: Me, count: usize, a: i32, h: i32) -> Call {
    assert_eq!((me.side, me.eid), (c.side, c.source));
    (None, format!("sample {count} {a} {h}"))
}

pub fn give_n(c: Recorder, side: usize, key: &'static str, count: usize) -> Call {
    assert_eq!(side, c.side);
    (Some(vec![key]), format!("hand {count}"))
}

// Retain the key before the provider converts it to its numeric identifier.
pub fn cid(key: &'static str) -> &'static str {
    key
}

pub fn give_all(c: Recorder, side: usize, keys: &[&'static str]) -> Call {
    assert_eq!(side, c.side);
    (Some(keys.to_vec()), format!("bundle {}", keys.len()))
}

pub fn give_random_of(c: Recorder, side: usize, pool: &[&'static str], n: i32) -> Call {
    assert_eq!(side, c.side);
    (Some(pool.to_vec()), format!("random {n}"))
}

pub fn summon_n(c: Recorder, me: Me, key: &'static str, count: usize, golden: bool) -> Call {
    assert_eq!((me.side, me.eid), (c.side, c.source));
    (
        Some(vec![key]),
        format!("board {count} {}", u8::from(golden)),
    )
}

pub fn spell_buff(c: Recorder, me: Me, target: EntityId, attack: i32, health: i32) -> Call {
    assert_eq!((me.side, me.eid, target), (c.side, c.source, c.target));
    (None, format!("chosen {attack} {health}"))
}

pub fn sc_buff(c: Recorder, me: Me, target: EntityId, attack: i32, health: i32, kw: Kw) -> Call {
    assert_eq!(
        (me.side, me.card, me.eid, target),
        (c.side, c.card, c.source, c.target)
    );
    let tag = if kw == Kw::NONE {
        "none"
    } else if kw == Kw::TAUNT {
        "taunt"
    } else if kw == Kw::STEALTH {
        "stealth"
    } else {
        assert!(kw == Kw::DIVINE_SHIELD);
        "shield"
    };
    (None, format!("craft {attack} {health} {tag}"))
}

pub fn tavern_this_game(c: Recorder, side: usize, attack: i32, health: i32) -> Call {
    assert_eq!(side, c.side);
    (None, format!("tavern {attack} {health}"))
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub struct RecordedPlayerStats {
    pub undead_atk: i32,
    pub beetle_atk: i32,
    pub beetle_hp: i32,
}

pub struct PlayerStatFields<'a> {
    recorder: &'a Recorder,
    pub combat: bool,
    stats: RecordedPlayerStats,
    bumped: bool,
    summon: Option<(&'static str, usize, bool)>,
}

impl PlayerStatFields<'_> {
    pub fn bump_player_stat(&mut self, side: usize, update: impl FnOnce(&mut RecordedPlayerStats)) {
        assert_eq!(side, self.recorder.side);
        assert!(!self.bumped && self.summon.is_none());
        update(&mut self.stats);
        self.bumped = true;
    }
}

pub fn summon_n_recorded(
    c: &mut PlayerStatFields,
    me: Me,
    item: &'static str,
    count: usize,
    golden: bool,
) {
    assert_eq!((me.side, me.eid), (c.recorder.side, c.recorder.source));
    assert!(c.bumped && c.summon.replace((item, count, golden)).is_none());
}

impl Recorder {
    pub fn record_player_stats(self, run: impl Fn(&mut PlayerStatFields)) -> Call {
        let before = RecordedPlayerStats {
            undead_atk: 7,
            beetle_atk: 13,
            beetle_hp: 5,
        };
        let [recruit, combat] = [false, true].map(|combat| {
            let mut fields = PlayerStatFields {
                recorder: &self,
                combat,
                stats: before,
                bumped: false,
                summon: None,
            };
            run(&mut fields);
            assert!(fields.bumped);
            fields
        });
        if recruit.stats.undead_atk != before.undead_atk {
            assert!(recruit.summon.is_none() && combat.summon.is_none());
            for fields in [&recruit, &combat] {
                assert_eq!(fields.stats.beetle_atk, before.beetle_atk);
                assert_eq!(fields.stats.beetle_hp, before.beetle_hp);
            }
            return (
                None,
                format!(
                    "undead {} {}",
                    recruit.stats.undead_atk - before.undead_atk,
                    combat.stats.undead_atk - before.undead_atk,
                ),
            );
        }
        assert!(recruit.stats == combat.stats && recruit.summon == combat.summon);
        let mut output = format!(
            "beetles {} {}",
            recruit.stats.beetle_atk - before.beetle_atk,
            recruit.stats.beetle_hp - before.beetle_hp,
        );
        let item = recruit.summon.map(|(item, count, golden)| {
            output.push_str(&format!(" then board {count} {}", u8::from(golden)));
            vec![item]
        });
        (item, output)
    }
}

pub fn gem_bonus(c: Recorder, side: usize, attack: i32, health: i32) -> Call {
    assert_eq!(side, c.side);
    (None, format!("gems {attack} {health}"))
}

// Only anonymous numeric aliases may leave this function. The binding is
// checked before replacing it, so a wrong real item cannot be hidden by a
// lucky alias assignment. Slot order follows the pinned module traversal.
pub fn capture(mut me: Me, target: EntityId) -> String {
    let probes: &[&[Probe]] = &[
        /*RECORDINGS*/
    ];
    assert_ne!(me.eid, target);
    assert_eq!(super::GROUPS.len(), probes.len());
    let mut aliases = std::collections::HashMap::new();
    let mut output = String::new();
    for (rows, group) in super::GROUPS.iter().zip(probes) {
        assert_eq!(rows.len(), group.len());
        for (&(input, item), probe) in rows.iter().zip(group.iter()) {
            let [normal, golden] = [false, true].map(|grade| {
                me.golden = grade;
                let c = Recorder {
                    side: me.side,
                    source: me.eid,
                    target,
                    card: me.card,
                    spell_form: if grade { 2 } else { 1 },
                    race_target: Some(Races::NAGA),
                };
                let (old_item, recorded) = probe(c, me, target);
                if input.starts_with("craft_race ") {
                    let k = if grade { 4 } else { 2 };
                    for race_target in [None, Some(Races::BEAST)] {
                        let miss = Recorder {
                            side: me.side,
                            source: me.eid,
                            target,
                            card: me.card,
                            spell_form: if grade { 2 } else { 1 },
                            race_target,
                        };
                        assert_eq!(probe(miss, me, target), (None, format!("chosen {k} {k}")));
                    }
                }
                assert!(old_item.as_deref() == item, "wrong private item binding");
                recorded
            });
            let alias = item.map_or(0, |key| {
                let next = aliases.len() + 1;
                *aliases.entry(key).or_insert(next)
            });
            output.push_str(&format!("{alias}|{input}|{normal}|{golden}\n"));
        }
    }
    output
}
