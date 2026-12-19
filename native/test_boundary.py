"""Negative controls against in-memory copies of the deployed source layout."""
import unittest

from check_boundary import HERE, host_inventory, source_check


class HostBoundary(unittest.TestCase):
    def setUp(self):
        self.build = (HERE / "build.ps1").read_text(encoding="utf-8-sig")
        self.player = (HERE / "play_local.py").read_text(encoding="utf-8")
        self.sources = {p.name: p.read_text(encoding="utf-8-sig") for p in HERE.glob("*.cs.in")}

    def check(self):
        return host_inventory(self.sources, self.build, self.player)

    def test_remaining_edges(self):
        report = source_check()
        self.assertEqual(len(report["types"]), 4)
        self.assertEqual(len(report["plugins"]), 2)
        self.assertEqual(report["engine_symbols"], 11)

    def test_reflection_regressions(self):
        for text in ('TypeByName("NativeHelpUI")', 'TypeByName("NativeFuture")',
                     'TypeByName(name)', "LegacyHost.Measure(go)"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.sources["GalleryControl.cs.in"] = text
                self.check()

    def test_compile_does_not_require_the_host(self):
        self.build = self.build.replace("$LocalSession -and ", "")
        with self.assertRaises(ValueError):
            self.check()

    def test_local_session_still_needs_the_host(self):
        self.build = self.build.replace("--validate-build", "")
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_offline_marker(self):
        self.player = self.player.replace(".solostone-client", "")
        with self.assertRaises(ValueError):
            self.check()


if __name__ == "__main__":
    unittest.main()
