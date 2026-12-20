"""Move simple, complete callbacks in the pinned QA copy into v1 rows.

The public core never sees source code. This importer runs only after the
source digest check. Reject changes to the recognized set even when the
remaining callbacks would still compile and the ABI suite happens to pass.
"""
from collections import Counter
from pathlib import Path
import hashlib
import re

from legacy import stage


TRIVIA = re.compile(r'//[^\n]*|/\*.*?\*/|r(?P<hash>#{0,15})".*?"(?P=hash)|'
                    r'"(?:[^"\\]|\\.)*"|\x27(?:\\.|[^\\\x27\n])\x27', re.S)

# Creation runs on the new object before it belongs to any zone. Only accept
# complete assignments. Keep the same traversal order as context callbacks.
CREATE = (r"(?P<create>\|m\| (?P<creation_body>m\.(?:"
          r"counter = if m\.golden \{ (?P<gold>[1-9][0-9]{0,2}) \} else \{ (?P<base>[1-9][0-9]{0,2}) \}"
          r"|counter = m\.eid as i32|races = Races::ALL)"
          r"|\{\s*if m\.atk >= (?P<attack>[1-9][0-9]{0,2}) \{\s*"
          r"m\.counter = (?P<shield_counter>[1-9][0-9]{0,2});\s*"
          r"m\.give\(Kw::DIVINE_SHIELD\);\s*\}\s*\}"
          r"|(?P<no_reward>\{\s*make_golden\(m\);\s*m\.triple_reward = false;\s*\}))"
          r"|(?P<shield_init>paradox_shield))"
          r"(?=\),?[ \t]*(?://[^\n]*)?$)")


# Recognize a complete draw and grant, optionally repeated with the source grade.
MINION_DRAW = (
    r"\{\s*(?P<own_tier>let tier = c\.tier\(me\.side\);\s*)?"
    r"(?P<repeat>for _ in 0\.\.(?:me\.g\(\)|[1-9][0-9]?)\s*\{\s*)?"
    r"if let Some\((?P<pick>\w+)\)\s*=\s*c\.random_minion\(\|d\| "
    r"(?:(?:d\.races\.intersects\(Races::(?P<race>[A-Z]+)\) && )?"
    r"d\.tier (?P<cmp>==|<=) (?P<tier>[1-7]|tier)"
    r"(?: && d\.races\.intersects\(Races::(?P<other_race>[A-Z]+)\))?)\)\s*"
    r"\{\s*c\.give_card\(me\.side, (?P=pick)\);\s*\}\s*(?(repeat)\}\s*)\}"
)

SPELL_DRAW = (
    r"\{\s*let tier = c\.tier\(me\.side\);\s*"
    r"(?:for _ in 0\.\.(?P<spell_count>(?:2 \* )?me\.g\(\)|[1-9][0-9]?)\s*\{\s*)?"
    r"if let Some\((?P<picked_spell>\w+)\)\s*=\s*c\.random_spell\(\|d\| "
    r"(?:d\.cost (?P<cost_cmp>==|>=) (?P<cost>[1-9]) && )?d\.tier <= tier\)\s*"
    r"\{\s*c\.give_card\(me\.side, (?P=picked_spell)\);\s*\}\s*(?(spell_count)\}\s*)\}"
)

# Only complete callbacks. Nested guards are accepted as a unit by state_row
# when both their lookup and their entire body have a reviewed shape.
LINKED = {
    ("on_attach", "if let Some(x) = db().get(me.card).reward_card { c.give_card(me.side, x); }"): "reward",
    ("on_attach", "if !c.combat && let Some(s) = db().get(me.card).spellcraft "
                  "{ c.give_temp_spell(me.side, s, 0); }"): "recruit",
    ("start_of_turn", "if let Some(s) = db().get(me.card).spellcraft "
                      "{ c.give_temp_spell(me.side, s, 0); }"): "temporary",
}


SHOP = r"(?<=on_fill_shop: Some\()(?P<shop>\|c, me\| (?P<shop_body>\{\n(?s:.*?)^ +\}))(?=\),[ \t]*$)"


def shop_recipe(body):
    text = " ".join(body[1:-1].split())
    simple = re.fullmatch(
        r"let (t|tier) = c\.tier\(me\.side\); "
        r"(for _ in 0\.\.me\.g\(\) \{ )?c\.add_shop_minion\(me\.side, 1, \1, "
        r"Races::(PIRATE|DRAGON)\);(?(2) \})", text)
    if simple:
        return f"shop_minion {'1/2' if simple[2] else '1'} {simple[3].lower()} tier"
    templates = {
        "let t = c.tier(me.side); if t < 6 { for _ in 0..me.g() { "
        "c.add_shop_minion(me.side, t + 1, t + 1, Races::NONE); } }":
            "1/2 any next",
        "let t = c.tier(me.side); for _ in 0..me.g() { "
        "if let Some(sid) = c.add_shop_minion(me.side, 1, t, Races::ELEMENTAL) "
        "&& let Some(p) = c.owner[me.side] "
        "&& let Some(s) = c.g.players[p].shop.iter_mut().find(|s| s.sid == sid) "
        "{ s.frozen = true; } }": "1/2 elemental frozen",
        "let r = Races(c.card_data(me.side, me.card) as u16); let tier = c.tier(me.side); "
        "for _ in 0..2 { c.add_shop_minion(me.side, 1, tier, r); }": "2 chosen tier",
        "let top = if c.player_ref(me.side).is_some_and(|p| p.tier7) { 7 } else { 6 }; "
        "let t = (c.tier(me.side) + 1).min(top); "
        "c.add_shop_minion(me.side, t, t, Races::NONE);": "1 any capped",
        "let n = c.minion(me.eid).map_or(0, |m| m.counter); "
        "let v = 7i32.saturating_mul(me.g().saturating_add(n)); let tier = c.tier(me.side); "
        "for _ in 0..2 { if let Some(sid) = c.add_shop_minion(me.side, 1, tier, Races::DEMON) { "
        "c.buff(sid, v, v); "
        "if let Some(slot)=c.player(me.side).and_then(|p|p.shop.iter_mut().find(|x|x.sid==sid)){ "
        "slot.kiljaeden_bonus=v; } } }": "2 demon bonus",
    }
    fields = templates.get(text)
    return "shop_minion " + fields if fields else None


TARGET_STEP = (r"(?:c\.buff\(t, [0-9]{1,3}, [0-9]{1,3}\)|"
               r"c\.give_kw\(t, Kw::(?:TAUNT|DIVINE_SHIELD|WINDFURY|REBORN)\))")
TIER_CRAFT = (r"(?P<tier_craft>\{\s*let k = c\.tier\(me\.side\) as i32 \* sc_g\(me\);"
              r"\s*sc_buff\(c, me, t, k, k, Kw::NONE\)\s*\})")
TARGET_SEQUENCE = r"(?P<target_sequence>\{\s*(?:" + TARGET_STEP + r";\s*){2,3}\})"
SET_SPELL_STATS = (
    r"(?P<set_spell_stats>\{\s*let \(ea, eh\) = c\.spell_extra\(me\.side\);"
    r"\s*c\.set_stats\(t, ea\.saturating_add\((?P<set_a>[0-9]{1,3})\), "
    r"eh\.saturating_add\((?P<set_h>[0-9]{1,3})\)\)\s*\})"
)
SET_TARGET_STATS = (
    r"(?P<set_target_stats>\{\s*let v = (?P<set_base>[1-9][0-9]{0,2}) \* me\.g\(\);"
    r"\s*c\.set_stats\(t, v, v\)\s*\})"
)
TOGGLE_TAUNT = (
    r"(?P<toggle_taunt>\{\s*let taunt = c\.find_any\(t\)\.is_some_and\(\|m\| m\.has\(Kw::TAUNT\)\);"
    r"\s*spell_buff\(c, me, t, (?P<toggle_a>[0-9]{1,3}), (?P<toggle_h>[0-9]{1,3})\);"
    r"\s*if taunt \{\s*let stripped = c\.observe_form\(t\);"
    r"\s*if let Some\(m\) = c\.find_any_mut\(t\) \{\s*m\.remove\(Kw::TAUNT\);\s*\}"
    r"\s*c\.finish_change\(stripped, tavern_core::effect::LifeOp::StripKeywords\);"
    r"\s*\} else \{\s*c\.give_kw\(t, Kw::TAUNT\);\s*\}\s*\})"
)
GOLDEN_TARGET = (
    r"(?P<golden_target>\{\s*if let Some\(m\) = c\.minion_mut\(t\) "
    r"\{\s*make_golden\(m\);\s*\}\s*\})"
)

# Match only complete combat-start stat callbacks. Bound the block depth to
# the loops and guards used by these shapes.
COMBAT_BUFF = (
    r"(?<=start_of_combat: Some\()(?P<combat_buff>\|c, me\| "
    r"(?P<combat_body>\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}))"
    r"(?=\),[ \t]*(?://[^\n]*)?$)"
)


def combat_tokens(body):
    body = TRIVIA.sub(lambda m: " " if m[0].startswith(("//", "/*")) else m[0], body)
    return " ".join(re.findall(r"[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[^\s]", body))


COMBAT_STATS = {
    combat_tokens("{ let (a, aura) = c.minion(me.eid).map_or((0, 0), |m| (m.atk, m.pbonus_atk)); "
                  "c.buff(me.eid, a.saturating_add(aura), 0); }"): "combat_self attack_aura",
    combat_tokens("{ let h = c.minion(me.eid).map(|m| m.hp).unwrap_or(0); "
                  "c.buff(me.eid, 0, h); }"): "combat_self health",
    combat_tokens("{ if let Some((a, h)) = c.minion(me.eid).map(|m| (m.atk, m.hp)) "
                  "{ c.buff(me.eid, a.saturating_mul(me.g()), h.saturating_mul(me.g())); } }"):
        "combat_self both",
    combat_tokens("{ let (mut a, mut h) = (0i32, 0i32); for n in c.neighbors(me.eid) "
                  "{ if let Some(m) = c.minion(n) "
                  "{ a = a.saturating_add(m.atk); h = h.saturating_add(m.hp); } } "
                  "c.buff(me.eid, a.saturating_mul(me.g()), h.saturating_mul(me.g())); }"):
        "combat_neighbors saturating",
    combat_tokens("{ let (mut a, mut h) = (0, 0); for n in c.neighbors(me.eid) "
                  "{ if let Some(m) = c.minion(n) { a += m.atk; h += m.hp; } } "
                  "c.buff(me.eid, a.saturating_mul(me.g()), h.saturating_mul(me.g())); }"):
        "combat_neighbors add",
    combat_tokens("{ for _ in 0..me.g() { "
                  "let a = c.leftmost(me.side).and_then(|t| c.minion(t)).map_or(0, |m| m.atk); "
                  "let h = c.rightmost(me.side).and_then(|t| c.minion(t)).map_or(0, |m| m.hp); "
                  "c.buff(me.eid, a, h); } }"): "combat_edges 1/2",
}

COUNTER = "me.g().saturating_add(c.minion(me.eid).map_or(0, |m| m.counter))"
COMBAT_COUNTER = [
    (re.escape(combat_tokens(template))
       .replace("ATTACK", r"(?P<attack>[1-9][0-9]{0,2})")
       .replace("HEALTH", r"(?P<health>[1-9][0-9]{0,2})"), qualifying)
    for template, qualifying in [
        ("{ let k = " + COUNTER + "; for t in c.friendly(me.side) "
         "{ c.buff(t, k.saturating_mul(ATTACK), k.saturating_mul(HEALTH)); } }", "any"),
        ("{ let k = ATTACK i32.saturating_mul(" + COUNTER + ",); "
         "for t in c.friendly(me.side) { c.buff(t, k, k); } }", "any"),
        ("{ let k = " + COUNTER + "; "
         "for t in c.friendly_where(me.side, |m| m.is(Races::ELEMENTAL) && m.eid != me.eid) "
         "{ c.buff(t, ATTACK i32.saturating_mul(k), HEALTH i32.saturating_mul(k)); } }", "elemental"),
    ]
]


def combat_buff_recipe(body):
    tokens = combat_tokens(body)
    if recipe := COMBAT_STATS.get(tokens):
        return recipe
    for pattern, qualifying in COMBAT_COUNTER:
        if match := re.fullmatch(pattern, tokens):
            attack = match["attack"]
            health = match.groupdict().get("health", attack)
            if max(int(attack), int(health)) <= 255:
                return f"combat_counter {attack} {health} {qualifying}"
    return None

CONSUME_BLOCK = (
    r"(?P<consume_block>\{\s*(?://[^\n]*\n\s*)*(?:"
    r"(?P<consume_guard>if t == 0 \{\s*return;\s*\}\s*c\.consume_random\(me\.side, t, me\.g\(\)\);)"
    r"|for _ in 0\.\.2 \{\s*if let Some\(kw\) = c\.consume_random\(me\.side, t, 1\) \{"
    r"\s*c\.give_kw\(t, bonus_keywords\(kw\)\);\s*\}\s*\}"
    r"|let \(l, r\) = \(c\.leftmost\(me\.side\), c\.rightmost\(me\.side\)\);"
    r"\s*for t in \[l, r\]\.into_iter\(\)\.flatten\(\) \{"
    r"\s*c\.consume_random\(me\.side, t, 1\);\s*if l == r \{\s*break;\s*\}\s*\}"
    r")\s*\})"
)


def target_sequence(body):
    fields = []
    for step in body[1:-1].strip().removesuffix(";").split(";"):
        stat = re.fullmatch(r"c\.buff\(t, ([0-9]{1,3}), ([0-9]{1,3})\)", step.strip())
        if stat:
            if any(int(n) > 255 for n in stat.groups()):
                return None
            fields.append(f"buff_{stat[1]}_{stat[2]}")
        else:
            keyword = re.fullmatch(r"c\.give_kw\(t, Kw::([A-Z_]+)\)", step.strip())
            fields.append(keyword[1].lower())
    return "target_sequence " + " ".join(fields)


SHOP_STATS = (
    r"(?P<shop_stats>\{\s*(?:let \(ea, eh\) = c\.spell_extra\(me\.side\);\s*)?"
    r"(?:if let Some\(p\) = c\.player\(me\.side\)\s*\{[^{}]{1,400}\}\s*)?"
    r"c\.buff_tavern\([^{}]{1,230}\);?\s*\})"
)


def shop_stats_recipe(body):
    text = " ".join(body[1:-1].split())
    spell = "let (ea, eh) = c.spell_extra(me.side); "
    boosted = text.startswith(spell)
    text = text.removeprefix(spell)
    expr = r"ea\.saturating_add\(([0-9]{1,3})\), eh\.saturating_add\(([0-9]{1,3})\)" if boosted else (
        r"([0-9]{1,3}), ([0-9]{1,3})"
    )
    buff = re.search(r"(?:^| )c\.buff_tavern\(\s*me\.side, " + expr
                     + r", Races::NONE(?:,\s*)?\);?$", text)
    if not buff or any(int(n) > 255 for n in buff.groups()):
        return None
    a, h = buff.groups()
    prefix = text[:buff.start()].rstrip()
    if prefix:
        atk = f"ea.saturating_add({a})" if boosted else a
        hp = f"eh.saturating_add({h})" if boosted else h
        if prefix != ("if let Some(p) = c.player(me.side) { "
                      f"p.stats.tavern_atk = p.stats.tavern_atk.saturating_add({atk}); "
                      f"p.stats.tavern_hp = p.stats.tavern_hp.saturating_add({hp}); }}"):
            return None
    if not prefix and not boosted:
        return None
    mode = ("spell_game" if prefix else "spell_current") if boosted else "game"
    return f"shop_stats {a} {h} {mode}"


OFFER_BLOCK = (
    r"(?P<offering>\{\s*(?:let (?P<tier_var>tier|t) = c\.tier\(me\.side\);\s*"
    r"(?P<offer_repeat>for _ in 0\.\.me\.g\(\) \{\s*)?"
    r"c\.discover_(?P<offer_kind>spell|minion)\(me\.side, me\.card, (?P<offer_count>[1-9][0-9]?), "
    r"\|d\| d\.tier (?P<offer_cmp>==|<=) (?P=tier_var)\);\s*"
    r"(?(offer_repeat)\}\s*)|"
    r"let slot = slot_of\(c, me\.side, me\.card\);\s*"
    r"c\.offer_hero_powers\(me\.side, (?P<source_power_count>[1-9][0-9]?), slot, &\[\]\);\s*|"
    r"c\.offer_hero_powers\(me\.side, (?P<power_count>[1-9][0-9]?), (?P<power_slot>[01]), &\[\]\);\s*"
    r"c\.gain_gold\(me\.side, (?P<offer_gold>[1-9][0-9]?)\);\s*)\})|"
    r"(?P<drop_offer>drop\(c\.offer_hero_powers\(me\.side, "
    r"(?P<drop_count>[1-9][0-9]?), (?P<drop_slot>[01]), &\[\]\)\))"
)
CALL = re.compile(
    SHOP + "|"
    r"(?P<bare>tier6|dune_dweller|get_spells)(?=\),[ \t]*$)|"
    r"(?P<stat_bare>plaguerunner|turquoise_skitterer|nest_swarmer)(?=\),[ \t]*$)|"
    r"(?P<signature>\|c, (?:me|_)(?P<arg>, (?:_|_e|t))?\| )"
    r"(?:(?P<draw>" + MINION_DRAW + r")|(?P<spell_draw>" + SPELL_DRAW + r")|"
    r"(?P<link>\{\s*(?://[^\n]*\n\s*)*if (?:!c\.combat\s*&& )?let Some\(\w\) = db\(\)"
    r"\.get\(me\.card\)\.\w+\s*\{[^{}]{1,100}\}\s*\})|"
    + "|".join((TARGET_SEQUENCE, TIER_CRAFT, SET_SPELL_STATS, SET_TARGET_STATS,
                TOGGLE_TAUNT, GOLDEN_TARGET, SHOP_STATS, CONSUME_BLOCK, OFFER_BLOCK)) + "|"
    r"(?P<player_stat>\{\s*let \w+ = [^;\n]{1,85};\s*"
    r"c\.bump_player_stat\(me\.side, \|\w+\| (?:\{[^{}]{1,175}\}|[^{}\n]{1,100})\);?\s*\})|"
    r"(?P<taunt>\{\s*spell_buff\(c, me, t, (?P<atk>[0-9]{1,3}), (?P<hp>[0-9]{1,3})\);"
    r"\s*c\.give_kw\(t, Kw::TAUNT\);\s*\})|"
    r"(?P<card_data>\{\s*let \w = [^{};\n]{1,100};\s*c\.set_card_data\(me\.side, me\.card, [^{};\n]{1,100}\);\s*\})|"
    r"(?P<copy_left>\{\s*if !c\.minion_turn_cycle\(me\.eid, if me\.golden \{ 1 \} else \{ 2 \}\) "
    r"\{\s*return;\s*\}\s*copy_left_most_hand_card\(c, me\.side\);\s*\})|"
    r"(?P<state>\{\s*(?:if let Some\(\w\) = c\.|for \w in c\.|if c\.tick_counter\()[^{}]{1,90}"
    r"\{[^{}]{1,350}\}\s*\})|(?P<block>\{\s*\n\s*)?"
    r"(?P<body>(?P<op>c\.gain_gold|c\.gold_next_turn|c\.add_max_gold|"
    r"c\.add_player_effect|c\.set_card_data|give_random_of|"
    r"c\.add_turn_data|c\.buff_perm|c\.give_kw|c\.add_fodder|fodder|"
    r"cast_each_turn|start_with|chroma|bounties|all_friendly|random_friendly_n|"
    r"give_last_tavern_spell|lockbox_or_hasten|c\.give_copy_of_hand|"
    r"c\.discover_minion|c\.discover_tier7|c\.offer_quests|c\.offer_hero_powers|discover_spells|"
    r"discover_timewarp|eclipse_offer|"
    r"c\.consume_random|consume_n|demons_consume|"
    r"reduce_upgrade|next_pool|tavern_this_game|naga_bonus|beetles|tier6|get_choose_one|gold_mallet|other_dragons|synthesizer|"
    r"get_spells|one_cost_spells|"
    r"undead_attack|nest_swarmer|"
    r"give_n|summon_n|c\.buff|spell_buff|sc_buff|gem_bonus|give_all|c\.give_temp_spell|"
    r"c\.trigger_deathrattles)"
    r'\((?P<args>(?:[^(){}\n]|d\.races\.is_none\(\)|me\.g\(\)|sc_g\(me\)|cid\("[a-zA-Z0-9_]+"\))*)\))'
    r"(?(block)(?P<semi>;)?[ \t]*(?://[^\n]*)?\n(?:[ \t]*//[^\n]*\n)*[ \t]*\})"
    r")(?=\)+,?[ \t]*(?://[^\n]*)?$)|" + CREATE, re.MULTILINE)
