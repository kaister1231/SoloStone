"""Synthetic Power.log, including damage, late tasks, sibling blocks and restarts."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import effect_review as review
import lint_match as lint

TURN = "TAG_CHANGE Entity=1 tag=TURN value=2"
PHASE = "TAG_CHANGE Entity=1 tag=BACON_IN_COMBAT_PHASE value=1"
UNIT = ["FULL_ENTITY - Creating ID=7 CardID=private_label", "tag=CARDTYPE value=MINION",
        "tag=ZONE value=PLAY", "tag=ATK value=2", "tag=HEALTH value=3", "tag=DAMAGE value=0"]
START = "BLOCK_START BlockType=TRIGGER Entity=5 Target=7"
END = "BLOCK_END"
INC = "TAG_CHANGE Entity=7 tag=ATK value=3"
HIT = "TAG_CHANGE Entity=7 tag=DAMAGE value=1"
FX = ["SUB_SPELL_START - SpellPrefabGUID=private_effect:test Source=5 TargetCount=1",
      "Targets[0] = 7", "SUB_SPELL_END"]


def match(events, tasks=None):
    def records(stream, entries):
        return "".join(f"12:34:56 {stream}.DebugPrintPower() - {e}\n" for e in [*UNIT, TURN, *entries])
    text = ("12:34:56 GameState.DebugPrintPower() - CREATE_GAME\n"
            "12:34:56 GameState.DebugPrintGame() - GameType=GT_BATTLEGROUNDS\n")
    return text + records("GameState", events) + (records("PowerTaskList", tasks) if tasks is not None else "")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.power = root / "Power.log"
        self.lint = root / "验收明细.json"
        self.dest = root / "summary.json"

    def generate(self, text):
        self.power.write_text(text, encoding="utf-8")
        with redirect_stdout(StringIO()):
            lint.run([self.power], None, None, self.power.parent)
        return json.loads(self.lint.read_bytes())

    def run_review(self, text):
        return review.review(self.power, self.generate(text))["games"][0]

    def test_keep_original_scope_and_denominators(self):
        events = [INC, START, *FX, INC[:-1] + "4", END]
        report = review.review(self.power, self.generate(match(events, events)))
        game, = report["games"]
        self.assertEqual(report["rendering"], "unobserved")
        self.assertNotIn("private_", json.dumps(report))
        self.assertEqual(game["writes"], 2)
        self.assertEqual(game["paired_writes"], 2)
        self.assertEqual(game["with_presentation"], 1)
        self.assertEqual(game["named_paired"], 1)
        self.assertEqual(game["lint_rules"], {"STAT": 1})
        row, = game["review"]
        self.assertLess(row["line"], row["task_line"])
        self.assertIsNone(row["block_source"])
        self.assertEqual(row["target"], 7)
        self.assertEqual(row["reason"], "presentation_unlinked")
        self.assertFalse(review.incomplete(game))

    def test_sibling_parent_phase_and_source_mismatch(self):
        events = [START, *FX, INC, END, START, END]
        for changed in ([START, END, START, *FX, INC, END],
                        [START.replace("Entity=5", "Entity=6"), *events[1:]],
                        [START.replace("Target=7", "Target=9"), *events[1:]],
                        [START, *events, END], [PHASE, *events], [TURN[:-1] + "3", *events]):
            with self.subTest(changed=changed):
                game = self.run_review(match(events, changed))
                self.assertEqual(game["paired_writes"], 0)
                self.assertEqual(game["named_paired"], 0)
                self.assertEqual(game["review"][0]["priority"], "task_gap")
                self.assertTrue(review.incomplete(game))

    def test_separate_games_never_lend_tasks(self):
        events = [START, *FX, INC, END]
        text = match(events, []) + match([], events)
        first, second = review.review(self.power, self.generate(text))["games"]
        self.assertEqual(first["named_paired"], 0)
        self.assertEqual(second["named_tasks"], 1)
        self.assertTrue(review.incomplete(first) and review.incomplete(second))

    def test_missing_task_stream_is_not_an_observed_zero(self):
        game = self.run_review(match([INC]))
        self.assertIsNone(game["named_tasks"])
        self.assertIsNone(game["task_writes"])
        self.assertEqual(game["review"][0]["priority"], "unobserved")
        self.assertTrue(review.incomplete(game))

    def test_no_match_for_reused_or_early_tasks(self):
        self.assertEqual(review.pair_lines([(8, "x"), (9, "x")], [(5, "x"), (13, "x")]), {8: 13})
        game = self.run_review(match([START, *FX, *FX, END], [START, *FX, END]))
        self.assertEqual((game["named_sent"], game["named_tasks"], game["named_paired"]), (2, 1, 1))
        self.assertTrue(review.incomplete(game))

    def test_named_effect_reordered_relative_to_its_change(self):
        game = self.run_review(match([START, *FX, INC, END], [START, INC, *FX, END]))
        self.assertEqual((game["paired_writes"], game["named_paired"]), (1, 1))
        crossing, = game["reordered"]
        self.assertLess(crossing["task_line"], crossing["expected_after"])
        self.assertTrue(review.incomplete(game))

    def test_merged_buffs_do_not_hide_interleaved_or_missing_tasks(self):
        second = INC[:-1] + "4"
        events = [START, INC, *FX, second, END]
        good = self.run_review(match(events, events))
        self.assertEqual((good["writes"], good["paired_components"]), (1, 2))
        self.assertFalse(review.incomplete(good))
        late = self.run_review(match(events, [START, INC, second, *FX, END]))
        self.assertEqual((late["paired_writes"], late["named_paired"]), (1, 1))
        self.assertTrue(late["reordered"])
        self.assertTrue(review.incomplete(late))
        single = self.run_review(match(events, [START, *FX, second, END]))
        self.assertEqual(len(single["component_gaps"]), 2)
        self.assertTrue(review.incomplete(single))

    def test_same_increment_on_wrong_initial_value(self):
        events = [START, INC, END]
        text = match(events, [START, INC[:-1] + "4", END])
        game = self.run_review(text.replace("PowerTaskList.DebugPrintPower() - tag=ATK value=2",
                                            "PowerTaskList.DebugPrintPower() - tag=ATK value=3"))
        self.assertEqual((game["paired_writes"], game["paired_components"]), (1, 0))
        self.assertTrue(review.incomplete(game))

    def test_damaged_or_truncated_log_not_passed(self):
        for events in ([START, HIT, END], [START, INC], [START, FX[0], "SUB_SPELL_END", END]):
            with self.subTest(events=events):
                self.assertTrue(review.incomplete(self.run_review(match(events, events))))

    def test_stale_lint_and_modified_totals_rejected(self):
        report = self.generate(match([INC], [INC]))
        self.power.write_text(match([HIT], [HIT]), encoding="utf-8")
        with self.assertRaises(ValueError):
            review.review(self.power, report)
        report = self.generate(match([INC], [INC]))
        report["games"][0]["counts"] = {}
        report["alerts"] = []
        with self.assertRaises(ValueError):
            review.review(self.power, report)

    def test_strict_cli_protects_input_and_previous_output(self):
        self.generate(match([INC]))
        before = self.lint.read_bytes()
        argv = ["effect_review.py", str(self.power), "--lint", str(self.lint),
                "--out", str(self.dest), "--strict"]
        with patch.object(sys, "argv", argv), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            self.assertEqual(review.main(), 1)
            self.assertEqual(before, self.lint.read_bytes())
            self.dest.write_bytes(b"keep me")
            self.assertEqual(review.main(), 2)
            self.assertEqual(self.dest.read_bytes(), b"keep me")


if __name__ == "__main__":
    unittest.main()
