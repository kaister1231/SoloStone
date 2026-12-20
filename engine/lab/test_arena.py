import io
import json
import tempfile
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import unittest

from compare import exact, game, opening, read_header
from report import summarize


def result(mask):
    entry = {"mask": mask, "seed": 15, "seven": 0, "curve": 0}
    network = iter(range(1, 5))
    baseline = iter(range(5, 9))
    for p in range(8):
        entry[f"seat{p}"] = next(network if mask & (1 << p) else baseline)
    return entry


class TestLab(unittest.TestCase):
    def test_mirrored_results_only(self):
        report = list(summarize([result(85), result(170)]))
        self.assertIn("model_better=1", report[0])
        self.assertIn("mean=6.500", report[1])
        self.assertIn("mean=2.500", report[2])
        with self.assertRaises(ValueError):
            list(summarize([result(85), result(170) | {"curve": 4}]))
        for batch in ([], [85], [85, 85], [85, 51], [254, 1]):
            with self.assertRaises(ValueError):
                list(summarize(map(result, batch)))

    def test_match_opening(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat, match = Path(tmp) / "cat", Path(tmp) / "record"
            cat.write_bytes(b"test")
            data = dict(format="tavern-match-v1", start=-4, seed=50, rules=1,
                        catalog=sha256(b"test").hexdigest().upper(), actions=[{"move": -99}])
            match.write_text(json.dumps(data), "utf8")
            self.assertEqual(opening(match, cat), (50, 1))
            for wrong in ({"format": "other"}, {"rules": 5}, {"seed": -1}, {"catalog": "other"}):
                match.write_text(json.dumps(data | wrong), "utf8")
                with self.assertRaises(ValueError):
                    opening(match, cat)

    def test_reject_truncation_or_layout_change(self):
        with self.assertRaises(RuntimeError):
            exact(io.BytesIO(b"abc"), 4)
        with self.assertRaises(ValueError):
            read_header(io.BytesIO(b"OBS2_CARDS=123\n\n\n"))

    def test_separate_seats_and_reset(self):
        class Policy:
            def new_game(self):
                self.count = 0

            def act(self, f, c, legal):
                self.count += 1
                return self.count
        model = Policy()
        for _ in range(2):
            body = bytes(4017*4+447*4) + bytes([1])*196
            data = b"".join(bytes([seat, 255])+body for seat in (1, 2, 1, 1))
            data += bytes([255, 1, 2, 3, 4, 5, 6, 7, 8])
            proc = SimpleNamespace(stdout=io.BytesIO(data), stdin=io.BytesIO())
            _, count, _ = game(proc, model, 13, 1, 6)
            self.assertEqual(count, 4)
            self.assertEqual(proc.stdin.getvalue(), b"13 1 6 0\n1\n1\n2\n3\n")

    def test_illegal_reply_rejected_before_write(self):
        model = SimpleNamespace(new_game=lambda: None, act=lambda *args: 4)
        proc = SimpleNamespace(stdout=io.BytesIO(bytes([0, 255]) + bytes(18052)), stdin=io.BytesIO())
        with self.assertRaisesRegex(ValueError, "illegal"):
            game(proc, model, 13, 0, 1)
        self.assertEqual(proc.stdin.getvalue(), b"13 0 1 0\n")


if __name__ == "__main__":
    unittest.main()
