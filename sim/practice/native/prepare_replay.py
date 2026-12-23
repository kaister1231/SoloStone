"""Prepare an isolated taverngym dependency for local rule corrections and replay observations."""
from pathlib import Path
import shutil
import sys

src, dst = [Path(s).resolve() for s in sys.argv[1:]]
if not (src / 'crates/taverngym/src/combat.rs').is_file() or dst.exists():
    raise SystemExit('Pass the AutoTavern root and a new build directory.')
dst.mkdir(parents=True)
crate = dst/'crates/taverngym'
shutil.copytree(src/'crates/taverngym', crate)
manifest = (src/'Cargo.toml').read_text(encoding='utf8')
(dst/'Cargo.toml').write_text(manifest.replace(', "crates/taverngym-py"', ''), encoding='utf8')
for name in ('LICENSE', 'NOTICE'):
    shutil.copy2(src/name, dst/name)

def edit(file, start, key, add, after=True):
    path = crate/'src'/file
    s = path.read_text(encoding='utf8')
    i = s.index(key, s.index(start)) + (len(key) if after else 0)
    path.write_text(s[:i] + add + s[i:], encoding='utf8')

# Match-local practice settings. Only the selected human player can rewind
# damage, after normal damage listeners have run and before elimination.
edit('state.rs', 'pub tier7: bool,', 'pub tier7: bool,',
     '\n    #[serde(skip)]\n    pub practice_flags: u8,')
edit('state.rs', 'tier7: false,', 'tier7: false,', '\n            practice_flags: 0,')
edit('engine.rs', 'pub fn hero_damage_ex(', '        self.hero_hit_by = prev_by;', """
        if self.player_ref(side).is_some_and(|p| p.practice_flags & 2 != 0) {
            self.rewind_hero_damage(side);
        }""")

# All tier-relative effects use the same seat limit as the upgrade action.
# Do not change fixed Tier 6 rewards or the indexing of six-element arrays.
edit('engine.rs', '    pub fn tier(&self, side: Side)', '    pub fn tier(&self, side: Side)', """
    pub(crate) fn recruit_tier_limit(&self, side: Side) -> u8 {
        self.g.cfg.max_regular_tier + u8::from(self.player_ref(side).is_some_and(|p| p.tier7))
    }
""", False)

def tier_rule(module, card, old, new):
    path = crate/'src'/'content'/(module+'.rs')
    text = path.read_text(encoding='utf8')
    start = text.index('\n            "'+card+'",')
    index = text.index(old, start)
    if index-start > 2200 or '\n        ),' in text[start:index]:
        raise ValueError(f'Unexpected location for {card}')
    path.write_text(text[:index]+new+text[index+len(old):], encoding='utf8')

for module,card,expr in [
        ('heroes_active','TB_BaconShop_HP_011','m.tier + 1'),
        ('heroes_active','TB_BaconShop_HP_052','tier + up'),
        ('buddies_b','TB_BaconShop_HERO_02_Buddy','tier + up'),
        ('buddies_b','TB_BaconShop_HERO_28_Buddy','c.tier(me.side) + 1'),
        ('buddies_c','TB_BaconShop_HERO_55_Buddy','tier + up'),
        ('darkmoon','BGS_Treasures_006','tier + 1'),
        ('trinkets_p8','BG30_MagicItem_416t','tier + 1')]:
    tier_rule(module,card,f'({expr}).min(6)',f'({expr}).min(c.recruit_tier_limit(me.side))')
for module,card in [('quests','BG27_Reward_504t'),('spells_p2','BG30_804')]:
    tier_rule(module,card,'let Some(new) = c.random_minion(|d| d.tier == (tier + 1).min(6))',
              'let next_tier = (tier + 1).min(c.recruit_tier_limit(me.side));\n'
              '                let Some(new) = c.random_minion(|d| d.tier == next_tier)')

# Retain the normal turn-ending frame. Only an actual follow-up strike
# needs an extra frame, after deaths and before the next exchange.
edit('combat.rs', 'fn attack_turn(', '        do_attack(ctx, side, attacker, target);',
     '        if made > 0 { ctx.frame(); }\n', False)

