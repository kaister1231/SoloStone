"""Faults in synthetic numeric output. No historical catalog required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trace_buffs import HEADER, audit, verify_sample


def sample(*rows):
    return ("\n".join((HEADER, *rows)) + "\n").encode("ascii")


FIRST = "722,2,1,1,0,Hand,,3,8,3,1,2,5,4,5"
SECOND = "722,2,3,1,6,Shop,11,9,19,4,5,5,5,6,6"


class TestWrites(unittest.TestCase):
    def test_known_and_missing_sources(self):
        zones, owners = audit(sample(FIRST, SECOND), 722)
        self.assertEqual(zones, {"Hand": 1, "Shop": 1})
        self.assertEqual(owners, {0, 6})

    def test_bad_identity_or_no_change(self):
        for row in (FIRST.replace("Hand", "Other"), FIRST.replace(",0,Hand", ",8,Hand"),
                    FIRST.replace("5,4,5", "3,1,2"), FIRST.replace("722", "721"),
                    FIRST.replace(",,3,", ",,-1,"), FIRST[:-2]):
            with self.subTest(row=row), self.assertRaises(ValueError):
                audit(sample(row), 722)

    def test_non_monotonic_offset(self):
        for rows in ((FIRST, FIRST), (SECOND, FIRST)):
            with self.assertRaises(ValueError):
                audit(sample(*rows), 722)

    def test_missing_tail_even_if_both_owners_remain(self):
        data = sample(FIRST, SECOND)
        _, owners = audit(data, 722)
        with self.assertRaisesRegex(ValueError, "722"):
            verify_sample(data, 722, owners)

    def test_missing_bot_writes(self):
        with self.assertRaisesRegex(ValueError, "bot-seat"):
            verify_sample(sample(FIRST), 722, {0})


if __name__ == "__main__":
    unittest.main()
