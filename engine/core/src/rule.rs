//! Small deterministic effects. Providers bind the hook and supply opaque item
//! keys. Resolving the grade never parses text or allocates.

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Gold {
    Now,
    NextTurn,
    Capacity,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Action<K> {
    Gold(Gold, u8),
    Give { item: K, count: u8 },
    Summon { item: K, count: u8, golden: bool },
    BuffSelf { attack: u8, health: u8 },
    BuffTarget { attack: u8, health: u8 },
    GemBonus { attack: u8, health: u8 },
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

fn quantity(field: &str) -> Result<[u8; 2], Error> {
    fn number(s: &str) -> Result<u8, Error> {
        if !s.bytes().all(|b| b.is_ascii_digit()) {
            return Err(Error::Quantity);
        }
        s.parse().map_err(|_| Error::Quantity)
    }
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
    /// Only give and summon take a provider-resolved item. Target selection,
    /// bonuses, limits and event emission remain the provider's responsibility.
    pub fn parse_v1(row: &str, item: Option<K>) -> Result<Self, Error> {
        let mut fields = row.split_ascii_whitespace();
        let op = fields.next().ok_or(Error::Syntax)?;
        let first = fields.next().ok_or(Error::Syntax)?;
        let second = fields.next();
        if fields.next().is_some() {
            return Err(Error::Syntax);
        }
        if item.is_some() && !matches!(op, "give" | "summon") {
            return Err(Error::UnexpectedItem);
        }
        let [normal, golden] = match (op, second) {
            ("gold" | "next_gold" | "max_gold", None) => {
                let kind = match op {
                    "gold" => Gold::Now,
                    "next_gold" => Gold::NextTurn,
                    _ => Gold::Capacity,
                };
                positive(first)?.map(|n| Action::Gold(kind, n))
            }
            ("give", None) => {
                let item = item.ok_or(Error::MissingItem)?;
                positive(first)?.map(|count| Action::Give { item, count })
            }
            ("summon", Some(mode)) => {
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
            ("self" | "target" | "gem", Some(hp)) => {
                let atk = quantity(first)?;
                let health = quantity(hp)?;
                [0, 1].map(|idx| {
                    let (attack, health) = (atk[idx], health[idx]);
                    match op {
                        "self" => Action::BuffSelf { attack, health },
                        "target" => Action::BuffTarget { attack, health },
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
}

#[cfg(test)]
#[path = "rule_tests.rs"]
mod tests;