CALLBACK = re.compile(COMBAT_BUFF + "|" + CALL.pattern, re.MULTILINE)
HOOK = re.compile(
    r"\b(?P<field>battlecry|deathrattle|rally|on_sell|on_attach|spell|hero_power|"
    r"start_of_turn|end_of_turn|on_event|avenge|activate|start_of_combat): "
    r"Some\((?:\(\d+, (?:\d+|TargetSpec::None|TargetSpec::FriendlyOther), )?$"
    r"|(?<!\w)(?P<helper>sp|tsp|plain|target_spell|sc_spell|active|each_turn|every_turn!)\([^()]*$")
KEY = re.compile(r'"[a-zA-Z0-9_]+"|(?:[a-z_]+::)?[A-Z][A-Z_0-9]*')
ECONOMY = {"c.gain_gold": "gold", "c.gold_next_turn": "next_gold", "c.add_max_gold": "max_gold"}
TIMEWARP_BODY = "dafd7f71cfeb9faef7cdb6240adfeef2c8978f53028d4461c65e645bb5298662"
ECLIPSE_BODY = "a889a2ee311972abfbdd08b32309c171ba9c1ebea86b6a8d1141e8707f30bc90"
EXPECTED = {"gold": 15, "next_gold": 5, "max_gold": 7, "give": 82,
            "summon": 12, "self": 8, "target": 5, "gem": 7,
            "effect": 8, "data": 6, "random": 24,
            "bundle": 13, "temporary": 16, "counter": 19, "create": 6, "refresh": 6,
            "spell_bonus": 10, "turn": 2, "fodder": 4, "left": 1, "right": 1,
            "direct": 2, "perm": 2, "shield_self": 2, "shield_target": 3,
            "all": 4, "spell_all": 3, "spell_random": 3, "recurring": 3, "start": 3,
            "spellcraft": 8, "craft_race": 4, "target_sequence": 4, "tier_craft": 2,
            "discover_minion": 4, "discover_seven": 2, "quest_options": 1,
            "power_options": 3, "discover_spells": 2,
            "discover_timewarp": 2,
            "board_counter_add": 1, "any_counter_add": 2, "tick_give": 2,
            "discount": 2, "tavern_bonus": 2, "card_data_flip": 1, "card_data_scale": 1,
            "linked": 3, "target_taunt": 2, "summon_taunt": 2,
            "draw_minion": 11, "draw_choose_one": 2, "shop_minion": 9,
            "power_counter_add": 2, "power_counter_set": 4, "power_counter_target": 1,
            "power_memory_clear": 2, "next_power": 2, "golden_played": 2, "other_tribe": 3, "shop_stats": 4, "draw_spell": 11,
            "combat_self": 3, "combat_neighbors": 2, "combat_edges": 1, "combat_counter": 3,
            "consume": 10, "offer_eclipse": 4, "discover_own_spell": 3, "discover_own_minion": 2,
            "power_options_source": 1, "power_options_gold": 1, "undead_attack": 3, "beetle_bonus": 5,
            "last_tavern_spell": 3, "lockbox": 4, "copy_hand": 1, "copy_left_hand": 1,
            "set_target_stats": 1, "set_spell_stats": 1, "toggle_taunt": 1, "golden_target": 1,
            "trigger_deathrattle": 1}
PREVIEW = re.compile(
    r'^(?P<start> +(?P<key>"[A-Za-z0-9_]+"),[^\n]*\n +Script \{\n(?: +//[^\n]*\n)*'
    r' +shown: Some\(\|c, sh\| )(?P<old>[^\n]+)'
    r'(?P<end>\),\n +\.\.(?:tsp|target_spell)\(ANY, \|c, me, t\| '
    r'crate::content::compiled::fire\(c, me, t, (?P<slot>\d+)\)\))$', re.MULTILINE)


def amount(expr, count=False):
    if expr.isascii() and expr.isdigit():
        return expr
    suffix = " as usize" if count else ""
    matched = re.fullmatch(r"(?:(\d+) \* )?me\.g\(\)" + suffix, expr)
    if not matched:
        return None
    base = int(matched[1] or 1)
    return f"{base}/{2 * base}"


# These three pinned templates contain only literal parameters. Expand just
# their call sites using the original Script text so both the recorder and
# the private probes evaluate the old bodies (including both paired hooks).
LITERAL = r'"[a-zA-Z0-9_]+"'
MACROS = {
    "every_turn": ("$id:literal", "$id", "give_n(c, me.side, $id, 1)"),
    "get_one": ("$($id:literal),+", "$($id),+", "give_all(c, me.side, &[$($id),+])"),
    "spellcraft_trinket": ("$spell:literal", "$spell", "{ c.give_temp_spell(me.side, cid($spell), 0); }"),
}


def expand_literals(source):
    for name, (param, token, body) in MACROS.items():
        definition = re.search(r"^macro_rules! " + name + r" \{\n    \(" + re.escape(param)
                               + r"\) => \{\n(?P<script>        Script \{.*?\n        \})\n    \};\n\}",
                               source, re.M | re.S)
        if not definition:
            continue
        paired = name != "get_one"
        fields = ["on_attach", "start_of_turn"] if paired else ["on_attach"]
        expected = "Script { " + "".join(f"{f}: Some(|c, me| {body}), " for f in fields) + "..E }"
        template = definition["script"]
        if " ".join(template.split()) != expected:
            raise ValueError(f"Review changed literal macro {name}")
        args = LITERAL if paired else LITERAL + r"(?:, " + LITERAL + ")*"
        call = re.compile(r"^(?P<left> +(?:\(" + LITERAL + r", )?)" + name
                          + r"!\((?P<ids>" + args + r")\)(?=\)?,[ \t]*(?://[^\n]*)?$)", re.M)
        expanded, hits = call.subn(lambda m: m["left"] + template.strip().replace(token, m["ids"]), source)
        if not hits or name + "!(" in expanded:
            raise ValueError(f"Unreviewed invocation of {name}")
        source = expanded.replace(definition[0], "", 1)
    return source


def state_row(body):
    """Keep player, board and source updates distinct even for identical values."""
    text = " ".join(body[1:-1].split())
    power = re.fullmatch(
        r"if let Some\((\w)\) = c\.power_mut\(me\.side, me\.card\) \{ \1\.(.+) \}", text)
    if power:
        if power[2] == "counter += 1;":
            return "power_counter_add 1", None
        if power[2] == "counter = t as i32;":
            return "power_counter_target target", None
        if power[2] == "memory.clear();":
            return "power_memory_clear memory", None
        setting = re.fullmatch(r"counter = (0|[1-9][0-9]{0,2});", power[2])
        if setting and int(setting[1]) <= 255:
            return f"power_counter_set {setting[1]}", None
    increment = re.fullmatch(
        r"if let Some\(m\) = c\.(minion_mut|find_any_mut)\(me\.eid\) "
        r"\{ m\.counter = m\.counter\.saturating_add\((.+)\); \}", text)
    if increment and (n := amount(increment[2])) and n != "0":
        op = "board_counter_add" if increment[1] == "minion_mut" else "any_counter_add"
        return f"{op} {n}", None
    tick = re.fullmatch(r"if c\.tick_counter\(me\.side, me\.card, ([1-9][0-9]*)\) "
                        r"\{ give_n\(c, me\.side, (.+?), (.+?)\); \}", text)
    if tick and KEY.fullmatch(tick[2]) and (n := amount(tick[3], True)) and n != "0":
        return f"tick_give {tick[1]} {n}", tick[2]
    counter = re.fullmatch(r"if let Some\(m\) = c\.minion_mut\(me\.eid\) \{ m\.counter = (.+); \}", text)
    if counter and (n := amount(counter[1])):
        return f"counter {n}", None
    player = re.fullmatch(r"if let Some\(p\) = c\.player\(me\.side\) \{ (.+) \}", text)
    if player:
        refresh = re.fullmatch(r"p\.free_refreshes \+= (.+);", player[1])
        if refresh and (n := amount(refresh[1])):
            return f"refresh {n}", None
        stats = {}
        for statement in player[1].split("; "):
            assignment = re.fullmatch(r"p\.stats\.spell_(atk|hp) = p\.stats\.spell_\1\.saturating_add\((.+)\);?",
                                      statement)
            if not assignment or assignment[1] in stats or not (n := amount(assignment[2])):
                return None
            stats[assignment[1]] = n
        if list(stats) in (["atk"], ["hp"], ["atk", "hp"]):
            return f"spell_bonus {stats.get('atk', '0')} {stats.get('hp', '0')}", None
    for action, source in (("left", "if let Some(t) = c.leftmost(me.side)"),
                           ("right", "if let Some(t) = c.rightmost(me.side)"),
                           ("all", "for t in c.friendly(me.side)")):
        buff = re.fullmatch(re.escape(source) + r" \{ c\.buff\(t, ([^,]+), ([^,]+)\); \}", text)
        if buff and (a := amount(buff[1])) and (h := amount(buff[2])):
            return f"{action} {a} {h}", None
    return None


def convert(op, args):
    """Return the numeric recipe and optional provider key, preserving its scope."""
    fields = args.split(", ")
    if op == "sc_buff" and len(fields) == 6 and fields[:3] == ["c", "me", "t"]:
        keywords = {"Kw::NONE": "none", "Kw::TAUNT": "taunt", "Kw::STEALTH": "stealth",
                    "Kw::DIVINE_SHIELD": "shield"}
        amounts = []
        for expr in fields[3:5]:
            if expr == "0":
                amounts.append("0")
            elif scaled := re.fullmatch(r"([1-9][0-9]*) \* sc_g\(me\)", expr):
                base = int(scaled[1])
                if 2 * base > 255:
                    return None
                amounts.append(f"{base}/{2 * base}")
            else:
                return None
        if keyword := keywords.get(fields[5]):
            return f"spellcraft {amounts[0]} {amounts[1]} {keyword}", None
    if op == "c.discover_minion":
        matched = re.fullmatch(r"me\.side, me\.card, ([1-9][0-9]?), \|d\| d\.tier == ([1-7])"
                               r"( && !d\.races\.is_none\(\))?", args)
        if matched:
            kind = "tribal" if matched[3] else "any"
            return f"discover_minion {matched[1]} {matched[2]} {kind}", None
    if op == "c.discover_tier7" and re.fullmatch(r"me\.side, me\.card, [1-9][0-9]?", args):
        return f"discover_seven {fields[-1]}", None
    if op == "c.offer_quests" and re.fullmatch(r"me\.side, [1-9][0-9]?", args):
        return f"quest_options {fields[-1]}", None
    if op == "c.offer_hero_powers" and re.fullmatch(r"me\.side, [1-9][0-9]?, [01], &\[\]", args):
        return f"power_options {fields[1]} {fields[2]}", None
    if op == "c.add_turn_data" and fields[:-1] == ["me.side", "me.card"] and (n := amount(fields[-1])):
        return f"turn {n}", None
    if op == "c.give_kw" and fields[1:] == ["Kw::DIVINE_SHIELD"]:
        if fields[0] in ("me.eid", "t"):
            return ("shield_self 1" if fields[0] == "me.eid" else "shield_target 1"), None
    if op in ("start_with", "cast_each_turn") and KEY.fullmatch(fields[-1]):
        if op == "start_with" and fields[:-1] == ["c", "me.side"]:
            return "start 1", fields[-1]
        if op == "cast_each_turn" and fields[:-1] == ["c", "me"]:
            return "recurring 1", fields[-1]
    if op == "fodder" and fields[:-1] == ["c", "me"] and fields[-1].isascii() and fields[-1].isdigit():
        return f"fodder 1/2 {fields[-1]}", None
    if op == "c.add_fodder" and fields[:-2] == ["me.side"] and all(x.isascii() and x.isdigit() for x in fields[1:]):
        return f"fodder {fields[1]} {fields[2]}", None
    if op in ("all_friendly", "random_friendly_n") and fields[:-3] == ["c", "me"]:
        if all(x.isascii() and x.isdigit() for x in fields[2:]):
            if op == "all_friendly":
                return f"spell_all {fields[4]} {fields[2]} {fields[3]}", None
            return f"spell_random {fields[2]} {fields[3]} {fields[4]}", None
    if op in ("c.add_player_effect", "c.set_card_data") and fields[:-1] == ["me.side", "me.card"]:
        if n := amount(fields[-1]):
            return ("effect " if op == "c.add_player_effect" else "data ") + n, None
    if op == "c.give_temp_spell":
        if m := re.fullmatch(r"me\.side, cid\((" + LITERAL + r")\), 0", args):
            return "temporary 1", m[1]
    if op in ("give_random_of", "give_all") and args.startswith("c, me.side, &"):
        pool = args.removeprefix("c, me.side, &")
        if op == "give_random_of":
            pool, _, qty = pool.rpartition(", ")
            if not (n := amount(qty)):
                return None
            if KEY.fullmatch(pool) and not pool.startswith('"'):
                return f"random {n}", "&" + pool
        if pool.startswith("[") and pool.endswith("]"):
            keys = pool[1:-1].split(", ")
            if all(KEY.fullmatch(k) for k in keys):
                recipe = f"bundle {len(keys)}" if op == "give_all" else f"random {n}"
                return recipe, "&" + pool
    if op in ECONOMY and len(fields) == 2 and fields[0] == "me.side":
        if n := amount(fields[1]):
            return f"{ECONOMY[op]} {n}", None
    if op == "give_n" and len(fields) == 4 and fields[:2] == ["c", "me.side"]:
        if KEY.fullmatch(fields[2]) and (n := amount(fields[3], True)):
            return f"give {n}", fields[2]
    if op == "summon_n" and len(fields) == 5 and fields[:2] == ["c", "me"]:
        mode = {"false": "normal", "me.golden": "match"}.get(fields[4])
        if mode and KEY.fullmatch(fields[2]) and (n := amount(fields[3], True)):
            return f"summon {n} {mode}", fields[2]
    destination = {
        ("c.buff", "me.eid"): "self",
        ("c.buff", "t"): "direct",
        ("c.buff_perm", "me.side, me.eid"): "perm",
        ("spell_buff", "c, me, t"): "target",
        ("gem_bonus", "c, me.side"): "gem",
    }.get((op, ", ".join(fields[:-2])))
    if destination and (atk := amount(fields[-2])) and (hp := amount(fields[-1])):
        return f"{destination} {atk} {hp}", None
    return None


def creation_recipe(match):
    if match["attack"]:
        if max(int(match["attack"]), int(match["shield_counter"])) > 255:
            return None
        return f'create attack_shield {match["attack"]} {match["shield_counter"]}'
    if match["no_reward"]:
        return "create golden_without_reward"
    if match["base"]:
        if max(int(match["base"]), int(match["gold"])) > 255:
            return None
        return f'counter {match["base"]}/{match["gold"]}'
    return "create all_tribes" if match["creation_body"] == "m.races = Races::ALL" else "create source_id"


def player_stat_recipe(body):
    text = " ".join(body.split())
    plain = re.fullmatch(
        r"\{ let (\w+) = me\.g\(\); c\.bump_player_stat\(me\.side, "
        r"\|(?P<stats>\w+)\| (?P=stats)\.undead_atk \+= \1\);? \}", text)
    if plain:
        return "undead_attack 1/2 plain", None
    phase = re.fullmatch(
        r"\{ let (\w+) = if c\.combat \{ ([1-9]\d?) \} else \{ ([1-9]\d?) \} \* me\.g\(\); "
        r"c\.bump_player_stat\(me\.side, \|(\w+)\| \{ \4\.undead_atk = "
        r"\4\.undead_atk\.saturating_add\(\1\) \}\); \}", text)
    if phase:
        return f"undead_attack {amount(phase[3] + ' * me.g()')} {amount(phase[2] + ' * me.g()')}", None
    beetles = re.fullmatch(
        r"\{ let (?P<scale>\w+) = (?:(?P<factor>[1-9]\d?) \* )?me\.g\(\); "
        r"c\.bump_player_stat\(me\.side, \|(?P<stats>\w+)\| \{ "
        r"(?P=stats)\.beetle_atk = (?P=stats)\.beetle_atk\.saturating_add\("
        r"(?:(?P<atk>[1-9]\d?) \* )?(?P=scale)\); "
        r"(?P=stats)\.beetle_hp = (?P=stats)\.beetle_hp\.saturating_add\("
        r"(?:(?P<hp>[1-9]\d?) \* )?(?P=scale)\); \}\);?"
        r"(?: summon_n\(c, me, (?P<token>[A-Z][A-Z_0-9]*), me\.g\(\) as usize, false\);)? \}", text)
    if not beetles:
        return None
    factor = int(beetles["factor"] or 1)
    atk, hp = (factor * int(beetles[stat] or 1) for stat in ("atk", "hp"))
    if max(atk, hp) > 127:
        return None
    token = beetles["token"]
    return f"beetle_bonus {atk}/{2 * atk} {hp}/{2 * hp}" + (" 1/2" if token else ""), token


