"""Produce a private, aggregate migration report from the pinned registration scan."""
import argparse
import json
from pathlib import Path
import sys

from rule_inventory import inventory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "native"))
from check_boundary import source_check


LABELS = {
    "battlecry": "战吼", "deathrattle": "亡语", "start_of_combat": "战斗开始",
    "rally": "进击", "avenge": "复仇", "on_sell": "出售",
    "hand_start_of_combat": "手牌战斗开始", "start_of_turn": "回合开始",
    "end_of_turn": "回合结束", "activate": "发动", "persistent_event": "持续事件",
    "on_fill_shop": "酒馆补牌", "on_event": "事件响应", "on_attach": "附加",
    "spell": "法术", "hero_power": "英雄技能", "scheduled": "延迟结算",
    "on_create": "创建", "followup": "后续效果", "after_attack": "攻击后",
    "on_stats": "属性变化", "on_merge": "合并", "discover_pick": "发现选择",
    "offer_ok": "候选筛选", "shown": "显示数值",
}
AUXILIARY = {"shown", "offer_ok"}


def summarize(rules):
    hooks = rules["hooks"]
    if rules["schema"] != 1 or set(hooks) != set(LABELS):
        raise ValueError("Review registration schema or new callback kinds")
    for row in hooks.values():
        if (any(type(n) is not int or n < 0 for n in row.values())
                or row["v1"] + row["remaining"] != row["total"]
                or row["remaining"] != row["previews"] + row["complex"] + row["unclassified"]):
            raise ValueError("Callback breakdown changed")
    for key, expected in rules["callbacks"].items():
        if sum(row[key] for row in hooks.values()) != expected:
            raise ValueError("Registration totals disagree")
    return {key: sum(row[key] for name, row in hooks.items() if name not in AUXILIARY)
            for key in ("total", "v1", "remaining")}


def render(rules, host, previous=None):
    behavior = summarize(rules)
    hooks, scripts, source = rules["hooks"], rules["scripts"], rules["source"]
    total, done, left = (behavior[key] for key in ("total", "v1", "remaining"))
    lines = [
        "# 引擎独立化进度　0.6.26",
        "",
        f"行为回调中有 **{done:,} / {total:,}** 已接入通用规则，**{left:,}** 仍待迁移。",
        "每个注册脚本的每个非空字段计一次。字段数量无法衡量开发工时，也不包含触发调度、目标选择、战斗流程和界面验收。",
        "",
        f"- 注册脚本 {scripts['total']:,} 个，其中 {scripts['without_callbacks']:,} 个未绑定回调。",
        f"- {scripts['with_v1']:,} 个脚本接入通用规则。按全部字段计，"
        f"{scripts['fully_v1']:,} 个全部接入，{scripts['partly_v1']:,} 个部分接入。",
        f"- {source['v1_slots']} 个源码位置中，{source['multi_bound_slots']} 个绑定多个字段，"
        f"{source['unbound_slots']} 个未绑定。",
        f"- 另有 {hooks['shown']['total']} 个显示字段和 {hooks['offer_ok']['total']} 个筛选字段，"
        "均单独统计。",
    ]
    if previous is not None:
        old = previous["rules"]
        summarize(old)
        if any(old["hooks"][k]["total"] != r["total"] for k, r in hooks.items()):
            raise ValueError("Cannot compare inventories with different registration counts")
        change = done - summarize(old)["v1"]
        lines.append(f"- 相对上次扫描，已接入行为字段净变化 {change:+,}。")
    lines += ["", "## 按待迁移数量排序", "",
              "| 回调 | 总数 | 已接入 | 待迁移 | 其中显式代码块 | 其余待分类 | 已联动预览 |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for name in sorted(hooks, key=lambda k: (k in AUXILIARY, -hooks[k]["remaining"], k)):
        row = hooks[name]
        label = LABELS[name] + ("（单列）" if name in AUXILIARY else "")
        lines.append(f"| {label} `{name}` | {row['total']} | {row['v1']} | {row['remaining']} | "
                     f"{row['complex']} | {row['unclassified']} | {row['previews']} |")
    lines += ["", "显式代码块只描述源码写法。其余项包括辅助函数和间接绑定，需逐类核对。"
              "已联动预览属于显示字段，单独列出以免重复计为行为。",
              "", "## 原生宿主依赖", "",
              f"- {len(host['types'])} 个反射类型，{'、'.join(host['types'])}。",
              f"- {len(host['plugins'])} 个插件声明，{'、'.join(host['plugins'])}。",
              f"- 原生启动检查仍涉及 {'、'.join(host['launch_checks'])}。",
              f"- C# 和 Rust 导出名称匹配 {host['engine_symbols']} 项。"
              "编译检查可使用引用目录。可玩会话仍需要已安装的离线宿主。",
              "", "本表来自注册扫描和源码检查。实际行为另看黑盒对照和实机记录。", ""]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New report directory")
    parser.add_argument("--previous", type=Path, help="Earlier inventory.json for the same baseline")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output directory")
    try:
        prior = json.loads(args.previous.read_text(encoding="utf8")) if args.previous else None
        host = source_check()
        rules = inventory(args.from_stage)
        text = render(rules, host, prior)
        report = dict(rules=rules, host=host, behavior=summarize(rules))
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out / "inventory.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n",
                                                 encoding="utf8")
        (args.out / "progress.md").write_text(text, encoding="utf8")
    except (Exception, SystemExit) as exc:
        sys.exit(f"Migration report failed ({type(exc).__name__}). Check the pinned QA inputs, "
                 "toolchain, source checks and report directory.")
    print("Behavior callbacks", report["behavior"], "host types", len(host["types"]))


if __name__ == "__main__":
    main()