# A newly summoned immediate attacker can die before the regular post-combat
# snapshot. Record both entities while they still exist, without rerolling.
edit('combat.rs', 'pub fn do_attack(', '    let card = ctx', """
    if ctx.g.cfg.record_log && ctx.frames.last().is_some_and(|frame|
        !frame.boards[side].iter().any(|m| m.eid == attacker) ||
        !frame.boards[1-side].iter().any(|m| m.eid == defender)) {
        ctx.frame();
    }
""",False)

# Observe the real callbacks. Only the recording bridge installs this observer.
with (crate/'src/lib.rs').open('a', encoding='utf8') as lib:
    lib.write("""
pub type EndObserver = fn(&Game, u32, Option<&[state::Minion]>);
thread_local! {
    pub static END_OBSERVER: std::cell::Cell<Option<EndObserver>> = const { std::cell::Cell::new(None) };
}
fn observe_end(game: &Game, eid: u32, board: Option<&[state::Minion]>) {
    if let Some(record) = END_OBSERVER.get() { record(game, eid, board); }
}
""")
for fn in ['pub fn run_board_hook_on(', 'pub fn run_player_hook_times(']:
    edit('engine.rs', fn, '                self.src = prev_src;', """
                if label == "end of turn" && self.owner[side] == Some(0) && self.g.cfg.record_log {
                    crate::observe_end(self.g, me.eid, Some(&self.boards[side]));
                }""")
edit('flow.rs', 'pub fn end_turn(', '        pl.last_board = pl.board.clone();', """
        if p == 0 && self.cfg.record_log { crate::observe_end(self, 0, None); }""")

# Keep pre-impact effects separate from the exchange, including repeated
# triggers and effects inherited from an attachment. The pending attack
# belongs to the next damage frame. No RNG, rules, or card effects change.
# A small immutable projection, shared by recruit and combat. Reading the
# final player totals for an earlier frame would expose future triggers.
edit('state.rs', 'pub struct PlayerStats {', '\n}', """
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct GiftCounts {
    pub battlecries: i32, pub deathrattles: i32, pub spells: i32, pub discards: i32,
}
impl PlayerStats {
    pub fn gift_counts(&self) -> GiftCounts {
        GiftCounts { battlecries: self.battlecries_triggered, deathrattles: self.deathrattles_triggered,
            spells: self.tavern_spells_cast, discards: self.cards_discarded }
    }
}
""")
# Capture successful additions, not the contents of a full hand after combat.
# The owner and the hand instance distinguish mirror matches and duplicates.
edit('engine.rs', 'pub struct CombatFrame {', '    pub attacks: Vec<(EntityId, EntityId)>,', """
    #[serde(skip)]
    pub observed_gifts: [Option<crate::state::GiftCounts>; 2],
    #[serde(skip)]
    pub observed_rally: Option<(EntityId, EntityId)>,
    #[serde(skip)]
    pub observed_gains: Vec<(EntityId, EntityId, bool)>,
    #[serde(skip)]
    pub observed_sigil: Vec<(EntityId,i32,i32)>,
    #[serde(skip)]
    pub deity_entry: Option<EntityId>,
    #[serde(skip)]
    pub awakening: Option<(EntityId, Vec<EntityId>)>,""")
edit('engine.rs', '    pub frame_attacks:', '    pub frame_attacks: Vec<(EntityId, EntityId)>,', """
    pub(crate) observed_origin: Option<(EntityId, bool)>,
    observed_gains: Vec<(EntityId, EntityId, bool)>,
    pub(crate) observed_sigil: Vec<(EntityId,i32,i32)>,""")
edit('engine.rs', 'frame_attacks: Vec::new()', 'frame_attacks: Vec::new(),',
     '\n            observed_origin: None, observed_gains: Vec::new(), observed_sigil: Vec::new(),')
for file, call, ctx, origin in [
    ('combat.rs','            fx(ctx, me, defender);','ctx','(attacker, true)'),
    ('engine.rs','                dr(self, me);','self','(m.eid, false)'),
]:
    indent=call[:len(call)-len(call.lstrip())]
    edit(file,call,call,f'{indent}let origin = {ctx}.observed_origin.replace({origin});\n',False)
    edit(file,call,call,f'\n{indent}{ctx}.observed_origin = origin;')
