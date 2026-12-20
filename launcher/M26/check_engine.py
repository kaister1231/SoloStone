"""Exercise the production catalog/hero preflight without a client, installer or loader."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SESSION = "3F8434E1FBA9FD05284C8D07FC1C12E2C1769A8D9DD84C30409176CE296122C4"
CATALOG = "7A02D10794CF80C56FA77B1DD235D49B892C8D3E31C2CF56887F696E2CF922A6"


def check(engine, catalog):
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    with tempfile.TemporaryDirectory(prefix="tavern-probe-") as td:
        root = Path(td)
        clean = root / "run"
        clean.mkdir()
        session = clean / "TavernSession.exe"
        shutil.copyfile(engine, session)
        if hashlib.sha256(session.read_bytes()).hexdigest().upper() != SESSION:
            raise ValueError("Use the session build pinned by this source revision")
        binding = (ROOT / "engine/host/ProcessBinding.cs.in").read_text(encoding="utf-8-sig")
        if binding.count("__HASH__") != 1:
            raise ValueError("Review the session binding")
        source = root / "Binding.cs"
        source.write_text("using System;using System.IO;using System.Runtime.InteropServices;\n"
                          + binding.replace("__HASH__", SESSION)
                          + '\nstatic class Pins { public const string Engine="' + SESSION
                          + '",Catalog="' + CATALOG + '"; }\n', encoding="utf-8-sig")
        exe = clean / "SessionCheck.exe"
        subprocess.run([compiler, "/nologo", "/platform:x64", "/optimize+", "/langversion:5",
                        "/define:TAVERN_SESSION_CHECK", "/codepage:65001", "/out:" + str(exe),
                        source, HERE / "Session.cs"], cwd=root, check=True)
        blob = exe.read_bytes().lower()
        for name in ("solostone", "bepinex", "locallobby.dll", "install.json", "unityengine"):
            if any(name.encode(enc) in blob for enc in ("utf-8", "utf-16le")):
                raise ValueError("Unexpected host marker " + name)

        def run(path, expected):
            result = subprocess.run([exe, "--check-engine", path], cwd=clean, capture_output=True,
                                    env={"SystemRoot": os.environ["SystemRoot"]}, timeout=60)
            if result.returncode != expected:
                raise RuntimeError("Unexpected result in isolated session check: " + str(result.returncode))

        run(catalog, 0)
        bad = root / "cards.json"
        bad.write_bytes(b"{}")
        run(bad, 1)
        bad.write_bytes(bytes(1754150))
        run(bad, 1)
        session.rename(root / session.name)
        run(catalog, 1)
        session.write_bytes(b"not a session")
        run(catalog, 1)
        print("PASS: isolated hero selection, rejected short/changed catalogs and absent/changed session")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    check(args.engine.resolve(strict=True), args.catalog.resolve(strict=True))
