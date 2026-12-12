use std::{cell::RefCell,fmt::Write};
use taverngym::{Action,Game,RulesConfig,bot,cards::{db,CardId},state::{Item,Pending,Minion}};
include!("policy.inc");

thread_local! {
    static TABLE: RefCell<Option<Game>> = const { RefCell::new(None) };
    static LOBBY: RefCell<Option<Game>> = const { RefCell::new(None) };
}
fn ai(g:&mut Game,p:usize)->Action {
    let base=bot::choose_action(g,p);
    intervene(g,p,base,47)
}
fn advance(g:&mut Game)->Option<()> {
    for _ in 0..24000 {
        if g.stopped_reason.is_some() || g.truncated_combats>0 || g.turn_limit_end {return None}
        if g.is_over() || !g.players[0].alive {return Some(())}
        if g.needs_action(0) {
            if g.auto_claim_buddy(0){continue}
            return Some(())
        }
        let p=(1..8).find(|&p|g.needs_action(p))?;
        if !g.auto_claim_buddy(p) {let a=ai(g,p);g.apply(p,a).ok()?;}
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
fn view(g:&Game)->Option<String> {
    let p=&g.players[0];
    let done=g.is_over() || !p.alive;
    let mut s=format!("M|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}|{}\n",g.turn,p.gold,p.tier,p.health,p.armor,g.upgrade_price(0),
        g.refresh_price(0),g.cfg.dark_gift_cost,p.placement,g.players.iter().filter(|q|q.alive).count(),done as u8);
    for (i,q) in g.players.iter().enumerate(){
        writeln!(s,"R|{i}|{}|{}|{}",q.health+q.armor,q.tier,q.placement).ok()?;
    }
    if let Some(c)=g.last_combats.iter().rev().find(|c|c.a==0 || c.b==Some(0)){
        let opp=if c.a==0 {c.b}else{Some(c.a)};
        let result=if c.winner==2 {"平局"} else if c.winner==(c.a!=0) as u8 {"胜利"}else{"失利"};
        writeln!(s,"L|{}|{}|{}|{}",c.turn,opp.map_or("幽灵".into(),|j|format!("席位 {}",j+1)),result,c.damage).ok()?;
    }
    if let Some(h)=p.hero {writeln!(s,"I|0|{}||",card(h)).ok()?;}
    for (i,v) in p.shop.iter().enumerate(){
        let price=g.slot_price(0,i).map_or("-".to_string(),|(n,h,_)|format!("{n}{}",if h{"血"}else{"金"}));
        writeln!(s,"S|{i}|{}|{}{}",item(&v.item),price,if v.frozen{" 冻"}else{""}).ok()?;
    }
    for (i,m) in p.board.iter().enumerate(){writeln!(s,"B|{i}|{}|",unit(m)).ok()?;}
    for (i,h) in p.hand.iter().enumerate(){writeln!(s,"H|{i}|{}|{}",item(&h.item),if h.locked>0{"锁定"}else{""}).ok()?;}
    for (i,x) in p.powers.iter().enumerate(){writeln!(s,"P|{i}|{}||{}金",card(x.card),g.hero_power_price(0,i).unwrap_or(0)).ok()?;}
    if done {return Some(s)}
    if let Some(top)=p.pending.last(){
        let title=match top {
            Pending::HeroSelect{..}=>"选择英雄".into(),Pending::Discover{..}=>"发现".into(),
            Pending::ChooseOne{..}=>"选择效果".into(),Pending::Target{..}=>"指定目标".into(),
            Pending::HeroPowerChoice{..}=>"选择技能".into(),Pending::Trinket{..}=>"选择饰品".into(),
            Pending::Quest{..}=>"选择任务".into(),Pending::Timewarp{chronum,..}=>format!("时空扭曲酒馆    余额 {chronum}"),
        };
        writeln!(s,"T|{title}").ok()?;
        for i in 0..top.len(){
            let v=match top {
                Pending::HeroSelect{options}|Pending::HeroPowerChoice{options,..}=>format!("{}||",card(options[i])),
                Pending::Trinket{options,free,..}=>format!("{}||{}金",card(options[i]),if *free{0}else{g.trinket_price(0,options[i])}),
                Pending::Quest{options,..}=>format!("{}||",card(options[i].0)),
                Pending::Discover{options,..}=>format!("{}|",item(&options[i])),
                Pending::ChooseOne{card:c,..}=>format!("{}||选项 {}",card(*c),i+1),
                Pending::Timewarp{options,..}=>options.get(i).map_or("|离开酒馆|0||".into(),|(v,c)|format!("{}|{c} 时币",item(v))),
                Pending::Target{options,..}=>{
                    let id=options[i];
                    if let Some((j,m))=p.board.iter().enumerate().find(|(_,m)|m.eid==id){format!("{}|阵容 {}",unit(m),j+1)}
                    else if let Some((j,v))=p.shop.iter().enumerate().find(|(_,v)|v.sid==id || v.item.as_minion().is_some_and(|m|m.eid==id)){format!("{}|商店 {}",item(&v.item),j+1)}
                    else if let Some((j,v))=p.hand.iter().enumerate().find(|(_,v)|v.hid==id){format!("{}|手牌 {}",item(&v.item),j+1)}
                    else {format!("|目标 {}|0||",i+1)}
                }
            };
            writeln!(s,"C|{i}|{v}").ok()?;
        }
    }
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
pub unsafe extern "C" fn board_step(seed:u64,action:i32,out:*mut u8,cap:usize)->i32{
    unsafe {step(&TABLE,seed,action,out,cap)}
}

// Separate native session. Starting or resuming one view must not reset the other.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn lobby_step(seed:u64,action:i32,out:*mut u8,cap:usize)->i32{
    unsafe {step(&LOBBY,seed,action,out,cap)}
}

unsafe fn step(slot:&'static std::thread::LocalKey<RefCell<Option<Game>>>,seed:u64,action:i32,out:*mut u8,cap:usize)->i32{
    if out.is_null() || cap==0 {return -1}
    std::panic::catch_unwind(|| slot.with(|cell|{
        let mut table=cell.borrow_mut();
        let mut g=if action == -1 {Game::new(seed,RulesConfig::from_json(include_str!("preset.json")).ok()?)}else{table.as_ref()?.clone()};
        if action == -3 || action>=0 {
            if !g.needs_action(0){return None}
            let n=if action == -3 {ai(&mut g,0).encode()} else {action as usize};
            if !g.legal_mask(0).get(n).copied().unwrap_or(false){return None}
            g.apply_index(0,n).ok()?;
        }else if action!= -1 && action!= -2 {return None}
        advance(&mut g)?;
        let s=describe(view(&g)?)?;
        if s.len()>cap{return None}
        unsafe{std::ptr::copy_nonoverlapping(s.as_ptr(),out,s.len());}
        *table=Some(g);
        Some(s.len() as i32)
    })).unwrap_or(Some(-2)).unwrap_or(-1)
}
