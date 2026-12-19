"""Run the shared v1 transport in a fresh process, without the native adapter."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from test_isolated_core import CORE_INPUTS, ROOT, clean_env

PROBE = Path("engine/session-probe")
DLL = "tavern_session_probe.dll"
EXE = "SessionProbe.exe"
EXPECTED = [
    "game=1 slot=0 strength=3/6 placement=2 replay=ok",
    "game=2 slot=2 strength=9/6 placement=1 replay=ok",
    "verified",
]


def build(work):
    source = work / "source"
    inputs = [Path("engine/core") / name for name in CORE_INPUTS]
    inputs += [Path("engine/src/exports.rs"), Path("engine/build.rs")]
    inputs += [PROBE / name for name in ("Cargo.toml", "Cargo.lock", "src/lib.rs", "src/tests.rs")]
    for name in inputs:
        src = ROOT / name
        if not src.is_file() or src.resolve() != src:
            raise ValueError(f"Missing or linked input {name}")
        dest = source / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
    env = clean_env(work)

    def cargo(command, *arguments):
        return subprocess.run(["cargo", command, "--offline", "--locked", *arguments],
                              cwd=source / PROBE, env=env, check=True,
                              stdout=subprocess.PIPE if command == "metadata" else None)

    graph = json.loads(cargo("metadata", "--format-version", "1").stdout)
    packages = graph["packages"]
    allowed = {"tavern-session-probe": source / PROBE / "Cargo.toml",
               "tavern-core": source / "engine/core/Cargo.toml"}
    if (len(packages) != 2 or any(p["source"] is not None for p in packages)
            or {p["name"]: Path(p["manifest_path"]).resolve() for p in packages} != allowed):
        raise AssertionError("Unexpected probe dependency")
    cargo("test", "--quiet", "--release")
    cargo("build", "--release")
    if sys.platform != "win32":
        return

    pair = work / "local probe"
    pair.mkdir()
    shutil.copyfile(work / "target/release" / DLL, pair / DLL)
    body = (pair / DLL).read_bytes()
    compile_channel("SessionProbe.cs", work, pair / EXE, sha256(body).hexdigest())
    for data in (body, (pair / EXE).read_bytes()):
        data = data.lower()
        for token in ("solostone", "taverngym", "hearthstone", "cards.json", "UnityEngine",
                      "BepInEx", str(ROOT), str(work), str(Path.home())):
            for value in {token.lower(), token.lower().replace("\\", "/")}:
                if any(value.encode(enc) in data for enc in ("utf-8", "utf-16-le")):
                    raise AssertionError("Unexpected external host, fixture or path marker")
    return pair


def compile_channel(entry, work, exe, digest):
    fragments = [(ROOT / "native" / name).read_text(encoding="utf-8-sig")
                 for name in (entry, "SessionChannel.cs.in", "EngineBinding.cs.in")]
    code = "\n".join(fragments).replace("__HASH__", digest.upper())
    src = work / "Probe.cs"
    src.write_text(code, encoding="utf-8-sig")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/platform:x64", "/define:TAVERN_QA", "/optimize+",
                    "/out:" + str(exe), src], cwd=work, check=True, stdout=subprocess.PIPE)


def exercise(work, pair):
    cwd = work / "unrelated working directory"
    cwd.mkdir()
    env = {k: v for k, v in os.environ.items()
           if k.upper() in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP")}
    env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32")

    def invoke(folder, *args, keys=""):
        return subprocess.run([folder / EXE, *args], cwd=cwd, env=env, input=keys.encode("ascii"),
                              capture_output=True, timeout=20)

    # A valid file in the working directory cannot substitute for a missing
    # or modified sibling. Test this with a disposable second copy.
    wrong = work / "wrong"
    wrong.mkdir()
    shutil.copy2(pair / EXE, wrong / EXE)
    shutil.copy2(pair / DLL, cwd / DLL)
    for bad in (None, b"invalid"):
        if bad is not None:
            (wrong / DLL).write_bytes(bad)
        response = invoke(wrong, "--verify")
        if response.returncode != 1 or response.stdout or b"Session check failed" not in response.stderr:
            raise AssertionError("Probe accepted a missing or modified library")
    (cwd / DLL).write_bytes(b"unusable")
    response = invoke(pair, "--verify")
    if response.returncode or response.stdout.decode("ascii").splitlines() != EXPECTED:
        raise AssertionError(f"Managed probe failed {response!r}")
    print(response.stdout.decode("ascii").strip())
    # Also exercise the menu, including a rejected choice and a return to the menu.
    response = invoke(pair, keys="\n1\n2\n\n0\nq\n")
    if (response.returncode or response.stdout.count(b"replay=ok") != 2
            or b"game=1 slot=2 strength=9/6 placement=1" not in response.stdout
            or b"game=2 slot=0 strength=3/6 placement=2" not in response.stdout):
        raise AssertionError("Menu did not complete two independent sessions")
    print("Shared C# channel passed, including restart and library isolation.")


def check(output=None):
    if output is not None and (output.exists() or sys.platform != "win32"):
        raise ValueError("Choose a new Windows output directory")
    with TemporaryDirectory(prefix="session-probe-") as tmp:
        work = Path(tmp).resolve()
        pair = build(work)
        if pair is None:
            print("Rust probe passed. Managed check requires Windows.")
            return
        exercise(work, pair)
        if output is not None:
            output.mkdir(parents=True, exist_ok=False)
            for name in (EXE, DLL):
                shutil.copyfile(pair / name, output / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Retain the verified local diagnostic pair")
    check(parser.parse_args().out)