edit('engine.rs','fn add_to_hand_impl(', '        self.emit(Event::CardAdded { side, hid });', """
        if p == 0 && self.combat && self.g.cfg.record_log {
            if let Some((source, rally)) = self.observed_origin {
                self.observed_gains.push((source, hid, rally));
            }
        }
""",False)
edit('engine.rs', 'pub fn frame(&mut self)', '        self.frames.push(CombatFrame {',
     '\n            observed_gifts: self.owner.map(|id| id.map(|p| self.g.players[p].stats.gift_counts())),\n            observed_rally: None, deity_entry: None, awakening: None,\n            observed_sigil: std::mem::take(&mut self.observed_sigil),\n            observed_gains: std::mem::take(&mut self.observed_gains),')
edit('combat.rs', 'pub fn run_rally(', '            ctx.src = prev_src;', """
            if ctx.g.cfg.record_log {
                let hits = std::mem::take(&mut ctx.frame_attacks);
                ctx.frame();
                ctx.frame_attacks = hits;
                if let Some(frame) = ctx.frames.last_mut() {
                    frame.observed_rally = Some((attacker, defender));
                }
            }""")

# Observe the common callback for both immediate and waiting summons.
# Snapshot after deathrattles, rebirths and the summon, before any keyword
# or split. Keep the original early returns inside the wrapped rule.
edit("content/mod.rs", "pub fn deity_awakened(", "pub fn deity_awakened(c: &mut Ctx, me: Me) {", """
    let record = c.combat && c.g.cfg.record_log;
    let mut targets = Vec::new();
    if record {
        c.frame();
        c.frames.last_mut().unwrap().deity_entry = Some(me.eid);
    }
    resolve_awakened(c, me, record.then_some(&mut targets));
    if record {
        c.frame();
        c.frames.last_mut().unwrap().awakening = Some((me.eid, targets));
    }
}

fn resolve_awakened(c: &mut Ctx, me: Me, mut targets: Option<&mut Vec<EntityId>>) {""")
edit("content/mod.rs", "fn resolve_awakened(", "        c.buff(e, ga, gh);", """
        let stats = |c: &Ctx| c.minion(e).map(|m| (m.atk, m.max_hp));
        let before = targets.as_ref().and_then(|_| stats(c));\n""", False)
edit("content/mod.rs", "fn resolve_awakened(", "        c.buff(e, ga, gh);", """
        if let Some(ids) = &mut targets && before != stats(c) {
            ids.push(e);
        }""")

# Observe actual deity gains at the same boundary as the rule, including
# repeated callbacks. Carry the host instance through attached scripts.
for file in ("minions", "aberrations", "spells", "tier7", "trinkets_p7"):
    source=crate/"src/content"/(file+".rs")
    body=source.read_text(encoding="utf8")
    if "buff_deity(c, me.side," not in body: raise ValueError("Recheck deity observer for "+file)
    source.write_text(body.replace("buff_deity(c, me.side,", "buff_deity(c, me.side, me.eid, Some(me.card),"),encoding="utf8")
buddy=crate/"src/content/buddies_c.rs"
body=buddy.read_text(encoding="utf8")
key="buff_deity(\n                c,\n                side,"
if body.count(key)!=2: raise ValueError("Recheck buddy deity observer")
buddy.write_text(body.replace(key,key+" eid, None,"),encoding="utf8")
edit("content/mod.rs","pub fn buff_deity(","side: Side,", " source: EntityId, card: Option<CardId>,")
edit("content/mod.rs","pub fn buff_deity(", "        d.hp = d.hp.saturating_add(hp);", """
        let stats=(d.atk,d.hp);
        if c.owner[side] == Some(0) {
            if c.combat {
                if c.g.cfg.record_log { c.observed_sigil.push((source,stats.0,stats.1)); }
            } else if let Some(record)=crate::SIGIL_OBSERVER.get() {
                record(source,card.map_or("", |id|db().get(id).id.as_str()),stats.0,stats.1);
            }
        }""")

