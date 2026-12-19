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

    observer = stage.read(Path(__file__).with_name("observation.rs"))
    files[f"{crate}/src/lib.rs"] += b"\npub mod observation {\n" + observer + b"\n}\n"
