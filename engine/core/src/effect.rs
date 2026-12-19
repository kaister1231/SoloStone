//! Provider-neutral values observed at action write sites. No client types or timing.
use crate::{BuffZone, RecruitBuff};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Phase {
    Recruit,
    Combat,
    Result,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MinionOp {
    CombatBuff,
    TavernBuff,
    TempStats,
    SetStats,
    Aura,
    Keyword,
    TempKeyword,
    Damage,
    Shield,
    VenomSpent,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MinionState {
    pub attack: i32,
    pub health: i32,
    pub maximum: i32,
    pub keywords: u32,
    pub bonus: u32,
    pub temporary: u32,
    pub shields: u8,
    pub destroyed: bool,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MinionWrite {
    pub turn: u32,
    pub phase: Phase,
    pub op: MinionOp,
    /// No player owns the ghost side of a combat.
    pub seat: Option<usize>,
    pub zone: BuffZone,
    pub source: Option<u16>,
    pub actor: u32,
    pub target: u32,
    pub entity: u32,
    pub before: MinionState,
    pub after: MinionState,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum HeroOp {
    HeroDamage,
    Rewind,
}

/// Both snapshots store [remaining health, armor]. A rewind is a separate
/// write even when the net cost of the command is zero.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct HeroWrite {
    pub turn: u32,
    pub phase: Phase,
    pub op: HeroOp,
    pub seat: usize,
    pub source: Option<u16>,
    pub before: [i32; 2],
    pub after: [i32; 2],
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Battle {
    pub turn: u32,
    pub left: usize,
    pub right: Option<usize>,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Effect {
    Buff(RecruitBuff),
    Minion(MinionWrite),
    Hero(HeroWrite),
    BattleStart(Battle),
    /// Damage here is nominal after the cap. Only HeroDamage reduces vitality.
    BattleEnd {
        battle: Battle,
        winner: usize,
        damage: i32,
    },
}
