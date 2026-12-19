// Compiled only inside the private, version-pinned provider. These two tables
// share a dense CardId. RuleFacts must not retain any localized strings.
#[derive(Clone, Debug)]
pub struct CardLabels {
    pub name: String,
    pub name_zh: String,
    pub text: String,
    pub text_zh: String,
}

impl CardLabels {
    pub fn localized_name(&self) -> &str {
        if self.name_zh.is_empty() { &self.name } else { &self.name_zh }
    }

    pub fn localized_text(&self) -> &str {
        if self.text_zh.is_empty() { &self.text } else { &self.text_zh }
    }
}

impl From<RawCard> for CardLabels {
    fn from(c: RawCard) -> Self {
        Self { name: c.name, name_zh: c.name_zh, text: c.text, text_zh: c.text_zh }
    }
}

impl CardDef {
    pub fn display(&self) -> &'static CardLabels {
        &db().labels[self.cid.idx()]
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct RuleFacts {
    pub friendly: bool,
    pub keyword_only: bool,
    pub early: u8,
    pub tier: u8,
    pub turn: u32,
    pub once: bool,
    pub start_only: bool,
    pub on_turn: u32,
    pub baller: bool,
    pub whelp: bool,
    pub rewinds: bool,
    pub tiger: bool,
    pub powers: Vec<CardId>,
}

type PowerIndex = std::collections::HashMap<String, Vec<CardId>>;

fn power_index(rows: &[RawCard]) -> PowerIndex {
    let mut powers = PowerIndex::new();
    for (i, c) in rows.iter().enumerate() {
        if CardKind::parse(&c.kind) == CardKind::HeroPower {
            powers.entry(c.name.to_ascii_lowercase()).or_default().push(CardId(i as u16));
        }
    }
    powers
}

impl RuleFacts {
    // The original expressions are spliced here from the pinned source by
    // catalog_patch.py. No registry access during database initialization.
    fn keyword_only(d: &RawCard) -> bool {
        /*KEYWORD_ONLY*/
    }

    fn early(text: &str) -> u8 {
        /*EARLY*/
    }

    fn compile(c: &RawCard, powers: &PowerIndex) -> Self {
        /*NUMBER*/
        let referenced = c.text.split('\'').nth(1).unwrap_or_default().to_ascii_lowercase();
        Self {
            friendly: c.text.to_lowercase().contains("friendly"),
            keyword_only: Self::keyword_only(c),
            early: Self::early(&c.text),
            /*LIMITS*/
            baller: c.name.ends_with("Baller"),
            whelp: c.name.contains("Whelp"),
            rewinds: c.text.contains("rewind it"),
            tiger: /*TIGER*/,
            powers: powers.get(&referenced).cloned().unwrap_or_default(),
        }
    }
}
