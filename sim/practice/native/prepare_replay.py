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

# Retain the normal turn-ending frame. Only an actual follow-up strike
# needs an extra frame, after deaths and before the next exchange.
edit('combat.rs', 'fn attack_turn(', '        do_attack(ctx, side, attacker, target);',
     '        if made > 0 { ctx.frame(); }\n', False)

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
edit('engine.rs', 'pub struct CombatFrame {', '    pub attacks: Vec<(EntityId, EntityId)>,',
     '\n    #[serde(skip)]\n    pub observed_rally: Option<(EntityId, EntityId)>,')
edit('engine.rs', 'pub fn frame(&mut self)', '        self.frames.push(CombatFrame {',
     '\n            observed_rally: None,')
edit('combat.rs', 'pub fn run_rally(', '            ctx.src = prev_src;', """
            if ctx.g.cfg.record_log {
                let hits = std::mem::take(&mut ctx.frame_attacks);
                ctx.frame();
                ctx.frame_attacks = hits;
                if let Some(frame) = ctx.frames.last_mut() {
                    frame.observed_rally = Some((attacker, defender));
                }
            }""")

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
thread_local! {
    pub static FEED_OBSERVER: std::cell::Cell<Option<FeedObserver>> = const { std::cell::Cell::new(None) };
}
""")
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
