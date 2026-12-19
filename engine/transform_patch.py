"""Observe in-place form changes in the pinned rules. Slot swaps use new handles."""


def instrument_transforms(change):
    finish = "c.finish_form(observed_form);"

    def bracket(file, handle, anchor, indent, method=None, *, guarded=False):
        # Capture before taking the mutable borrow. End inside the success
        # branch, before any deferred listener, pool return or triple check.
        pad = " " * indent
        begin = f"let observed_form = c.observe_form({handle});"
        end = f"if old.is_some() {{ {finish} }}" if guarded else finish
        change(f"content/{file}", anchor, f"{begin}\n{pad}{anchor}\n{pad}{end}", method)

    # t is a board entity or an external offer/hand handle. It need not
    # equal the eid of the minion stored in a slot.
    for file, lookup, indent in (
        ("spells_p2", "find_any_mut", 16),
        ("heroes_active", "find_any_mut", 20),
        ("quests", "find_any_mut", 20),
        ("buddies_a", "minion_mut", 4),
    ):
        pad = " " * indent
        anchor = (f"if let Some(slot) = c.{lookup}(t) {{\n"
                  f"{pad}    m.eid = slot.eid;\n{pad}    *slot = m;")
        change(f"content/{file}", anchor,
               f"let observed_form = c.observe_form(t);\n{pad}{anchor}\n{pad}    {finish}")

    for file in ("aberrations", "buddies_b"):
        bracket(file, "me.eid",
                "let old = c.minion_mut(me.eid).map(|slot| std::mem::replace(slot, m));",
                20, guarded=True)

    bracket("tw_beasts", "me.eid", "c.boards[s][i] = m;", 20)
    bracket("trinkets_p7", "eid", "c.boards[s][i] = m;", 4, "transform")
    replace = "let old = std::mem::replace(&mut c.boards[s][i], m);"
    bracket("tw_quilboar_neutral", "eid", replace, 4, "transform_into")
    bracket("trinkets_p8", "eid", replace, 8, "transform_any")

    # The second path in transform_any keeps the shop sid. Release the
    # mutable slot borrow before looking up the resulting minion.
    shop = "if let Some(slot) = c.g.players[p].shop.iter_mut().find(|s| s.sid == eid) {"
    change("content/trinkets_p8", shop,
           f"let observed_form = c.observe_form(eid);\n    {shop}", "transform_any")
    change("content/trinkets_p8", "slot.frozen = false;",
           f"slot.frozen = false;\n        {finish}", "transform_any")

    # Morph keeps enchantments and recalculates innate keywords in place.
    lookup = "let Some(m) = c.find_any_mut(eid) else { return };"
    change("content/starcraft", lookup,
           f"let observed_form = c.observe_form(eid);\n    {lookup}", "morph")
    last = "m.shield_hits = m.shield_max.max(1);\n    }"
    change("content/starcraft", last, f"{last}\n    {finish}", "morph")
