import unittest
from check import assess, log_versions, classify, parse

HEADER = 'Region!STRING:0|BuildId!DEC:4|VersionsName!String:0\n'
ROWS = 'us|260747|37.2.2.260747.258741\neu|258741|37.2.0.258741'


class Compatibility(unittest.TestCase):
    def test_policy(self):
        for v, outcome in [('37.2.0','baseline'), ('37.2.2','patch'), ('37.3.0','minor-review'),
                           ('37.1.9','blocked'), ('38.0.0','blocked')]:
            self.assertEqual(classify(v), outcome)
        for v in ('37.2.02','37.2.x','37.2.0\n'):
            with self.assertRaises(ValueError):
                classify(v)

    def test_staggered(self):
        self.assertEqual(parse(HEADER + ROWS), {'us':('37.2.2','260747','258741'), 'eu':('37.2.0','258741',None)})

    def test_recorded_session(self):
        self.assertEqual(log_versions('*** BattleNet version: Product = 37.2.0.0, Data = 37202'),
                         ('37.2.0.0', '37202'))
        self.assertEqual(assess(*parse(HEADER + ROWS)['us']), 'tested-data')

    def test_program_drift(self):
        for version, program, result in [('37.2.3','258741','data-only'),
                                         ('37.2.2','260748','program-review'),
                                         ('37.2.0','260748','program-review'),
                                         ('37.2.3',None,'unknown-program'),
                                         ('37.3.0','258741','minor-review'),
                                         ('38.0.0','258741','blocked')]:
            self.assertEqual(assess(version, '260748', program), result)

    def test_only_client_feed(self):
        from unittest.mock import patch
        import io
        from check import FEED, watch
        with patch('check.urlopen', return_value=io.BytesIO((HEADER + ROWS).encode())) as get:
            self.assertEqual(watch(), 0)
            get.assert_called_once_with(FEED, timeout=20)

    def test_invalid_feed(self):
        for rows in ('', ROWS.replace('eu','us'), ROWS.replace('us|260747','us|20')):
            with self.assertRaises(ValueError):
                parse(HEADER + rows)