def lower(source, first=0):
    source = expand_literals(source)
    rows, probes, recordings, sites = [], [], [], []
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), source)

    def helper_body(signature, expected, *, digest=False):
        """Accept one reviewed, module-level definition outside trivia and macros."""
        name = signature.split("(", 1)[0]
        if name not in masked or len(re.findall(r"\bfn\s+" + name + r"\b", masked)) != 1:
            return None
        helper = re.search(r"^fn " + re.escape(signature) + r" (?P<body>\{.*?^\})", masked, re.M | re.S)
        if not helper:
            return None
        prefix = masked[:helper.start()]
        body = source[slice(*helper.span("body"))]
        normalized = " ".join(body.split())
        if digest:
            normalized = hashlib.sha256(normalized.encode()).hexdigest()
        if prefix.count("{") == prefix.count("}") and normalized == expected:
            return body
        return None

    stat_helpers = {}
    for helper in ("plaguerunner", "turquoise_skitterer", "nest_swarmer"):
        definition = re.search(r"^fn " + helper + r"\(c: &mut Ctx, me: Me\) (\{.*?^\})", masked, re.M | re.S)
        if definition:
            body = source[slice(*definition.span(1))]
            if helper_body(f"{helper}(c: &mut Ctx, me: Me)", " ".join(body.split())):
                recipe = player_stat_recipe(body)
                if recipe:
                    stat_helpers[helper] = (body, recipe)
    undead_attack_body = helper_body(
        "undead_attack(c: &mut Ctx, side: Side, n: i32)",
        "{ c.bump_player_stat(side, |st| st.undead_atk = st.undead_atk.saturating_add(n)); }")

    # Resolve the pool in the declaring module, never by card or file name.
    wrappers = {m[1]: m for m in re.finditer(
        r"^fn (chroma|bounties)\(c: &mut Ctx, me: Me\) \{\s*"
        r"(give_random_of\(c, me\.side, &([A-Z_0-9]+), me\.g\(\)\));\s*\}", source, re.M)}

    spell_helper = re.search(r"^fn discover_spells\(c: &mut Ctx, me: Me, n: usize\) "
                            r"(?P<body>\{[^{}]+\{[^{}]+\}\s*\})", source, re.M)
    spell_template = ("{ let tier = c.tier(me.side); for _ in 0..n { "
                      "c.discover_spell(me.side, me.card, 3, |d| d.tier <= tier); } }")
    timewarp_body = helper_body(
        "discover_timewarp(c: &mut Ctx, me: Me, tier: u8)",
        TIMEWARP_BODY,
        digest=True,
    )
    eclipse_body = helper_body(
        "eclipse_offer(c: &mut Ctx, me: Me, kind: CardKind)", ECLIPSE_BODY, digest=True,
    )
    source_power_slot = helper_body(
        "slot_of(c: &Ctx, side: Side, card: CardId) -> usize",
        "{ c.player_ref(side) .and_then(|p| p.powers.iter().position(|h| h.card == card)) .unwrap_or(0) }",
    )

    next_power_body = helper_body(
        "next_pool(c: &mut Ctx, me: Me, next: &str)",
        "{ let slot = c .player_ref(me.side) "
        ".and_then(|p| p.powers.iter().position(|h| h.card == me.card)) "
        ".unwrap_or(0); c.set_hero_power(me.side, slot, cid(next)); }")
    discount_body = helper_body(
        "reduce_upgrade(c: &mut Ctx, side: Side, n: i32)",
        "{ if let Some(p) = c.player(side) { p.upgrade_cost = (p.upgrade_cost - n).max(0); } }")
    tavern_body = helper_body(
        "tavern_this_game(c: &mut Ctx, side: Side, a: i32, h: i32)",
        "{ if let Some(p) = c.player(side) { "
        "p.stats.tavern_atk = p.stats.tavern_atk.saturating_add(a); "
        "p.stats.tavern_hp = p.stats.tavern_hp.saturating_add(h); } "
        "c.buff_tavern(side, a, h, Races::NONE); }")
    race_body = helper_body(
        "naga_bonus(c: &mut Ctx, me: Me, t: EntityId, kw: Kw)",
        "{ let k = 2 * sc_g(me); c.buff(t, k, k); "
        "if c.find_any(t).is_some_and(|m| m.is(Races::NAGA)) "
        "{ sc_buff(c, me, t, 0, 0, kw); } }")
    summons = helper_body(
        "beetles(c: &mut Ctx, side: Side, n: usize)",
        "{ for _ in 0..n { let mut b = c.new_minion(side, cid(BEETLE)); b.give(Kw::TAUNT); "
        "let pos = c.boards[side].len(); c.summon(side, pos, b); } }")

    tier_six = helper_body(
        "tier6(c: &mut Ctx, me: Me)",
        "{ for _ in 0..me.g() { if let Some(m) = c.random_minion(|d| d.tier == 6) "
        "{ c.give_card(me.side, m); } } }")

    get_spells = helper_body(
        "get_spells(c: &mut Ctx, me: Me)",
        "{ let tier = c.tier(me.side); for _ in 0..me.g() { "
        "if let Some(s) = c.random_spell(|d| d.tier <= tier) { c.give_card(me.side, s); } } }")
    one_cost_spells = helper_body(
        "one_cost_spells(c: &mut Ctx, side: Side, n: i32)",
        "{ let tier = c.tier(side); for _ in 0..n { "
        "if let Some(s) = c.random_spell(|d| d.cost == 1 && d.tier <= tier) "
        "{ c.give_card(side, s); } } }")
    copy_left_body = helper_body(
        "copy_left_most_hand_card(c: &mut Ctx, side: Side)",
        "{ let first = c .player_ref(side) .and_then(|p| p.hand.first()) "
        ".map(|h| h.item.clone()); match first { "
        "Some(Item::Spell { card, data }) if card == cid(crate::recruit::TRIPLE_REWARD) => "
        "{ c.add_to_hand(side, Item::Spell { card, data }); } "
        "Some(item) => { c.give_card(side, db().normal_of(item.card())); } None => {} } }")

    shield_init = re.search(
        r"^fn paradox_shield\(m: &mut Minion\) (?P<body>\{\s*"
        r"m\.shield_max = if m\.golden \{ (?P<gold>[1-9][0-9]{0,2}) \} else \{ (?P<base>[1-9][0-9]{0,2}) \};\s*"
        r"m\.shield_hits = m\.shield_max;\s*\})", masked, re.M)

    def draw_recipe(body):
        draw = re.fullmatch(MINION_DRAW, body)
        if not draw or bool(draw["own_tier"]) != (draw["tier"] == "tier"):
            return None
        if draw["race"] and draw["other_race"]:
            return None
        race = (draw["race"] or draw["other_race"] or "any").lower()
        if race not in ("any", "beast", "demon", "mech"):
            return None
        if draw["cmp"] == "==":
            tier = "own" if draw["own_tier"] else draw["tier"]
        elif draw["own_tier"]:
            tier = "up_to_own"
        else:
            return None
        repeat = draw["repeat"]
        count = ("1" if repeat is None else "1/2" if "me.g()" in repeat
                 else re.search(r"0\.\.(\d+)", repeat)[1])
        return f"draw_minion {count} {tier} {race}", None

    # Keep the provider's weighted picker, including the zero-weight fallback.
    # Pin its full normalized definition without duplicating the helper here.
    choose_helper = helper_body(
        "get_choose_one(c: &mut Ctx, side: Side, n: usize)",
        "41018c38d7df562e1814fbb1ff509d918b427035565ffad4c3e402b67fcfb2bd", digest=True)

    board_helpers = {
        "gold_mallet": ("end_of_turn", "|c, me| ", "golden_played", helper_body(
            "gold_mallet(c: &mut Ctx, me: Me, a: i32, h: i32)",
            "{ let k = 1 + c.player_ref(me.side).map_or(0, |p| p.stats.golden_played); "
            "for e in c.friendly(me.side) { c.buff(e, a.saturating_mul(k), h.saturating_mul(k)); } }")),
        "other_dragons": ("battlecry", "|c, me, _| ", "other_tribe", helper_body(
            "other_dragons(c: &mut Ctx, me: Me, a: i32, h: i32)",
            "{ for d in c.friendly_where(me.side, |m| m.is(Races::DRAGON) && m.eid != me.eid) "
            "{ c.buff(d, a.saturating_mul(me.g()), h.saturating_mul(me.g())); } }")),
    }

    dune = helper_body(
        "dune_dweller(c: &mut Ctx, me: Me, _t: EntityId)",
        "{ let g = me.g(); if let Some(p) = c.player(me.side) { "
        "p.stats.tavern_elemental_atk = p.stats.tavern_elemental_atk.saturating_add(g); "
        "p.stats.tavern_elemental_hp = p.stats.tavern_elemental_hp.saturating_add(g); } "
        "c.buff_tavern(me.side, g, g, Races::ELEMENTAL); }")
    synthesizer = helper_body(
        "synthesizer(c: &mut Ctx, me: Me)",
        "{ for e in c.friendly_where(me.side, |m| m.is(Races::DRAGON) && m.eid != me.eid) "
        "{ c.buff(e, me.g(), me.g()); } }")
    bare_hooks = {
        "get_spells": (get_spells, "deathrattle", "|c, me| ", "get_spells(c, me)"),
        "tier6": (tier_six, "deathrattle", "|c, me| ", "tier6(c, me)"),
        "dune_dweller": (dune, "battlecry", "|c, me, _| ", "dune_dweller(c, me, 0)"),
    }

    repeated_consume = helper_body(
        "consume_n(c: &mut Ctx, side: Side, eater: EntityId, n: usize, mult: i32)",
        "{ for _ in 0..n { c.consume_random(side, eater, mult); } }")
    demon_consume = helper_body(
        "demons_consume(c: &mut Ctx, side: Side, except: EntityId, mult: i32)",
        "{ for d in c.friendly_where(side, |m| m.is(Races::DEMON) && m.eid != except) "
        "{ c.consume_random(side, d, mult); } }")

    def consume_recipe(match, field, signature):
        targeted = signature == "|c, me, t| "
        if (field, signature) not in {
            ("battlecry", "|c, me, _| "), ("battlecry", "|c, me, t| "),
            ("end_of_turn", "|c, me| "), ("activate", "|c, me, _| "),
            ("spell", "|c, me, t| "),
        }:
            return None
        body = match[0][len(signature):]
        setup = ""
        if match["consume_block"]:
            text = " ".join(re.sub(r"//[^\n]*", "", body).split())
            if field == "battlecry" and targeted and match["consume_guard"]:
                recipe = "consume 1 1/2 chosen_if_set"
            elif field == "spell" and text.startswith("{ for _ in 0..2 "):
                recipe = "consume 2 1 chosen_keywords"
            elif field == "end_of_turn" and text.startswith("{ let (l, r) "):
                recipe = "consume 1 1 edges"
            else:
                return None
        elif match["op"] == "c.consume_random":
            if targeted or field not in ("battlecry", "end_of_turn"):
                return None
            if match["args"] != "me.side, me.eid, me.g()" or not match["semi"]:
                return None
            recipe = "consume 1 1/2 source"
        elif match["op"] == "consume_n" and repeated_consume:
            args = re.fullmatch(r"c, me\.side, (me\.eid|t), ([1-9][0-9]{0,2}), (me\.g\(\)|1)",
                                match["args"])
            if (not args or targeted != (args[1] == "t") or int(args[2]) > 255
                    or field != ("spell" if targeted else "battlecry")):
                return None
            recipe = f"consume {args[2]} {amount(args[3])} {'chosen' if targeted else 'source'}"
            setup = ("fn consume_n(c: &mut ConsumeFields, side: usize, eater: EntityId, "
                     "n: usize, mult: i32) " + repeated_consume)
        elif match["op"] == "demons_consume" and demon_consume:
            args = re.fullmatch(r"c, me\.side, (0|me\.eid), me\.g\(\)", match["args"])
            if not args or targeted or field not in ("battlecry", "end_of_turn", "activate"):
                return None
            recipe = "consume 1 1/2 " + ("other_demons" if args[1] == "me.eid" else "demons")
            setup = ("fn demons_consume(c: &mut ConsumeFields, side: usize, except: EntityId, "
                     "mult: i32) " + demon_consume)
        else:
            return None
        if recipe.endswith(" chosen_if_set"):
            # A local unit-returning closure preserves the original early return.
            body = "(|| " + body + ")()"
        record = ("{ " + setup + " let mut fields = c.consume_fields(); let c = &mut fields; "
                  + body + "; fields.finish() }")
        return (recipe, None), record

    def replace(match):
        prefix = source[source.rfind("\n", 0, match.start()) + 1:match.start()]
        bare = match["bare"] is not None
        if bare:
            helper, required_hook, bare_signature, bare_call = bare_hooks[match["bare"]]
            if (not helper or prefix.strip() != required_hook + ": Some("
                    or masked[match.start():match.end()] != match["bare"]):
                return match[0]
        stat_bare = match["stat_bare"]
        if stat_bare and (stat_bare not in stat_helpers or prefix.strip() != "deathrattle: Some("
                          or masked[match.start():match.end()] != stat_bare):
            return match[0]
        if not (bare or stat_bare or match["shield_init"]) and masked[match.start()] != "|":
            return match[0]
        if match["shop"]:
            if not re.fullmatch(r"[ \t]*on_fill_shop: Some\(", prefix):
                return match[0]
            body = match["shop_body"]
            recipe = shop_recipe(body)
            if not recipe:
                return match[0]
            slot = first + len(rows)
            call = f"crate::content::compiled::fire(c, me, 0, {slot})"
            rows.append(f'    ("{recipe}", None),')
            sites.append(("on_fill_shop", recipe))
            probes.append(f"    (|c, me, _| {body}, |c, me, _| {call}),")
            recordings.append("    |c, me, _| { let mut fields = c.shop_fields(); "
                              "let c = &mut fields; " + body + " fields.finish() },")
            return "|c, me| " + call
        if match["create"]:
            if not re.fullmatch(r"[ \t]*on_create: Some\(", prefix):
                return match[0]
            start = "|c, me, _| crate::content::compiled::probe_creation(c, me, "
            body = match["creation_body"]
            if match["shield_init"]:
                if (not shield_init or masked[match.start():match.end()] != "paradox_shield"
                        or max(int(shield_init["base"]), int(shield_init["gold"])) > 255):
                    return match[0]
                recipe = f'create shield_hits {shield_init["base"]}/{shield_init["gold"]}'
                body = source[slice(*shield_init.span("body"))]
                record = f"record_shield_hits(me, |m| {body})"
            else:
                recipe = creation_recipe(match)
                if match["attack"]:
                    record = f'record_attack_shield(me, {match["attack"]}, |m| {body})'
                elif match["no_reward"]:
                    record = f"record_golden_creation(me, |m| {body})"
                    start = "|c, me, _| crate::content::compiled::probe_golden_creation(c, me, "
                else:
                    record = "{ let mut m = Creation::new(me); " + body + "; m.finish() }"
            if not recipe:
                return match[0]
            slot = first + len(rows)
            call = f"crate::content::compiled::initialize(m, {slot})"
            rows.append(f'    ("{recipe}", None),')
            sites.append(("on_create", recipe))
            # Only in tests, lend a real minion to each initializer. The
            # production entry point requires neither a context nor a zone.
            probes.append(f'    ({start}{match[0]}), {start}|m| {call})),')
            recordings.append(f"    |_, me, _| {record},")
            return "|m| " + call
        hook = HOOK.search(prefix)
        if "//" in prefix:
            return match[0]
        if hook:
            field = hook["field"] or hook["helper"]
        elif match["target_sequence"] and re.fullmatch(r"[ \t]*friendly_spell\(", prefix):
            field = "spell"
        elif match["golden_target"] and re.fullmatch(
                r"[ \t]*target_spell\(TargetSpec::FriendlyNonGoldenMaxTier\([1-7]\), ", prefix):
            field = "target_spell"
        else:
            return match[0]
        op = match["op"]
        record = match["body"]
        signature = bare_signature if bare else "|c, me| " if stat_bare else match["signature"]
        if match["player_stat"] or stat_bare or op in ("undead_attack", "nest_swarmer"):
            if stat_bare:
                body, result = stat_helpers[stat_bare]
            elif op == "nest_swarmer" and op in stat_helpers and match["args"] == "c, me" and field in ("battlecry", "rally"):
                body, result = stat_helpers[op]
            elif op == "undead_attack" and undead_attack_body and field == "end_of_turn":
                n = re.fullmatch(r"c, me\.side, ([1-9]\d?)", match["args"])
                if not n:
                    return match[0]
                body = "{ let side = me.side; let n: i32 = " + n[1] + "; " + undead_attack_body + " }"
                result = ("undead_attack " + n[1], None)
            elif match["player_stat"] and field == "battlecry":
                body = match["player_stat"]
                result = player_stat_recipe(body)
            else:
                return match[0]
            if signature != ("|c, me, _| " if field in ("battlecry", "rally") else "|c, me| "):
                return match[0]
            record = ("{ #[allow(unused_imports)] use crate::content::compiled::record::summon_n_recorded "
                      "as summon_n; c.record_player_stats(|c| " + body + ") }")
        elif match["consume_block"] or op in ("c.consume_random", "consume_n", "demons_consume"):
            consume = consume_recipe(match, field, signature)
            if not consume:
                return match[0]
            result, record = consume
        elif match["bare"] == "dune_dweller" or match["shop_stats"]:
            body = dune if bare else match["shop_stats"]
            if bare:
                recipe = "shop_stats 1/2 1/2 elemental"
            elif field in ("sp", "spell") and signature == "|c, me, _| ":
                recipe = shop_stats_recipe(body)
            else:
                return match[0]
            if not recipe:
                return match[0]
            result = (recipe, None)
            record = ("{ let mut fields = c.shop_stats(); let c = &mut fields; "
                      + body + " fields.finish() }")
        elif match["draw"] or match["bare"] == "tier6" or op == "tier6":
            if field == "every_turn!":
                return match[0]
            body = match["draw"]
            if not body:
                if not tier_six or (not bare and match["args"] != "c, me"):
                    return match[0]
                body = tier_six
            result = draw_recipe(body)
            record = ("{ let mut draws = c.minion_draws(); let c = &mut draws; "
                      + body + " draws.finish() }")
        elif match["spell_draw"] or match["bare"] == "get_spells" or op in ("get_spells", "one_cost_spells"):
            if signature not in ("|c, me| ", "|c, me, _| ") or field == "every_turn!":
                return match[0]
            if match["spell_draw"]:
                count = amount(match["spell_count"] or "1")
                cost = "any" if not match["cost"] else (
                    ("exact_" if match["cost_cmp"] == "==" else "at_least_") + match["cost"])
                body = match["spell_draw"]
            elif op == "one_cost_spells":
                if not one_cost_spells or field != "deathrattle" or match["args"] != "c, me.side, me.g()":
                    return match[0]
                count, cost = "1/2", "exact_1"
                body = "let side = me.side; let n = me.g(); " + one_cost_spells
            else:
                if not get_spells or field not in ("battlecry", "deathrattle", "rally") or (
                        not bare and match["args"] != "c, me"):
                    return match[0]
                count, cost = "1/2", "any"
                body = get_spells
            result = (f"draw_spell {count} {cost}", None)
            record = ("{ let mut draws = c.spell_draws(); let c = &mut draws; "
                      + body + " draws.finish() }")
        elif match["link"]:
            body = re.sub(r"//[^\n]*", "", match["link"][1:-1])
            method = LINKED.get((field, " ".join(body.split())))
            if not method or match["signature"] != "|c, me| ":
                return match[0]
            result = ("linked " + method, None)
            record = ("record_link(me, |c, catalog| { let db = || catalog; "
                      + body + " })")
        elif match["tier_craft"]:
            if field != "sc_spell" or signature != "|c, me, t| ":
                return match[0]
            result = ("tier_craft both", None)
            record = ("{ let sc_g = c.spell_form_lookup(); "
                      + match["tier_craft"] + " }")
        elif match["target_sequence"]:
            if field not in ("tsp", "target_spell", "spell"):
                return match[0]
            body = match["target_sequence"]
            recipe = target_sequence(body)
            if not recipe:
                return match[0]
            result = (recipe, None)
            record = ("{ let mut steps = TargetSteps::new(c); let c = &mut steps; "
                      + body + " steps.finish() }")
        elif match["drop_offer"]:
            if field != "on_attach" or signature != "|c, me| ":
                return match[0]
            result = (f'power_options {match["drop_count"]} {match["drop_slot"]}', None)
            record = ("{ let mut c = c.power_offers(); "
                      + match["drop_offer"] + "; c.finish() }")
        elif match["offering"]:
            body = match["offering"]
            if match["offer_kind"]:
                if field not in ("on_attach", "battlecry", "activate", "sp", "spell", "hero_power"):
                    return match[0]
                count = match["offer_count"]
                times = "1/2" if match["offer_repeat"] else "1"
                if match["offer_kind"] == "spell":
                    tier = "at_most" if match["offer_cmp"] == "<=" else "exact"
                    result = (f"discover_own_spell {times} {count} {tier}", None)
                    record = "{ let mut c = c.spell_offers(); " + body + " c.finish() }"
                else:
                    if match["offer_repeat"] or match["offer_cmp"] != "==":
                        return match[0]
                    result = (f"discover_own_minion {count}", None)
                    record = "{ let mut c = c.minion_offers(); " + body + " c.finish() }"
            else:
                if field != "on_attach" or signature != "|c, me| ":
                    return match[0]
                if match["source_power_count"]:
                    if not source_power_slot:
                        return match[0]
                    result = (f'power_options_source {match["source_power_count"]}', None)
                    record = ("{ fn slot_of(c: &PowerOffers, side: usize, card: CardId) -> usize "
                              + source_power_slot + " let mut fields = c.power_offers(); "
                              "let c = &mut fields; " + body + " fields.finish() }")
                else:
                    result = (f'power_options_gold {match["power_count"]} {match["power_slot"]} '
                              f'{match["offer_gold"]}', None)
                    record = ("{ let mut c = c.power_offers(); " + body + " c.finish() }")
        elif match["set_spell_stats"]:
            if field != "tsp" or signature != "|c, me, t| ":
                return match[0]
            a, h = int(match["set_a"]), int(match["set_h"])
            if max(a, h) > 255:
                return match[0]
            result = (f"set_spell_stats {a} {h}", None)
            record = match["set_spell_stats"]
        elif match["set_target_stats"]:
            base = int(match["set_base"])
            if field != "activate" or signature != "|c, me, t| " or base > 127:
                return match[0]
            result = (f"set_target_stats {base}/{2 * base}", None)
            record = match["set_target_stats"]
        elif match["toggle_taunt"]:
            if field != "target_spell" or signature != "|c, me, t| ":
                return match[0]
            a, h = int(match["toggle_a"]), int(match["toggle_h"])
            if max(a, h) > 255:
                return match[0]
            result = (f"toggle_taunt {a} {h}", None)
            record = ("{ use crate::content::compiled::record::toggle_spell_buff as spell_buff; "
                      "c.target_edits(|c| " + match["toggle_taunt"] + ") }")
        elif match["golden_target"]:
            if field != "target_spell" or signature != "|c, _, t| ":
                return match[0]
            result = ("golden_target board", None)
            record = ("{ use crate::content::compiled::record::record_target_golden as make_golden; "
                      "c.target_edits(|c| " + match["golden_target"] + ") }")
        elif op == "c.trigger_deathrattles":
            if field != "spell" or signature != "|c, me, t| " or match["args"] != "me.side, t":
                return match[0]
            result = ("trigger_deathrattle target", None)
        elif match["taunt"]:
            if field != "tsp" or match["signature"] != "|c, me, t| ":
                return match[0]
            a, h = int(match["atk"]), int(match["hp"])
            if max(a, h) > 255:
                return match[0]
            result = (f"target_taunt {a} {h}", None)
            record = ("{ use crate::content::compiled::record::ordered_buff as spell_buff; "
                      "let mut fields = OrderedBuff::new(c); let c = &mut fields; "
                      + match["taunt"] + " fields.finish() }")
        elif op == "beetles":
            count = re.fullmatch(r"c, me\.side, ([1-9][0-9]{0,2})", match["args"])
            if not summons or signature != "|c, me| " or field != "avenge" or not count or int(count[1]) > 255:
                return match[0]
            result = ("summon_taunt " + count[1], "BEETLE")
            record = ("{ let side = me.side; let n: usize = " + count[1] + "; "
                      "let mut c = Summons::new(side); " + summons + " c.finish() }")
        elif match["card_data"]:
            if signature != "|c, me| ":
                return match[0]
            body = " ".join(match["card_data"].split())
            flip = re.fullmatch(
                r"\{ let (\w) = ([1-9][0-9]{0,2}) - c\.card_data\(me\.side, me\.card\); "
                r"c\.set_card_data\(me\.side, me\.card, \1\); \}", body)
            scale = re.fullmatch(
                r"\{ let (\w) = c\.card_data\(me\.side, me\.card\)\.max\(([1-9][0-9]{0,2})\); "
                r"c\.set_card_data\(me\.side, me\.card, \1\.saturating_mul\(([1-9][0-9]{0,2})\)\); \}", body)
            if flip and field == "end_of_turn" and int(flip[2]) <= 255:
                result = (f"card_data_flip {flip[2]}", None)
            elif scale and field == "start_of_turn" and all(int(n) <= 255 for n in scale.groups()[1:]):
                result = (f"card_data_scale {scale[2]} {scale[3]}", None)
            else:
                return match[0]
            record = "{ c.record_card_data(|c| " + match["card_data"] + ") }"
        elif match["state"]:
            result = state_row(match["state"])
            record = "{ let mut c = c.track(); " + match["state"] + " c.finish() }"
        elif op == "get_choose_one":
            times = re.fullmatch(r"c, me\.side, ([12])", match["args"])
            if field != "every_turn!" or signature != "|c, me| " or not choose_helper or not times:
                return match[0]
            result = (f"draw_choose_one {times[1]}", None)
            record = ("{ use crate::content::compiled::record::get_choose_one; "
                      + record + " }")
        elif match["copy_left"]:
            if field != "end_of_turn" or signature != "|c, me| " or not copy_left_body:
                return match[0]
            result = ("copy_left_hand 2/1", None)
            record = ("{ use crate::content::compiled::record::copy_left_most_hand_card; "
                      "let mut hand = c.copy_fields(); let c = &mut hand; "
                      "(|| " + match["copy_left"] + ")(); hand.finish() }")
        elif op in ("give_last_tavern_spell", "lockbox_or_hasten", "c.give_copy_of_hand"):
            signatures = {
                "give_last_tavern_spell": {"hero_power": "|c, me, _| ", "end_of_turn": "|c, me| "},
                "lockbox_or_hasten": {"on_attach": "|c, me| ", "start_of_turn": "|c, me| ",
                                      "battlecry": "|c, me, _| ", "deathrattle": "|c, me| "},
                "c.give_copy_of_hand": {"on_attach": "|c, me| "},
            }
            if signatures[op].get(field) != signature:
                return match[0]
            if op == "c.give_copy_of_hand":
                if match["args"] != "me.side, me.eid" or not match["semi"]:
                    return match[0]
                result = ("copy_hand source", None)
                record = ("{ let mut hand = c.copy_fields(); let c = &mut hand; "
                          + match[0][len(signature):] + "; hand.finish() }")
            else:
                args = re.fullmatch(r"c, me\.side, ([1-9][0-9]?|me\.g\(\))", match["args"])
                if not args:
                    return match[0]
                action = "last_tavern_spell" if op == "give_last_tavern_spell" else "lockbox"
                result = (f"{action} {amount(args[1])}", None)
                record = ("{ use crate::content::compiled::record::" + op + "; "
                          "let mut hand = c.copy_fields(); let c = &mut hand; "
                          + match[0][len(signature):] + "; hand.finish() }")
        elif op == "next_pool":
            if not next_power_body or field != "hero_power" or match["signature"] != "|c, me, _| ":
                return match[0]
            power = re.fullmatch(r"c, me, (" + LITERAL + r")", match["args"])
            if not power:
                return match[0]
            result = ("next_power source_slot", power[1])
            record = ("{ fn next_pool(mut c: NextPowerFields, me: Me, next: &'static str) -> Call { "
                      + next_power_body + " c.finish() } let c = c.next_power_fields(); "
                      + record + " }")
        elif op == "reduce_upgrade":
            if not discount_body or field not in ("on_attach", "start_of_turn"):
                return match[0]
            if match["signature"] != "|c, me| ":
                return match[0]
            discount = re.fullmatch(r"c, me\.side, ([1-9][0-9]{0,2})", match["args"])
            if not discount or int(discount[1]) > 255:
                return match[0]
            result = (f"discount {discount[1]}", None)
            record = ("{ fn reduce_upgrade(mut c: DiscountFields, side: usize, n: i32) -> Call { "
                      + discount_body + " c.finish() } let c = c.discount_fields(); "
                      + record + " }")
        elif op == "synthesizer":
            if (not synthesizer or field != "battlecry" or signature != "|c, me, _| "
                    or match["args"] != "c, me"):
                return match[0]
            result = ("other_tribe 1/2 1/2 dragon", None)
            record = ("{ let mut fields = c.board_fields(); let c = &mut fields; "
                      + synthesizer + " fields.finish() }")
        elif op in board_helpers:
            hook, signature, action, body = board_helpers[op]
            if field != hook or match["signature"] != signature or not body:
                return match[0]
            args = re.fullmatch(r"c, me, ([0-9]{1,3}), ([0-9]{1,3})", match["args"])
            if not args or any(int(n) > 255 for n in args.groups()):
                return match[0]
            atk, hp = args.groups()
            if action == "other_tribe":
                atk, hp = (f"{v}/{2 * int(v)}" for v in (atk, hp))
                if any(int(v) > 127 for v in args.groups()):
                    return match[0]
            recipe = f"{action} {atk} {hp}"
            if action == "other_tribe":
                recipe += " dragon"
            result = (recipe, None)
            record = ("{ let mut fields = c.board_fields(); let c = &mut fields; "
                      f"let a: i32 = {args[1]}; let h: i32 = {args[2]}; "
                      + body + " fields.finish() }")
        elif op == "naga_bonus":
            if (field != "sc_spell" or match["signature"] != "|c, me, t| "
                    or not race_body):
                return match[0]
            kw = re.fullmatch(r"c, me, t, Kw::(REBORN|WINDFURY)", match["args"])
            if not kw:
                return match[0]
            result = (f"craft_race 2/4 2/4 naga {kw[1].lower()}", None)
            record = ("{ let sc_g = c.spell_form_lookup(); "
                      "let mut fields = c.race_fields(); let c = &mut fields; "
                      f"let kw = Kw::{kw[1]}; " + race_body[1:-1].replace(
                          "sc_buff(c, ", "race_sc_buff(c, ") + " fields.finish() }")
        elif op == "discover_timewarp":
            tier = re.fullmatch(r"c, me, ([35])", match["args"])
            if not timewarp_body or not tier or field != "on_attach" or match["signature"] != "|c, me| ":
                return match[0]
            result = ("discover_timewarp " + {"3": "minor", "5": "major"}[tier[1]], None)
            record = ("{ use crate::content::compiled::record::discover_timewarp; "
                      + record + " }")
        elif op == "eclipse_offer":
            kind = re.fullmatch(r"c, me, CardKind::Trinket(Lesser|Greater)", match["args"])
            allowed = {"on_attach": "|c, me| ", "spell": "|c, me, _| "}
            if not eclipse_body or not kind or allowed.get(field) != signature:
                return match[0]
            result = ("offer_eclipse " + kind[1].lower(), None)
            record = ("{ use crate::content::compiled::record::eclipse_offer; " + record + " }")
        elif op == "discover_spells":
            if not spell_helper or " ".join(spell_helper["body"].split()) != spell_template:
                return match[0]
            times = re.fullmatch(r"c, me, ([1-9][0-9]?)", match["args"])
            if not times:
                return match[0]
            result = (f"discover_spells {times[1]}", None)
            record = ("{ let mut c = c.spell_offers(); let n: usize = " + times[1] + "; "
                      + spell_helper["body"] + " c.finish() }")
        elif op == "tavern_this_game":
            signatures = {"battlecry": "|c, me, _| ", "deathrattle": "|c, me| "}
            if signatures.get(field) != match["signature"]:
                return match[0]
            if not tavern_body:
                return match[0]
            fields = match["args"].split(", ")
            if len(fields) != 4 or fields[:2] != ["c", "me.side"]:
                return match[0]
            stats = [amount(expr) for expr in fields[2:]]
            if any(value is None or any(int(n) > 255 for n in value.split("/")) for value in stats):
                return match[0]
            result = ("tavern_bonus " + " ".join(stats), None)
            record = ("{ use crate::content::compiled::record::tavern_this_game; " + record + " }")
        elif op in wrappers and match["args"] == "c, me":
            result = ("random 1/2", "&" + wrappers[op][3])
            record = wrappers[op][2]
        else:
            result = convert(op, match["args"])
        if not result:
            return match[0]
        recipe, key = result
        targeted = match["arg"] == ", t"
        action = recipe.split()[0]
        if action == "spellcraft":
            if field != "sc_spell" or match["signature"] != "|c, me, t| ":
                return match[0]
            # Only replace the lookup environment. The old arithmetic, keyword
            # expression and helper call are compiled a second time unchanged.
            record = "{ let sc_g = c.spell_form_lookup(); " + record + " }"
        if action in ("board_counter_add", "any_counter_add", "tick_give"):
            record = ("{ use crate::content::compiled::record::counter_give as give_n; "
                      "let mut fields = c.counters(); let c = &mut fields; "
                      + match["state"] + " fields.finish() }")
        if action in ("power_counter_add", "power_counter_set", "power_counter_target",
                      "power_memory_clear"):
            if not match["signature"].startswith("|c, me") or targeted != (action == "power_counter_target"):
                return match[0]
            record = ("{ let mut fields = c.power_fields(); let c = &mut fields; "
                      + match["state"] + " fields.finish() }")
        if signature.startswith("|c, _,") and action not in ("direct", "shield_target", "target_sequence", "golden_target"):
            return match[0]
        if action == "direct" and field not in ("activate", "spell"):
            return match[0]
        if field == "activate" and ("TargetSpec::FriendlyOther" in prefix) != targeted:
            return match[0]
        targeted_action = action in ("target", "target_taunt", "target_sequence", "direct", "shield_target", "spellcraft", "tier_craft", "craft_race", "power_counter_target",
                                  "set_spell_stats", "set_target_stats", "toggle_taunt", "golden_target", "trigger_deathrattle")
        targeted_action |= action == "consume" and recipe.split()[-1].startswith("chosen")
        if targeted != targeted_action:
            raise ValueError("Unexpected target binding")
        slot = first + len(rows)
        if op in ("c.give_temp_spell", "c.add_turn_data", "c.offer_hero_powers") and not match["semi"]:
            return match[0]
        if key and not key.startswith("&"):
            key = f"&[{key}]"
        binding = f"Some({key})" if key else "None"
        rows.append(f'    ("{recipe}", {binding}),')
        target = "t" if targeted else "0"
        replacement = f"crate::content::compiled::fire(c, me, {target}, {slot})"
        # Normalize only the probe's calling convention. Keep the original
        # expression verbatim and in scope for constants local to this module.
        sig = "|c, me, t|" if targeted else "|c, me, _|"
        original = bare_call if bare else f"{stat_bare}(c, me)" if stat_bare else match[0][len(signature):]
        probes.append(f"    ({sig} {original}, {sig} {replacement}),")
        # Compile the unconverted expression a second time against a recorder.
        # Its return value is the old primitive, independent of the v1 parser.
        recordings.append(f"    {sig} {record},")
        sites.append((field, recipe))
        return signature.replace("|c, _,", "|c, me,") + replacement

    # Reuse the existing patterns when a different start-of-combat block
    # matches their own complete callback shape.
    def rewrite_callback(match):
        if not match["combat_buff"]:
            return replace(match)
        if masked[match.start()] != "|":
            return match[0]
        body = match["combat_body"]
        recipe = combat_buff_recipe(body)
        if recipe is None:
            previous = CALL.match(source, match.start())
            return replace(previous) if previous and previous.end() == match.end() else match[0]
        slot = first + len(rows)
        call = f"crate::content::compiled::fire(c, me, 0, {slot})"
        rows.append(f'    ("{recipe}", None),')
        sites.append(("start_of_combat", recipe))
        probes.append(f"    (|c, me, _| {body}, |c, me, _| {call}),")
        recordings.append("    |c, me, _| { let mut fields = c.combat_fields(); "
                          "let c = &mut fields; " + body + " fields.finish() },")
        return "|c, me| " + call

    rewritten = CALLBACK.sub(rewrite_callback, source)

    def annotate(text, name, annotation):
        code = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
        pos, = (m.start() for m in re.finditer(r"^fn " + name + r"\(", code, re.M))
        return text[:pos] + annotation + text[pos:]

    if any(recipe.startswith("draw_choose_one ") for _, recipe in sites):
        rewritten = annotate(rewritten, "get_choose_one", "pub(super) ")
    if any(recipe.startswith("offer_eclipse ") for _, recipe in sites):
        rewritten = annotate(rewritten, "eclipse_offer", "pub(super) ")
    if any(recipe.startswith("power_options_source ") for _, recipe in sites):
        rewritten = annotate(rewritten, "slot_of", "pub(super) ")
    if any(recipe.startswith("draw_minion 1/2 6 ") for _, recipe in sites) and tier_six:
        # Only the historical probes still call the helper.
        rewritten = annotate(rewritten, "tier6", '#[cfg(feature = "rule-checks")]\n')
    if dune and ("battlecry", "shop_stats 1/2 1/2 elemental") in sites:
        rewritten = annotate(rewritten, "dune_dweller", '#[cfg(feature = "rule-checks")]\n')
    for name, helper in (("get_spells", get_spells), ("one_cost_spells", one_cost_spells)):
        mentions = re.compile(r"\b" + name + r"\b")
        if helper and len(mentions.findall(masked)) > 1:
            live = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), rewritten)
            if len(mentions.findall(live)) == 1:
                rewritten = annotate(rewritten, name, '#[cfg(feature = "rule-checks")]\n')
    if any(recipe.startswith("consume ") for _, recipe in sites):
        live = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), rewritten)
        for name, body in (("consume_n", repeated_consume), ("demons_consume", demon_consume)):
            if body and len(re.findall(r"\b" + name + r"\(", live)) == 1:
                rewritten = annotate(rewritten, name, '#[cfg(feature = "rule-checks")]\n')
    for helper in stat_helpers:
        # Retain the original helper when any other production use remains.
        if len(re.findall(r"\b" + helper + r"\b", rewritten)) == 1:
            rewritten = annotate(rewritten, helper, '#[cfg(feature = "rule-checks")]\n')
    if rows:
        rewritten += "\npub(super) const RULE_ROWS: &[crate::content::compiled::Row] = &[\n"
        rewritten += "\n".join(rows) + "\n];\n"
        rewritten += '\n#[cfg(feature = "rule-checks")]\n'
        rewritten += "pub(super) const RULE_PROBES: &[(crate::script::FxT, crate::script::FxT)] = &[\n"
        rewritten += "\n".join(probes) + "\n];\n"
        rewritten += '\n#[cfg(feature = "rule-checks")]\n'
        rewritten += "pub(super) const RULE_RECORDINGS: &[crate::content::compiled::record::Probe] = {\n"
        rewritten += "    #[allow(unused_imports)] use crate::content::compiled::record::*;\n    &[\n"
        rewritten += "\n".join(recordings) + "\n    ]\n};\n"
    return rewritten, sites


