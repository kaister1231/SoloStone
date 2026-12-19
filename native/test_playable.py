"""Synthetic faults for the two-lobby ABI check. No DLLs or catalog needed."""
import os
import unittest
from unittest.mock import Mock, patch

import check_playable as check


def draft():
    return [["M", "0", "0", "1", "30", "0", "6", "1", "3", "0", "8", "0"]] + [
        row for i in range(4) for row in (
            ["C", str(i), f"hero{i}"], ["Q", str(i)], ["A", str(30+i), "pick", str(i)])]


def records(raw):
    return Mock(run=Mock(side_effect=[(len(raw), b""), (len(raw), raw), (len(raw), raw)]))


REPLAY = b"R|1|opponent|1|30|2|3\nF\nU|1|1|1|unit|1|2|3|3|\nF\n"
RESULT = [["L", "1", "opponent", "失利", "3"]]


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        self.log = ["Local session engine verified ABCDEF123456", "Offline lobby bindings ready",
                    "Native table staged", "Mulligan submit 1 n=1"]
        self.actions = "Game entity=TB_BaconShop local=True friendly=True input=OPTION options=True"
        for i, (gold, count) in enumerate(((3, 4), (0, 4), (0, 4), (4, 5)), 3):
            message = (f"Table readback revision={i} board=True hero=True gold={gold}/{gold} "
                       f"entities={count}/{count} visible={count}")
            self.log.extend([self.actions, message[:-1] + "1", self.actions, message])
            if i != 6:
                option = ("6 11 -1 0", "8 0 -1 1", "0 0 -1 0")[i-3]
                self.log.append(f"Option {i} {option}")

    def inspect(self, messages):
        return check.readback(("[Info   :Local Lobby Preview] " + line for line in messages),
                              "abcdef123456" + "0" * 52)

    def test_wait_for_stable_readback(self):
        self.assertEqual(self.inspect(self.log), [(3, 3, 4), (4, 0, 4), (5, 0, 4), (6, 4, 5)])

    def test_partial_stale_or_mixed_evidence(self):
        for old, new in (("ABCDEF123456", "ABCDEF111111"), ("Mulligan submit", "No submit"),
                         ("gold=3/3", "gold=5/5"), ("Option 4", "Option 3"),
                         ("Option 5 0", "Option 5 2"), ("visible=5", "visible=1"),
                         ("options=True", "options=False"), ("revision=6", "revision=7")):
            with self.subTest(change=old), self.assertRaises(RuntimeError):
                self.inspect([line.replace(old, new) for line in self.log])
        for boundary in ("Table closed destination=BACON", "Native table staged", self.log[0]):
            with self.subTest(boundary=boundary), self.assertRaises(RuntimeError):
                self.inspect(self.log[:-4] + [boundary] + self.log[-4:])


class PlayableTests(unittest.TestCase):
    def test_clean_restart_and_residual_state(self):
        lib = Mock(run=Mock(return_value=(0, b"")))
        self.assertEqual(check.draft(lib, draft()), "hero0")
        self.assertEqual([c.args[0].op for c in lib.run.call_args_list], list(check.RECORDS))
        for tag in ("H", "B", "I", "S", "DUEL", "L", "Z"):
            with self.subTest(tag=tag), self.assertRaises(RuntimeError):
                check.draft(lib, draft() + [[tag]])

    def test_preselected_hero_or_stale_replay(self):
        view = draft()
        view[0][1] = "1"
        with self.assertRaises(RuntimeError):
            check.draft(Mock(), view)
        lib = Mock(run=Mock(side_effect=lambda c: (int(c.op == "lobby_replay"), b"")))
        with self.assertRaisesRegex(RuntimeError, "lobby_replay"):
            check.draft(lib, draft())

    def test_replay_rejects_wrong_turn_result_and_empty_frames(self):
        self.assertEqual(check.replay(records(REPLAY), "1", RESULT), 2)
        for raw in (b"", REPLAY.replace(b"R|1", b"R|2"), REPLAY.replace(b"|2|3\n", b"|1|3\n"),
                    REPLAY.replace(b"|2|3\n", b"|2|4\n"), b"R|1|opponent|1|30|2|3\nF\n"):
            with self.subTest(raw=raw), self.assertRaises(RuntimeError):
                check.replay(records(raw), "1", RESULT)

    def test_record_is_repeatable(self):
        n = len(REPLAY)
        lib = Mock(run=Mock(side_effect=[(n, b""), (n, REPLAY), (0, b"")]))
        with self.assertRaisesRegex(RuntimeError, "consumed"):
            check.replay(lib, "1", RESULT)

    def test_final_place_must_match_complete_standings(self):
        view = [["M", "8", "9", "2", "0", "0", "1", "1", "3", "8", "7", "1"]]
        view += [["Z", str(i), str(8-i)] for i in range(8)]
        self.assertEqual(check.placement(view), 8)
        for bad in (view[:-1], view[:-1] + [view[2]], view[:-1] + [["Z", "7", "8"]]):
            with self.assertRaises(RuntimeError):
                check.placement(bad)
        view[0][9] = "1"
        with self.assertRaises(RuntimeError):
            check.placement(view)

    def test_receipt_failure_prevents_loading(self):
        pair = Mock()
        pair.resolve.side_effect = ValueError("wrong hash")
        with patch.object(check.engine_pair, "load", return_value=pair), patch.object(check, "Library") as load:
            with self.assertRaisesRegex(ValueError, "wrong hash"):
                check.verified_run()
            pair.resolve.assert_called_once_with("new")
            load.assert_not_called()

    def test_catalog_scoped_to_candidate_and_restored_after_failure(self):
        pair = Mock()
        pair.resolve.return_value = ("verified", "digest", "fixture")
        with patch.dict(os.environ, {check.CATALOG: "prior"}), \
                patch.object(check.engine_pair, "load", return_value=pair), \
                patch.object(check, "Library") as load, patch.object(check, "exercise") as run:
            def abort(lib):
                self.assertEqual(os.environ[check.CATALOG], "fixture")
                self.assertIs(lib, load.return_value)
                raise RuntimeError("abort")
            run.side_effect = abort
            with self.assertRaisesRegex(RuntimeError, "abort"):
                check.verified_run()
            load.assert_called_once_with("verified")
            self.assertEqual(os.environ[check.CATALOG], "prior")


if __name__ == "__main__":
    unittest.main()
