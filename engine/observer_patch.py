"""Insert read-only observation calls in a digest-pinned, private provider copy."""
from pathlib import Path

from legacy import stage


def instrument(files, crate):
    def change(file, anchor, replacement, method=None):
        key = f"{crate}/src/{file}.rs"
        data = files[key].decode("utf-8")
        start, end = 0, len(data)
        if method:
            sign = f"fn {method}("
            if data.count(sign) != 1:
                raise ValueError(f"Ambiguous observation method {file}.{method}")
            start = data.index(sign)
            indent = "    " if data[data.rfind("\n", 0, start)+1:start].startswith("    ") else ""
            end = data.index("\n" + indent + "}", start)
        scope = data[start:end]
        if scope.count(anchor) != 1:
            raise ValueError(f"Unexpected {file}.{method} boundary at {anchor!r}")
        files[key] = (data[:start] + scope.replace(anchor, replacement) + data[end:]).encode("utf-8")

    def before(method, anchor, code, file="engine"):
        change(file, anchor, code + "\n        " + anchor, method)

    def after(method, anchor, code, file="engine"):
        change(file, anchor, anchor + "\n        " + code, method)

    change("engine", "pub struct Game {",
           "pub struct Game {\n    #[serde(skip)]\n    pub observed_effects: crate::observation::Journal,")
    change("flow", "let mut g = Game {",
           "let mut g = Game {\n            observed_effects: Default::default(),")
    for file in ("engine", "combat", "recruit"):
        files[f"{crate}/src/{file}.rs"] += b"\nuse tavern_core::effect::MinionOp as ObservedOp;\n"

    # Keep writes in program order, before on-gain and on-hit callbacks.
    begin = "let observed = self.observe_target(eid);"
    before("buff_inner", "let (got_atk, got_hp);", begin)
    before("buff_inner", "if combat && keep", "self.finish_buff(observed);")
    before("buff_temp", "if let Some(m) = self.find_any_mut(eid)", begin)
    after("buff_temp", "m.add_temp_stats(atk, hp, in_tavern);\n        }",
          "self.finish_target(observed, ObservedOp::TempStats, 0);")
    before("set_stats", "let Some(m) = self.find_any_mut(eid)", begin)
    before("set_stats", "if da > 0 || dh > 0", "self.finish_target(observed, ObservedOp::SetStats, 0);")
    for method, last, kind in (("give_kw", "m.give(k);", "Keyword"),
                               ("give_kw_temp", "m.temp_kw = temp;", "TempKeyword")):
        before(method, "if let Some(m) = self.find_any_mut(eid)", begin)
        after(method, last + "\n        }", f"self.finish_target(observed, ObservedOp::{kind}, 0);")

    before("bump_player_stat", "let Player {", "let observed = self.observe_batch(side, false);")
    before("bump_player_stat", "if !marked.is_empty()", "self.finish_batch(side, observed, ObservedOp::Aura);")
    before("buff_tavern", "for s in self.g.players[p].shop.iter_mut()",
           "let observed = self.observe_batch(side, true);", "recruit")
    after("buff_tavern", "m.record(src, crate::state::ModKind::Add, atk, hp);\n                }\n            }\n        }",
          "self.finish_batch(side, observed, ObservedOp::TavernBuff);", "recruit")

    before("damage", "let m = &mut self.boards[side][i];", "let hit = self.observe_target(target);")
    shield = "self.finish_target(hit, ObservedOp::Shield, source);"
    before("damage", "self.emit(Event::ShieldLost", shield)
    after("damage", "self.emit(Event::ShieldLost { side, eid: target });\n            }",
          "else { " + shield + " }")
    before("damage", "if src_venom\n", "self.finish_target(hit, ObservedOp::Damage, source);\n"
           "        let venom = if src_venom && !self.keep_venom { self.observe_target(source) } else { None };")
    before("damage", "self.emit(Event::Damaged", "self.finish_target(venom, ObservedOp::VenomSpent, source);")
    after("do_attack", "ctx.keep_venom = false;", "let venom = ctx.observe_target(attacker);", "combat")
    after("do_attack", "m.remove(Kw::VENOMOUS);\n        }",
          "ctx.finish_target(venom, ObservedOp::VenomSpent, attacker);", "combat")

    # Scope the temporary shop board to this context. Nested attacks restore
    # the previous mapping. A ghost in a real combat keeps a null owner.
    change("engine", "pub struct Ctx<'g> {",
           "pub struct Ctx<'g> {\n    pub(crate) observed_tavern: Option<(usize, usize)>,")
    change("engine", "let mut ctx = Ctx {",
           "let mut ctx = Ctx {\n            observed_tavern: None,")
    before("tavern_attack", "self.boards[other].push(target);",
           "let previous = self.observed_tavern.replace((other, p));")
    after("tavern_attack", "self.resolve_deaths();",
          "self.observed_tavern = previous;\n        let restore = self.observe_target(attacker);")
    after("tavern_attack", "m.give(Kw::VENOMOUS);\n        }",
          "self.finish_target(restore, ObservedOp::Keyword, attacker);")

    # Hero writes precede aura resyncs. A nominal combat outcome is a separate event.
    before("hero_damage_ex", "let Some(p) = self.player(side) else",
           "let observed = self.observe_hero(side, tavern_core::effect::HeroOp::HeroDamage);")
    before("rewind_hero_damage", "if let Some(p) = self.player(side)",
           "let observed = self.observe_hero(side, tavern_core::effect::HeroOp::Rewind);")
    for method in ("hero_damage_ex", "rewind_hero_damage"):
        before(method, "self.bump_player_stat(side,", "self.finish_hero(observed);")
    before("simulate_combat_mode", "let board_a = prepare(",
           "self.observed_effects.battle(self.turn, a, b, None);", "combat")
    before("apply_combat_result", "let alive = match self.turn_alive",
           "self.observed_effects.result();", "combat")
    after("apply_combat_result", "frames: std::mem::take(&mut self.last_frames),\n        });",
          "self.observed_effects.battle(self.turn, a, b, Some((out.winner, "
          "if out.winner == 2 { 0 } else { dmg })));", "combat")

    # Record inserts after the capacity guard. Capture each removal before its
    # callbacks can alter the board, including a simultaneous death wave.
    change("engine", "pub struct Ctx<'g> {",
           "pub struct Ctx<'g> {\n    pub(crate) observed_reborn: Option<(u32, u32)>,")
    change("engine", "let mut ctx = Ctx {",
           "let mut ctx = Ctx {\n            observed_reborn: None,")
    after("summon", "self.boards[side].insert(pos, m);", "self.observed_slot(side, pos, true);")
    before("resolve_deaths_inner", "let m = self.boards[s].remove(i);",
           "self.observed_slot(s, i, false);")
    change("engine", "if let Some(e) = self.summon(side, pos, m) {",
           "let parent = self.observed_reborn.replace((dead.eid, m.eid));\n"
           "        let spawned = self.summon(side, pos, m);\n"
           "        self.observed_reborn = parent;\n"
           "        if let Some(e) = spawned {", "reborn")
    before("frame", "crate::FRAME_NS.set(", "self.observed_frame();")
    before("destroy", "if let Some(m) = self.minion_mut(eid) {",
           "let destroyed = self.observe_form(eid);")
    after("destroy", "m.destroyed = true;\n        }",
          "self.finish_change(destroyed, tavern_core::effect::LifeOp::Destroy);")

    # These direct assignments bypass the shared keyword and stat writers.
    # Observe the chosen target without sampling again or inserting a frame.
    after("do_attack", "ctx.cs[side].attacks_made += 1;",
          "let revealed = ctx.observe_form(attacker);", "combat")
    after("do_attack", "m.remove(Kw::STEALTH);\n    }",
          "ctx.finish_change(revealed, tavern_core::effect::LifeOp::Reveal);", "combat")
    for file, depth, lookup, removed in (
            ("neutral", 20, "minion_mut", ["REBORN", "TAUNT"]),
            ("spells_p2", 24, "find_any_mut", ["TAUNT"])):
        indent = " " * depth
        target = f"if let Some(m) = c.{lookup}(t) {{\n"
        target += "".join(f"{indent}    m.remove(Kw::{kw});\n" for kw in removed)
        target += indent + "}"
        change(f"content/{file}", target,
               f"let stripped = c.observe_form(t);\n{indent}{target}\n{indent}"
               "c.finish_change(stripped, tavern_core::effect::LifeOp::StripKeywords);")
    change("content/spells_p2",
           "if let Some(&t) = c.g.rng.pick(&foes)\n                    && let Some(m) = c.minion_mut(t)\n"
           "                {\n                    m.hp = 1;\n                    m.max_hp = 1;\n                }",
           "if let Some(&t) = c.g.rng.pick(&foes) {\n"
           "                    let observed = c.observe_form(t);\n"
           "                    if let Some(m) = c.minion_mut(t) {\n"
           "                        m.hp = 1;\n                        m.max_hp = 1;\n"
           "                        c.finish_change(observed, tavern_core::effect::LifeOp::SetHealth);\n"
           "                    }\n                }")

    after("magnetize_onto", "for _ in 0..times {",
          "let observed_merge = ctx.observe_form(host);", "recruit")
    after("magnetize_onto", "hm.gained_dr.extend(m.gained_dr.iter().copied());\n        }",
          "ctx.finish_merge(observed_merge, &m);", "recruit")

    for zone, container, handle in (("Board", "for m in pl.board.iter_mut() {", "m.eid"),
                                    ("Hand", "if let Item::Minion(m) = &mut h.item {", "h.hid"),
                                    ("Shop", "if let Item::Minion(m) = &mut s.item {", "s.sid")):
        indent = " " * (12 if zone == "Board" else 16)
        prefix = container + "\n" + indent
        change("flow", prefix + "expire_temp(m);",
               prefix + "self.observed_effects.expire(self.turn, p, "
               f"tavern_core::BuffZone::{zone}, {handle}, m, expire_temp);", "start_turn_player")

    from transform_patch import instrument_transforms
    instrument_transforms(change)
    observer = stage.read(Path(__file__).with_name("observation.rs"))
    observer += b"\n" + stage.read(Path(__file__).with_name("lifecycle.rs"))
    files[f"{crate}/src/lib.rs"] += b"\npub mod observation {\n" + observer + b"\n}\n"
