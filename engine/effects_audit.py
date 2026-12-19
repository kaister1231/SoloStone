"""Compare private QA observations to the frozen catalog and 0.6.26 gift layouts."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
from uuid import uuid4

import candidate
import code_stage
from engine_pair import BASE, LAB, plain_file
from legacy import stage

# 0.6.26 and the newer season must not share an expected keyword set.
STATUS = {
    "TAUNT": "嘲讽", "DIVINE_SHIELD": "圣盾", "REBORN": "复生", "VENOMOUS": "烈毒",
    "POISONOUS": "剧毒", "WINDFURY": "风怒", "STEALTH": "潜行", "MAGNETIC": "磁力",
    "IMMUNE": "免疫", "IMMUNE_ATTACKING": "攻击时免疫", "CLEAVE": "顺劈",
    "MEGA_WINDFURY": "超级风怒（历史）",
}
BONUS = {"TAUNT", "DIVINE_SHIELD", "REBORN", "VENOMOUS", "WINDFURY", "STEALTH"}
CASE_HEADER = ["关键词", "0.6.26 验收信号", "已测范围或版本差异", "待实机核对的画面"]
CASES = [
    ["嘲讽", "TAUNT", "优先选择可见嘲讽，固定种子多次取样命中两名候选", "护框出现与清除，攻击落点"],
    ["圣盾", "DIVINE_SHIELD", "挡住烈毒或剧毒，生命不变，盾消失", "盾层亮起、破盾、重获，不能伴随错误扣血"],
    ["复生", "REBORN", "普通样本换新实体、1 血，清除额外攻血、外加圣盾及嘲讽，不再复生", "旧实体退场和新实体入场顺序。自带能力、持续光环与完整复生另验"],
    ["烈毒", "VENOMOUS", "单击打盾保留，实际伤害后消耗。同次顺劈两侧可分别致死", "毒效消耗一次，受击、破盾及死亡目标逐一对应"],
    ["剧毒", "POISONOUS", "先破盾，随后连续两次有效命中均致死", "连续两次毒效，第一击后状态保留"],
    ["风怒", "WINDFURY", "两次攻击之间有独立伤害帧，目标 9 → 6 → 3", "两次移动和两次扣血逐击交替。历史四击标记只查编码"],
    ["潜行", "STEALTH", "排除潜行目标，主动出手后可被选中", "遮罩在主动攻击时解除，独立于随机关键词池"],
    ["坚韧", "0.6.26 未定义", "37.2 对照项，未执行。防守承受 9 点时预期扣 5，主动攻击受 9 点反击预期扣 9", "单列防守减伤和主动反击，不用同名增益代替"],
    ["磁力", "MAGNETIC / ATT", "宿主继承属性与嘲讽，核对来源实体，部件库存 3 → 2 → 3 → 3", "左侧吸附、宿主附魔和出售清理。回池时点在合体"],
    ["免疫", "IMMUNE / IMMUNE_WHILE_ATTACKING", "一般免疫挡伤。攻击免疫仅挡反击，随后挨打扣血", "两种保护的出现与消失。敌方指定限制待核"],
    ["顺劈", "CLEAVE / 相邻实体", "中间破盾，两侧被烈毒击杀，第四个目标无伤", "同次打击的三处反馈，适配器跳过单独的顺劈标记"],
    ["额外关键词", "实际获授的单项标记", "分别只留一个缺项，六种均能获得。旧池含潜行，37.2 用坚韧替换潜行", "按抽到的关键词核对表现，不能要求统一图标"],
]


def statuses(cards, lines):
    flags, base = {}, {}
    for line in lines:
        kind, _, body = line.lstrip(".").partition("|")
        if kind == "STATUS":
            key, wire, bonus = body.split("|")
            expected = "IMMUNE_WHILE_ATTACKING" if key == "IMMUNE_ATTACKING" else key
            if key in flags or wire != expected or bonus != str(int(key in BONUS)):
                raise ValueError("Keyword alias, pool or multiplicity changed")
            flags[key] = wire
        elif kind == "BASE":
            key, traits = body.split("|")
            names = traits.split(",") if traits else []
            if key in base or not set(names) <= STATUS.keys():
                raise ValueError("Invalid base keyword entry")
            base[key] = [STATUS[n] for n in names]
    if flags.keys() != STATUS.keys() or base.keys() != {d["id"] for d in cards if d["kind"] == "minion"}:
        raise ValueError("Incomplete keyword or minion coverage")
    return base


def probe(fixture):
    env = candidate.build_env()
    env[candidate.CATALOG] = str(fixture)
    env["TAVERN_QA_EFFECTS"] = "1"
    # No client, sidecar or DLL export. Only a cfg(test) target can emit these.
    command = ["cargo", "test", "--workspace", "--lib", "--locked", "--offline", "--release",
               "--quiet", "--target-dir", candidate.ROOT / "qa-target",
               "--features", "tavern-catalog/qa-fixture", "projection::", "--",
               "--nocapture", "--test-threads=1"]
    result = subprocess.run(command, env=env, cwd=candidate.HERE / "crates",
                            stdout=subprocess.PIPE, encoding="utf-8")
    if result.returncode:
        raise RuntimeError("Projection tests failed. Run the private test suite without capture.")
    # Run serially. Cargo prints test progress immediately before a row.
    return result.stdout.splitlines()


def frozen_layouts(bridge):
    body = bridge.split("const GIFT_LAYOUTS:", 1)[1].split("fn gift_fields", 1)[0]
    layouts = {}
    values = {"Printed": "", "Remaining(2)": "1", "GrowthAttack": "2", "GrowthHealth": "3",
              "Battlecries": "11", "Deathrattles": "13", "Spells": "17", "Discards": "19"}
    for src, effect, row in re.findall(r'\("([^"]+)",\s*"([^"]+)",\s*\[([^\]]+)\]\)', body):
        if src in layouts:
            raise ValueError("Duplicate baseline layout")
        slots = row.replace("Printed;4", "Printed,Printed,Printed,Printed").split(",")
        if len(slots) != 4:
            raise ValueError("Bad baseline slots")
        layouts[src] = [effect] + [values[s.strip()] for s in slots]
    return layouts


def validate(cards, expected, lines):
    observed, layouts = {}, {}
    for line in lines:
        tag, _, body = line.lstrip(".").partition("|")
        if tag == "HOOK":
            key, hooks, cost = body.split("|")
            if key in observed or (int(cost) >= 0) != ("activate" in hooks.split(",")):
                raise ValueError("Invalid registry entry")
            observed[key] = (hooks.split(",") if hooks else [], int(cost))
        elif tag == "LAYOUT":
            key, *fields = body.split("|")
            if key in layouts:
                raise ValueError("Duplicate attachment")
            layouts[key] = fields
    gifts = {d["id"] for d in cards if d["kind"] == "dark_gift"}
    if len(cards) != len(observed) or set(observed) != {d["id"] for d in cards}:
        raise ValueError("Missing, duplicate or extra catalog entry")
    for d in cards:
        if d["reachable"] and "CHOOSE_ONE" in d["keywords"] and "choose_one" not in observed[d["id"]][0]:
            raise ValueError("Reachable choose-one definition missing its handler")
    if set(layouts) != gifts or not expected.keys() <= gifts:
        raise ValueError("Incomplete gift observations")
    for key in gifts:
        if layouts[key] != expected.get(key, [""]):
            raise ValueError("Gift effect or dynamic fields differ from 0.6.26")
        if key not in expected and "scheduled" not in observed[key][0]:
            raise ValueError("Unmapped gift without a delayed task")
    return observed


# These are search aids, not an estimate of trigger counts or an execution log.
MARKERS = {
    "宝石成长": r"\bgem_bonus\s*\(|\bstats\.gem_(?:atk|hp)\s*[-+*/]?=(?!=)",
    "宝石施加": r"\b(?:play_gem(?:_perm|_sized|_inner)?|gems_on)\s*\(",
    "法术成长": r"\bstats\.spell_(?:atk|hp)\s*[-+*/]?=(?!=)",
    "法术加成取值": r"\bspell_extra\s*\(",
    "法术施加": r"\bspell_buff\s*\(",
    "属性": r"\b(?:buff|buff_inner|add_stats|add_stats_under_tavern_held|set_stats|buff_perm)\s*\(",
    "临时": r"\b(?:buff_temp|give_kw_temp|clear_temp|add_temp)\s*\(",
    "关键词": r"\b(?:give_kw(?:_perm)?|give_random_bonus_keyword)\s*\(|\.kw\.(?:set|clear)\(",
    "附着": r"\b(?:attach|attach_gifts|magnetize)\s*\(",
    "继承与光环": r"\b(?:apply_bonuses(?:_to)?|apply_tavern_bonuses|merge_golden|bump_player_stat|add_tavern_turn_bonus)\s*\(",
    "属性直接写入": r"\.(?:atk|hp|max_hp)\s*[-+*/]?=(?!=)",
}
PATTERNS = {key: re.compile(value) for key, value in MARKERS.items()}


def scan(files, ids):
    mentions, sites = defaultdict(list), []
    for path, data in sorted(files.items()):
        if not path.endswith(".rs"):
            continue
        path = path.removeprefix(code_stage.CRATE + "/src/")
        for number, raw in enumerate(data.decode("utf-8").splitlines(), 1):
            line = raw.partition("//")[0]
            loc = f"{path}:{number}"
            for key in set(re.findall(r'"([A-Za-z0-9_]+)"', line)) & ids:
                mentions[key].append(loc)
            hits = [k for k, pattern in PATTERNS.items() if pattern.search(line)]
            if hits:
                sites.append([loc, "、".join(hits)])
    return mentions, sites


def inventory(cards, hooks, layouts, mentions, base):
    for d in cards:
        key = d["id"]
        callbacks, cost = hooks[key]
        gift = layouts.get(key)
        labels = []
        kind = d["kind"]
        # Include unclassified, unreachable, generated and golden entries too.
        if kind == "minion":
            labels.append("随从")
            labels.extend(base[key])
            if d["golden"]:
                labels.append("三连关联")
            if cost >= 0:
                labels.append("发动")
        if kind == "dark_gift":
            labels.append("黑暗之赐")
            if not gift:
                labels.append("缺映射")
            elif any(gift[1:]):
                labels.append("动态槽")
        printed = "CHOOSE_ONE" in d["keywords"]
        if printed or "choose_one" in callbacks:
            labels.append("抉择")
            if printed != ("choose_one" in callbacks):
                labels.append("抉择差异")
        text = " ".join(d.get(k) or "" for k in ("text", "text_zh", "text_alt", "text_alt_zh"))
        if kind == "minion" and re.search(r"(?:发动|activate)\s*[（(]\d+", text, re.I) and cost < 0:
            labels.append("缺发动脚本")
        if re.search(r"同时拥有两种效果|both effects|both options", text, re.I):
            labels.append("双选来源线索")
        if re.search(r"鲜血宝石|blood gems?", text, re.I) or "鲜血宝石" in d["name_zh"]:
            labels.append("宝石相关")
        if re.search(r"酒馆法术|tavern spells?", text, re.I) or kind == "tavern_spell":
            labels.append("法术相关")
        if re.search(r"[+＋]|翻倍|属性值|攻击力|生命值|\bstats\b|\bdouble\b", text, re.I):
            labels.append("数值线索")
            if kind == "minion":
                labels.append("随从数值线索")
        if "AURA" in d["keywords"]:
            labels.append("光环")
        if "listens_in_hand" in callbacks or "hand_start_of_combat" in callbacks:
            labels.append("手牌触发")
        refs = mentions.get(key, [])
        if not refs and d["normal"]:
            refs = ["普通版 " + ref for ref in mentions.get(d["normal"], [])]
        yield [d["name_zh"] or d["name"], key, kind, "金色" if d["normal"] else "普通或独立",
               d["tier"], "是" if d["reachable"] else "否", "、".join(labels),
               cost if cost >= 0 else "", d["golden"] or d["normal"],
               ", ".join(callbacks), ", ".join(d["keywords"]), gift[0] if gift else "",
               " / ".join(n or "·" for n in gift[1:]) if gift else "", ", ".join(refs)]


HEADER = ["名称", "定义", "类别", "版本", "星级", "可达标记", "筛选", "发动费用", "金色或普通关联",
          "已注册处理", "定义关键词", "附魔映射", "四槽取样", "规则引用位置"]
SITE_HEADER = ["历史规则相对位置", "匹配项"]


def save(rows, sites):
    directory = LAB / "checks" / ("effects-" + uuid4().hex[:12])
    directory.mkdir(parents=True, exist_ok=False)
    for name, header, values in [("catalog", HEADER, rows), ("sites", SITE_HEADER, sites),
                                 ("keywords", CASE_HEADER, CASES)]:
        with (directory / (name + ".csv")).open("x", encoding="utf-8-sig", newline="") as out:
            writer = csv.writer(out)
            writer.writerow(header)
            for row in values:
                writer.writerow("'" + v if isinstance(v, str) and v.lstrip().startswith(
                    ("+", "=", "-", "@")) else v for v in row)
    template = (candidate.HERE / "effects_report.html").read_text(encoding="utf-8")
    payload = json.dumps([HEADER, rows, SITE_HEADER, sites, CASE_HEADER, CASES],
                         ensure_ascii=False).replace("<", r"\u003c")
    (directory / "index.html").write_text(template.replace("/*PRIVATE_DATA*/", payload), encoding="utf-8")
    print("Local only:", directory.name + "/index.html")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, required=True)
    parser.add_argument("--report", action="store_true", help="Create a private searchable index and CSVs")
    args = parser.parse_args()
    root = args.from_stage.absolute() / "observed"
    fixture = plain_file(root / stage.CRATE / "data/cards.json")
    files = stage.sources(root)
    stage.check("Private 0.6.26 fixture", files, BASE["prepared_sha256"])
    cards = json.loads(files[fixture.relative_to(root).as_posix()])["cards"]
    bridge = stage.read(plain_file(root.parent / "bridge.rs"))
    if sha256(bridge).hexdigest() != BASE["bridge_sha256"]:
        raise ValueError("Unexpected reference bridge")
    expected = frozen_layouts(bridge.decode("utf-8"))
    if len(expected) != 46:
        raise ValueError("Unexpected number of frozen layouts")
    observed = probe(fixture)
    hooks = validate(cards, expected, observed)
    base = statuses(cards, observed)
    mentions, sites = scan(code_stage.check_code(code_stage.CODE), set(hooks))
    rows = list(inventory(cards, hooks, expected, mentions, base))
    labels = Counter(tag for row in rows for tag in set(row[6].split("、")) if tag)
    print("Registry", len(rows), "search hits (lines)", len(sites), dict(labels))
    print("Rule and encoder probes only. Native rendering unverified.")
    if args.report:
        save(rows, sites)


if __name__ == "__main__":
    main()