# Wall time is diagnostic only. Never include it in Game, frames or the wire view.
with (crate/"src/lib.rs").open("a",encoding="utf8") as lib:
    lib.write("""
pub type SigilObserver = fn(u32,&str,i32,i32);
thread_local! {
    pub static SIGIL_OBSERVER: std::cell::Cell<Option<SigilObserver>> = const { std::cell::Cell::new(None) };
    pub static COMBAT_NS: std::cell::Cell<u64> = const { std::cell::Cell::new(0) };
    pub static FRAME_NS: std::cell::Cell<u64> = const { std::cell::Cell::new(0) };
}
""")
edit("combat.rs","pub fn simulate_combat(", "        self.simulate_combat_mode(a, b, ghost, None)", """
        let started=std::time::Instant::now();
        let result = """,False)
edit("combat.rs","pub fn simulate_combat(", "        self.simulate_combat_mode(a, b, ghost, None)", """;
        crate::COMBAT_NS.set(crate::COMBAT_NS.get()+started.elapsed().as_nanos() as u64);
        result""")
edit("engine.rs","pub fn frame(&mut self)", "        let start = self.frame_log_start",
     "        let started=std::time::Instant::now();\n",False)
edit("engine.rs","pub fn frame(&mut self)", "        });", """
        crate::FRAME_NS.set(crate::FRAME_NS.get()+started.elapsed().as_nanos() as u64);""")

# Query the simulator's own use limit independently of funds or a pending
# choice. Reuse its calculation only in this temporary observer build.
recruit = (crate/'src/recruit.rs').read_text(encoding='utf8')
start = recruit.index('        let sous_chef =', recruit.index('    pub fn can_hero_power('))
stop = recruit.index('        if h.uses_turn >= s.hero_power_uses + extra', start)
edit('recruit.rs', '    pub fn can_hero_power(', '    pub fn can_hero_power(', """
    pub fn observed_power_limit(&self, p: PlayerId, slot: usize) -> u32 {
        let pl = &self.players[p];
        let Some(s) = script(pl.powers[slot].card) else { return 0 };
""" + recruit[start:stop] + """        s.hero_power_uses.saturating_add(extra)
    }
""", False)

# This data revision predates the change from start-of-turn to Activate.
# Only change the temporary dependency and fail closed on source drift.
demons=crate/"src/content/demons.rs"
s=demons.read_text(encoding="utf8")
i=s.index('        // Timewarped Devourer:')
j=s.index('        // Trapped Clapper:',i)
if '"BG34_Giant_583"' not in s[i:j] or 'start_of_turn:' not in s[i:j]:
    raise ValueError("Recheck the installed Devourer rule before adapting this engine")
demons.write_text(s[:i]+"""        // Timewarped Devourer. Select another friendly unit, including non-Demons.
        (
            "BG34_Giant_583",
            Script {
                activate: Some((0, TargetSpec::FriendlyOther, |c, me, t| {
                    if c.consume_friendly(me.side, me.eid, t, me.g()).is_some() {
                        c.gain_gold(me.side, 3 * me.g());
                    }
                })),
                ..E
            },
        ),
"""+s[j:],encoding="utf8")
import json
cards=crate/"data/cards.json"
data=json.loads(cards.read_text(encoding="utf8"))
for row in data["cards"]:
    if row["id"] in ("BG34_Giant_583","BG34_Giant_583_G"):
        gold=6 if row["normal"] else 3
        row["text_zh"]="发动（0）：吞食另一个友方随从以获得其"+("双倍" if gold==6 else "")+f"属性值和{gold}枚铸币。"
        row["text"]="Activate (0): Consume another friendly minion to gain "+("double " if gold==6 else "")+f"its stats and {gold} Gold."
        row["keywords"]=[x for x in row["keywords"] if x!="TRIGGER_VISUAL"]
cards.write_text(json.dumps(data,ensure_ascii=False),encoding="utf8")

# Materialise only a size and digest in code. Keep upstream's indexed parser
# and OnceLock. A bad table is recoverable before a match is started.
import hashlib
raw = cards.read_bytes()
loader = Path(__file__).with_name("local_cards.rs").read_text(encoding="utf8")
loader = loader.replace("__CARD_LENGTH__", str(len(raw))).replace(
    "__CARD_SHA256__", str(list(hashlib.sha256(raw).digest())))