def link_previews(source, sites, previews):
    """Only couple adjacent displays whose old values agree with the effect."""
    def replace(m):
        slot = int(m["slot"])
        if sites[slot][1].startswith(("set_spell_stats ", "toggle_taunt ")):
            return m[0]
        op, atk, hp = sites[slot][1].split()
        both = f"shown_spell_stats(c, sh, {atk}, {hp})"
        attack = f"vec![c.spell_extra(sh.side).0.saturating_add({atk})]"
        health = f"vec![c.spell_extra(sh.side).1.saturating_add({hp})]"
        if op not in ("target", "target_taunt") or not (
                m["old"] == both or (hp == "0" and m["old"] == attack) or (atk == "0" and m["old"] == health)):
            raise ValueError(f"Unexpected spell preview for rule {slot}")
        previews.append(f'({m["key"]}, |c, sh| {m["old"]}),')
        mode = "Attack" if m["old"] == attack else "Health" if m["old"] == health else "Both"
        return f'{m["start"]}crate::content::compiled::shown(c, sh, {slot}, crate::content::compiled::Preview::{mode}){m["end"]}'

    return PREVIEW.sub(replace, source)


# Review positions address complete trees in the pinned pass, never card IDs.
# Refuse shifts in that sequence. A callback with no observable positive in
# the old fixture remains native until it has a better test. Pin generated
# ports too, since a bare function name does not identify its implementation.
BASE_FLOW_COUNT = 737
LATE_FLOW_COUNT = 183
FLOW_COUNT = BASE_FLOW_COUNT + LATE_FLOW_COUNT + 1
FLOW_MANIFEST = "1245f7da1c7834724f56876191bd8df0411a4a7e013d1efe6bc2d1a730b77f5e"
FLOW_DEFERRED = frozenset((
    321, 322, 323, 324,
))
EXPECTED["flow"] = FLOW_COUNT
EXPECTED["resolution"] = 7

# Ordered by variant name so the importer and provider use the same route key.
EVENT_VARIANTS = (
    "AttackDone",
    "Attacks",
    "BattlecryTriggered",
    "Bought",
    "CardAdded",
    "CardPlayed",
    "Consumed",
    "Damaged",
    "DeathrattleTriggered",
    "Died",
    "Discarded",
    "Discovered",
    "GemPlayed",
    "GoldSpent",
    "HeroDamaged",
    "Killed",
    "Magnetized",
    "Played",
    "Reborn",
    "Refreshed",
    "ShieldLost",
    "Sold",
    "SpellCast",
    "Summoned",
    "Upgraded",
)
EVENT_KEYS = {name: key for key, name in enumerate(EVENT_VARIANTS, 1)}

