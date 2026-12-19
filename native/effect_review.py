"""Reconcile one ordinary Power.log with its unmodified lint_match JSON.

A task-side attribute change is evidence of processing the change. It is not
evidence that a separate animation was requested, started or displayed.
"""
import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import sys

if __package__:
    from . import lint_match as lint
else:
    import lint_match as lint


class Observed(lint.Scan):
    """Keep the original scanner's decisions and add per-stream block addresses."""

    def __init__(self):
        super().__init__()
        self.serial = 0
        self.path = []
        self.sites = {}
        self.spells = []
        self.tags = []

    def scope(self):
        # Root writes before and after a top-level block cannot pair either.
        return tuple(self.path) or ((self.serial, "root", 0, 0),)

    def read(self, s, line, clock, kind="Power"):
        closing = self.fx[-1] if s.startswith("SUB_SPELL_END") and self.fx else None
        super().read(s, line, clock, kind)
        if kind == "EntityChoices":
            return
        if s.startswith("BLOCK_START"):
            self.serial += 1
            block = self.stack[-1]
            target = lint.entity(s, "Target=") if "Target=" in s else 0
            self.path.append((self.serial, block["kind"], block["src"], target))
        elif s.startswith("BLOCK_END") and self.path:
            self.path.pop()
        elif s.startswith("TAG_CHANGE"):
            events = self.stack[-1]["events"]
            if events and events[-1][3]["line"] == line:
                self.sites[line] = self.scope()
                # Lint groups buffs on the same target. Check every component
                # too, including its absolute value and position relative to FX.
                tag, target, delta, site = events[-1]
                value = lint.number(dict(lint.FIELD.findall(s)).get("value", "0"))
                key = (self.scope(), site["turn"], site["phase"], target, tag, delta, value)
                self.tags.append((line, key))
        elif s.startswith("SUB_SPELL_START"):
            self.fx[-1]["scope"] = self.scope()
        elif closing:
            site = closing["site"]
            signature = (site["turn"], site["phase"], closing["scope"], closing["resource"],
                         closing["src"], tuple(closing["targets"]))
            if (not closing["resource"] or closing["count"] != len(closing["targets"])
                    or closing["scope"] != self.scope()):
                signature = None
            self.spells.append((site["line"], signature))

    def writes(self):
        for e in self.changes:
            yield e["line"], (self.sites[e["line"]], e["turn"], e["phase"], e["source"],
                               e["target"], e["kind"], e["detail"], e["evidence"])


def pair_lines(sent, received):
    """Pair equal occurrences once, within a game. Never use earlier task lines."""
    tasks = defaultdict(deque)
    for line, key in sorted(received):
        if key is not None:
            tasks[key].append(line)
    paired = {}
    for line, key in sorted(sent):
        queue = tasks.get(key)
        while queue and queue[0] <= line:
            queue.popleft()
        if queue:
            paired[line] = queue.popleft()
    return paired


def validate(game, state, tasks, alerts):
    if (game["events"] != state.changes or game["blocks"] != dict(state.blocks)
            or game["samples"] != dict(state.samples)
            or game["counts"] != dict(Counter(row["level"] for row in alerts))):
        raise ValueError("Power.log and lint summary disagree")
    # Reference games may promote a STAT to high without changing its location.
    def keys(rows):
        return Counter(tuple(row.get(k) for k in
                       ("rule", "turn", "phase", "line", "time", "source", "target")) for row in rows)
    if keys(alerts) != keys(lint.check(state, tasks, {})):
        raise ValueError("Power.log and lint findings disagree")


def entity_id(label):
    value = int(label.rsplit("#", 1)[1])
    return value or None