(crate/"src/local_cards.rs").write_text(loader, encoding="utf8")
db_path = crate/"src/cards.rs"
db = db_path.read_text(encoding="utf8").replace("embedded at compile time", "read locally at runtime")
start = db.index('const CARDS_JSON: &str = include_str!("../data/cards.json");')
end = db.index('impl CardDb {', start)
db = db[:start] + """#[path = "local_cards.rs"]
mod local_cards;
static DB: OnceLock<CardDb> = OnceLock::new();

pub fn load_local_db() -> bool {
    if DB.get().is_some() { return true; }
    let Some(text) = local_cards::read() else { return false; };
    DB.get_or_init(|| CardDb::parse(&text));
    true
}

pub fn db() -> &'static CardDb {
    assert!(load_local_db(), "Missing or incompatible local cards.json");
    DB.get().unwrap()
}

""" + db[end:]
db_path.write_text(db, encoding="utf8")


# 37.2. Limit corrections to the enabled pool and preserve existing golden
# multipliers. The old automatic hooks must not fire as well as Activate.
tw=crate/"src/content/tw_quilboar_neutral.rs"
s=tw.read_text(encoding="utf8")
def update(text,card,hook):
    a=text.index("            Script {",text.index('"'+card+'",'))
    b=text.index("                ..E",a)
    return text[:a]+"            Script {\n"+hook+text[b:]
s=update(s,"BG34_Giant_604","""                activate: Some((1, TargetSpec::None, |c, me, _| {
                    c.add_max_gold(me.side, me.g());
                })),
""")
s=update(s,"BG34_PreMadeChamp_076","""                activate: Some((0, TargetSpec::None, |c, me, _| {
                    for _ in 0..5 * me.g() {
                        c.add_to_hand(me.side, Item::Spell{card:cid(BLOOD_GEM),data:TAVERN_GEM});
                    }
                })),
""")
s=update(s,"BG34_PreMadeChamp_078","""                activate: Some((0, TargetSpec::Hand, |c, me, t| {
                    if crate::recruit::discard_card(c,me.side,t).is_none(){return;}
                    for target in c.friendly(me.side){gems_on(c,me.side,target,4*me.g());}
                })),
""")
tw.write_text(s,encoding="utf8")
slab=crate/"src/content/tier7.rs"
s=slab.read_text(encoding="utf8")
a=s.index('"BG34_950",')
b=s.index('                ..E',a)
body=s[a:b]
assert "m.counter > 0" in body
body=body.replace('m.counter > 0','m.counter <= 0').replace('m.counter = 1;', 'm.counter = 0;')
body=body.replace('                on_event:', """                activate: Some((0, TargetSpec::None, |c,me,_|{
                    if let Some(m)=c.minion_mut(me.eid){m.counter=1;}
                })),
                on_event:""")
slab.write_text(s[:a]+body+s[b:],encoding="utf8")

# Keep the exact two bonus offers together even when later effects replace a
# default offer via swap_remove. Never infer their identity from race or stats.
edit("state.rs","pub struct ShopSlot {","    pub filled: bool,", """
    #[serde(skip)]
    pub kiljaeden_bonus: i32,""")
edit("state.rs","impl ShopSlot {","            filled: false,", """
            kiljaeden_bonus: 0,""")
edit("content/tw_demons.rs",'"BG34_Giant_313",',"                            c.buff(sid, v, v);","""
                            if let Some(slot)=c.player(me.side).and_then(|p|p.shop.iter_mut().find(|x|x.sid==sid)){
                                slot.kiljaeden_bonus=v;
                            }""")
edit("recruit.rs","self.run_board_hook(side, |s| s.on_fill_shop", "        self.emit(Event::Refreshed { side, auto: !yours });","""
        if let Some(player)=self.player(side){
            player.shop.sort_by_key(|s|s.kiljaeden_bonus>0 && !s.kept);
        }""")