TOKEN = re.compile(
    r'\s+|//[^\n]*|/\*|(?:br|r)(?P<hash>#{0,255})"|'
    r'''(?:b|c)?"(?:\\.|[^"\\])*"|b?'(?:\\.|[^'\\\n])'|'''
    r'[a-zA-Z_][a-zA-Z_0-9]*|::|&&|\|\||\S',
    re.S,
)
BLOCK_COMMENT = re.compile(r"/\*|\*/")
OPEN = {"(": ")", "{": "}", "[": "]"}
CLOSE = frozenset(OPEN.values())
RETURN = (["return"], ["return", ";"], ["return", "(", ")", ";"])


def lex(source):
    """Return literal-safe tokens and balanced delimiter ranges or raise ValueError."""
    tokens, pairs, stack = [], {}, []
    end = 0
    while m := TOKEN.search(source, end):
        end = m.end()
        token = m[0]
        if token.isspace() or token.startswith("//"):
            continue
        if token == "/*":
            depth = 1
            while depth:
                comment = BLOCK_COMMENT.search(source, end)
                if comment is None:
                    raise ValueError("unterminated comment")
                end = comment.end()
                depth += 1 if comment[0] == "/*" else -1
            continue
        if m["hash"] is not None:
            delimiter = '"' + m["hash"]
            stop = source.find(delimiter, end)
            if stop < 0:
                raise ValueError("unterminated raw literal")
            end = stop + len(delimiter)
            token = "<literal>"
        if token == '"':
            raise ValueError("unterminated string")
        if token in OPEN:
            stack.append((len(tokens), OPEN[token]))
        elif token in CLOSE:
            if not stack or stack[-1][1] != token:
                raise ValueError("unbalanced delimiters")
            pairs[stack.pop()[0]] = len(tokens)
        tokens.append(token)
    if stack:
        raise ValueError("unbalanced delimiters")
    return tokens, pairs


def event_pattern(tokens, pairs, start):
    if tokens[start:start + 1] == ["&"]:
        start += 1
    if tokens[start:start + 2] != ["Event", "::"]:
        return 0, start
    if tokens[start + 3:start + 4] != ["{"]:
        return 0, start
    stop = pairs[start + 3] + 1
    if "|" in tokens[start:stop] or "||" in tokens[start:stop]:
        return 0, stop
    return EVENT_KEYS.get(tokens[start + 2], 0), stop


def match_test(tokens, pairs, start):
    if tokens[start:start + 5] != ["matches", "!", "(", "e", ","]:
        return 0, start
    stop = pairs[start + 2]
    key, tail = event_pattern(tokens, pairs, start + 5)
    if key and (tail == stop or tokens[tail:tail + 1] == ["if"]):
        if "||" not in tokens[tail:stop] and "|" not in tokens[tail:stop]:
            return key, stop + 1
    return 0, start


def only_body(tokens, pairs, start, end):
    if tokens[start:start + 1] != ["{"]:
        return False
    tail = pairs[start] + 1
    return tail == end or tokens[tail:end] == [";"]


def guarded_body(tokens, pairs, start, end):
    """Allow conjunctive guard tails and the sole body of a positive if."""
    if tokens[start:start + 1] != ["&&"]:
        return only_body(tokens, pairs, start, end)
    body = start + 1
    while body < end and tokens[body] not in {"{", ";"}:
        body = pairs.get(body, body) + 1
    return (
        body > start + 1
        and "||" not in tokens[start:body]
        and only_body(tokens, pairs, body, end)
    )


def event_filter(expr: str) -> int:
    """Get an event route or zero. The callback argument must be named e."""
    try:
        tokens, pairs = lex(expr)
    except ValueError:
        return 0
    start, end = 0, len(tokens)
    while tokens[start:start + 1] == ["{"] and pairs[start] == end - 1:
        start += 1
        end -= 1
    if tokens[start:start + 1] == ["let"]:
        key, tail = event_pattern(tokens, pairs, start + 1)
        if key and tokens[tail:tail + 4] == ["=", "e", "else", "{"]:
            stop = pairs[tail + 3]
            if tokens[tail + 4:stop] in RETURN and tokens[stop + 1:stop + 2] == [";"]:
                return key
        return 0
    if tokens[start:start + 2] == ["if", "let"]:
        key, tail = event_pattern(tokens, pairs, start + 2)
        if key and tokens[tail:tail + 2] == ["=", "e"] and guarded_body(tokens, pairs, tail + 2, end):
            return key
        return 0
    if tokens[start:start + 2] == ["if", "!"]:
        key, tail = match_test(tokens, pairs, start + 2)
        if key and tokens[tail:tail + 1] == ["{"]:
            stop = pairs[tail]
            if tokens[tail + 1:stop] in RETURN:
                return key
        return 0
    if tokens[start:start + 1] == ["if"]:
        key, tail = match_test(tokens, pairs, start + 1)
        return key if key and guarded_body(tokens, pairs, tail, end) else 0
    key, tail = match_test(tokens, pairs, start)
    return key if tail == end else 0


def rust_keys() -> str:
    """Generate an exhaustive key extractor for the provider's Event enum."""
    return "\n".join([
        "fn event_key(e: &crate::event::Event) -> u8 {",
        "    match e {",
        *(f"        crate::event::Event::{name} {{ .. }} => {key}," for name, key in EVENT_KEYS.items()),
        "    }",
        "}",
    ])


# The second pass only sees callbacks left intact by the primitive importer.
# Compile full control trees. Each leaf is a typed provider port. Locals live
# only in the subtree of their binding, including borrowed or mutable values.
FLOW_HOOKS = {
    "battlecry", "deathrattle", "start_of_combat", "rally", "avenge",
    "on_sell", "hand_start_of_combat", "start_of_turn", "end_of_turn",
    "activate", "persistent_event", "on_fill_shop", "on_event", "on_attach",
    "spell", "hero_power", "followup", "after_attack", "on_stats",
}
FLOW_EVENTS = {"on_event", "persistent_event"}
FLOW_TARGETED = {"battlecry", "rally", "activate", "spell", "hero_power", "followup"}
FLOW_HELPERS = {"tsp": "spell", "sp": "spell", "sc_spell": "spell",
                "plain": "spell", "target_spell": "spell", "friendly_spell": "spell",
                "active": "hero_power", "each_turn": "start_of_turn",
                "soc": "start_of_combat", "next_combat": "start_of_combat",
                "quest": "on_event", "counted": "on_event",
                "refresh_effect": "persistent_event", "every_turn!": "every_turn!"}
FLOW_SITE = re.compile(
    r"\b(?:(?P<field>\w+):\s*Some\(\s*(?:\([^,\n]*?,\s*[^,\n]*?,\s*)?"
    r"|(?P<helper>" + "|".join(map(re.escape, FLOW_HELPERS)) + r")"
    r"\(\s*(?:(?:ev::\w+(?:\s*\|\s*ev::\w+)*|[^,|\n]{1,65}),\s*)?)"
    r"(?:(?P<signature>\|c,\s*(?P<actor>me|_me|_)(?:,\s*(?P<arg>[a-z_]+))?\|)\s*"
    r"(?:(?P<brace>\{)|(?P<call>\w+\())|(?P<named>\w+)(?=\s*,?\s*\)))")


class NotProgram(Exception):
    """The whole body stays on its original path."""


def close_at(text, left):
    # Strings and comments were already blanked out.
    pairs = {"(": ")", "{": "}", "[": "]"}
    pending = [pairs[text[left]]]
    for i in range(left + 1, len(text)):
        ch = text[i]
        if ch in pairs:
            pending.append(pairs[ch])
        elif ch in ")}]":
            if not pending or pending.pop() != ch:
                raise NotProgram
            if not pending:
                return i
    raise NotProgram


def top(text, seek):
    i = 0
    while i < len(text):
        if text.startswith(seek, i):
            return i
        if text[i] in "([{":
            i = close_at(text, i)
        i += 1
    return len(text)


def conditions(cond, body):
    parts = []
    while cond:
        end = top(cond, "&&")
        parts.append(cond[:end].strip())
        cond = cond[end + 2:].strip()
    if len(parts) > 1 and any(top(p, "||") < len(p) for p in parts):
        raise NotProgram
    for term in reversed(parts):
        if term.startswith("let "):
            body = [("with", normalize_binding(term[4:]), body)]
        elif re.fullmatch(r"![a-zA-Z_]\w*(?:\.[a-zA-Z_]\w*)*", term):
            body = [("unless", term[1:], body)]
        else:
            body = [("if", term, body)]
    return body


def normalize_binding(value):
    if " = " in value:
        return value
    if match := re.fullmatch(r"((?:Some\([a-zA-Z_]\w*\)|(?:mut )?[a-zA-Z_]\w*))\s*=(?!=)\s*(.+)", value):
        return " = ".join(match.groups())
    return value


def selected_input(value):
    """A conditional binding with two expression inputs and one continuation."""
    pat, expr = value.split(" = ", 1)
    wrap = expr.startswith("cid(if ") and expr.endswith(")")
    if wrap:
        expr = expr[4:-1]
    if not expr.startswith("if "):
        return None
    pos = top(expr, "{")
    if pos == len(expr) or re.search(r"\blet\b", expr[:pos]):
        raise NotProgram
    end = close_at(expr, pos)
    rest = expr[end+1:].strip()
    if not rest.startswith("else "):
        raise NotProgram
    rest = rest[5:].strip()
    if not rest.startswith("{") or close_at(rest, 0) != len(rest) - 1:
        raise NotProgram
    a, b = expr[pos+1:end].strip(), rest[1:-1].strip()
    if not a or not b or re.search(r"[;{}]|\blet\b", a + " " + b):
        raise NotProgram
    if wrap:
        a, b = f"cid({a})", f"cid({b})"
    return pat, expr[3:pos].strip(), a, b


def match_parts(code):
    if not code.startswith("match "):
        raise NotProgram
    opening = top(code, "{")
    if opening == len(code):
        raise NotProgram
    end = close_at(code, opening)
    scrutinee = code[6:opening].strip()
    rest = code[opening + 1:end].strip()
    arms = []
    while rest:
        arrow = top(rest, "=>")
        if arrow == len(rest):
            raise NotProgram
        pattern = rest[:arrow].strip()
        rest = rest[arrow + 2:].lstrip()
        block = rest.startswith("{")
        stop = close_at(rest, 0) + 1 if block else top(rest, ",")
        arm = rest[1:stop - 1] if block else rest[:stop]
        if not pattern or (not block and not arm.strip()):
            raise NotProgram
        arms.append((pattern, arm.strip()))
        rest = rest[stop:].lstrip().removeprefix(",").lstrip()
    if not scrutinee or len(arms) < 2:
        raise NotProgram
    return scrutinee, arms, code[end + 1:].strip()


def statements(code, *, matches=False, in_loop=False, loops=False):
    nodes = []
    code = code.strip()
    while code:
        if matches and code.startswith("match "):
            value, arms, code = match_parts(code)
            nodes.append(("switch", value, [
                (pattern, statements(arm, matches=True, in_loop=in_loop, loops=loops)) for pattern, arm in arms
            ]))
            code = code.removeprefix(";").lstrip()
            continue
        if code.startswith(("if ", "for ")) or (loops and code.startswith("while ")):
            pos = 0
            # An enum destructuring pattern can precede the actual body.
            while True:
                pos += top(code[pos:], "{")
                if pos == len(code):
                    raise NotProgram
                end = close_at(code, pos)
                if re.match(r"\s*=(?!=)", code[end+1:]) and re.match(r"if let ", code):
                    pos = end + 1
                    continue
                break
            header = code[:pos].strip()
            body = statements(code[pos+1:end], matches=matches, loops=loops,
                              in_loop=in_loop or header.startswith(("for ", "while ")))
            if not body:
                raise NotProgram
            if header.startswith("if "):
                rest = code[end+1:].lstrip()
                if rest.startswith("else"):
                    other = rest[4:].lstrip()
                    # Bindings in if-let and chained else-if require different
                    # lifetimes. Leave those entire callbacks on their old path.
                    if not other.startswith("{") or re.search(r"\blet\b", header):
                        raise NotProgram
                    stop = close_at(other, 0)
                    alternate = statements(other[1:stop], matches=matches, in_loop=in_loop, loops=loops)
                    if not alternate:
                        raise NotProgram
                    nodes.append(("choice", header[3:], (body, alternate)))
                    code = other[stop+1:].strip().lstrip(";").strip()
                    continue
                nodes.extend(conditions(header[3:], body))
            elif header.startswith("while "):
                nodes.append(("while", header[6:], body))
            else:
                target, sep, source = header[4:].partition(" in ")
                if not sep:
                    raise NotProgram
                repeat = {"0..me.g()": "grade", "0..1": "once", "0..2": "twice"}
                if target == "_" and source in repeat:
                    nodes.append((repeat[source], "", body))
                else:
                    nodes.append(("each", header[4:], body))
            code = code[end+1:].strip().lstrip(";").strip()
            if code.startswith("else"):
                raise NotProgram
            continue
        end = top(code, ";")
        line, code = code[:end].strip(), code[end+1:].strip()
        if not line:
            continue
        if line.startswith("let "):
            value = line[4:]
            attempt = re.fullmatch(
                r"(.+?)\s+else\s*\{\s*(return|break|continue)\s*;?\s*\}", value, re.S
            )
            if attempt:
                action, value = attempt[2], attempt[1]
                if action != "return" and not in_loop:
                    raise NotProgram
                kind = {"return": "require", "break": "requirebreak", "continue": "requirecontinue"}[action]
            else:
                kind = "read"
            value = normalize_binding(value)
            tail = statements(code, matches=matches, in_loop=in_loop, loops=loops)
            if not tail or " = " not in value:
                raise NotProgram
            if matches and kind == "read":
                pattern, expr = value.split(" = ", 1)
                if expr.startswith("match "):
                    scrutinee, arms, remainder = match_parts(expr)
                    if remainder or any(not arm for _, arm in arms):
                        raise NotProgram
                    nodes.append(("matchval", (pattern, scrutinee, arms), tail))
                    break
            selected = selected_input(value) if kind == "read" else None
            nodes.append(("select", selected, tail) if selected else (kind, value, tail))
            break
        if line == "return":
            nodes.append(("stop", "", []))
            break
        if loops and line == "break" and in_loop:
            nodes.append(("break", "", []))
            break
        if not re.match(r"[a-zA-Z_]\w*", line) and not (
            loops and re.fullmatch(r"\*\w+ = .+", line)
        ):
            raise NotProgram
        if re.search(r"\b(?:buff\w*|spell_buff|give_kw|set_stats)\(", line):
            kind = "buff"
        elif re.search(r"\b(?:give\w*|add_to_hand|gold_next_turn|gain_gold)\(",line):
            kind = "give"
        elif "summon" in line:
            kind = "summon"
        elif re.search(r"(?:[^!=<>]=[^=>]|\.set_\w+\()", line):
            kind = "set"
        else:
            kind = "call"
        nodes.append((kind, line, []))
    return nodes


class FlowEmitter:
    def __init__(self):
        self.ops = []
        self.numbers = []
        self.effects = 0

    def bind(self, expr):
        # Rule amounts are u8. Never treat a tuple index, an item ID or a
        # pattern as an amount. Dynamic reads remain in their original port.
        if ";" in expr or re.search(r"\b(?:return|break|continue|loop|while|for|unsafe|match|async)\b", expr):
            raise NotProgram
        if re.search(r"\bif\b", expr) and "matches!(" not in expr:
            raise NotProgram
        expr = re.sub(r"\bme\.g\(\)", "__plan.grade()", expr)
        expr = re.sub(r"\bme\.golden\b", "__plan.golden()", expr)

        def amount(m):
            if int(m[1]) > 255:
                raise NotProgram
            idx = len(self.numbers)
            self.numbers.append(m[1])
            return f", __plan.value({idx}).into()"
        if re.match(r"^(?:\w+::)*(?:c\.)?[a-z][a-z_0-9]*\(", expr) and "|" not in expr:
            expr = re.sub(r",\s*([0-9]+)(?=\s*[,)])", amount, expr)
        return expr

    def block(self, nodes, scope):
        arms = []
        for op, raw, children in nodes:
            port = len(self.ops)
            self.ops.append(op)
            if op in ("switch", "matchval"):
                stmt = self.emit_match(op, raw, children)
                self.ops[port] += str(len(self.ops) - port - 1)
                arms.append("if let Some(__op) = __steps.next() { assert_eq!(__op.port(), "
                            + str(port) + "); " + stmt + " }")
                continue
            arg = None if op == "select" else self.bind(raw)
            if op == "select":
                pat, test, yes, no = raw
                cond, a, b = map(self.bind, (test, yes, no))
                sub = self.block(children, "__child")
                self.ops[port] += str(len(self.ops) - port - 1)
                stmt = (f"let (__selected, __child) = __op.select({cond}, || {a}, || {b}); "
                        f"let {pat} = __selected; " + sub)
            elif op == "choice":
                alternatives = []
                for tag, variant, nodes_in_arm in zip(("if", "unless"), ("Then", "Else"), children):
                    marker = len(self.ops)
                    self.ops.append(tag)
                    sub = self.block(nodes_in_arm, "__child")
                    self.ops[marker] += str(len(self.ops) - marker - 1)
                    alternatives.append("tavern_core::rule::Branch::" + variant + "(__child) => " + sub)
                self.ops[port] += str(len(self.ops) - port - 1)
                stmt = "match __op.choose(" + arg + ") { " + ", ".join(alternatives) + " }"
            elif children:
                sub = self.block(children, "__child")
                self.ops[port] += str(len(self.ops) - port - 1)
                if op == "read":
                    stmt = "let " + arg + "; let __child = __op.body(); " + sub
                elif op == "require":
                    # Preserve the Rust let-else temporary lifetime. A match
                    # would keep the scrutinee alive for the whole subtree.
                    stmt = ("let " + arg + " else { if __op.required() { return; } "
                            + 'unreachable!("expected required binding"); }; '
                            + "let __child = __op.body(); " + sub)
                elif op in ("requirebreak", "requirecontinue"):
                    stmt = (
                        "let " + arg + " else { "
                        + "match __op.loop_exit() { "
                        + "tavern_core::rule::LoopExit::Break => break, "
                        + "tavern_core::rule::LoopExit::Continue => continue, "
                        + "} }; let __child = __op.body(); " + sub
                    )
                elif op == "with":
                    if " = " not in arg:
                        raise NotProgram
                    pat, value = arg.split(" = ", 1)
                    single = re.fullmatch(r"Some\((.+)\)", pat)
                    binding = r"(\w+|\(\w+, \w+\))"
                    pair = re.fullmatch(r"\(Some\(" + binding + r"\), Some\(" + binding + r"\)\)", pat)
                    if single:
                        stmt = ("if let Some((" + single[1] + ", __child)) = __op.first("
                                + value + ") { " + sub + " }")
                    elif pair:
                        stmt = ("if let Some(((" + pair[1] + ", " + pair[2]
                                + "), __child)) = __op.pair(" + value + ") { " + sub + " }")
                    else:
                        # Destructure provider-specific event and item enums
                        # without allocating or cloning the borrowed fields.
                        stmt = ("match " + value + " { " + pat + " => { let __child = __op.body(); "
                                + sub + " }, _ => {} }")
                elif op == "each":
                    pat, value = arg.split(" in ", 1)
                    stmt = "for (" + pat + ", __child) in __op.each(" + value + ") { " + sub + " }"
                elif op == "while":
                    stmt = "while let Some(__child) = __op.while_step(" + arg + ") { " + sub + " }"
                elif op in ("grade", "twice", "once"):
                    stmt = "for __child in __op.repeat() { " + sub + " }"
                else:
                    stmt = "let __child = __op.branch(" + arg + "); " + sub
            elif op == "stop":
                stmt = "return;"
            elif op == "break":
                stmt = ("match __op.loop_exit() { tavern_core::rule::LoopExit::Break => break, "
                        + "tavern_core::rule::LoopExit::Continue => continue, }")
            else:
                self.effects += 1
                stmt = arg + ";"
            kind = {"read": "Read", "each": "Each", "buff": "Buff", "give": "Grant",
                    "summon": "Summon", "set": "State", "call": "Effect", "stop": "Stop"}.get(op)
            guard = ("assert_eq!(__op.operation(), tavern_core::rule::Operation::" + kind + "); "
                     if kind else "")
            arms.append("if let Some(__op) = __steps.next() { assert_eq!(__op.port(), "
                        + str(port) + "); " + guard + stmt + " }")
        # Unroll the finite sibling list. A consumed binding must never be
        # borrowed again by the next iteration of a synthetic Rust loop.
        return "{ let mut __steps = " + scope + "; " + " ".join(arms) + " }"

    def emit_match(self, op, raw, children):
        is_value = op == "matchval"
        if is_value:
            binding, value, alternatives = raw
        else:
            value, alternatives = raw, children
        value = self.bind(value)
        branches = []
        for index, (pattern, arm) in enumerate(alternatives):
            marker = len(self.ops)
            self.ops.append("case")
            guard = top(pattern, " if ")
            if guard < len(pattern):
                pattern = pattern[:guard] + " if " + self.bind(pattern[guard + 4:])
            selector = f"__op.match_arm({index})"
            if is_value and arm not in ("return", "return;"):
                body = f"__op.match_value({index}, || {{ {self.bind(arm)} }})"
            elif is_value:
                self.ops[marker] = "case1"
                self.ops.append("stop")
                body = f"{{ __op.match_stop({index}); return; }}"
            else:
                body = self.block(arm, selector) if arm else f"{{ let _ = {selector}; }}"
                child_span = len(self.ops) - marker - 1
                if child_span:
                    self.ops[marker] += str(child_span)
            branches.append(f"{pattern} => {body}")
        dispatch = "match " + value + " { " + ", ".join(branches) + " }"
        if not is_value:
            return dispatch + ";"
        marker = len(self.ops)
        self.ops.append("resume")
        tail = self.block(children, "__op.match_resume()")
        self.ops[marker] += str(len(self.ops) - marker - 1)
        return f"let {binding} = {dispatch}; " + tail

    def sequence(self, nodes):
        kinds = {"buff": "Buff", "give": "Grant", "summon": "Summon",
                 "set": "State", "call": "Effect"}
        arms = []
        for index, (op, raw, children) in enumerate(nodes):
            if children or op not in kinds or "|" in raw:
                raise NotProgram
            self.ops.append(op)
            self.effects += 1
            expr = self.bind(raw)
            arms.append(f"({index}, tavern_core::rule::Operation::{kinds[op]}) => {{ {expr}; }}, ")
        if not self.numbers or all(op == "call" for op in self.ops):
            raise NotProgram
        return ("for __op in __plan.sequence(__event_key) { "
                "match (__op.port(), __op.operation()) { " + "".join(arms)
                + '_ => unreachable!("unexpected effect port"), } }')

    def value_decision(self):
        return False

    def emit(self, body, event, *, matches=False, loops=False):
        # Only simple provider keys can occur in expression ports. Hide
        # them before tokenizing so punctuation, grade rewrites and amount
        # extraction never see text from a literal. Restore in Rust alone.
        if any(x in body for x in ("/*", "compiled::", "__", "give_random_spellcraft")):
            raise NotProgram
        literals = {}

        def hide(match):
            token = match[0]
            if token.startswith("//"):
                return " "
            if not re.fullmatch(LITERAL, token):
                raise NotProgram
            marker = f"__literal_{len(literals)}__"
            literals[marker] = token
            return marker

        plain = " ".join(TRIVIA.sub(hide, body).split())
        if '"' in plain:
            raise NotProgram
        if not plain or len(plain) > 1100:
            raise NotProgram
        nodes = statements(plain, matches=matches, loops=loops)
        sequential = len(nodes) >= 2 and all(not children for _, _, children in nodes)
        code = self.sequence(nodes) if sequential else self.block(nodes, "__plan.start(__event_key)")
        if not self.effects or not 2 <= len(self.ops) <= 15 or len(self.numbers) > 8:
            raise NotProgram
        # A binding followed by a call is not a flow migration by itself.
        if not sequential and not self.value_decision() and not any(re.match(r"(?:if|unless|require(?:break|continue)?|with|grade|each|once|twice|choice|select|switch|matchval|while)\d", op)
                   for op in self.ops):
            raise NotProgram
        gate = event_filter("{ " + plain + " }") if event else 0
        recipe = f"flow {gate} " + "_".join(self.ops)
        if self.numbers:
            recipe += " " + "_".join(self.numbers)
        for marker, literal in literals.items():
            if code.count(marker) != 1:
                raise NotProgram
            code = code.replace(marker, literal)
        return recipe, code


