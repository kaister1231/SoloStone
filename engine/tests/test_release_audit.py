"""Exercise the release checker with synthetic bytes and no game files."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import release_audit as audit


class AuditTests(unittest.TestCase):
    def test_review_binds_origin_and_exact_bytes(self):
        row = dict(name="demo.json", sha256=sha256(b"[]").hexdigest(),
                   creator="Test", source="Test", evidence="Synthetic test fixture",
                   license="CC0-1.0", attribution="Test", origin="independent-third-party",
                   client_derived=False, redistribution=True)
        with TemporaryDirectory() as tmp:
            record = Path(tmp) / "review.json"

            def review(**changes):
                record.write_text(json.dumps(dict(version=1, approved=[dict(row, **changes)])), encoding="utf8")
                return audit.reviewed_resources(record)

            approved = review()
            self.assertFalse(audit.inspect(row["name"], b"[]", public=True, reviewed=approved))
            self.assertTrue(audit.inspect(row["name"], b"{}", public=True, reviewed=approved))
            self.assertTrue(audit.inspect("other.json", b"[]", public=True, reviewed=approved))
            for changes in [dict(client_derived=True), dict(redistribution=False), dict(evidence=""),
                            dict(origin="unspecified")]:
                with self.assertRaises(ValueError):
                    review(**changes)

    def test_qa_and_player_files_cannot_pass(self):
        for leaf in ("local_players.v1.txt", "players.txt.bak", "session.log", ".env", "crash.dmp"):
            self.assertIn("private_file", audit.inspect(leaf, b"data"))
        for enc in ("utf8", "utf-16le"):
            self.assertIn("player_profile", audit.inspect("out", "TABLE1|example".encode(enc)))
            marker = "SOLOSTONE_TAVERN_TEST_CATALOG".encode(enc)
            self.assertIn("qa_provider", audit.inspect("out", b"x" + marker))
            self.assertIn("game_identifier", audit.inspect("out", ("BG" + "99_Example").encode(enc), public=True))
            path = ("Q" + ":/示例/dir").encode(enc)
            self.assertTrue(audit.inspect("out", b"x" + path))

    def test_public_policy_rejects_renamed_binaries_and_third_party_data(self):
        for leaf, data in (("demo", b"MZexample"), ("input.dll", b"demo"), ("data.json", b"{}")):
            self.assertFalse(audit.inspect(leaf, data))
            self.assertTrue(audit.inspect(leaf, data, public=True))

    def test_fingerprint_checks_beyond_header(self):
        blob = b'{"dbf":0}' + bytes(160)
        sig = (1, len(blob), sha256(blob[:128]).hexdigest(), sha256(blob).hexdigest())
        self.assertTrue(audit.has_baseline(b'"dbf"' + blob + b"trailer", sig))
        self.assertFalse(audit.has_baseline(blob[:-1] + b"x", sig))
        self.assertFalse(audit.has_baseline(blob[:-1], sig))

    def test_alternate_encodings_and_unaligned_paths(self):
        row = '{"name_zh":"","text_zh":"","dbf":0}'
        path = "Q" + ":/example/dir/file"
        for encoding in ("ascii", "utf-16le"):
            with self.subTest(encoding=encoding):
                data = b"x" + (row + row + path).encode(encoding)
                hits = audit.inspect("test.dll", data)
                self.assertEqual(hits["catalog_keys_" + encoding], 2)
                self.assertEqual(hits["paths_" + encoding], 1)
                self.assertFalse(audit.inspect("test.dll", row.encode(encoding)))

    def test_filenames_prefixes_and_false_positives(self):
        self.assertEqual(audit.inspect("CARDS.JSON", b"[]"), {"cards_file": 1})
        self.assertFalse(audit.inspect("NOTICE", b"https://example.org/info"))
        found = audit.inspect("out", b"SAMPLE\\LOCAL", ["sample/local"])
        self.assertEqual(found, {"private_prefix_utf8": 1})

    def test_standalone_cli(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            tool = folder / "release_audit.py"
            tool.write_bytes((HERE / tool.name).read_bytes())
            dest = folder / "staging"
            dest.mkdir()
            file = dest / "output.bin"
            for payload, rc in ((b"demo", 0), (b"example/local", 1),
                                (b"PK\x03\x04archive", 2), (b"", 2)):
                with self.subTest(payload=payload):
                    file.write_bytes(payload)
                    result = subprocess.run(
                        [sys.executable, "-I", "-B", tool, "--prefix", "example/local", dest],
                        cwd=folder, capture_output=True,
                    )
                    self.assertEqual(result.returncode, rc, result.stderr)
                    self.assertNotIn(b"example/local", result.stdout + result.stderr)
                    self.assertNotIn(file.name.encode(), result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
