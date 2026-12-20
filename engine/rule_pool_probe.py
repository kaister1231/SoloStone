"""Extra QA-only pool input to exercise the four otherwise dormant grant paths."""


def install_craft_probe(body, slots):
    anchor = "pub fn give_random_spellcraft("
    loop = "    for _ in 0..n {\n        if let Some(&s) = c.g.rng.pick(ids) {"
    if body.count(anchor) != 1 or len(set(slots)) != 4:
        raise ValueError("Unexpected grant helper")
    offset = body.index(anchor)
    end = body.index("\n}", offset)
    if body[offset:end].count(loop) != 1:
        raise ValueError("Grant helper has changed")
    # Never replace or mutate the catalog, static pool, random sampler or hand logic.
    extra = '''    #[cfg(feature = "rule-checks")]
    let ids = {
        let alternate = QA_CRAFT_CHOICES.with(|p| p.get());
        if let Some(choices) = alternate {
            assert!(ids.is_empty(), "review historical grant fixtures");
            choices
        } else {
            ids.as_slice()
        }
    };
'''
    preamble = '''
#[cfg(feature = "rule-checks")]
thread_local! {
    static QA_CRAFT_CHOICES: std::cell::Cell<Option<&'static [CardId]>> =
        const { std::cell::Cell::new(None) };
}

#[cfg(feature = "rule-checks")]
pub fn qa_craft_slots() -> &'static [usize] {
    &@SLOTS@
}

#[cfg(feature = "rule-checks")]
pub fn qa_with_craft_choices<T>(check: impl FnOnce() -> T) -> T {
    static OPTIONS: std::sync::OnceLock<Vec<CardId>> = std::sync::OnceLock::new();
    let choices = OPTIONS.get_or_init(|| {
        let mut choices: Vec<_> = db().iter()
            .filter(|d| d.is_minion() && d.normal.is_none())
            .filter_map(|d| d.spellcraft).collect();
        choices.sort_unstable();
        choices.dedup();
        assert!(choices.len() >= 2, "insufficient test choices");
        choices
    });
    struct Restore;
    impl Drop for Restore {
        fn drop(&mut self) { QA_CRAFT_CHOICES.with(|p| p.set(None)); }
    }
    QA_CRAFT_CHOICES.with(|p| {
        assert!(p.get().is_none());
        p.set(Some(choices.as_slice()));
    });
    let _restore = Restore;
    check()
}
'''
    i = body.index(loop, offset, end)
    return body[:i] + extra + body[i:] + preamble.replace("@SLOTS@", repr(slots))
