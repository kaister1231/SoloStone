use std::{cell::RefCell,fmt::Write};
use taverngym::{Action,Game,RulesConfig,bot,cards::{db,CardId},state::{Item,Pending,Minion,Continuation,GiftCounts}};
include!("policy.inc");

thread_local! {
    static END_NS: std::cell::Cell<u64> = const { std::cell::Cell::new(0) };
    static LAST_TIMING: std::cell::Cell<[u64;7]> = const { std::cell::Cell::new([0;7]) };
    static RESERVES: std::cell::Cell<[Option<CardId>;4]> = const {std::cell::Cell::new([None;4])};
    static TABLE: RefCell<Option<Game>> = const { RefCell::new(None) };
    static LEDGER: RefCell<String> = const { RefCell::new(String::new()) };
    static LOBBY: RefCell<Option<Game>> = const { RefCell::new(None) };
    static LAST_END: RefCell<String> = const { RefCell::new(String::new()) };
    static FEEDS: RefCell<String> = const { RefCell::new(String::new()) };
    static END_STEPS: RefCell<String> = const { RefCell::new(String::new()) };
    static REPLAY: RefCell<String> = const { RefCell::new(String::new()) };
}
// Keep a decision trace without changing the AI policy.
fn ai(g:&mut Game,p:usize)->Action {
    let base=bot::choose_action(g,p);
    intervene(g,p,base,47)
}
fn label(id:CardId)->String {card(id).split('|').nth(1).unwrap_or("").to_owned()}
fn lineup(g:&Game,p:usize)->String{
    g.players[p].board.iter().map(|m|format!("{} {}/{}",label(m.card),m.atk,m.hp)).collect::<Vec<_>>().join("、")
}
fn explain(g:&Game,p:usize,a:Action)->String{
    use Action::*;
    let pl=&g.players[p];
    match a{
        Buy(i)=>format!("买入 {}",label(pl.shop[i].item.card())),
        Sell(i)=>format!("卖出 {}",label(pl.board[i].card)),
        Play{hand,pos}=>format!("打出 {} · 第{}格",label(pl.hand[hand].item.card()),pos+1),
        Magnetize{hand,board}=>format!("磁力 {} → {}",label(pl.hand[hand].item.card()),label(pl.board[board].card)),
        Move{from,to}=>format!("移动 {} → 第{}格",label(pl.board[from].card),to+1),
        Activate(i)=>format!("发动 {}",label(pl.board[i].card)),
        HeroPower(i)=>format!("技能 {}",label(pl.powers[i].card)),
        Choose(i)=>match pl.pending.last(){
            Some(Pending::HeroSelect{options})=>format!("选将 {}",label(options[i])),
            Some(Pending::Discover{options,..})=>format!("发现 {}",label(options[i].card())),
            Some(Pending::Timewarp{options,..})=>options.get(i).map_or("离开时空酒馆".into(),|(it,c)|format!("时空酒馆 {} · {} 时币",label(it.card()),c)),
            Some(Pending::Target{options,..})=>format!("目标 {}",pl.board.iter().find(|m|m.eid==options[i]).map_or_else(||format!("第{}个",i+1),|m|label(m.card))),
            _=>format!("选择第{}项",i+1)
        },
        DarkGift=>"黑暗之赐".into(),Upgrade=>"升级酒馆".into(),Refresh=>"刷新".into(),
        Freeze=>"冻结或解冻".into(),Cancel=>"取消".into(),EndTurn=>"结束招募".into()
    }
}
fn advance(g:&mut Game,ledger:&mut String)->Option<()> {
    for _ in 0..24000 {
        if g.stopped_reason.is_some() || g.truncated_combats>0 || g.turn_limit_end {return None}
        if g.is_over() || !g.players[0].alive {return Some(())}
        if g.needs_action(0) {
            if g.auto_claim_buddy(0){continue}
            return Some(())
        }
        let p=(1..8).find(|&p|g.needs_action(p))?;
        let before=&g.players[p];
        let (t,tier,gold)=(g.turn,before.tier,before.gold);
        let boarding=lineup(g,p);
        let (id,desc,ending)=if g.auto_claim_buddy(p){(-1,"领取伙伴".to_string(),false)}else{
            let a=ai(g,p);
            if !g.legal_mask(p).get(a.encode()).copied().unwrap_or(false){return None}
            let record=(a.encode() as i32,explain(g,p,a),matches!(a,Action::EndTurn));
            g.apply(p,a).ok()?;
            record
        };
        let after=&g.players[p];
        let (endgold,endtier)=if g.turn!=t {(gold,tier)}else{(after.gold,after.tier)};
        let final_board=if ending {boarding}else{lineup(g,p)};
        writeln!(ledger,"{t}|{p}|{id}|{gold}|{endgold}|{tier}|{endtier}|{desc}|{final_board}").ok()?;
    }
    None
}
fn card(c:CardId)->String {
    let d=db().get(c);
    let name=if d.name_zh.is_empty(){&d.name}else{&d.name_zh};
    format!("{}|{}|{}",d.id,name.replace(['|','\n','\r']," "),d.tier)
}
// Text belongs to the simulation revision. Hero descriptions live on the power.
fn describe(mut s:String)->Option<String> {
    let mut ids=std::collections::BTreeSet::new();
    for line in s.lines() {
        let mut fields=line.split('|');
        if matches!(fields.next(),Some("I"|"S"|"C"|"P"|"B"|"H")){
            if let Some(id)=fields.nth(1).filter(|id|!id.is_empty()){ids.insert(id.to_owned());}
        }
    }
    for id in ids {
        let Some(cid)=db().find(&id) else {continue};
        let d=db().get(cid);
        let subject=d.hero_power.map(|p|db().get(p)).unwrap_or(d);
        let text=if subject.text_zh.is_empty(){&subject.text}else{&subject.text_zh};
        writeln!(s,"D|{id}|{}|{}",subject.id,text.replace(['|','\n','\r']," ")).ok()?;
    }
    Some(s)
}
fn unit(m:&Minion)->String {format!("{}|{} / {}",card(m.card),m.atk,m.hp)}
fn item(v:&Item)->String {v.as_minion().map(unit).unwrap_or_else(||format!("{}|法术",card(v.card())))}
// The same verified layout feeds Discover, recruit and each combat frame.
// Columns after the definition: enchantment NUM_1/2, source spell NUM_2/3.
// Printed slots defer to the client. No fallback based on a card ID suffix.
#[derive(Clone,Copy)]
enum GiftValue { Printed, Remaining(u32), GrowthAttack, GrowthHealth, Battlecries, Deathrattles, Spells, Discards }
// Display definitions only. A stat enchantment with the same stem is not a
// substitute for the gift. Incubation needs a one-shot timer, not m.cycle.
const GIFT_LAYOUTS:&[(&str,&str,[GiftValue;4])]={
    use GiftValue::*;
    &[
        ("BG36_MidGameEffect_000t", "BG36_MidGameEffect_000te2", [Printed;4]),
        ("BG36_MidGameEffect_000t2", "BG36_MidGameEffect_000t2e2", [Printed;4]),
        ("BG36_MidGameEffect_000t3", "BG36_MidGameEffect_000t3e2", [Printed;4]),
        ("BG36_MidGameEffect_000t5", "BG36_MidGameEffect_000t5e2", [Printed;4]),
        ("BG36_MidGameEffect_000t7", "BG36_MidGameEffect_000t7e2", [Printed;4]),
        ("BG36_MidGameEffect_000t9", "BG36_MidGameEffect_000t9e2", [Printed;4]),
        ("BG36_MidGameEffect_000t10", "BG36_MidGameEffect_000t10e2", [Printed;4]),
        ("BG36_MidGameEffect_000t12", "BG36_MidGameEffect_000t12e", [Printed;4]),
        ("BG36_MidGameEffect_000t13", "BG36_MidGameEffect_000t13e", [Printed;4]),
        ("BG36_MidGameEffect_000t14", "BG36_MidGameEffect_000t14e", [Printed;4]),
        ("BG36_MidGameEffect_000t15", "BG36_MidGameEffect_000t15e", [Printed;4]),
        ("BG36_MidGameEffect_000t16", "BG36_MidGameEffect_000t16e", [Printed;4]),
        ("BG36_MidGameEffect_000t18", "BG36_MidGameEffect_000t18e", [Remaining(2),Printed,Printed,Printed]),
        ("BG36_MidGameEffect_000t21", "BG36_MidGameEffect_000t21e", [Printed;4]),
        ("BG36_MidGameEffect_000t11", "BG36_MidGameEffect_000t11e", [Printed;4]),
        ("BG36_MidGameEffect_000t28", "BG36_MidGameEffect_000t28e", [Printed,Battlecries,Battlecries,Printed]),
        ("BG36_MidGameEffect_000t29", "BG36_MidGameEffect_000t29e", [Printed,Deathrattles,Deathrattles,Printed]),
        ("BG36_MidGameEffect_000t30", "BG36_MidGameEffect_000t30e", [Printed,Spells,Spells,Printed]),
        ("BG36_MidGameEffect_000t50", "BG36_MidGameEffect_000t50e", [Printed;4]),
        ("BG36_MidGameEffect_000t51", "BG36_MidGameEffect_000t51e", [GrowthAttack,GrowthHealth,GrowthAttack,GrowthHealth]),
        ("BG36_MidGameEffect_000t52", "BG36_MidGameEffect_000t52e", [Printed;4]),
        ("BG36_MidGameEffect_000t22", "BG36_MidGameEffect_000t22e", [Printed;4]),
        ("BG36_MidGameEffect_000t60", "BG36_MidGameEffect_000t60e", [Printed;4]),
        ("BG36_MidGameEffect_000t61", "BG36_MidGameEffect_000t61e", [Printed;4]),
        ("BG36_MidGameEffect_000t62", "BG36_MidGameEffect_000t62e", [Printed;4]),
        ("BG36_MidGameEffect_000t65", "BG36_MidGameEffect_000t65e", [Printed;4]),
        ("BG36_MidGameEffect_000t66", "BG36_MidGameEffect_000t66e", [Printed;4]),
        ("BG36_MidGameEffect_000t69", "BG36_MidGameEffect_000t69e", [Printed;4]),
        ("BG36_MidGameEffect_000t71", "BG36_MidGameEffect_000t71e", [Printed;4]),
        ("BG36_MidGameEffect_000t64", "BG36_MidGameEffect_000t64e", [Printed;4]),
        ("BG36_MidGameEffect_000t72", "BG36_MidGameEffect_000t72e", [Printed;4]),
        ("BG36_MidGameEffect_000t73", "BG36_MidGameEffect_000t73e", [Printed;4]),
        ("BG36_MidGameEffect_000t74", "BG36_MidGameEffect_000t74e", [Printed;4]),
        ("BG36_MidGameEffect_000t75", "BG36_MidGameEffect_000t75e", [Printed;4]),
        ("BG36_MidGameEffect_000t64t", "BG36_MidGameEffect_000t64te", [Printed;4]),
        ("BG36_MidGameEffect_000t78", "BG36_MidGameEffect_000t78e", [Printed;4]),
        ("BG36_MidGameEffect_000t79", "BG36_MidGameEffect_000t79e", [Printed;4]),
        ("BG36_MidGameEffect_000t80", "BG36_MidGameEffect_000t80e", [Printed;4]),
        ("BG36_MidGameEffect_000t28t", "BG36_MidGameEffect_000t28te", [Printed,Battlecries,Battlecries,Printed]),
        ("BG36_MidGameEffect_000t29t", "BG36_MidGameEffect_000t29te", [Printed,Deathrattles,Deathrattles,Printed]),
        ("BG36_MidGameEffect_000t30t", "BG36_MidGameEffect_000t30te", [Printed,Spells,Spells,Printed]),
        ("BG36_MidGameEffect_000t81", "BG36_MidGameEffect_000t81e", [Printed;4]),
        ("BG36_MidGameEffect_000t82", "BG36_MidGameEffect_000t82e", [Remaining(2),Printed,Printed,Printed]),
        ("BG36_MidGameEffect_000t88", "BG36_MidGameEffect_000t88e", [Printed,Discards,Discards,Printed]),
        ("BG36_MidGameEffect_000t89", "BG36_MidGameEffect_000t89e", [Printed;4]),
        ("BG36_MidGameEffect_000t90", "BG36_MidGameEffect_000t90e", [Printed;4]),
    ]
};
fn gift_fields(s:&mut String,id:&str,stage:i32,cycle:u32,counts:Option<GiftCounts>)->Option<()> {
    use GiftValue::*;
    s.push_str("|G|");
    let Some((_,effect,slots))=GIFT_LAYOUTS.iter().find(|r|r.0==id) else{return Some(())};
    s.push_str(effect);
    for slot in *slots {
        s.push('|');
        let growth=||taverngym::content::STEADY_GROWTH[stage.clamp(0,2) as usize];
        let value=match slot {
            Printed=>continue,
            Remaining(n)=>(n-cycle%n) as i32,
            GrowthAttack=>growth().0,
            GrowthHealth=>growth().1,
            counter=>{
                let Some(c)=counts else{s.push('?');continue};
                match counter {
                    Battlecries=>c.battlecries, Deathrattles=>c.deathrattles,
                    Spells=>c.spells, Discards=>c.discards,
                    _=>unreachable!(),
                }
            }
        };
        write!(s,"{value}").ok()?;
    }
    Some(())
}
// Send current keywords rather than a list inferred from localized text.
// The printed mechanics of enchantments (e.g. magnetized cards) also apply.
fn keywords(s:&mut String,zone:char,i:usize,m:&Minion,hint:u8,counts:Option<GiftCounts>)->Option<()> {
    use taverngym::types::{Kw,Mech};
    let mut flags=std::collections::BTreeSet::new();
    for name in Kw::NAMES {
        if m.has(Kw::from_name(name)){
            flags.insert(if name=="IMMUNE_ATTACKING" {"IMMUNE_WHILE_ATTACKING"}else{name});
        }
    }
    for id in std::iter::once(m.card).chain(m.attached.iter().copied()){
        let d=db().get(id);
        for name in ["BATTLECRY","DEATHRATTLE","START_OF_COMBAT","END_OF_TURN_TRIGGER",
                     "AVENGE","BACON_RALLY","CHOOSE_ONE","DISCOVER","AURA"]{
            if d.mech.has(Mech::from_name(name)){flags.insert(name);}
        }
    }
    if !m.gained_dr.is_empty(){flags.insert("DEATHRATTLE");}
    match hint {
        1=>{flags.insert("BACON_PAIR_CANDIDATE");}
        2=>{flags.insert("BACON_TRIPLE_CANDIDATE");}
        _=>{}
    }
    if m.golden {flags.insert("PREMIUM");}
    let state=flags.into_iter().collect::<Vec<_>>().join(",");
    use taverngym::types::Races;
    let races=if m.races==Races::ALL {"ALL".to_owned()} else {
        Races::NAMES.iter().copied().filter(|name|m.is(Races::from_name(name))).collect::<Vec<_>>().join(",")
    };
    let d=db().get(m.card);
    let upgrade=d.golden.map_or(0,|id|db().get(id).dbf);
    let normal=d.normal.map_or(0,|id|db().get(id).dbf);
    writeln!(s,"K|{zone}|{i}|{state}|{}|{races}|{upgrade}|{normal}",m.eid).ok()?;
    for (index,&source) in m.attached.iter().enumerate(){
        let def=db().get(source);
        let data=m.attachment_data_at(index);
        let (origin,a,h)=m.effect_source(index);
        let magnetic=origin!=m.eid && (def.mech.has(Mech::MAGNETIC) || def.kw.has(Kw::MAGNETIC));
        // Preserve the fixed ATT prefix for magnetic and direct attachments.
        write!(s,"ATT|{zone}|{i}|{}|{index}|{}|{}|{data}|{}|0|{origin}|{a}|{h}",
            m.eid,def.id,def.dbf,magnetic as u8).ok()?;
        if def.kind==taverngym::cards::CardKind::DarkGift {
            gift_fields(s,&def.id,data,m.cycle,counts)?;
        }
        s.push('\n');
    }
    Some(())
}
fn choice_face(parent:CardId,i:usize)->CardId {
    let d=db().get(parent);
    let base=match d.id.as_str() {
        "BG31_893"=>"BG31_326",
        other=>other,
    };
    // Boundless Potential lists the minion before the spell in the engine.
    let first=(i==0) != (base=="BG31_890");
    let suffix=if first {"t"}else{"t2"};
    db().find(&format!("{base}{suffix}")).unwrap_or(parent)
}
// Per-instance text uses the engine's numeric hooks. Extra casts remain
// independent effects, not a multiplication of the preview.
fn unit_values(s:&mut String,c:&taverngym::engine::Ctx,zone:char,i:usize,m:&Minion)->Option<()> {
    let p=&c.g.players[0];
    let eligible=match (zone,p.pending.last()){
        ('S',_)=>true,
        ('C',Some(Pending::Discover{source,..}))=>{
            let limit=if c.g.cfg.experimental_mode {c.g.cfg.hand_size.max(p.timewarp_hand_limit)}else{c.g.cfg.hand_size};
            // Virtual, locked, transformed and script-consumed picks are not a free copy.
            p.hand.len()<limit && taverngym::script::script(*source).is_none_or(|s|s.discover_pick.is_none())
                && !matches!(db().get(db().normal_of(*source)).id.as_str(),
                    "TB_BaconShop_HP_011"|"BG25_HERO_100p"|"BG25_HERO_100pt"|"BG23_HERO_303p2"|
                    "BG34_330"|"BG34_Treasure_301"|"BG30_MagicItem_416t"|"BG22_HERO_001p"|
                    "TB_BaconShop_HP_081"|"BG22_HERO_201p"|"BG24_Reward_363"|"BG33_Reward_011"|
                    "TB_BaconShop_HP_020"|"BG27_HERO_801p2"|"BG36_HERO_101p"|"BG21_HERO_000p"|
                    "BG31_HERO_802p"|"BG31_HERO_811p"|"BG31_HERO_811p2"|"BG31_HERO_811p3")
                && c.g.legal_mask(0).get(Action::Choose(i).encode()).copied().unwrap_or(false)
        }
        _=>false,
    };
    keywords(s,zone,i,m,if eligible{c.triple_hint(0,m)}else{0},Some(p.stats.gift_counts()))?;
    if let Some(f)=taverngym::script::script(m.card).and_then(|sc|sc.shown){
        let values=f(c,&taverngym::script::Shown{side:0,card:m.card,golden:m.golden,minion:Some(m),data:0});
        if !values.is_empty(){
            write!(s,"N|{zone}|{i}").ok()?;
            for v in values{write!(s,"|{v}").ok()?;}
            s.push('\n');
        }
    }
    Some(())
}
fn item_values(s:&mut String,c:&taverngym::engine::Ctx,zone:char,i:usize,it:&Item)->Option<()> {
    use taverngym::script::{Shown,script};
    let (card,data)=match it {Item::Minion(m)=>return unit_values(s,c,zone,i,m),Item::Spell{card,data}=>(*card,*data)};
    if let Some(sc)=script(card){
        if sc.choose_one {writeln!(s,"K|{zone}|{i}|CHOOSE_ONE|0").ok()?;}
    }
    let Some(shown)=script(card).and_then(|sc|sc.shown) else{return Some(())};
    let sh=Shown{side:0,card,golden:db().get(card).normal.is_some(),minion:None,data};
    let values=shown(c,&sh);
    if values.is_empty(){return Some(())}
    write!(s,"V|{zone}|{i}").ok()?;
    for value in values {write!(s,"|{value}").ok()?;}
    s.push('\n');
    Some(())
}
fn live_numbers(s:&mut String,g:&Game)->Option<()> {
    // The recruit context can perform housekeeping. Never run it on the
    // authoritative state just to update a tooltip.
    let mut tmp=g.clone();
    tmp.cfg.record_log=false;
    tmp.with_recruit(0,|c|{
        let (ga,gh)=c.gem_stats(0);
        let (sa,sh)=c.spell_extra(0);
        // Player tags carry the extra only. A hand Gem carries the total.
        let stats=&c.g.players[0].stats;
        writeln!(s,"G|{}|{}|{sa}|{sh}|{}|{}",ga.saturating_sub(1),gh.saturating_sub(1),stats.elem_give_atk,stats.elem_give_hp).ok()?;
        let p=&c.g.players[0];
        for (i,h) in p.powers.iter().enumerate(){
            if let Some(f)=taverngym::script::script(h.card).and_then(|sc|sc.shown){
                let values=f(c,&taverngym::script::Shown{side:0,card:h.card,golden:false,minion:None,data:0});
                if !values.is_empty(){
                    write!(s,"V|P|{i}").ok()?;
                    for value in values {write!(s,"|{value}").ok()?;}
                    s.push('\n');
                }
            }
        }
        for (i,m) in c.boards[0].iter().enumerate(){unit_values(s,c,'B',i,m)?;}
        for (i,v) in p.shop.iter().enumerate(){item_values(s,c,'S',i,&v.item)?;}
        for (i,v) in p.hand.iter().enumerate(){
            item_values(s,c,'H',i,&v.item)?;
            if v.combined || v.temporary || v.locked>0 {
                writeln!(s,"F|{i}|{}|{}|{}",v.combined as u8,v.temporary as u8,v.locked).ok()?;
            }
        }
        // A hand spell can still be cancelled during a mode or target prompt.
        // Neither the card nor its payment is committed until the last pick.
        if let Some(Pending::Timewarp{chronum,..})=p.pending.last(){
            writeln!(s,"ALT|{chronum}").ok()?;
        }
        if let Some(Pending::ChooseOne{cont:Continuation::HandSpell{hid,..},..}
            | Pending::Target{cont:Continuation::HandSpell{hid,..},..})=p.pending.last(){
            let i=p.hand.iter().position(|h|h.hid==*hid)?;
            writeln!(s,"W|{i}").ok()?;
        }
        match p.pending.last(){
            Some(Pending::ChooseOne{card,..})=>{
                if let Some(f)=taverngym::script::script(*card).and_then(|sc|sc.shown){
                    let values=f(c,&taverngym::script::Shown{side:0,card:*card,golden:false,minion:None,data:0});
                    if values.len()==4{
                        for i in 0..2{writeln!(s,"V|C|{i}|{}|{}",values[i*2],values[i*2+1]).ok()?;}
                    }
                }
            }
            Some(Pending::Discover{options,..})=>{
                for (i,v) in options.iter().enumerate(){item_values(s,c,'C',i,v)?;}
            }
            Some(Pending::Timewarp{options,..})=>{
                for (i,(v,_)) in options.iter().enumerate(){item_values(s,c,'C',i,v)?;}
            }
            _=>{}
        }
        Some(())
    })
}
fn recruit_rows(s:&mut String,g:&Game)->Option<()> {
    let p=&g.players[0];
    if let Some(d)=&p.deity {
        let card=db().get(d.card);
        writeln!(s,"DEITY|{}|{}|{}|{}|{}|{}|{}",card.id,card.dbf,g.cfg.deity_threshold,d.atk,d.hp,
            u8::from(d.golden),u8::from(d.reborn)).ok()?;
    }
    for (i,v) in p.shop.iter().enumerate(){
        if v.kiljaeden_bonus>0{writeln!(s,"EXTRA|{i}|{}",v.kiljaeden_bonus).ok()?;}
        let price=g.slot_price(0,i).map_or("-".to_string(),|(n,h,_)|format!("{n}{}",if h{"血"}else{"金"}));
        writeln!(s,"S|{i}|{}|{}{}",item(&v.item),price,if v.frozen{" 冻"}else{""}).ok()?;
        writeln!(s,"SLOT|{i}|{}|{}",v.sid,SHOP_DROP-(i*SHOP_STRIDE) as i32).ok()?;
    }
    // The same minion can move, sell or activate. Keep the intrinsic
    // cost/use state separate from legal_actions, which queries the live turn.
    for (i,m) in p.board.iter().enumerate(){
        let cost=taverngym::script::script(m.card).and_then(|s|s.activate).map_or(-1,|a|a.0);
        writeln!(s,"B|{i}|{}||{cost}|{}",unit(m),m.activations).ok()?;
    }
    for (i,h) in p.hand.iter().enumerate(){
        writeln!(s,"H|{i}|{}|{}",item(&h.item),if h.locked>0{"锁定"}else{""}).ok()?;
        writeln!(s,"HID|{i}|{}",h.hid).ok()?;
    }
    Some(())
}
// Called from the simulator after each real hook and after turn cleanup.
// with_recruit temporarily moves the warband out of the player.
fn end_snapshot(g:&Game,eid:u32,board:Option<&[Minion]>) {
    let started=std::time::Instant::now();
    let mut copy=g.clone();
    if let Some(v)=board {copy.players[0].board=v.to_vec();}
    let mut s=format!("E|{eid}|{}\n",g.turn);
    if recruit_rows(&mut s,&copy).is_some() && live_numbers(&mut s,&copy).is_some(){
        END_STEPS.with(|slot|slot.borrow_mut().push_str(&s));
    }
    END_NS.set(END_NS.get()+started.elapsed().as_nanos() as u64);
}
fn sigil_step(source:u32,card:&str,atk:i32,hp:i32){
    FEEDS.with(|list|{writeln!(list.borrow_mut(),"SIGIL|{source}|{card}|{atk}|{hp}").ok();});
}
fn feed_step(pos:usize,food:&Minion,demon:u32,a:i32,h:i32,atk:i32,hp:i32,refill:u32){
    FEEDS.with(|list|{
        let d=db().get(food.card);
        writeln!(list.borrow_mut(),"FEED|{pos}|{}|{demon}|{a}|{h}|{atk}|{hp}|{refill}|{}|{}|{}|{}",food.eid,d.id,food.atk,food.hp,d.tier).ok();
    });
}
fn observe_shop(card:&str,id:u32,a:i32,h:i32,atk:i32,hp:i32){
    FEEDS.with(|list|{
        writeln!(list.borrow_mut(),"TRIGGER_SHOP|{card}|{id}|{a}|{h}|{atk}|{hp}").ok();
    });
}
struct ObservingEnd;
impl Drop for ObservingEnd {
    fn drop(&mut self){
        taverngym::SIGIL_OBSERVER.set(None);
        taverngym::END_OBSERVER.set(None);
        taverngym::FEED_OBSERVER.set(None);
        taverngym::SHOP_OBSERVER.set(None);
    }
}
// Play out the remaining bot seats on a copy after our placement is known.
// This must never overwrite the final visible combat or continue the live session.
fn results(g:&Game,s:&mut String)->Option<()> {
    let mut sim=g.clone();
    sim.cfg.record_log=false;
    for _ in 0..24000 {
        if sim.is_over() || sim.stopped_reason.is_some(){break;}
        let Some(p)=(1..8).find(|&p|sim.needs_action(p)) else {break};
        if !sim.auto_claim_buddy(p){
            let a=ai(&mut sim,p);
            if sim.apply(p,a).is_err(){break;}
        }
    }
    for (seat,p) in sim.players.iter().enumerate(){
        let place=if sim.is_over() && p.alive && p.placement==0 {1} else {p.placement};
        writeln!(s,"Z|{seat}|{place}").ok()?;
    }
    Some(())
}
fn view(g:&Game)->Option<String> {
    let p=&g.players[0];
    let done=g.is_over() || !p.alive;
    let mut s=format!("M|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}\n",g.turn,p.gold,p.tier,p.health,p.armor,g.upgrade_price(0),
        g.refresh_price(0),g.cfg.dark_gift_cost,p.placement,g.players.iter().filter(|q|q.alive).count(),done as u8);
    use taverngym::types::Races;
    let pool=Game::draft_types().into_iter().fold(g.lobby_races, Races::union);
    // No explicit inactive list in this ruleset. Do not infer one from NAGA.
    writeln!(s,"RACES|{}|{}|",expanded_tribes(g.lobby_races),expanded_tribes(pool)).ok()?;
    let health=if g.refresh_price(0)>0 { g.malchezaar(0).map_or(0,|i|p.board[i].counter) }else{0};
    writeln!(s,"REF|{}|{health}",p.free_refreshes).ok()?;
    for (i,q) in g.players.iter().enumerate(){
        let hero=q.hero.map(|h|db().get(h).id.as_str()).unwrap_or("");
        let power=q.powers.first().map(|p|db().get(p.card).id.as_str()).unwrap_or("");
        let next=q.next_opponent.map_or(0,|seat|seat+1);
        for (slot,&card) in q.trinkets.iter().enumerate(){
            let d=db().get(card);
            writeln!(s,"TRINKET|{i}|{slot}|{}|{}",d.id,d.dbf).ok()?;
        }
        writeln!(s,"R|{i}|{}|{}|{}|{hero}|{}|{}|{power}|{next}",q.health+q.armor,q.tier,q.placement,q.health,q.armor).ok()?;
    }
    for c in &g.last_combats {
        if let Some(b)=c.b.or(g.ghost_player) {
            writeln!(s,"DUEL|{}|{}|{b}|{}|{}|{}",c.turn,c.a,c.winner,c.damage,u8::from(c.b.is_none())).ok()?;
        }
    }
    if let Some(c)=g.last_combats.iter().rev().find(|c|c.a==0 || c.b==Some(0)){
        let opp=if c.a==0 {c.b}else{Some(c.a)};
        let result=if c.winner==2 {"平局"} else if c.winner==(c.a!=0) as u8 {"胜利"}else{"失利"};
        writeln!(s,"L|{}|{}|{}|{}",c.turn,opp.map_or("幽灵".into(),|j|format!("席位 {}",j+1)),result,c.damage).ok()?;
    }
    if let Some(h)=p.hero {writeln!(s,"I|0|{}||",card(h)).ok()?;}
    recruit_rows(&mut s,g)?;
    let gifts=g.cfg.dark_gift_tiers(g.turn);
    writeln!(s,"DG|{}|{}",gifts.first().unwrap_or(&0),gifts.last().unwrap_or(&0)).ok()?;
    writeln!(s,"Y|{}|{}|{}|{}|{}|{}",g.cfg.dark_gift_unlock_turn,g.cfg.dark_gift_uses.saturating_sub(p.dark_gift_uses),
        p.dark_gift_used_turn as u8,g.cfg.timewarp_turns[0],g.cfg.timewarp_turns[1],g.cfg.timewarp_enabled as u8).ok()?;
    for (i,x) in p.powers.iter().enumerate(){
        let limit=g.observed_power_limit(0,i);
        // A targeting capability belongs to the power even when the hand is empty.
        if taverngym::script::script(x.card).is_some_and(|s|
            s.hero_power_target==taverngym::script::TargetSpec::Hand) {
            writeln!(s,"K|P|{i}|CAN_TARGET_CARDS_IN_HAND|0").ok()?;
        }
        writeln!(s,"P|{i}|{}||{}金|{}|{}|{}|{}",card(x.card),g.hero_power_price(0,i).unwrap_or(0),
            x.uses_turn,limit,x.cooldown,x.uses_game).ok()?;
    }
    if done {
        results(g,&mut s)?;
        if p.hero.is_some(){live_numbers(&mut s,g)?;}
        return Some(s)
    }
    if let Some(top)=p.pending.last(){
        let title=match top {
            Pending::HeroSelect{..}=>"选择英雄".into(),Pending::Discover{..}=>"发现".into(),
            Pending::ChooseOne{..}=>"选择效果".into(),Pending::Target{..}=>"指定目标".into(),
            Pending::HeroPowerChoice{..}=>"选择技能".into(),Pending::Trinket{..}=>"选择饰品".into(),
            Pending::Quest{..}=>"选择任务".into(),Pending::Timewarp{chronum,..}=>format!("时空扭曲酒馆    余额 {chronum}"),
        };
        writeln!(s,"T|{title}").ok()?;
        if let Pending::Discover{source,..}=top {
            let def=db().get(*source);
            writeln!(s,"ORIGIN|{}|{}",def.id,u8::from(def.kind.is_spell())).ok()?;
        }
        for i in 0..top.len(){
            let v=match top {
                Pending::HeroSelect{options}|Pending::HeroPowerChoice{options,..}=>format!("{}||",card(options[i])),
                Pending::Trinket{options,free,..}=>format!("{}||{}金",card(options[i]),if *free{0}else{g.trinket_price(0,options[i])}),
                Pending::Quest{options,..}=>format!("{}||",card(options[i].0)),
                Pending::Discover{options,..}=>format!("{}|",item(&options[i])),
                Pending::ChooseOne{card:c,..}=>format!("{}||选项 {}",card(choice_face(*c,i)),i+1),
                Pending::Timewarp{options,..}=>options.get(i).map_or("|离开酒馆|0||".into(),|(v,c)|format!("{}|{c} 时币",item(v))),
                Pending::Target{options,..}=>{
                    let id=options[i];
                    if let Some((j,m))=p.board.iter().enumerate().find(|(_,m)|m.eid==id){format!("{}|阵容 {}",unit(m),j+1)}
                    else if let Some((j,v))=p.shop.iter().enumerate().find(|(_,v)|v.sid==id || v.item.as_minion().is_some_and(|m|m.eid==id)){format!("{}|商店 {}",item(&v.item),j+1)}
                    else if let Some((j,v))=p.hand.iter().enumerate().find(|(_,v)|v.hid==id){format!("{}|手牌 {}",item(&v.item),j+1)}
                    else {format!("|目标 {}|0||",i+1)}
                }
            };
            if let Pending::Discover{options,..}=top {
                if let Some(m)=options[i].as_minion(){
                    for &gift in &m.attached{
                        let d=db().get(gift);
                        if d.kind!=taverngym::cards::CardKind::DarkGift{continue}
                        let text=if d.text_zh.is_empty(){&d.text}else{&d.text_zh};
                        writeln!(s,"J|{i}|{}|{}",card(gift),text.replace(['|','\n','\r']," ")).ok()?;
                    }
                }
            }
            if let Pending::HeroSelect{options}=top{
                let d=db().get(options[i]);
                writeln!(s,"Q|{i}|{}|{}|{}|{}",d.armor,d.hero_power.map_or(0,|power|db().get(power).dbf),u8::from(g.legal_mask(0)[Action::Choose(i).encode()]),d.dbf).ok()?;
            }
            writeln!(s,"C|{i}|{v}").ok()?;
        }
    }
    if p.hero.is_some() {live_numbers(&mut s,g)?;}
    for n in g.legal_actions(0){
        use Action::*;
        let (key,x,y)=match Action::decode(n)?{
            EndTurn=>("end",0,0),Refresh=>("roll",0,0),Freeze=>("ice",0,0),Upgrade=>("up",0,0),
            DarkGift=>("gift",0,0),HeroPower(i)=>("power",i,0),Cancel=>("cancel",0,0),
            Buy(i)=>("buy",i,0),Sell(i)=>("sell",i,0),Activate(i)=>("use",i,0),Choose(i)=>("pick",i,0),
            Play{hand,pos}=>("play",hand,pos),Magnetize{hand,board}=>("mag",hand,board),Move{from,to}=>("move",from,to)
        };
        writeln!(s,"A|{n}|{key}|{x}|{y}").ok()?;
    }
    Some(s)
}
// -1 starts a session, -2 reads it, -3 asks the practice policy to act once.
// Only commit a move after generating its complete display state.
#[unsafe(no_mangle)]
pub extern "C" fn lobby_cards_ready() -> i32 {
    std::panic::catch_unwind(taverngym::cards::load_local_db).unwrap_or(false) as i32
}