# Resolve only local, unambiguous free functions. A delegated call may be
# expanded when it occupies the entire callback, has no captures and takes
# only the incoming context and simple by-value parameters. Preserve all
# arguments before the first provider write.
FLOW_FN = re.compile(
    r"^(?:(?:pub|pub\((?:super|crate)\))\s+)?fn\s+(\w+)\s*\("
    r"c:\s*&mut Ctx,\s*([^()]*)\)\s*\{", re.M)
FLOW_ARG = re.compile(
    r"(\w+):\s*(Me|Side|CardId|EntityId|Races|i32|u8|u32|usize|bool|&Event|crate::cards::CardKind)")
FLOW_VALUE = re.compile(
    r"me(?:\.side|\.eid|\.card|\.g\(\)|\.golden)?|true|false|[0-9]+|Races::[A-Z_]+|[et]"
    r"|crate::cards::CardKind::Trinket(?:Lesser|Greater)")


def local_flows(text, masked):
    functions = {}
    for fn in FLOW_FN.finditer(masked):
        name = fn[1]
        args = [FLOW_ARG.fullmatch(x.strip()) for x in fn[2].strip().rstrip(",").split(",")]
        if name in functions or not all(args):
            functions[name] = None
            continue
        end = close_at(masked, fn.end() - 1)
        functions[name] = ([arg.groups() for arg in args], text[fn.end():end])
    return functions


def call_body(functions, expr, arg):
    call = re.fullmatch(r"(\w+)\(\s*c,\s*([^;{}]+?)\s*,?\s*\)\s*;?", expr.strip(), re.S)
    if not call or not (definition := functions.get(call[1])):
        raise NotProgram
    params, body = definition
    passed = [a.strip() for a in call[2].split(",")]
    if len(params) != len(passed) or not all(FLOW_VALUE.fullmatch(a) for a in passed):
        raise NotProgram
    bindings = []
    for (name, ty), source in zip(params, passed):
        if source in ("e", "t") and source != arg:
            raise NotProgram
        if source == name and name in ("me", arg):
            continue
        if name in ("me", "c", "e", "t") or source in ("e", "me"):
            raise NotProgram
        bindings.append(f"let {name}: {ty} = {source}; ")
    return "".join(bindings) + body


def counter_program(body):
    """Lower a whole gold-counter callback to a routed flow."""
    if "__" in body:
        raise NotProgram
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), body)
    call = re.match(
        r"\s*gold_counter\(\s*c,\s*me,\s*e,\s*([1-9][0-9]{0,2}),\s*"
        r"(\|c,\s*me\|)\s*", masked
    )
    if not call or int(call[1]) > 255:
        raise NotProgram
    outer_end = close_at(masked, masked.index("(", call.start()))
    leaf_start = call.end()
    if masked[leaf_start:leaf_start + 1] == "{":
        leaf_end = close_at(masked, leaf_start) + 1
    elif (effect := re.match(r"\w+\(", masked[leaf_start:])):
        leaf_end = close_at(masked, leaf_start + effect.end() - 1) + 1
    else:
        raise NotProgram
    if not re.fullmatch(r"\s*,?\s*", masked[leaf_end:outer_end]):
        raise NotProgram
    if not re.fullmatch(r"\s*;?\s*", masked[outer_end + 1:]):
        raise NotProgram
    leaf = body[call.start(2):leaf_end]
    rewards = ("each", "_ in 0..__counter_count", [
        ("call", "__counter_effect(c, me)", []),
    ])
    card = [("read", "(__counter_left, __counter_count) = "
             "__plan.counter(0, c.card_data(me.side, me.card), *amount)", [
        ("set", "c.set_card_data(me.side, me.card, __counter_left)", []),
        rewards,
    ])]
    minion = [("require", "Some(__counter_minion) = c.minion_mut(me.eid)", [
        ("read", "(__counter_left, __counter_count) = "
         "__plan.counter(0, __counter_minion.counter, *amount)", [
            ("set", "__counter_minion.counter = __counter_left", []),
            rewards,
        ]),
    ])]
    nodes = [("require", "crate::event::Event::GoldSpent { side, amount } = e", [
        ("if", "*side == me.side", [
            ("choice", "me.eid == 0", (card, minion)),
        ]),
    ])]
    emitter = FlowEmitter()
    # The only numeric input is the threshold. Build the shared leaf once,
    # retaining the original function-pointer type and its return boundary.
    emitter.numbers.append(call[1])
    code = emitter.block(nodes, "__plan.start(__event_key)")
    recipe = f"flow {EVENT_KEYS['GoldSpent']} {'_'.join(emitter.ops)} {call[1]}"
    ports = ("let __counter_effect: fn(&mut crate::engine::Ctx, crate::script::Me) = "
             + leaf + "; " + code)
    return recipe, ports


class AmountFlowEmitter(FlowEmitter):
    """Interpret bounded grade coefficients as values in an otherwise supported flow."""

    def __init__(self):
        super().__init__()
        self.scaled = False

    def value_decision(self):
        return self.scaled

    def bind(self, expr):
        binding = re.fullmatch(r"(\w+(?:: (?:i32|usize|u8))? = )(.+)", expr)
        if not binding:
            return super().bind(expr)
        rhs = binding[2]
        factor = re.fullmatch(r"([1-9][0-9]{0,2}) \* me\.g\(\)( as (?:usize|u8))?", rhs)
        scale = re.fullmatch(r"me\.g\(\) \* \(([1-9][0-9]{0,2}) \+ (\w+)\)", rhs)
        if not (factor or scale):
            return super().bind(expr)
        value = (factor or scale)[1]
        # The original cast applies to the grade before multiplication.
        # Only move it after scaling when both grades fit the original type.
        maximum = 127 if factor and factor[2] == " as u8" else 255
        if int(value) > maximum:
            raise NotProgram
        index = len(self.numbers)
        self.numbers.append(value)
        self.scaled = True
        offset = f"i32::from(__plan.value({index}))"
        if factor:
            return binding[1] + f"__plan.scale_grade(0, {offset})" + (factor[2] or "")
        return binding[1] + f"__plan.scale_grade({scale[2]}, {offset})"


def amount_program(body, event):
    emitter = AmountFlowEmitter()
    recipe, ports = emitter.emit(body, event)
    if not emitter.scaled:
        raise NotProgram
    return recipe, ports


def reset_avenge_program(original, body, hook):
    if (hook != "start_of_combat" or original != "reset_avenge"
            or " ".join(body.split()) != "c.set_card_data(me.side, me.card, 0);"):
        raise NotProgram
    return (
        "flow 0 reset",
        "for __op in __plan.start(__event_key) { "
        "assert_eq!(__op.port(), 0); c.set_card_data(me.side, me.card, __op.reset_value()); }",
    )


def extra_primitive_program(body, helper, event, arg):
    """Lower two single-expression families with core event decisions or counts."""
    body = " ".join(TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body).split())
    if event:
        match = re.fullmatch(
            r"refresh_random_tavern_minion\(c, me, e, ([1-9][0-9]{0,2}), ([1-9][0-9]{0,2})\)\s*;?",
            body,
        )
        if not match or helper != "refresh_effect" or arg != "e":
            raise NotProgram
        values = match.groups()
        if max(map(int, values)) > 255:
            raise NotProgram
        nodes = [("require", "crate::event::Event::Refreshed { side, .. } = e", [
            ("if", "*side == me.side", [
                ("require", "Some(__refresh_target) = __refresh_pick(c, me)", [
                    ("choice", "crate::content::is_tavern_spell(me.card)", (
                        [("read", "(__refresh_attack, __refresh_health) = c.spell_extra(me.side)", [
                            ("buff", "c.buff(__refresh_target, "
                             "i32::from(__plan.value(0)).saturating_add(__refresh_attack), "
                             "i32::from(__plan.value(1)).saturating_add(__refresh_health))", []),
                        ])],
                        [("buff", "c.buff(__refresh_target, __plan.value(0).into(), "
                         "__plan.value(1).into())", [])],
                    )),
                ]),
            ]),
        ])]
        prelude = (
            "let __refresh_pick = |c: &mut crate::engine::Ctx, me: crate::script::Me| { "
            "let seq = c.emit_seq; c.event_picks.retain(|x| x.0 == seq); "
            "if let Some(x) = c.event_picks.first() { return Some(x.2); } "
            "let candidates = c.tavern_minions(me.side); "
            "let &target = c.g.rng.pick(&candidates)?; "
            "c.event_picks.push((seq, me.card, target)); Some(target) }; "
        )
        gate = EVENT_KEYS["Refreshed"]
    else:
        match = re.fullmatch(r"give_random_spellcraft\(c, me\.side, ([1-9][0-9]{0,2})\)\s*;?", body)
        if not match or int(match[1]) > 255:
            raise NotProgram
        values = match.groups()
        nodes = [("each", "_ in 0..i32::from(__plan.value(0))", [
            ("give", "give_random_spellcraft(c, me.side, 1_i32)", []),
        ])]
        prelude = ""
        gate = 0
    emitter = FlowEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    recipe = f"flow {gate} {'_'.join(emitter.ops)} {'_'.join(values)}"
    return recipe, prelude + ports


SECRET_BUILDERS = {
    "secret_on_attack": ("Attacks", "let Some(t) = attacked(c, me, e)", 6),
    "secret_on_death": ("Died", "let Some((eid, card)) = friendly_died(me, e)", 5),
}


def secret_shared_program(builder, body):
    """Route shared secrets through gated core plans with typed provider arms."""
    if builder not in SECRET_BUILDERS or "__" in body:
        raise NotProgram
    event, head, arm_count = SECRET_BUILDERS[builder]
    literals = {}

    def hide(match):
        if match[0].startswith("//"):
            return " "
        if not re.fullmatch(LITERAL + r"|'[a-z]'", match[0]):
            raise NotProgram
        marker = f"__secret_literal_{len(literals)}__"
        literals[marker] = match[0]
        return marker

    plain = " ".join(TRIVIA.sub(hide, body).split())
    if not plain.startswith(head + " else {") or "/*" in plain:
        raise NotProgram
    boundary = top(plain, "match ")
    if boundary == len(plain):
        raise NotProgram
    prefix = plain[:boundary].strip()
    if not re.search(r"\bif !c\.use_secret\(me\.side, me\.card\) \{ return; \}", prefix):
        raise NotProgram
    if builder == "secret_on_death":
        # These two lookups share a binding port. Preserve their evaluation
        # order and run both before dispatch, including for the default arm.
        pair = re.search(r"let rec = (.+?); let slot = (.+?);$", prefix)
        if not pair:
            raise NotProgram
        prefix = prefix[:pair.start()] + f"let (rec, slot) = ({pair[1]}, {pair[2]});"
    value, arms, tail = match_parts(plain[boundary:])
    if tail or len(arms) != arm_count or arms[-1] != ("_", ""):
        raise NotProgram
    expected = "id" if event == "Died" else "db().get(me.card).id.as_str()"
    if value != expected:
        raise NotProgram
    effects = {}
    alternatives = []
    for pattern, action in arms[:-1]:
        if not action or not re.fullmatch(r"__secret_literal_\d+__(?: \| __secret_literal_\d+__)*", pattern):
            raise NotProgram
        placeholder = f"__secret_action_{len(effects)}__"
        effects[placeholder] = "{ " + action + " }"
        alternatives.append((pattern, [("call", placeholder, [])]))
    alternatives.append(("_", []))
    # Keep each compound early guard as one boolean, then make its
    # successful continuation an explicit core branch.
    prefix = re.sub(r"if ([^;{}]+?) \{ return; \}",
                    lambda guard: f"if ({guard[1]}) {{ return; }}", prefix)

    def continue_on_success(block):
        for index, (op, test, children) in enumerate(block):
            if op == "if" and children == [("stop", "", [])]:
                return block[:index] + [("unless", test, continue_on_success(block[index + 1:]))]
            if children:
                block[index] = (op, test, continue_on_success(children))
        return block

    nodes = continue_on_success(statements(prefix + " secret_dispatch();"))
    continuation = nodes
    while continuation[-1][2]:
        continuation = continuation[-1][2]
    if continuation[-1] != ("call", "secret_dispatch()", []):
        raise NotProgram
    continuation[-1] = ("switch", value, alternatives)
    emitter = FlowEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    if len(emitter.ops) > 15 or len(emitter.numbers) > 8:
        raise NotProgram
    for marker, action in effects.items():
        if ports.count(marker) != 1:
            raise NotProgram
        ports = ports.replace(marker, action)
    for marker, literal in literals.items():
        if ports.count(marker) != 1:
            raise NotProgram
        ports = ports.replace(marker, literal)
    recipe = f"flow {EVENT_KEYS[event]} {'_'.join(emitter.ops)}"
    if emitter.numbers:
        recipe += " " + "_".join(emitter.numbers)
    return recipe, ports


def secret_shared_sites(text):
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for builder in re.finditer(r"^fn (secret_on_attack|secret_on_death)\(\) -> Script \{", masked, re.M):
        finish = close_at(masked, builder.end() - 1)
        closure = FLOW_SITE.search(masked, builder.end(), finish)
        if not closure or closure["field"] != "on_event" or closure["arg"] != "e" or not closure["brace"]:
            raise NotProgram
        end = close_at(masked, closure.start("brace")) + 1
        recipe, ports = secret_shared_program(builder[1], text[closure.end():end - 1])
        yield closure.start("signature"), end, "on_event", "e", recipe, ports


def discard_shared_sites(text):
    """Compile the shared hand-discard activation and its per-source actions."""
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    site = re.search(
        r"^const DISCARD_ACTIVATE: Script = Script \{\s*"
        r"activate: Some\(\(0, TargetSpec::Hand, (discard_then)\)\),", masked, re.M
    )
    if not site:
        return
    definition = local_flows(text, masked).get("discard_then")
    if not definition or definition[0] != [("me", "Me"), ("t", "EntityId")]:
        raise NotProgram
    literals = {}

    def hide(match):
        if match[0].startswith("//"):
            return " "
        if not re.fullmatch(LITERAL, match[0]):
            raise NotProgram
        marker = f"__discard_literal_{len(literals)}__"
        literals[marker] = match[0]
        return marker

    body = " ".join(TRIVIA.sub(hide, definition[1]).split())
    start = re.match(
        r"let g = me\.g\(\); let id = db\(\)\.get\(db\(\)\.normal_of\(me\.card\)\)\.id\.as_str\(\); "
        r"if id == (__discard_literal_\d+__) \{", body
    )
    if not start:
        raise NotProgram
    split = close_at(body, start.end() - 1)
    special = body[start.end():split].strip()
    if not special.endswith("crate::recruit::discard_card(c, me.side, t); return;"):
        raise NotProgram
    standard = body[split + 1:].lstrip()
    guard = "if crate::recruit::discard_card(c, me.side, t).is_none() { return; } "
    if not standard.startswith(guard):
        raise NotProgram
    value, arms, tail = match_parts(standard[len(guard):])
    if value != "id" or tail or len(arms) != 5 or arms[-1] != ("_", ""):
        raise NotProgram
    effects = {}
    branches = []
    for pattern, action in [(start[1], special), *arms[:-1]]:
        if not action or not re.fullmatch(r"__discard_literal_\d+__", pattern):
            raise NotProgram
        marker = f"__discard_action_{len(effects)}__"
        effects[marker] = "{ " + action + " }"
        branches.append((pattern, [("call", marker, [])]))
    branches.append(("_", []))
    nodes = [("read", "(g, id) = (me.g(), db().get(db().normal_of(me.card)).id.as_str())", [
        ("if", f"id == {start[1]} || crate::recruit::discard_card(c, me.side, t).is_some()", [
            ("switch", "id", branches),
        ]),
    ])]
    plan = FlowEmitter()
    ports = plan.block(nodes, "__plan.start(__event_key)")
    if len(plan.ops) > 15 or plan.numbers:
        raise NotProgram
    for marker, action in effects.items():
        if ports.count(marker) != 1:
            raise NotProgram
        ports = ports.replace(marker, action)
    for marker, literal in literals.items():
        count = 2 if marker == start[1] else 1
        if ports.count(marker) != count:
            raise NotProgram
        ports = ports.replace(marker, literal)
    entry, finish = site.span(1)
    yield entry, finish, "activate", "t", f"flow 0 {'_'.join(plan.ops)}", ports