# The engine resolves Fodder inside one action. Report the real eater, pre/post
# stats and replacement identity. Do not execute a second roll for playback.
with (crate/"src/lib.rs").open("a",encoding="utf8") as lib:
    lib.write("""
pub type FeedObserver = fn(usize, &state::Minion, u32, i32, i32, i32, i32, u32);
pub type ShopObserver = fn(&str, u32, i32, i32, i32, i32);
thread_local! {
    pub static SHOP_OBSERVER: std::cell::Cell<Option<ShopObserver>> = const { std::cell::Cell::new(None) };
    pub static FEED_OBSERVER: std::cell::Cell<Option<FeedObserver>> = const { std::cell::Cell::new(None) };
}
""")
# Observe the refresh listener itself. Fodder refills occur later and must
# never be mistaken for missed targets or given a second buff.
refresh_fx='                    fx(self, me, &e);'
edit('engine.rs',refresh_fx,refresh_fx,"""
                    let watch = crate::SHOP_OBSERVER.get().filter(|_| {
                        self.owner[s] == Some(0) && matches!(&e, Event::Refreshed{side,..} if *side==s)
                            && self.player_ref(s).is_some_and(|p|p.trinkets.contains(&card))
                    }).map(|record| {
                        let targets=self.tavern_minions(s).into_iter().filter_map(|id|{
                            self.find_any(id).map(|m|(id,m.atk,m.hp))
                        }).collect::<Vec<_>>();
                        (record,targets)
                    });
""",False)
edit('engine.rs',refresh_fx,refresh_fx,"""
                    if let Some((record,targets))=watch {
                        for (id,a,h) in targets {
                            if let Some(m)=self.find_any(id){
                                record(&db().get(card).id,m.eid,a,h,m.atk,m.hp);
                            }
                        }
                    }""")
edit("recruit.rs","pub fn feed_fodder(","            self.consume(side, demon, sid, mult);","""
            let frame=if p==0 {crate::FEED_OBSERVER.get().and_then(|record|{
                let food=self.g.players[p].shop[pos].item.as_minion()?.clone();
                let host=self.minion(demon)?;
                Some((record,food,host.atk,host.hp))
            })}else{None};
            let mut refill=0;
""",False)
edit("recruit.rs","pub fn feed_fodder(","                let sid = m.eid;","""
                refill=sid;""")
edit("recruit.rs","pub fn feed_fodder(","                    .insert(pos, ShopSlot::new(sid, Item::Minion(m)));\n            }","""
            if let Some((record,food,a,h))=frame && let Some(host)=self.minion(demon){
                record(pos,&food,demon,a,h,host.atk,host.hp,refill);
            }""")

# Extract the engine's read-only eligibility and priority rules. A hypothetical
# copy is considered last. No hand insertion, triggers, or RNG in this path.
engine = crate/'src/engine.rs'
code = engine.read_text(encoding='utf8')
start = code.index('    /// Merge copies of a non-golden minion')
a = code.index('            let mut counts:', start)
b = code.index('            let Some(card) = pick', a)
matcher = code[a:b].replace('            // Elemental of Surprise', """
            if let Some(m) = extra {
                if !m.golden && !m.combat_only && db().get(m.card).golden.is_some() {
                    bump(m.card);
                }
            }
            // Elemental of Surprise""", 1).replace(
    'let wild = normal_wild + golden_wild;', """
            let wild = normal_wild + golden_wild
                + usize::from(extra.is_some_and(|m| m.card == gsurprise));""", 1)
helper = """
    fn triple_match(&self, side: Side, p: usize, extra: Option<&Minion>)
        -> (Option<CardId>, Vec<(CardId, usize)>, usize) {
""" + matcher + """
            (pick, counts, wild)
    }

    pub fn triple_hint(&self, side: Side, m: &Minion) -> u8 {
        let Some(p) = self.owner[side] else { return 0 };
        let surprise = crate::cardid!("BG26_175");
        let wild_card = m.card == surprise || m.card == db().golden_of(surprise);
        if m.combat_only || (!wild_card && (m.golden || db().get(m.card).golden.is_none())) {
            return 0;
        }
        let (before, counts, wild) = self.triple_match(side, p, None);
        let (after, _, _) = self.triple_match(side, p, Some(m));
        if after != before && after.is_some_and(|id| id == m.card || wild_card) {
            return 2;
        }
        let related = |card| db().get(card).races.intersects(Races::ELEMENTAL);
        let matches = if wild_card {
            wild + counts.iter().filter(|(id,_)| *id != surprise && related(*id))
                .map(|x| x.1).max().unwrap_or(0)
        } else {
            counts.iter().find(|x| x.0 == m.card).map_or(0, |x| x.1)
                + if related(m.card) {wild} else {0}
        };
        u8::from(matches > 0 && matches + 2 == self.triple_need(side, m.card))
    }

"""
engine.write_text(code[:start] + helper + code[start:a] + """
            let surprise = crate::cardid!("BG26_175");
            let gsurprise = db().golden_of(surprise);
            let (pick, _, _) = self.triple_match(side, p, None);
""" + code[b:], encoding='utf8')

