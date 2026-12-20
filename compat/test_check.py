import unittest
from check import classify, parse

HEADER = 'Region!STRING:0|BuildId!DEC:4|VersionsName!String:0\n'
ROWS = 'us|260747|37.2.2.260747.258741\neu|258741|37.2.0.258741'


class Compatibility(unittest.TestCase):
    def test_policy(self):
        for v, outcome in [('37.2.0','baseline'), ('37.2.2','patch'), ('37.3.0','minor-review'),
                           ('37.1.9','blocked'), ('38.0.0','blocked')]:
            self.assertEqual(classify(v, '0.7.0'), outcome)
        self.assertEqual(classify('37.2.2', '0.7.1'), 'host-review')
        for v in ('37.2.02','37.2.x','37.2.0\n'):
            with self.assertRaises(ValueError):
                classify(v, '0.7.0')

    def test_staggered(self):
        self.assertEqual(parse(HEADER + ROWS), {'us':('37.2.2','260747'), 'eu':('37.2.0','258741')})

    def test_invalid_feed(self):
        for rows in ('', ROWS.replace('eu','us'), ROWS.replace('us|260747','us|20')):
            with self.assertRaises(ValueError):
                parse(HEADER + rows)