def timewarp_shared_sites(text):
    """Preserve specialization of the attach turn and the matching-turn visit."""
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    builder = re.search(r"^fn extra_timewarp\(major: bool\) -> Script \{", masked, re.M)
    if not builder:
        return
    finish = close_at(masked, builder.end() - 1)
    def normalize(source):
        return " ".join(source.split())

    def checked_body(signature, expected):
        fn = re.search(signature, masked, re.M)
        if not fn or normalize(masked[fn.end():close_at(masked, fn.end() - 1)]) != expected:
            raise NotProgram

    checked_body(
        r"^fn tw_arm<const TURN: u32>\(c: &mut Ctx, me: Me\) \{",
        "let at = TURN; if let Some(h) = c.power_mut(me.side, me.card) { h.counter = at as i32; }",
    )
    checked_body(
        r"^fn tw_visit<const MAJOR: bool>\(c: &mut Ctx, me: Me\) \{",
        "let turn = c.g.turn as i32; if c.power_mut(me.side, me.card) "
        ".is_some_and(|h| h.counter == turn) { timewarp::open(c, me.side, MAJOR); }",
    )
    pattern = re.compile(
        r"on_attach: Some\(if major \{\s*(tw_arm::<8>)\s*\} else \{\s*(tw_arm::<5>)\s*\}\),"
        r"\s*start_of_turn: Some\(if major \{\s*(tw_visit::<true>)\s*\} else \{\s*(tw_visit::<false>)\s*\}\),"
    )
    fields = pattern.search(masked, builder.end(), finish)
    if not fields:
        raise NotProgram
    for group, hook, value in ((1, "on_attach", 8), (2, "on_attach", 5),
                               (3, "start_of_turn", 1), (4, "start_of_turn", 0)):
        if hook == "on_attach":
            nodes = [("with", "Some(h) = c.power_mut(me.side, me.card)", [
                ("set", "h.counter = __plan.value(0).into()", []),
            ])]
        else:
            nodes = [("read", "turn = c.g.turn as i32", [
                ("if", "c.power_mut(me.side, me.card).is_some_and(|h| h.counter == turn)", [
                    ("call", "timewarp::open(c, me.side, __plan.value(0) != 0)", []),
                ]),
            ])]
        plan = FlowEmitter()
        ports = plan.block(nodes, "__plan.start(__event_key)")
        entry, end = fields.span(group)
        yield entry, end, hook, None, f"flow 0 {'_'.join(plan.ops)} {value}", ports


VOLUMIZER_PLAY = (
    "if matches!(e, Event::Played { eid, .. } if *eid == me.eid) && !c.magnet_play { "
    "let fresh = c.minion_mut(me.eid).is_some_and(|m| { if m.first_play_reward_used { return false; } "
    "if m.card != me.card && last_volumizer(m) != Some(me.card) { return false; } "
    "m.first_play_reward_used = true; true }); if fresh { volumizer_bonus(c, me); } }"
)


def extra_event_program(body):
    """Compile validated event gates and grade-dependent state updates."""
    masked = TRIVIA.sub(lambda m: " " if m[0].startswith("//") else m[0], body)
    text = " ".join(masked.split())
    values = ()
    leaf = None
    if text == VOLUMIZER_PLAY:
        event = "Played"
        nodes = [("require", "crate::event::Event::Played { eid, .. } = e", [
            ("if", "*eid == me.eid && !c.magnet_play", [
                ("require", "Some(m) = c.minion_mut(me.eid)", [
                    ("if", "!m.first_play_reward_used && (m.card == me.card || "
                     "last_volumizer(m) == Some(me.card))", [
                        ("set", "m.first_play_reward_used = true", []),
                        ("call", "volumizer_bonus(c, me)", []),
                    ]),
                ]),
            ]),
        ])]
    elif (stat := re.fullmatch(
        r"if (matches!\(e, Event::(AttackDone|Played) \{ [\w ,.]+ \} if [^{};]+\)) \{ "
        r"let (\w+) = ([1-9][0-9]?) \* me\.g\(\); "
        r"(c\.bump_player_stat\(me\.side, \|(\w+)\| \{ ([^{}]+) \}\)); \}",
        text,
    )):
        predicate, event, quantity, factor, leaf, stats, mutations = stat.groups()
        amount = int(factor)
        fields = (
            ("beetle_atk", "beetle_hp") if event == "AttackDone"
            else ("elem_give_atk", "elem_give_hp")
        )
        expected = [
            f"{stats}.{field} = {stats}.{field}.saturating_add({quantity});"
            if event == "AttackDone" else f"{stats}.{field} += {quantity};"
            for field in fields
        ]
        if mutations.strip() != " ".join(expected):
            raise NotProgram
        values = (f"{amount}/{2 * amount}",)
        nodes = [("if", predicate, [
            ("read", f"{quantity}: i32 = __plan.value(0).into()", [
                ("set", "__extra_event_write", []),
            ]),
        ])]
    elif (counter := re.fullmatch(
        r"if let Event::Played \{ side, played, \.\. \} = e && "
        r"(\*side == me\.side && played\.source != me\.eid && played\.races\.intersects\(Races::DRAGON\)) "
        r"\{ c\.counter_perm\(me\.side, me\.eid, if me\.golden \{ ([1-9][0-9]?) \} "
        r"else \{ ([1-9][0-9]?) \}\); \}",
        text,
    )):
        event = "Played"
        values = (f"{counter[3]}/{counter[2]}",)
        nodes = [("require", "crate::event::Event::Played { side, played, .. } = e", [
            ("if", counter[1], [
                ("set", "c.counter_perm(me.side, me.eid, __plan.value(0).into())", []),
            ]),
        ])]
    elif (parity := re.fullmatch(
        r"if (matches!\(e, Event::SpellCast \{ side, \.\. \} if \*side == me\.side\)) "
        r"&& let Some\(m\) = c\.minion_mut\(me\.eid\) \{ "
        r"m\.counter \+= if m\.counter % 2 == 0 \{ 1 \} else \{ 2 \* me\.g\(\) - 1 \}; \}",
        text,
    )):
        event = "SpellCast"
        values = ("1", "1/3")
        nodes = [("if", parity[1], [
            ("with", "Some(m) = c.minion_mut(me.eid)", [
                ("select", ("delta", "m.counter % 2 == 0", "i32::from(__plan.value(0))",
                            "i32::from(__plan.value(1))"), [
                    ("set", "m.counter += delta", []),
                ]),
            ]),
        ])]
    else:
        raise NotProgram
    emitter = FlowEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    if leaf:
        ports = ports.replace("__extra_event_write", leaf)
    recipe = f"flow {EVENT_KEYS[event]} {'_'.join(emitter.ops)}"
    if values:
        recipe += " " + "_".join(values)
    return recipe, ports


def extra_event_sites(text):
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in FLOW_SITE.finditer(masked):
        if site["field"] != "on_event" or site["arg"] != "e" or not site["brace"]:
            continue
        end = close_at(masked, site.start("brace")) + 1
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        begin = site.start("signature")
        try:
            recipe, ports = extra_event_program(text[site.end():end - 1])
        except NotProgram:
            continue
        yield begin, end, "on_event", "e", recipe, ports


def extra_recruit_death_program(body, hook):
    """Use core quantities for grade-scaled recruit and death effects."""
    literals = {}

    def hide(match):
        if match[0].startswith("//"):
            return " "
        if not re.fullmatch(LITERAL, match[0]):
            raise NotProgram
        key = f"__extra_effect_literal_{len(literals)}__"
        literals[key] = match[0]
        return key

    plain = " ".join(TRIVIA.sub(hide, body).split())
    if hook not in ("battlecry", "deathrattle"):
        raise NotProgram
    leaf = None
    if re.fullmatch(
        r"buff_deity\(c, me\.side, me\.eid, Some\(me\.card\), 2 \* me\.g\(\), me\.g\(\)\)\s*;?",
        plain,
    ):
        values = "2/4_1/2"
        nodes = [("read", "(attack, health) = (i32::from(__plan.value(0)), i32::from(__plan.value(1)))", [
            ("buff", "buff_deity(c, me.side, me.eid, Some(me.card), attack, health)", []),
        ])]
    elif hook == "battlecry" and (summon := re.fullmatch(
        r"let pos = c\.pos_right_of\(me\.eid\); c\.summon_card\(me\.side, pos, "
        r"cid\((\w+)\), ([1-9][0-9]?) \* me\.g\(\) as usize\);",
        plain,
    )):
        base = int(summon[2])
        values = f"{base}/{2 * base}"
        nodes = [("read", "pos = c.pos_right_of(me.eid)", [
            ("summon", f"c.summon_card(me.side, pos, cid({summon[1]}), usize::from(__plan.value(0)))", []),
        ])]
    elif hook == "battlecry" and (increase := re.fullmatch(
        r"let key = cid\((__extra_effect_literal_\d+__)\); "
        r"let n = c\.card_data\(me\.side, key\) \+ me\.g\(\); c\.set_card_data\(me\.side, key, n\);",
        plain,
    )):
        values = "1/2"
        nodes = [("read", f"key = cid({increase[1]})", [
            ("read", "n = c.card_data(me.side, key) + i32::from(__plan.value(0))", [
                ("set", "c.set_card_data(me.side, key, n)", []),
            ]),
        ])]
    else:
        nodes, values, leaf = extra_death_repeat(plain, hook)
    emitter = FlowEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    if leaf:
        ports = ports.replace("__extra_death_effect", leaf)
    for marker, literal in literals.items():
        if ports.count(marker) != 1:
            raise NotProgram
        ports = ports.replace(marker, literal)
    return f"flow 0 {'_'.join(emitter.ops)} {values}", ports


def extra_death_repeat(plain, hook):
    if hook != "deathrattle":
        raise NotProgram
    if (mirror := re.fullmatch(
        r"let stats = match c\.minion\(me\.eid\) \{ Some\(m\) => Some\(\(m\.atk, m\.max_hp\)\), "
        r"None => c\.dead_record\(me\.side, me\.eid\)\.map\(\|d\| \(d\.atk, d\.max_hp\)\), \}; "
        r"let Some\(\(a, h\)\) = stats else \{ return \}; for _ in 0\.\.([1-9][0-9]?) \* me\.g\(\) "
        r"\{ let mut m = c\.new_minion\(me\.side, cid\((\w+)\)\); m\.set_stats\(a, h\); "
        r"c\.summon\(me\.side, me\.pos, m\); \}", plain
    )):
        base = int(mirror[1])
        leaf = ("{ let mut m = c.new_minion(me.side, cid(" + mirror[2]
                + ")); m.set_stats(a, h); c.summon(me.side, me.pos, m); }")
        nodes = [("require", "Some((a, h)) = c.minion(me.eid).map(|m| (m.atk, m.max_hp))"
                  ".or_else(|| c.dead_record(me.side, me.eid).map(|d| (d.atk, d.max_hp)))", [
            ("each", "_ in 0..i32::from(__plan.value(0))", [("summon", "__extra_death_effect", [])]),
        ])]
    elif (random := re.fullmatch(
        r"let tier = c\.tier\(me\.side\); let mut pos = me\.pos; "
        r"for _ in 0\.\.([1-9][0-9]?) \* me\.g\(\) \{ (.+) \}",
        plain,
    )):
        action = random[2].replace("c .random_minion", "c.random_minion")
        if action != (
            "let Some(card) = c.random_minion(|d| d.races.intersects(Races::PIRATE) && d.tier <= tier) "
            "else { break; }; let m = c.new_minion(me.side, card); "
            "if c.summon(me.side, pos, m).is_some() { pos += 1; } c.give_card(me.side, card);"
        ):
            raise NotProgram
        base = int(random[1])
        leaf = "{ " + action + " }"
        nodes = [("read", "tier = c.tier(me.side)", [
            ("read", "mut pos = me.pos", [
                ("each", "_ in 0..i32::from(__plan.value(0))", [("summon", "__extra_death_effect", [])]),
            ]),
        ])]
    else:
        raise NotProgram
    return nodes, f"{base}/{2 * base}", leaf


def extra_recruit_death_sites(text):
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    for site in FLOW_SITE.finditer(masked):
        hook = site["field"]
        if hook not in ("battlecry", "deathrattle") or site["named"] or site["actor"] != "me":
            continue
        arg = site["arg"]
        if (hook == "battlecry") != bool(arg):
            continue
        if site["brace"]:
            close = close_at(masked, site.start("brace"))
            body = text[site.end():close]
        else:
            close = close_at(masked, site.end() - 1)
            body = text[site.start("call"):close + 1]
        end = close + 1
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        try:
            recipe, ports = extra_recruit_death_program(body, hook)
        except NotProgram:
            continue
        yield site.start("signature"), end, hook, arg, recipe, ports


def flow_sites(text):
    reviewed = list(_flow_sites(text))
    reviewed.extend(timewarp_shared_sites(text))
    occupied = {(site[0], site[1]) for site in reviewed}
    for scanner in (extra_event_sites, extra_recruit_death_sites):
        for site in scanner(text):
            if site[:2] not in occupied:
                reviewed.append(site)
                occupied.add(site[:2])
    candidates = sorted(reviewed, key=lambda site: site[0])
    if any(left[1] > right[0] for left, right in zip(candidates, candidates[1:])):
        raise ValueError("Overlapping flow sites")
    yield from candidates


def _flow_sites(text):
    from rule_shared import spell_parts, spell_program
    from rule_turn import TURN_HOOKS, delegated_turn, named_turn, random_grant

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_flows(text, masked)
    shared_sites = {begin: (recipe, ports) for scanner in (secret_shared_sites, discard_shared_sites)
                    for begin, _, _, _, recipe, ports in scanner(text)}
    last = -1
    for site in FLOW_SITE.finditer(masked):
        field = site["field"] or FLOW_HELPERS[site["helper"]]
        if (field not in FLOW_HOOKS and field != "every_turn!") or site.start() < last:
            continue
        event = field in FLOW_EVENTS
        if site["named"]:
            definition = functions.get(site["named"])
            if not definition:
                continue
            params, body = definition
            expected = ["Me"]
            if event:
                expected.append("&Event")
            elif field in FLOW_TARGETED:
                expected.append("EntityId")
            if [ty for _, ty in params] != expected or params[0][0] != "me":
                continue
            arg = params[1][0] if len(params) == 2 else None
            start, end = site.span("named")
        else:
            arg = site["arg"]
            start = site.start("signature")
            if site["brace"]:
                end = close_at(masked, site.start("brace")) + 1
                body = text[site.end():end-1]
            else:
                end = close_at(masked, site.end() - 1) + 1
                body = text[site.start("call"):end]
            if site["actor"] != "me" and re.search(r"\b_?me\b", body):
                # An unused incoming argument must not shadow an outer name.
                continue
        if event and arg not in ("e", "event"):
            continue
        if (field in FLOW_EVENTS | FLOW_TARGETED) != bool(arg):
            continue
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        last = end
        def programs():
            yield lambda: FlowEmitter().emit(body, event)
            yield lambda: FlowEmitter().emit(call_body(functions, body, arg), event)
            if event and arg == "e":
                yield lambda: counter_program(body)
            if start in shared_sites:
                yield lambda: shared_sites[start]
            if field == "spell" and (shared := spell_parts(text[start:end], text)):
                yield lambda: spell_program(shared, FlowEmitter())
            if "match " in body:
                yield lambda: FlowEmitter().emit(body, event, matches=True)
            yield lambda: extra_primitive_program(body, site["helper"], event, arg)
            if site["named"] == "reset_avenge":
                yield lambda: reset_avenge_program(site["named"], body, field)
            if "me.g()" in body:
                yield lambda: amount_program(body, event)

            if field in TURN_HOOKS:
                def turn_program():
                    emit = FlowEmitter().emit
                    expanded = random_grant(body, text, close_at, TRIVIA)
                    if expanded is not None:
                        return emit(expanded, False)
                    result = (named_turn(body, emit) if site["named"] else
                              delegated_turn(body, functions, call_body, emit))
                    if result is None:
                        raise NotProgram
                    return result

                yield turn_program

        for lower in programs():
            try:
                recipe, ports = lower()
                break
            except NotProgram:
                continue
        else:
            continue
        yield start, end, field, arg, recipe, ports


def flow_adapter(slot, hook, arg, original, ports, host=None):
    # Give each registration a stable function identity so QA can look up
    # its live card rather than substituting a representative callback.
    name = f"__flow_{slot}"
    path = "crate::content::compiled::"
    signature = "c: &mut crate::engine::Ctx, me: crate::script::Me"
    target, event, inputs = "0", "None", ""
    payload = hook == "scheduled" and "__scheduled" in ports
    if hook == "scheduled":
        parameter = "__scheduled" if payload else "_"
        signature += f", {parameter}: &crate::state::Scheduled"
        check = f"Scheduled({original}, {name})"
    elif hook in FLOW_EVENTS:
        signature += ", e: &crate::event::Event"
        event, inputs = "Some(e)", f'let {arg} = __event.expect("event required"); '
        check = f"Event({original}, {name})"
    elif arg:
        signature += ", t: crate::content::EntityId"
        target = "t"
        if arg != "_":
            inputs = f"let {arg} = __target; "
        check = (f"HostSpell({original}, {name}, || cid({host}))" if host else
                 f"Simple({original}, {name})")
    else:
        if original.startswith("|"):
            previous = original.split("|", 2)[2].strip()
        else:
            previous = f"{original}(c, me)"
        check = f"Plain(|c, me, _| {previous}, {name}, |c, me, _| {name}(c, me))"
    fn = (f"#[inline(never)] fn {name}({signature}) {{ "
          f"{path}run_flow(c, me, {target}, {event}, {slot}); }}")
    user = "me" if re.search(r"\bme\b", ports) else "_me"
    port = f"    |c, {user}, __target, __event, __plan, __event_key| {{ " + inputs + ports + " }"
    if payload:
        fn = (f"#[inline(never)] fn {name}({signature}) {{ "
              f"let __plan = {path}flow_plan({slot}, me.golden); let __event_key = 0; "
              + ports + " }")
        port = '    |_, _, _, _, _, _| unreachable!("scheduled flow requires its typed payload")'
    test = f'    ("{hook}", {path}FlowCheck::{check}),'
    return name, fn, port, test


