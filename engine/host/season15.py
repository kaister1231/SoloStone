"""Optional S15 mechanics for a verified, disposable provider build. Never alters the source table."""
from pathlib import Path


def install(src: Path, *, expanded=True):
    pending = {}

    def edit(name, old, new, count=1):
        path = src / name
        if path not in pending:
            pending[path] = path.read_text("utf8")
        text = pending[path]
        if text.count(old) != count:
            raise ValueError(f"Review S15 hook in {name}: {old!r}")
        pending[path] = text.replace(old, new)

    # Append a flag. Do not reassign the legacy Stealth bit (innate Stealth still exists).
    edit("types.rs", 'pub const NAMES: [&\'static str; 12]',
         'pub const RESILIENT: Kw = Kw(1 << 12);\n    pub const NAMES: [&\'static str; 13]')
    edit("types.rs", '"IMMUNE_ATTACKING",', '"IMMUNE_ATTACKING",\n        "RESILIENT",')
    edit("types.rs", 'Kw::STEALTH,\n    ];', 'Kw::RESILIENT,\n    ];')
    edit("types.rs", 'Venomous, Windfury, Stealth.', 'Venomous, Windfury, Resilient.')
    edit("content/mod.rs", 'Kw::STEALTH,\n];', 'Kw::RESILIENT,\n];')
    edit("content/demons.rs", 'Kw::STEALTH,\n    ] {', 'Kw::RESILIENT,\n    ] {')

    # Resolve after Rally strips protective keywords. Only the primary defender was
    # attacked. Keep the original attack for cleave and the original return hit.
    edit("combat.rs", 'let atk_a = a.atk;', '''let atk_a = a.atk;
    let direct = if d.has(Kw::RESILIENT) && atk_a > 0 {
        atk_a / 2 + atk_a % 2
    } else { atk_a };''')
    edit("combat.rs", 'ctx.damage(attacker, defender, atk_a)', 'ctx.damage(attacker, defender, direct)')
    edit("combat.rs", 'else { atk_a - d.hp }', 'else { direct - d.hp }')

    # Both the compiled handler and its parity probe must agree.
    edit("content/neutral.rs", 'm.remove(Kw::TAUNT);',
         'm.remove(Kw::TAUNT); m.remove(Kw::RESILIENT);', 2)

    # The death resolver already computes insertion points adjusted for previous
    # deathrattles and reborns. Preserve that gap even on the deferred summon path.
    edit("engine.rs", "pub aberration_deaths: u32,",
         "pub aberration_deaths: u32,\n    pub last_aberration_slot: usize,")
    edit("engine.rs", "for ((s, _, m), p) in dead.iter().zip(at) {",
         """for ((s, _, m), p) in dead.iter().zip(at) {
                if m.races.intersects(Races::ABERRATION) {
                    self.cs[*s].last_aberration_slot = p + back[*s];
                }""")
    edit("engine.rs", "Deity(Minion),", "Deity(Minion, usize),")
    edit("engine.rs", """let pos = self.boards[side].len();
        if self.board_full(side) {
            self.cs[side].waiting.push(SpaceReq::Deity(m));""",
         """let pos = self.cs[side].last_aberration_slot.min(self.boards[side].len());
        if self.board_full(side) {
            self.cs[side].waiting.push(SpaceReq::Deity(m, pos));""")
    edit("engine.rs", "SpaceReq::Deity(m) => {",
         "SpaceReq::Deity(m, slot) => {\n                        let pos = slot.min(self.boards[s].len());")
    # Pin the old inputs and apply only reviewed numeric deltas in memory.
    # Normal and golden IDs are both checked. No names, text, art or new table.
    boundary = "        assert!(\n            raw.cards.len() <= CardId::BASE_MASK"
    edit("cards.rs", boundary, """        let mut raw = raw;
        let mut patched = 0;
        for row in &mut raw.cards {
            let (expected, stats) = match row.id.as_str() {
                "BG36_109" => ((6, 8), (10, 10)),
                "BG36_109_G" => ((12, 16), (20, 20)),
                "BG36_116" => ((2, 2), (2, 1)),
                "BG36_116_G" => ((4, 4), (4, 2)),
                "BG26_805" => ((1, 4), (1, 3)),
                "BG26_805_G" => ((2, 8), (2, 6)),
                "BG32_873" => ((4, 8), (8, 8)),
                "BG32_873_G" => ((8, 16), (16, 16)),
                "BG34_856" => ((5, 1), (3, 1)),
                "BG34_856_G" => ((10, 2), (6, 2)),
                "BG36_762" => ((4, 7), (4, 8)),
                "BG36_762_G" => ((8, 14), (8, 16)),
                _ => continue,
            };
            assert_eq!((row.atk, row.hp), expected, "review S15 balance input");
            (row.atk, row.hp) = stats;
            patched += 1;
        }
        assert_eq!(patched, 12, "incomplete S15 balance input");
""" + boundary)
    for grade in ("me.g()", "__plan.grade()"):
        edit("content/aberrations.rs",
             f"buff_deity(c, me.side, me.eid, Some(me.card), 4 * {grade}, 5 * {grade});",
             f"buff_deity(c, me.side, me.eid, Some(me.card), 5 * {grade}, 5 * {grade});")

        edit("content/demons_p1.rs",
             f"c.add_tavern_turn_bonus(me.side, {grade}, 2 * {grade});",
             f"c.add_tavern_turn_bonus(me.side, {grade}, {grade});")
        edit("content/minions.rs",
             f"c.buff(x, 2 * {grade}, 2 * {grade});",
             f"c.buff(x, 3 * {grade}, 3 * {grade});")
    refresh = "flow 20 require8_if7_require6_choice5_if2_read1_buff_unless1_buff "
    edit("content/minions.rs", refresh + '4_4"', refresh + '6_6"')
    edit("content/minions.rs", "refresh_random_tavern_minion(c, me, e, 4, 4), __flow_733",
         "refresh_random_tavern_minion(c, me, e, 6, 6), __flow_733")

    # Keep Beast-only effects separate from the all-minion combat aura.
    edit("engine.rs", "pub beast_atk_aura: i32,", "pub all_atk_aura: i32,\n    pub beast_atk_aura: i32,")
    edit("engine.rs", "let aura = if self.combat && m.is(Races::BEAST) {",
         "let mut aura = if self.combat && m.is(Races::BEAST) {")
    edit("engine.rs", "// Entering the board is no stat gain:",
         "if self.combat { aura.0 += self.cs[side].all_atk_aura; }\n        // Entering the board is no stat gain:")
    path = src / "content/minions.rs"
    lines = path.read_text("utf8").splitlines()
    for grade in ("me.g()", "__plan.grade()"):
        start = f"c.cs[me.side].beast_atk_aura += {grade};"
        index, = [i for i, line in enumerate(lines) if start in line]
        body = lines[index]
        if grade == "me.g()":
            body += "\n" + lines[index+1]
        pred = "c.friendly_where(me.side, |m| m.is(Races::BEAST))"
        if body.count(pred) != 1:
            raise ValueError("Review S15 combat aura recipients")
        edit("content/minions.rs", body, body.replace("beast_atk_aura", "all_atk_aura")
             .replace(pred, "c.friendly_where(me.side, |_| true)"))

    if expanded:
        edit("cards.rs", "#[derive(Deserialize)]\nstruct RawCard {",
             "#[derive(Default, Deserialize)]\nstruct RawCard {")
        edit("cards.rs", "        let mut raw = raw;",
             "        let mut raw = raw;\n        season_cards::extend(&mut raw.cards);")
        cards = Path(__file__).with_name("season15_cards.rs").read_text("utf8")
        pending[src / "cards.rs"] += "\npub(crate) mod season_cards {\n" + cards + "\n}\n"
        edit("content/mod.rs", "let mut v = minions::scripts();",
             "let mut v = minions::scripts();\n    v.extend(crate::cards::season_cards::scripts());")
        edit("types.rs", '"BATTLECRY" => Mech::BATTLECRY,',
             '"ACTIVATE" => Mech::ACTIVATE,\n            "BATTLECRY" => Mech::BATTLECRY,')
        edit("state.rs", "pub elementals_played: i32,",
             "pub elementals_played: i32,\n    #[serde(default)]\n    pub oozes_discarded: i32,")
        edit("content/mod.rs", '"BG36_303" => c.add_max_gold(side, 2),',
             '"BG36_303" => c.add_max_gold(side, 2),\n        "BG36_305" => crate::cards::season_cards::discard_ooze(c,side,card),')
        # Only actual additions on a board count. A combined grant emits one
        # event per newly acquired bonus; cards in the shop and hand do not.
        edit("event.rs", "pub enum Event {", "pub enum Event {\n    BonusGained { side: Side },")
        edit("event.rs", "pub mod ev {", "pub mod ev {\n    pub const BONUS_GAINED: u32 = 1 << 25;")
        edit("event.rs", "Event::Played { .. } => ev::PLAYED,",
             "Event::BonusGained { .. } => ev::BONUS_GAINED,\n            Event::Played { .. } => ev::PLAYED,")
        edit("event.rs", "Event::Played { side, .. }\n            | Event::Summoned",
             "Event::BonusGained { side }\n            | Event::Played { side, .. }\n            | Event::Summoned")
        upgraded = "crate::event::Event::Upgraded { .. } => 25,"
        edit("content/mod.rs", upgraded, upgraded + "\n        crate::event::Event::BonusGained { .. } => 26,")
        grant = "    pub fn give_kw(&mut self, eid: EntityId, k: Kw) {"
        edit("engine.rs", grant, """    pub(crate) fn bonus_gains(&mut self, eid: EntityId, before: Option<Kw>) {
        let Some(old) = before else { return };
        let Some((side, index)) = self.locate(eid) else { return };
        let now = self.boards[side][index].kw;
        for flag in Kw::BONUS {
            if !old.has(flag) && now.has(flag) { self.emit(Event::BonusGained { side }); }
        }
    }

""" + grant)
        for suffix, op in [("", "Keyword"), ("_temp", "TempKeyword")]:
            head = grant.replace("give_kw(", f"give_kw{suffix}(")
            edit("engine.rs", head, head + "\n        let previous = self.minion(eid).map(|m| m.kw);")
            changed = f"self.finish_target(observed, ObservedOp::{op}, 0);"
            edit("engine.rs", changed, changed + "\n        self.bonus_gains(eid, previous);")
        edit("recruit.rs", "let observed_merge = ctx.observe_form(host);",
             "let previous = ctx.minion(host).map(|m|m.kw);\n        let observed_merge = ctx.observe_form(host);")
        edit("recruit.rs", "ctx.finish_merge(observed_merge, &m);",
             "ctx.finish_merge(observed_merge, &m);\n        ctx.bonus_gains(host, previous);")
        # Keep free buys, explicit slot prices and health payments intact.
        edit("recruit.rs", "let mut price = s.price.unwrap_or_else(|| self.minion_price(p));",
             """let mut price = s.price.unwrap_or_else(|| {
                    let price = self.minion_price(p);
                    if m.is_card("BG37_238") { price.min(2) } else { price }
                });""")

    for path, text in pending.items():
        path.write_bytes(text.encode("utf8"))