# Share the exact draft pool (including the separately appended type).
flow = crate/'src/flow.rs'
code = flow.read_text(encoding='utf8')
a = code.index('        let optional = [')
b = code.index('        let mut lobby =', a)
pool = code[a:b]
append = '        optional.push(Races::ABERRATION);'
assert append in code
code = code[:a] + code[b:].replace('let mut optional = optional.to_vec();',
    'let mut optional = Self::draft_types();', 1).replace(append, '', 1)
method = '    pub fn draft_types() -> Vec<Races> {\n' + pool + """
        let mut optional = optional.to_vec();
""" + append + """
        optional
    }

"""
anchor = code.index('    /// Create a lobby:')
flow.write_text(code[:anchor] + method + code[anchor:], encoding='utf8')

# A combat-only copy drops Doppelganger. Remove the same indices from
# attachment_data so a later effect does not read the previous one's state.
gifts = crate/'src/content/gifts.rs'
code = gifts.read_text(encoding='utf8')
a = code.index('                copy.attached', code.index('"BG36_MidGameEffect_000t90"'))
b = code.index('                c.summon(me.side, pos, copy);', a)
assert '.retain(' in code[a:b] and '000t90' in code[a:b]
gifts.write_text(code[:a] + """
                copy.attached.clear();
                copy.attachment_data.clear();
                for (index, &source) in m.attached.iter().enumerate() {
                    if db().get(source).id != "BG36_MidGameEffect_000t90" {
                        copy.attach(source, m.attachment_data_at(index));
                    }
                }
""" + code[b:], encoding='utf8')

# Keep origin identity for presentation only, independent of the hand/board
# entity created by merging. Direct pushes default to the first host.
edit('state.rs','pub attachment_data:', 'pub attachment_data: Vec<i32>,',
     '\n    #[serde(skip)]\n    pub effect_sources: Vec<(EntityId, i32, i32)>,')
edit('state.rs','attachment_data: Vec::new()', 'attachment_data: Vec::new(),',
     '\n            effect_sources: Vec::new(),')
edit('state.rs','    pub fn attach(', '    pub fn attach(', """
    pub fn effect_source(&self, i: usize) -> (EntityId, i32, i32) {
        self.effect_sources.get(i).copied().unwrap_or((self.eid, 0, 0))
    }
    pub fn mark_source(&mut self, origin: (EntityId, i32, i32)) {
        self.effect_sources.resize(self.attached.len(), (self.eid, 0, 0));
        *self.effect_sources.last_mut().unwrap() = origin;
    }

""", False)
edit('state.rs','pub fn extend_attachments_from', 'self.attach(card, other.attachment_data_at(i));',
     '\n            self.mark_source(other.effect_source(i));')
edit('recruit.rs','pub fn magnetize_onto', 'hm.attach(m.card, 0);',
     '\n            hm.mark_source((m.eid, m.atk, m.hp));')
edit('engine.rs','fn reborn(', 'm.attachment_data = dead.attachment_data.clone();',
     '\n            m.effect_sources = (0..dead.attached.len()).map(|i| dead.effect_source(i)).collect();')
edit('content/gifts.rs','copy.attached.clear();', 'copy.attachment_data.clear();',
     '\n                copy.effect_sources.clear();')
edit('content/gifts.rs','copy.attached.clear();', 'copy.attach(source, m.attachment_data_at(index));',
     '\n                        copy.mark_source(m.effect_source(index));')
edit('content/gifts.rs','const STEADY_GROWTH:', 'const STEADY_GROWTH:', 'pub ', False)
edit('content/mod.rs','pub use gifts::{','pub use gifts::{','\n    STEADY_GROWTH,')