def review_game(game, state, tasks, alerts):
    validate(game, state, tasks, alerts)
    pairs = pair_lines(state.writes(), tasks.writes())
    components = pair_lines(state.tags, tasks.tags)
    effects = pair_lines(state.spells, tasks.spells)
    # Preserve the pair totals even when a task overtakes an earlier change
    # or a named effect in the same dispatch stream.
    reordered = []
    last_task = 0
    for line, task in sorted((components | effects).items()):
        if task < last_task:
            reordered.append(dict(line=line, task_line=task, expected_after=last_task))
        last_task = max(last_task, task)
    high = {row["line"] for row in alerts if row["level"] == "高"}
    rows = []
    groups = Counter()
    for e in state.changes:
        line = e["line"]
        task = pairs.get(line)
        if e["evidence"] and task:
            continue
        # The source of an enclosing attack is not necessarily the buff giver.
        if line in high:
            priority = "high"
        elif not task:
            priority = "task_gap" if tasks.total else "unobserved"
        else:
            priority = "review"
        reason = "presentation_unlinked" if not e["evidence"] else "task_unlinked"
        block = state.sites[line][-1]
        groups[priority, reason, e["phase"], e["block"], e["detail"]] += 1
        rows.append(dict(priority=priority, reason=reason, line=line, turn=e["turn"],
                         phase=e["phase"], block=e["block"], block_index=block[0],
                         block_source=entity_id(e["source"]), target=entity_id(e["target"]),
                         change=e["detail"], presentation=e["evidence"] or None,
                         task_line=task))
    priorities = ("high", "task_gap", "unobserved", "review")
    summary = [dict(priority=p, reason=r, phase=phase, block=b, change=delta, count=count)
               for (p, r, phase, b, delta), count in sorted(
                   groups.items(), key=lambda item: (priorities.index(item[0][0]), -item[1], item[0]))]
    return dict(game=game["game"], lint_counts=dict(game["counts"]),
                lint_rules=dict(Counter(a["rule"] for a in alerts)),
                writes=len(state.changes),
                with_presentation=sum(bool(e["evidence"]) for e in state.changes),
                task_stream=bool(tasks.total), task_writes=len(tasks.changes) if tasks.total else None,
                paired_writes=len(pairs),
                component_count=len(state.tags), component_tasks=len(tasks.tags) if tasks.total else None,
                paired_components=len(components),
                component_gaps=[line for line, _ in state.tags if line not in components],
                named_sent=len(state.spells), named_tasks=len(tasks.spells) if tasks.total else None,
                named_paired=len(effects), reordered=reordered,
                named_unpaired_lines=[line for line, _ in state.spells if line not in effects],
                groups=summary, review=sorted(rows, key=lambda row: row["line"]))


def review(power, report):
    scans = lint.parse(power, scan=Observed)
    games = report["games"]
    ids = [f"1.{n+1}" for n in range(len(scans))]
    if not scans or [g["game"] for g in games] != ids:
        raise ValueError("Expected lint output for this single Power.log")
    alerts = defaultdict(list)
    for row in report["alerts"]:
        if row["game"] not in ids and row["game"] != "插件":
            raise ValueError("Unknown lint game")
        alerts[row["game"]].append(row)
    results = [review_game(game, state, tasks, alerts[game["game"]])
               for game, (state, tasks) in zip(games, scans)]
    return dict(schema=1, rendering="unobserved", games=results)


def incomplete(game):
    return (not game["task_stream"] or game["lint_counts"].get("高", 0) > 0
            or game["lint_rules"].get("TAIL", 0) > 0 or bool(game["reordered"])
            or not (game["writes"] == game["paired_writes"] == game["task_writes"])
            or not (game["component_count"] == game["paired_components"] == game["component_tasks"])
            or not (game["named_sent"] == game["named_paired"] == game["named_tasks"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("power", type=Path)
    parser.add_argument("--lint", type=Path, required=True, help="lint_match JSON for this log")
    parser.add_argument("--out", type=Path, required=True, help="New private JSON file")
    parser.add_argument("--strict", action="store_true", help="Fail on high game findings or incomplete task pairs")
    args = parser.parse_args()
    try:
        result = review(args.power, json.loads(args.lint.read_text(encoding="utf-8-sig")))
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2)
            output.write("\n")
    except (OSError, KeyError, IndexError, TypeError, ValueError) as exc:
        print("Review failed:", exc, file=sys.stderr)
        return 2
    for g in result["games"]:
        print(f"Game {g['game']}  writes {g['writes']}  linked events {g['with_presentation']}  "
              f"paired writes {g['paired_writes']}  components {g['paired_components']}/{g['component_count']}  "
              f"named pairs {g['named_paired']}/{g['named_sent']}  "
              f"review {len(g['review'])}  reordered {len(g['reordered'])}  rendering unobserved")
    return int(args.strict and any(incomplete(g) for g in result["games"]))


if __name__ == "__main__":
    sys.exit(main())