def repeat_death_program(body, functions):
    """Lower opaque typed death effects when the core owns their repetition."""
    literals = {}

    def hide(match):
        if match[0].startswith("//"):
            return " "
        if not re.fullmatch(LITERAL, match[0]):
            raise NotProgram
        key = f"__death_pool_literal_{len(literals)}__"
        literals[key] = match[0]
        return key

    plain = " ".join(TRIVIA.sub(hide, body).split())
    if selection := re.fullmatch(r"give_random_of\(c, me\.side, &(\w+), me\.g\(\)\)\s*;?", plain):
        pool = selection[1]
        nodes = [("grade", "", [("give", "__death_repeat_effect", [])])]
        leaf = (f"{{ let i = c.g.rng.below({pool}.len()); c.give_card(me.side, cid({pool}[i])); }}")
        values = ""
    elif stats := re.fullmatch(
        r"let \(a, h\) = c\s*\.deathrattle_stats\(me\.side, me\.eid\)"
        r"\s*\.unwrap_or_else\(\|\| \(db\(\)\.get\(me\.card\)\.atk, db\(\)\.get\(me\.card\)\.hp\)\); "
        r"let mut m = c\.new_minion\(me\.side, cid\((\w+)\)\); "
        r"m\.set_stats\(a\.saturating_mul\(me\.g\(\)\), h\.saturating_mul\(me\.g\(\)\)\); "
        r"c\.summon\(me\.side, me\.pos, m\);",
        plain,
    ):
        values = " 1/2"
        nodes = [
            ("read", "(a, h) = c.deathrattle_stats(me.side, me.eid)"
             ".unwrap_or_else(|| (db().get(me.card).atk, db().get(me.card).hp))", [
                ("read", "grade = i32::from(__plan.value(0))", [
                    ("summon", "__death_repeat_effect", []),
                ]),
            ]),
        ]
        leaf = ("{ let mut m = c.new_minion(me.side, cid(" + stats[1]
                + ")); m.set_stats(a.saturating_mul(grade), h.saturating_mul(grade)); "
                "c.summon(me.side, me.pos, m); }")
    else:
        delegation = re.fullmatch(r"(\w+)\(c, me\.side, me\.g\(\)\)\s*;?", plain)
        if delegation:
            definition = functions.get(delegation[1])
            if not definition or definition[0] != [("side", "Side"), ("n", "i32")]:
                raise NotProgram
            native = " ".join(TRIVIA.sub(hide, definition[1]).split())
            if not native.startswith("let tier = c.tier(side); for _ in 0..n { let card = match c.g.rng.below(3)"):
                raise NotProgram
            plain = "let side = me.side; " + native.replace("for _ in 0..n", "for _ in 0..me.g()")
        loop = re.search(r"\bfor _ in 0\.\.(?:(me\.g\(\))|\(([1-9][0-9]?) \* me\.g\(\)\)) \{", plain)
        if not loop:
            raise NotProgram
        end = close_at(plain, loop.end() - 1)
        leaf = plain[loop.end():end].strip()
        if not any(effect in leaf for effect in (
            "c.summon(", "c.summon_card(", "c.add_to_hand(", "c.give_card(", "m.gained_dr.extend(",
        )):
            raise NotProgram
        if re.search(r"\b(?:unsafe|loop|while|for)\b", leaf) or "__death_repeat_effect" in leaf:
            raise NotProgram
        factor = int(loop[2]) if loop[2] else None
        values = f" {factor}/{2 * factor}" if factor else ""
        source = "0..i32::from(__plan.value(0))" if factor else "0..me.g()"
        synthetic = (
            plain[:loop.start()] + f"for _ in {source} {{ __death_repeat_effect; }}" + plain[end + 1:]
        )
        nodes = statements(synthetic)
        leaf = "{ " + leaf + " }"
    emitter = FlowEmitter()
    ports = emitter.block(nodes, "__plan.start(__event_key)")
    if len(emitter.ops) > 15 or emitter.numbers or ports.count("__death_repeat_effect") != 1:
        raise NotProgram
    ports = ports.replace("__death_repeat_effect", leaf)
    for marker, literal in literals.items():
        if ports.count(marker) != 1:
            raise NotProgram
        ports = ports.replace(marker, literal)
    return f"flow 0 {'_'.join(emitter.ops)}{values}", ports


def late_named_state_sites(text):
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_flows(text, masked)
    for site in FLOW_SITE.finditer(masked):
        hook = site["field"]
        if hook not in ("deathrattle", "on_event"):
            continue
        arg = site["arg"]
        if site["named"]:
            definition = functions.get(site["named"])
            if hook != "deathrattle" or not definition or definition[0] != [("me", "Me")]:
                continue
            begin, end = site.span("named")
            body = definition[1]
        elif "deathrattle" == hook and site["actor"] == "me" and not arg and site["call"]:
            begin = site.start("signature")
            end = close_at(masked, site.end() - 1) + 1
            body = text[site.start("call"):end]
        elif "on_event" == hook and site["actor"] == "me" and arg == "_" and site["call"]:
            begin = site.start("signature")
            end = close_at(masked, site.end() - 1) + 1
            body = text[site.start("call"):end]
        else:
            continue
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        try:
            if hook == "deathrattle":
                recipe, ports = repeat_death_program(body, functions)
            else:
                call = re.fullmatch(r"(\w+)\(c, me\)", body)
                definition = functions.get(call[1]) if call else None
                if not definition or definition[0] != [("me", "Me")]:
                    raise NotProgram
                compact = " ".join(definition[1].split())
                if not compact.startswith("if c.card_data(me.side, me.card) != 0 ||"):
                    raise NotProgram
                recipe, ports = FlowEmitter().emit(definition[1], False)
        except NotProgram:
            continue
        yield begin, end, hook, arg, recipe, ports


def discovery_sites(text):
    from rule_discovery import (
        bounded_gift_program, gifted_program, optional_cast_program, sampled_discovery_program,
    )
    from rule_turn import TURN_HOOKS

    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), text)
    functions = local_flows(text, masked)
    last = -1
    for site in FLOW_SITE.finditer(masked):
        field = site["field"] or FLOW_HELPERS[site["helper"]]
        if (field not in FLOW_HOOKS and field != "every_turn!") or site.start() < last:
            continue
        event = field in FLOW_EVENTS
        if site["named"]:
            definition = functions.get(site["named"])
            if not definition:
                continue
            params, body = definition
            expected = ["Me"]
            if event:
                expected.append("&Event")
            elif field in FLOW_TARGETED:
                expected.append("EntityId")
            if [ty for _, ty in params] != expected or params[0][0] != "me":
                continue
            arg = params[1][0] if len(params) == 2 else None
            start, end = site.span("named")
        else:
            arg = site["arg"]
            start = site.start("signature")
            if site["brace"]:
                end = close_at(masked, site.start("brace")) + 1
                body = text[site.end():end-1]
            else:
                end = close_at(masked, site.end() - 1) + 1
                body = text[site.start("call"):end]
            if site["actor"] != "me" and re.search(r"\b_?me\b", body):
                # An unused incoming argument must not shadow an outer name.
                continue
        if event and arg not in ("e", "event"):
            continue
        if (field in FLOW_EVENTS | FLOW_TARGETED) != bool(arg):
            continue
        if not re.match(r"\s*,?\s*\)", masked[end:]):
            continue
        last = end
        if field == "on_fill_shop":
            from rule_shop import shop_program

            try:
                recipe, ports = shop_program(body, text, functions, FlowEmitter, call_body, NotProgram)
            except NotProgram:
                continue
            yield start, end, field, arg, recipe, ports
            continue
        if field == "on_sell":
            from rule_sell import linked_sale_program, sell_sample_program

            try:
                result = sell_sample_program(body, FlowEmitter, close_at, TRIVIA)
                if result is None:
                    result = linked_sale_program(call_body(functions, body, arg), FlowEmitter)
            except NotProgram:
                continue
            if result is not None:
                recipe, ports = result
                yield start, end, field, arg, recipe, ports
            continue
        if field not in TURN_HOOKS:
            continue
        def discovery_program():
            emit = FlowEmitter().emit
            result = gifted_program(body, text, emit)
            if result is None:
                result = optional_cast_program(body, text, emit)
            if result is None and not site["named"]:
                expanded = call_body(functions, body, arg)
                result = bounded_gift_program(expanded, emit) or sampled_discovery_program(expanded, emit)
            if result is None:
                raise NotProgram
            return result

        try:
            recipe, ports = discovery_program()
        except NotProgram:
            try:
                from rule_turn_effects import adjacent_program, scaled_grant_program
                from rule_rewards import rewards_program
                result = adjacent_program(body, text, FlowEmitter().emit)
                if result is None and not site["named"]:
                    try:
                        result = scaled_grant_program(call_body(functions, body, arg), FlowEmitter)
                    except NotProgram:
                        pass
                if result is None:
                    result = rewards_program(body, text, FlowEmitter)
                if result is None and field == "on_attach":
                    from rule_compose import compose_program

                    result = compose_program(body, FlowEmitter)
                if result is None and field == "start_of_turn":
                    from rule_turn_boundary import logged_cast_program
                    from rule_quest_turn import quest_turn_program
                    from rule_sell import sell_sample_program
                    from rule_turn_offers import crew_offer_program, flight_program

                    result = logged_cast_program(body, FlowEmitter)
                    if result is None:
                        result = quest_turn_program(body, FlowEmitter, close_at, TRIVIA, sell_sample_program)
                    if result is None:
                        result = (flight_program(body, FlowEmitter, close_at, TRIVIA)
                                  or crew_offer_program(body, FlowEmitter))
                if result is None:
                    continue
                recipe, ports = result
            except NotProgram:
                continue
        yield start, end, field, arg, recipe, ports


def previously_empty_grants(text):
    # Revisit only the four cold registrations left by the frozen first pass.
    if "give_random_spellcraft(c, me.side," not in text:
        return
    for site in flow_sites(text):
        begin, end, hook, _, _, ports = site
        if (hook in {"spell", "on_attach", "start_of_turn"}
                and re.fullmatch(r"\|c, me(?:, _)?\| give_random_spellcraft\(c, me\.side, [13]\)",
                                 text[begin:end])
                and "give_random_spellcraft(c, me.side, 1_i32)" in ports):
            yield site


def late_flow_sites(text, provider="", death_provider="", engine_provider="", wheel_providers=("", "", "")):
    from rule_upgrade import upgrade_assignment_sites
    from rule_cast import cast_sites
    from rule_combat_more import combat_more_sites
    from rule_aura import aura_sites
    from rule_combat_snapshots import snapshot_sites
    from rule_remaining_cast import remaining_cast_sites
    from rule_cast_menus import menu_sites
    from rule_scheduled import scheduled_sites
    from rule_muster import copied_death_sites, muster_sites
    from rule_late_events import multi_event_sites, nested_activate_sites
    from rule_combat_finalize import finish_combat_sites
    from rule_resync import resync_sites
    from rule_final_casts import final_cast_sites
    from rule_cast_direct import direct_cast_sites
    from rule_last_powers import final_power_sites
    from rule_late_turn_end import late_end_turn_sites
    from rule_attach_choices import attach_choice_sites
    from rule_wheel import wheel_sites
    from rule_turn_boundary import starting_turn_sites
    from rule_cast_finish import final_shop_sites
    from rule_creation import creation_sites
    from rule_last_board import final_board_sites
    from rule_linked_cast import linked_cast_sites

    candidates = sorted([*previously_empty_grants(text), *upgrade_assignment_sites(text), *late_named_state_sites(text),
                         *cast_sites(text), *discovery_sites(text), *combat_more_sites(text),
                         *aura_sites(text, provider, FlowEmitter().emit, TRIVIA),
                         *snapshot_sites(text), *remaining_cast_sites(text), *menu_sites(text), *muster_sites(text),
                         *multi_event_sites(text), *nested_activate_sites(text), *copied_death_sites(text, death_provider),
                         *finish_combat_sites(text),
                         *direct_cast_sites(text), *final_cast_sites(text), *final_power_sites(text),
                         *late_end_turn_sites(text), *attach_choice_sites(text),
                         *wheel_sites(text, *wheel_providers, close_at, TRIVIA),
                         *starting_turn_sites(text, FlowEmitter, close_at, TRIVIA),
                         *final_shop_sites(text), *creation_sites(text),
                         *final_board_sites(text), *linked_cast_sites(text, TRIVIA),
                         *resync_sites(text, engine_provider, FlowEmitter, close_at, TRIVIA),
                         *scheduled_sites(text, FlowEmitter, close_at, TRIVIA, local_flows, call_body, NotProgram)])
    if any(left[1] > right[0] for left, right in zip(candidates, candidates[1:])):
        raise ValueError("Overlapping appended programs")
    yield from candidates


def compile_flows(files, prefix, sites, bindings, *, pinned=False, append=False, craft=None):
    from rule_shared import spell_parts

    groups = []
    manifest = hashlib.sha256()
    position = 0
    if append:
        provider = files.get(prefix + "trinkets_p6.rs", b"").decode()
        death_provider = files.get(prefix + "buddies_a.rs", b"").decode()
        engine_provider = files.get(prefix.removesuffix("content/") + "engine.rs", b"").decode()
        wheel_providers = tuple(files.get(prefix + name, b"").decode()
                                for name in ("yogg.rs", "buddies_b.rs", "mod.rs"))
    for key in sorted(files):
        if not key.startswith(prefix) or not key.endswith(".rs") or key == prefix + "mod.rs":
            continue
        module = Path(key).stem
        live, sep, tail = files[key].decode().partition("pub(super) const RULE_ROWS:")
        if append and not sep:
            live, sep, tail = live.partition("pub(super) const FLOW_ROWS:")
        edits, methods, rows, tests = [], [], [], []
        table = "LATE_FLOW" if append else "FLOW"
        entries = (late_flow_sites(live, provider, death_provider, engine_provider, wheel_providers)
                   if append else flow_sites(live))
        for begin, end, hook, arg, recipe, ports in entries:
            original = live[begin:end]
            if pinned:
                manifest.update(f"{module}\0{hook}\0{recipe}\0{original}\0{ports}\n".encode())
                position += 1
                if position - 1 in FLOW_DEFERRED:
                    continue
                if (recipe.startswith("flow 0 ") and not re.search(
                        r"__op\.(?:branch|choose|select|repeat|each|first|pair|required)\("
                        r"|__plan\.sequence\(__event_key\)|__op\.(?:match_arm|match_value|match_stop|loop_exit|reset_value)\("
                        r"|__plan\.(?:scale_grade|value)\(", ports)):
                    raise ValueError("Missing core decision for a reviewed flow")
            slot = len(sites)
            if craft is not None and "give_random_spellcraft(c, me.side, 1_i32)" in ports:
                craft.append(slot - 437)
            shared = spell_parts(original, live) if hook == "spell" else None
            name, fn, port, test = flow_adapter(slot, hook, arg, original, ports, shared["host"] if shared else None)
            edits.append((begin, end, name))
            methods.append(fn)
            rows.append(f'    ("{recipe}",\n{port}),')
            tests.append(test)
            bindings.append(dict(slot=slot, module=module, hook=hook, action="flow"))
            sites.append((hook, recipe))
        if not edits:
            continue
        groups.append(module)
        for begin, end, name in reversed(edits):
            live = live[:begin] + name + live[end:]
        # Retain an unreferenced private callback for the differential
        # test only. Public functions and any live callers keep their body.
        written = live + sep + tail
        retained = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), written + "\n".join(rows))
        references = Counter(re.findall(r"\b\w+\b", retained))
        tested = set(re.findall(r"\b\w+\b", "\n".join(tests)))
        for fn in reversed(list(FLOW_FN.finditer(retained))):
            if fn[0].startswith("fn ") and fn[1] in tested and references[fn[1]] == 1:
                written = written[:fn.start()] + '#[cfg(feature = "rule-checks")]\n' + written[fn.start():]
        written += f"\npub(super) const {table}_ROWS: &[(&str, crate::content::compiled::Port)] = &[\n"
        written += "\n".join(rows) + "\n];\n" + "\n".join(methods) + "\n"
        written += '#[cfg(feature = "rule-checks")]\n'
        written += f"pub(super) const {table}_TESTS: &[(&str, crate::content::compiled::FlowCheck)] = &[\n"
        written += "\n".join(tests) + "\n];\n"
        files[key] = written.encode()
    if pinned and manifest.hexdigest() != FLOW_MANIFEST:
        raise ValueError("Changed control tree or input sequence, review the program fixtures")
    return groups


def migrate(files, crate):
    prefix = f"{crate}/src/content/"
    modules, sites, previews, bindings, links = [], [], [], [], []
    for key in sorted(files):
        if not key.startswith(prefix) or not key.endswith(".rs") or key == prefix + "mod.rs":
            continue
        rewritten, entries = lower(files[key].decode(), len(sites))
        if entries:
            for slot, (hook, recipe) in enumerate(entries, len(sites)):
                if recipe.startswith("linked "):
                    builder = "get_reward_card" if recipe == "linked reward" else "spellcraft_reward"
                    keys = re.findall(r"\((" + LITERAL + "), " + builder + r"\(\)\)", rewritten)
                    if not keys or len(keys) != len(set(keys)):
                        raise ValueError("Missing or duplicate linked reward registrations")
                    links.append(f'({slot}, &[{", ".join(keys)}]),')
                bindings.append(dict(slot=slot, module=Path(key).stem,
                                     hook=hook, action=recipe.split()[0]))
            sites.extend(entries)
            files[key] = link_previews(rewritten, sites, previews).encode()
            modules.append(Path(key).stem)
    flow_modules = compile_flows(files, prefix, sites, bindings, pinned=True)
    if len(sites) != 437 + BASE_FLOW_COUNT:
        raise ValueError("Historical registration count changed")
    craft = []
    late_modules = compile_flows(files, prefix, sites, bindings, append=True, craft=craft)
    if len(craft) != 4:
        raise ValueError("Unexpected number of dormant grant callbacks")
    from rule_creation import creation_support
    support = [(key, changed) for key in files if key.startswith(prefix) and key.endswith(".rs")
               if (changed := creation_support(files[key].decode())) is not None]
    if len(support) != 1:
        raise ValueError("Unexpected creation provider membership")
    key, changed = support[0]
    files[key] = changed.encode()
    from rule_cast_finish import battlecry_dispatch_support
    from rule_last_board import triple_support
    engine_key = f"{crate}/src/engine.rs"
    engine = battlecry_dispatch_support(files[engine_key].decode())
    if engine is None:
        raise ValueError("Battlecry dispatch provider changed")
    files[engine_key] = triple_support(engine).encode()
    accounting_slot = len(sites)
    from rule_power_accounting import accounting_source, install as install_accounting
    accounting_module = Path(accounting_source(files, crate)[0]).stem
    bindings.append(dict(slot=accounting_slot, module=accounting_module, hook="hero_power", action="flow"))
    sites.append(("hero_power", "flow 0 with4_set_set_if1_set 1"))
    from rule_resolution import migrate_resolutions
    resolution_modules, resolution_checks = migrate_resolutions(files, prefix, sites, bindings, close_at)
    counts = Counter(recipe.split()[0] for _, recipe in sites)
    if counts != EXPECTED or len(modules) != 52 or len(previews) != 5:
        raise ValueError(f"Review changed coverage: {counts}, modules={len(modules)}, previews={len(previews)}")
    bridge = stage.read(Path(__file__).with_name("rule_bridge.rs")).decode()
    recording = stage.read(Path(__file__).with_name("rule_record.rs")).decode()
    bridge += '\n#[cfg(feature = "rule-checks")]\npub mod record {\n' + recording + "\n}\n"
    bridge = bridge.replace("/*PREVIEWS*/", "\n".join(previews))
    bridge = bridge.replace("/*LINKED_SOURCES*/", "\n".join(links))
    for kind in ("ROWS", "PROBES", "RECORDINGS"):
        group = "\n".join(f"crate::content::{module}::RULE_{kind}," for module in modules)
        bridge = bridge.replace(f"/*{kind}*/", group)
    bridge = bridge.replace("/*EVENT_KEY*/", rust_keys()) + resolution_checks
    for kind in ("FLOW_ROWS", "FLOW_TESTS"):
        group = "\n".join(
            [f"crate::content::{module}::{kind}," for module in flow_modules]
            + [f"crate::content::{module}::LATE_{kind}," for module in late_modules]
        )
        bridge = bridge.replace(f"/*{kind}*/", group)
    body = files[prefix + "mod.rs"].decode()
    marker = "    let mut v = minions::scripts();"
    if body.count(marker) != 1:
        raise ValueError("Unexpected script registration boundary")
    body = body.replace(marker, "    compiled::table();\n    compiled::flow_table();\n" + marker)
    from rule_pool_probe import install_craft_probe
    body = install_craft_probe(body, craft)
    files[prefix + "mod.rs"] = (body + "\npub mod compiled {\n" + bridge + "\n}\n").encode()
    install_accounting(files, crate, accounting_slot)
    files[f"{crate}/Cargo.toml"] += b'\n[features]\nrule-checks = []\n'
    return dict(version=1, actions=dict(counts), bindings=bindings,
                modules=len(set(modules) | set(flow_modules) | set(late_modules) | set(resolution_modules)),
                previews=len(previews), total=len(sites))
