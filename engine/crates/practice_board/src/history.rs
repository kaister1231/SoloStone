//! Keep the v1 human-readable ledger out of the bot policy.
use std::fmt::Write;
use taverngym::{
    Action, Game,
    cards::{CardId, db},
    state::Pending,
};

pub(super) fn card(c: CardId) -> String {
    let d = db().get(c);
    let name = if d.name_zh.is_empty() {
        &d.name
    } else {
        &d.name_zh
    };
    format!(
        "{}|{}|{}",
        d.id,
        name.replace(['|', '\n', '\r'], " "),
        d.tier
    )
}

fn label(id: CardId) -> String {
    card(id).split('|').nth(1).unwrap_or("").to_owned()
}
fn lineup(g: &Game, p: usize) -> String {
    g.players[p]
        .board
        .iter()
        .map(|m| format!("{} {}/{}", label(m.card), m.atk, m.hp))
        .collect::<Vec<_>>()
        .join("、")
}
fn explain(g: &Game, p: usize, a: Action) -> String {
    use Action::*;
    let pl = &g.players[p];
    match a {
        Buy(i) => format!("买入 {}", label(pl.shop[i].item.card())),
        Sell(i) => format!("卖出 {}", label(pl.board[i].card)),
        Play { hand, pos } => format!(
            "打出 {} · 第{}格",
            label(pl.hand[hand].item.card()),
            pos + 1
        ),
        Magnetize { hand, board } => format!(
            "磁力 {} → {}",
            label(pl.hand[hand].item.card()),
            label(pl.board[board].card)
        ),
        Move { from, to } => format!("移动 {} → 第{}格", label(pl.board[from].card), to + 1),
        Activate(i) => format!("发动 {}", label(pl.board[i].card)),
        HeroPower(i) => format!("技能 {}", label(pl.powers[i].card)),
        Choose(i) => match pl.pending.last() {
            Some(Pending::HeroSelect { options }) => format!("选将 {}", label(options[i])),
            Some(Pending::Discover { options, .. }) => format!("发现 {}", label(options[i].card())),
            Some(Pending::Timewarp { options, .. }) => {
                options.get(i).map_or("离开时空酒馆".into(), |(it, c)| {
                    format!("时空酒馆 {} · {} 时币", label(it.card()), c)
                })
            }
            Some(Pending::Target { options, .. }) => format!(
                "目标 {}",
                pl.board
                    .iter()
                    .find(|m| m.eid == options[i])
                    .map_or_else(|| format!("第{}个", i + 1), |m| label(m.card))
            ),
            _ => format!("选择第{}项", i + 1),
        },
        DarkGift => "黑暗之赐".into(),
        Upgrade => "升级酒馆".into(),
        Refresh => "刷新".into(),
        Freeze => "冻结或解冻".into(),
        Cancel => "取消".into(),
        EndTurn => "结束招募".into(),
    }
}

pub(crate) struct Decision {
    turn: u32,
    seat: usize,
    gold: i32,
    tier: u8,
    before: String,
    action: Option<(Action, String)>,
}

impl Decision {
    pub fn begin(g: &Game, seat: usize) -> Self {
        let p = &g.players[seat];
        Self {
            turn: g.turn,
            seat,
            gold: p.gold,
            tier: p.tier,
            before: lineup(g, seat),
            action: None,
        }
    }

    pub fn selected(&mut self, g: &Game, a: Action) {
        self.action = Some((a, explain(g, self.seat, a)));
    }

    pub fn write(self, g: &Game, history: &mut String) -> Option<()> {
        let Self {
            turn,
            seat,
            gold,
            tier,
            before,
            action,
        } = self;
        let after = &g.players[seat];
        let (endgold, endtier) = if g.turn != turn {
            (gold, tier)
        } else {
            (after.gold, after.tier)
        };
        let (id, desc, ending) = match action {
            Some((a, text)) => (a.encode() as i32, text, matches!(a, Action::EndTurn)),
            None => (-1, "领取伙伴".to_owned(), false),
        };
        let board = if ending { before } else { lineup(g, seat) };
        writeln!(
            history,
            "{turn}|{seat}|{id}|{gold}|{endgold}|{tier}|{endtier}|{desc}|{board}"
        )
        .ok()
    }
}