#[unsafe(no_mangle)]
pub unsafe extern "C" fn board_step(seed:u64,action:i32,out:*mut u8,cap:usize)->i32{
    unsafe {step(&TABLE,seed,action,out,cap,false,Request::Play)}
}

// Separate native session. Starting or resuming one view must not reset the other.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_step(seed:u64,action:i32,out:*mut u8,cap:usize)->i32{
    unsafe {step(&LOBBY,seed,action,out,cap,true,Request::Play)}
}

const SEVEN:u8=1;
const GRANT:u8=4;
const UNLIMITED:u8=8;
enum Request { Play, Custom(u8), Grant(u32) }

#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_custom(seed:u64,flags:u32,out:*mut u8,cap:usize)->i32{
    if flags>15 {return -1}
    unsafe{step(&LOBBY,seed,-4,out,cap,true,Request::Custom(flags as u8))}
}

// The gallery shows the seed's actual shop universes. Do not filter by
// remaining stock or current tier, or include other seasons' generated cards.
fn gallery(g:&Game)->impl Iterator<Item=CardId>+'_ {
    let max=if g.players[0].tier7 {7} else {6};
    g.universe.iter().chain(&g.spell_universe).copied().filter(move |&id|{
        let d=db().get(id);
        d.dbf>0 && d.tier>0 && d.tier<=max
    })
}
fn tribes(r:taverngym::types::Races)->String{
    use taverngym::types::Races;
    if r==Races::ALL {return "ALL".into()}
    expanded_tribes(r)
}
fn expanded_tribes(r:taverngym::types::Races)->String{
    use taverngym::types::Races;
    Races::NAMES.iter().copied().filter(|&name|r.intersects(Races::from_name(name))).collect::<Vec<_>>().join(",")
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_pool(out:*mut u8,cap:usize)->i32{
    std::panic::catch_unwind(||LOBBY.with(|slot|{
        let state=slot.borrow();
        let g=state.as_ref()?;
        let mut s=format!("T|{}\n",tribes(g.lobby_races));
        for id in gallery(g){
            let d=db().get(id);
            let kind=if d.kind==taverngym::cards::CardKind::Minion {"M"} else {"S"};
            writeln!(s,"{kind}|{}|{}|{}|{}",d.dbf,d.id,d.tier,tribes(d.races)).ok()?;
        }
        if out.is_null() || cap<s.len(){return None}
        unsafe{std::ptr::copy_nonoverlapping(s.as_ptr(),out,s.len());}
        Some(s.len() as i32)
    })).unwrap_or(Some(-2)).unwrap_or(-1)
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_grant(dbid:u32,out:*mut u8,cap:usize)->i32{
    unsafe{step(&LOBBY,0,-20,out,cap,true,Request::Grant(dbid))}
}
fn grant(g:&mut Game,dbid:u32)->Option<()>{
    let p=&g.players[0];
    if p.practice_flags & GRANT==0 || !g.needs_action(0) || p.hero.is_none() ||
        !p.pending.is_empty() || p.hand.len()>=g.cfg.hand_size || dbid==0 {return None}
    let card=gallery(g).find(|&id|db().get(id).dbf as u32==dbid)?;
    g.with_recruit(0,|ctx|{
        // A generated minion has no pool copies. Selling it cannot inflate
        // or drain another player's supply. Normal hand triggers still run.
        if db().get(card).kind==taverngym::cards::CardKind::Minion {
            let m=ctx.new_minion(0,card);
            ctx.add_to_hand(0,Item::Minion(m))?;
        }else{ctx.give_card(0,card)?;}
        ctx.check_triples(0);
        ctx.resolve_deaths();
        Some(())
    })
}

// Preview the first target prompt using the same legal move and RNG state.
// Positions refer to the current view (before insertion of a battlecry minion).
// No mutation, auto-advance or choice commitment during option construction.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_targets(action:i32,out:*mut u8,cap:usize)->i32{
    if out.is_null() || cap==0 || action<0 {return -1}
    std::panic::catch_unwind(|| LOBBY.with(|cell|{
        let table=cell.borrow();
        let current=table.as_ref()?;
        let p=&current.players[0];
        let mut g=current.clone();
        if !g.legal_mask(0).get(action as usize).copied().unwrap_or(false){return None}
        g.apply_index(0,action as usize).ok()?;
        let Some(Pending::Target{options,..})=g.players[0].pending.last() else{return Some(0)};
        let mut s=String::new();
        for (i,&id) in options.iter().enumerate(){
            if !g.legal_mask(0).get(Action::Choose(i).encode()).copied().unwrap_or(false){continue}
            let (zone,index)=if let Some(j)=p.board.iter().position(|m|m.eid==id){("B",j)}
                else if let Some(j)=p.shop.iter().position(|v|v.sid==id || v.item.as_minion().is_some_and(|m|m.eid==id)){("S",j)}
                else if let Some(j)=p.hand.iter().position(|v|v.hid==id){("H",j)}
                else {return Some(0)};
            writeln!(s,"{zone}|{index}|{i}").ok()?;
        }
        if s.len()>cap{return None}
        unsafe{std::ptr::copy_nonoverlapping(s.as_ptr(),out,s.len());}
        Some(s.len() as i32)
    })).unwrap_or(Some(-2)).unwrap_or(-1)
}

// A separate variable-length view keeps the recruit packet small. Snapshots
// and strikes belong to the actual resolved fight, including generated units.
fn combat_view(g:&Game)->Option<String>{
    let Some(r)=g.last_combats.iter().rev().find(|r|!r.frames.is_empty() && (r.a==0 || r.b==Some(0)))
        else{return Some(String::new())};
    let us=usize::from(r.a!=0);
    let foe=if us==0{r.b}else{Some(r.a)};
    let hero=foe.and_then(|j|g.players[j].hero).map(|id|db().get(id).id.as_str()).unwrap_or("TB_BaconShopBob");
    let tier=foe.map_or(1,|j|g.players[j].tier);
    let health=foe.map_or(30,|j|g.players[j].health+g.players[j].armor);
    let result=if r.winner==2{0}else if r.winner as usize==us{1}else{2};
    let mut s=format!("R|{}|{hero}|{tier}|{health}|{result}|{}\n",r.turn,r.damage);
    for frame in &r.frames{
        s.push_str("F\n");
        if let Some(id)=frame.deity_entry{writeln!(s,"DEITY_IN|{id}").ok()?;}
        if let Some((id,targets))=&frame.awakening{
            write!(s,"AWAKEN|{id}").ok()?;
            for target in targets{write!(s,"|{target}").ok()?;}
            s.push('\n');
        }
        if let Some((a,b))=frame.observed_rally{writeln!(s,"RALLY|{a}|{b}").ok()?;}
        for &(source,atk,hp) in &frame.observed_sigil{
            writeln!(s,"SIGIL|{source}|{atk}|{hp}").ok()?;
        }
        for &(source,hid,rally) in &frame.observed_gains{
            writeln!(s,"GAIN|{source}|{hid}|{}",u8::from(rally)).ok()?;
        }
        for (a,b) in &frame.attacks{writeln!(s,"A|{a}|{b}").ok()?;}
        for side in 0..2{
            for (pos,m) in frame.boards[us^side].iter().enumerate(){
                let d=db().get(m.card);
                write!(s,"U|{}|{}|{}|{}|{}|{}|{}|{}|",m.eid,side+1,pos+1,d.id,d.tier,m.atk,m.hp,m.max_hp).ok()?;
                keywords(&mut s,'X',pos,m,0,frame.observed_gifts[us^side])?;
            }
        }
    }
    Some(s)
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_history(out:*mut u8,cap:usize)->i32 {
    unsafe { read_record(&LEDGER,out,cap) }
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_replay(out:*mut u8,cap:usize)->i32 {
    unsafe { read_record(&REPLAY,out,cap) }
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_end_steps(out:*mut u8,cap:usize)->i32 {
    unsafe { read_record(&LAST_END,out,cap) }
}
unsafe fn read_record(key:&'static std::thread::LocalKey<RefCell<String>>,out:*mut u8,cap:usize)->i32{
    std::panic::catch_unwind(||key.with(|slot|{
        let s=slot.borrow();
        if !out.is_null() && cap>=s.len(){unsafe{std::ptr::copy_nonoverlapping(s.as_ptr(),out,s.len());}}
        s.len() as i32
    })).unwrap_or(-1)
}

// Read synchronously on the thread that committed the last native step.
// Times in ns: combat (inclusive), frame copies, closing snapshots, replay, view,
// game construction/clone and automatic moves (may include combat).
#[unsafe(no_mangle)]
pub extern "C" fn lobby_time_ns(index:u32)->u64 {
    LAST_TIMING.get().get(index as usize).copied().unwrap_or(0)
}
// Local shop drops are replayable bridge commands, outside the training action
// space and the draft/grant codes. Export the base so the client only needs
// to subtract the zero-based destination. Move the entire slot, including sid.
const SHOP_DROP:i32 = -100;
const SHOP_STRIDE:usize = 16;
fn reposition_shop(g:&mut Game,action:i32)->Option<()> {
    if !g.needs_action(0) || g.is_over(){return None}
    let p=&mut g.players[0];
    if p.hero.is_none() || !p.pending.is_empty() || !p.alive {return None}
    let code=SHOP_DROP.checked_sub(action)? as usize;
    let (from,to)=(code/SHOP_STRIDE,code%SHOP_STRIDE);
    if p.shop.len()>SHOP_STRIDE || from>=p.shop.len() || to>=p.shop.len(){return None}
    let offer=p.shop.remove(from);
    p.shop.insert(to,offer);
    Some(())
}
unsafe fn step(slot:&'static std::thread::LocalKey<RefCell<Option<Game>>>,seed:u64,action:i32,out:*mut u8,cap:usize,native:bool,request:Request)->i32{
    if out.is_null() || cap==0 {return -1}
    if lobby_cards_ready()==0 { return -1; }
    std::panic::catch_unwind(|| slot.with(|cell|{
        let mut table=cell.borrow_mut();
        // -4 is a normal offline table. Four candidates, all draftable.
        // -1 preserves the original two-card deterministic regression fixtures.
        let four=native && action == -4;
        let mut ledger=String::new();
        let mut reserves=RESERVES.get();
        let setup=std::time::Instant::now();
        let mut g=if action == -1 || four {
            let mut cfg=RulesConfig::from_json(include_str!("preset.json")).ok()?;
            // Reserve from the very same shuffled and lobby-filtered pool.
            // All eight seats keep four offers. Hidden replacements can never
            // overlap another player's offered cards or a previous selection.
            if four{cfg.hero_choices=6;}
            let mut game=Game::new(seed,cfg);
            if let Request::Custom(flags)=request {
                // Seven is a table rule. The three testing aids are private.
                if flags & SEVEN!=0 {for p in &mut game.players {p.tier7=true;}}
                game.players[0].practice_flags=flags;
            }
            if four{
                // Keep the six-card deal and RNG stream. The first two reserves
                // are unchanged, the others come from unused tails in seat order.
                let mut shown=Vec::new();
                let mut tails=Vec::new();
                for player in &mut game.players{
                    let Some(Pending::HeroSelect{options})=player.pending.last_mut() else{return None};
                    if options.len()!=6{return None}
                    tails.extend(options.drain(4..));
                    shown.extend_from_slice(options);
                }
                let mut available=tails.into_iter().filter(|id|{
                    if shown.contains(id){return false}
                    shown.push(*id);
                    true
                });
                for reserve in &mut reserves{*reserve=Some(available.next()?);}
                game.cfg.hero_choices=4;
            }
            game
        }else{table.as_ref()?.clone()};
        let setup_ns=setup.elapsed().as_nanos() as u64;
        FEEDS.with(|list|list.borrow_mut().clear());
        let record=native && action==Action::EndTurn.encode() as i32;
        if native {
            taverngym::COMBAT_NS.set(0);
            taverngym::FRAME_NS.set(0);
            END_NS.set(0);
        }
        let logging=g.cfg.record_log;
        if record{g.cfg.record_log=true;}
        let shop_drop=native && action<=SHOP_DROP;
        if shop_drop {
            reposition_shop(&mut g,action)?;
        }else if let Request::Grant(dbid)=request {
            let _observer=ObservingEnd;
            taverngym::SIGIL_OBSERVER.set(Some(sigil_step));
            grant(&mut g,dbid)?;
        }else if native && (-13..=-10).contains(&action) {
            if g.cfg.hero_choices!=4{return None}
            let index=(-10-action) as usize;
            let next=reserves[index].take()?;
            if g.players.iter().any(|pl|matches!(pl.pending.last(),Some(Pending::HeroSelect{options}) if options.contains(&next))){return None}
            let Some(Pending::HeroSelect{options})=g.players[0].pending.last_mut() else{return None};
            *options.get_mut(index)?=next;
        }else if action == -3 || action>=0 {
            if !g.needs_action(0){return None}
            let n=if action == -3 {ai(&mut g,0).encode()} else {action as usize};
            if !g.legal_mask(0).get(n).copied().unwrap_or(false){return None}
            let _observer=native.then(||{
                if !record{
                    taverngym::SIGIL_OBSERVER.set(Some(sigil_step));
                    taverngym::FEED_OBSERVER.set(Some(feed_step));
                    taverngym::SHOP_OBSERVER.set(Some(observe_shop));
                }
                END_STEPS.with(|s|s.borrow_mut().clear());
                if record{taverngym::END_OBSERVER.set(Some(end_snapshot));}
                ObservingEnd
            });
            g.apply_index(0,n).ok()?;
        }else if action!= -1 && action!= -2 && !four {return None}
        let advancing=std::time::Instant::now();
        if !shop_drop {advance(&mut g,&mut ledger)?;}
        let advance_ns=advancing.elapsed().as_nanos() as u64;
        // Refill after real costs and their triggers. Timewarp currency,
        // reroll tokens and the other seven seats remain independent.
        if !shop_drop && g.players[0].practice_flags & UNLIMITED!=0 && g.players[0].hero.is_some(){
            g.players[0].gold=99;
        }
        if record{g.cfg.record_log=logging;}
        let combat=taverngym::COMBAT_NS.get();
        let frames=taverngym::FRAME_NS.get();
        let start=std::time::Instant::now();
        let replay=if record{combat_view(&g)?}else{String::new()};
        let replay_ns=if record{start.elapsed().as_nanos() as u64}else{0};
        if record && !logging{
            for r in &mut g.last_combats {r.frames.clear();}
            g.log.clear();
        }
        let start=std::time::Instant::now();
        let mut s=describe(view(&g)?)?;
        let view_ns=start.elapsed().as_nanos() as u64;
        if native{s.push_str(&FEEDS.take());}
        if s.len()>cap{return None}
        unsafe{std::ptr::copy_nonoverlapping(s.as_ptr(),out,s.len());}
        if native && action != -2 {
            LAST_TIMING.set([combat,frames,END_NS.get(),replay_ns,view_ns,setup_ns,advance_ns]);
            LEDGER.with(|out|*out.borrow_mut()=ledger);
            RESERVES.set(reserves);
            REPLAY.with(|slot|*slot.borrow_mut()=replay);
            let end=if record{END_STEPS.take()}else{String::new()};
            LAST_END.with(|slot|*slot.borrow_mut()=end);
        }
        *table=Some(g);
        Some(s.len() as i32)
    })).unwrap_or(Some(-2)).unwrap_or(-1)
}

// Compare the installed client definition with the active script, without
// running an action or changing the current match.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_activation_cost(name:*const std::ffi::c_char)->i32 {
    if name.is_null() || lobby_cards_ready()==0 { return -2; }
    let Ok(name)=(unsafe{std::ffi::CStr::from_ptr(name)}).to_str() else { return -2 };
    let Some(id)=db().find(name) else {return -2};
    taverngym::script::script(id).and_then(|s|s.activate).map_or(-1,|a|a.0 as i32)
}

// Emit only numeric shapes for the local parity check. No client data or
// testing entry points are linked into the deployed library.
#[test]
fn preview_catalog() {
    for &(source,effect,_) in GIFT_LAYOUTS {
        println!("GIFT|{source}|{effect}");
    }
    use taverngym::{cards::CardKind,script::{script,Shown}};
    let mut g=Game::new(722,RulesConfig::from_json(include_str!("preset.json")).unwrap());
    for pass in 0..2 {
        if pass==1 {
            let stats=&mut g.players[0].stats;
            stats.gold_spent_turn=11;
            stats.gold_spent_total=37;
            stats.gem_atk=3;
            stats.gem_hp=7;
            stats.cards_played=9;
            stats.minions_bought=8;
            stats.elementals_played=5;
            stats.refreshes=4;
        }
        g.with_recruit(0,|c|{
            for d in db().iter() {
                let sc=script(d.cid);
                let Some(f)=sc.and_then(|s|s.shown) else {continue};
                let m=(d.kind==CardKind::Minion).then(||c.new_minion(0,d.cid));
                let values=f(c,&Shown{side:0,card:d.cid,golden:d.normal.is_some(),minion:m.as_ref(),data:0});
                println!("PREVIEW|{}|{}|{}",d.id,pass,
                    values.iter().map(i32::to_string).collect::<Vec<_>>().join(","));
            }
        });
    }
}

#[test]
fn native_awakening_frames(){
    use taverngym::{content::deity_awakened,script::Me,types::Kw};
    for (name,count,golden,experiment) in [
        ("BGFYM_000",0,false,false),("BGFYM_000",2,false,false),
        ("BGFYM_000",3,true,true),("BGFYM_011",2,false,true)
    ]{
        let mut game=Game::new(722,RulesConfig::from_json(include_str!("preset.json")).unwrap());
        game.cfg.record_log=true;
        if experiment{game.players[0].trinkets.push(db().id("BG36_MagicItem_416"));}
        game.with_recruit(0,|c|{
            c.combat=true;
            let base=db().id(name);
            let card=if golden{db().golden_of(base)}else{base};
            let mut deity=c.new_minion(0,card);
            deity.set_stats(7,4);
            let eid=deity.eid;
            for _ in 0..count{
                let ally=c.new_minion(0,db().id("BG36_098"));
                c.boards[0].push(ally);
            }
            c.boards[0].push(deity);
            deity_awakened(c,Me{side:0,eid,card,golden,opt:0,pos:count,data:0});
            let [entry,wake]=c.frames.as_slice() else{panic!("Expected two observations")};
            assert_eq!(entry.deity_entry,Some(eid));
            let recipients=if name=="BGFYM_000"{count}else{0};
            let ids=entry.boards[0][..recipients].iter().map(|m|m.eid).collect();
            assert_eq!(wake.awakening,Some((eid,ids)));
            assert!(!entry.boards[0][count].has(Kw::REBORN));
            assert_eq!(wake.boards[0][count].has(Kw::REBORN),experiment);
            let gain=entry.boards[0].iter().zip(&wake.boards[0]).fold((0,0),|(a,h),(x,y)|
                (a+y.atk-x.atk,h+y.max_hp-x.max_hp));
            let mult=if recipients==0{0}else if golden{2}else{1};
            assert_eq!(gain,(7*mult,4*mult));
        });
    }
}

#[test]
fn gift_layouts_are_explicit(){
    let mut seen=std::collections::HashSet::new();
    for &(id,_,_) in GIFT_LAYOUTS {
        assert!(seen.insert(id));
        assert_eq!(db().get(db().id(id)).kind,taverngym::cards::CardKind::DarkGift);
    }
    for (source,expected) in [
        ("BG36_MidGameEffect_000t18","|G|BG36_MidGameEffect_000t18e|1|||"),
        ("BG36_MidGameEffect_000t51","|G|BG36_MidGameEffect_000t51e|2|3|2|3"),
        ("BG36_MidGameEffect_000t28t","|G|BG36_MidGameEffect_000t28te||?|?|"),
        ("BG36_MidGameEffect_000t28","|G|BG36_MidGameEffect_000t28e||?|?|"),
        ("BG36_MidGameEffect_000t82","|G|BG36_MidGameEffect_000t82e|1|||"),
        ("BG36_MidGameEffect_000t4","|G|"),
    ]{
        let mut fields=String::new();
        gift_fields(&mut fields,source,1,1,None).unwrap();
        assert_eq!(fields,expected);
    }
}

#[test]
fn scars_counts_battlecries_per_frame(){
    let mut g=Game::new(722,RulesConfig::from_json(include_str!("preset.json")).unwrap());
    g.cfg.record_log=true;
    g.with_recruit(0,|c|{
        let mut m=Minion::new(1000,db().id("BG31_177"));
        m.attach(db().id("BG36_MidGameEffect_000t28t"),0);
        c.boards[0].push(m);
        for n in 1..=2 {
            c.bump_player_stat(0,|st|{
                st.battlecries_triggered=n;st.deathrattles_triggered=n+1;
                st.tavern_spells_cast=n+2;st.cards_discarded=n+3;
            });
            c.frame();
        }
        for (frame,n) in c.frames.iter().zip(1..=2){
            assert_eq!(frame.observed_gifts,[Some(GiftCounts{battlecries:n,deathrattles:n+1,spells:n+2,discards:n+3}),None]);
            for (gift,count) in [("BG36_MidGameEffect_000t29t",n+1),("BG36_MidGameEffect_000t30",n+2),
                                  ("BG36_MidGameEffect_000t88",n+3)]{
                let mut fields=String::new();
                gift_fields(&mut fields,gift,0,0,frame.observed_gifts[0]).unwrap();
                assert!(fields.ends_with(&format!("||{count}|{count}|")));
            }
            let m=&frame.boards[0][0];
            assert_eq!((m.atk,m.hp),(3+2*n,1+2*n));
            let mut out=String::new();
            keywords(&mut out,'X',0,m,0,frame.observed_gifts[0]).unwrap();
            assert!(out.ends_with(&format!("|G|BG36_MidGameEffect_000t28te||{n}|{n}|\n")));
        }
        assert_eq!(c.frames.len(),2);
    });
}

#[test]
fn native_hint_rules(){
    use taverngym::types::Races;
    let mut g=Game::new(722,RulesConfig::from_json(include_str!("preset.json")).unwrap());
    g.players[0].pending.clear();
    g.with_recruit(0,|c|{
        let id=db().id("BGS_004");
        let m=Minion::new(1000,id);
        assert_eq!(c.triple_hint(0,&m),0);
        let mut host=Minion::new(1001,id);
        host.attach(id,0);
        c.boards[0].push(host);
        assert_eq!(c.triple_hint(0,&m),1);
        c.g.cfg.triple_copies=2;
        assert_eq!(c.triple_hint(0,&m),2);
        c.g.cfg.triple_copies=3;
        c.add_to_hand(0,Item::Minion(Minion::new(1002,id))).unwrap();
        assert_eq!(c.triple_hint(0,&m),2);
        assert_eq!(c.triple_hint(0,&Minion::new(1003,db().golden_of(id))),0);
        c.g.players[0].hand[0].locked=1;
        assert_eq!(c.triple_hint(0,&m),1);
        c.boards[0][0].combat_only=true;
        assert_eq!(c.triple_hint(0,&m),0);
        let wild=db().id("BG26_175");
        let elem=db().iter().find(|d|d.id!="BG26_175" && d.golden.is_some() &&
            d.races.intersects(Races::ELEMENTAL)).unwrap().cid;
        c.boards[0]=vec![Minion::new(1,elem),Minion::new(2,elem)];
        for card in [wild,db().golden_of(wild)]{
            assert_eq!(c.triple_hint(0,&Minion::new(3,card)),2);
            c.boards[0][1]=Minion::new(2,card);
            assert_eq!(c.triple_hint(0,&Minion::new(3,elem)),2);
            c.boards[0][1]=Minion::new(2,elem);
        }
        let mut mixed=m.clone();
        mixed.attach(db().id("BG36_MidGameEffect_000t52"),7);
        mixed.attach(db().id("BG36_MidGameEffect_000t90"),9);
        let mut out=String::new();
        keywords(&mut out,'X',2,&mixed,0,Some(GiftCounts::default())).unwrap();
        assert!(out.contains("ATT|X|2|1000|0|BG36_MidGameEffect_000t52|") &&
            out.contains("|7|0|0") && out.contains("|9|0|0"));
    });
    let mut cfg=RulesConfig::from_json(include_str!("preset.json")).unwrap();
    cfg.lobby_types=vec!["NAGA".into()];
    let forced=Game::new(722,cfg);
    assert!(forced.lobby_races.intersects(Races::NAGA));
    assert_eq!(expanded_tribes(Races::ALL).split(',').count(),Races::COUNT);
}
