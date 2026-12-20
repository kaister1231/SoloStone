"""Build and run the core without the parent workspace, ABI or QA provider."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "engine/core"
# Only these sources reach the detached crate. No recursive source-tree copy.
CORE_INPUTS = (
    "Cargo.toml", "src/lib.rs", "src/tests.rs", "src/commit.rs", "src/effect.rs",
    "src/driver.rs", "src/driver_tests.rs", "src/lobby.rs", "src/lobby_tests.rs",
    "src/placement.rs", "src/placement_tests.rs",
    "src/practice.rs", "src/query.rs", "src/resolution.rs", "src/rule.rs", "src/rule_tests.rs",
    "tests/rules.rs", "tests/numeric_session.rs", "tests/support/numeric_fixture.rs",
    "tests/offers.rules", "tests/reference.rules", "examples/numeric_session.rs",
)
EXE = "numeric_session" + (".exe" if sys.platform == "win32" else "")


def clean_env(work):
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CARGO_", "TAVERN_", "SOLOSTONE_"))
           and k.upper() not in ("RUSTFLAGS", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER")}
    home = work / "empty cargo home"
    home.mkdir()
    flags = []
    for root, name in ((work, "build"), (Path.home(), "user")):
        for prefix in sorted({str(root), root.as_posix()}):
            flags.append(f"--remap-path-prefix={prefix}=/{name}")
    env.update(CARGO_HOME=str(home), CARGO_TARGET_DIR=str(work / "target"),
               CARGO_PROFILE_RELEASE_STRIP="symbols", CARGO_NET_OFFLINE="true",
               CARGO_ENCODED_RUSTFLAGS="\x1f".join(flags))
    return env


def detached_build(work):
    source = work / "source"
    for name in CORE_INPUTS:
        src = CORE / name
        if not src.is_file() or src.resolve() != src:
            raise ValueError(f"Missing or linked core input {name}")
        dst = source / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    env = clean_env(work)

    def cargo(command, *args):
        return subprocess.run(["cargo", command, "--offline", *args], cwd=source,
                              env=env, check=True, stdout=subprocess.PIPE if command == "metadata" else None)

    cargo("generate-lockfile")
    graph = json.loads(cargo("metadata", "--locked", "--format-version", "1").stdout)
    packages = graph["packages"]
    if (Path(graph["workspace_root"]).resolve() != source or len(packages) != 1
            or packages[0]["name"] != "tavern-core" or packages[0]["dependencies"]
            or Path(packages[0]["manifest_path"]).resolve() != source / "Cargo.toml"):
        raise AssertionError("Expected a single independent crate with zero dependencies")
    cargo("test", "--locked", "--release", "--quiet")
    cargo("build", "--locked", "--release", "--example", "numeric_session")
    binary = work / "target/release/examples" / EXE
    data = binary.read_bytes().lower()
    for text in ("solostone", "taverngym", "hearthstone", "cards.json", "practice_board.dll",
                 str(ROOT), str(Path.home()), str(work)):
        for value in {text.lower(), text.lower().replace("\\", "/")}:
            if any(value.encode(enc) in data for enc in ("utf-8", "utf-16-le")):
                raise AssertionError("Unexpected host, QA or local path marker in detached example")
    return source, binary


def probe(binary, work):
    # The executable has neither a sibling input file nor a project working directory.
    folder, cwd = work / "single file", work / "empty working directory"
    folder.mkdir()
    cwd.mkdir()
    exe = folder / EXE
    shutil.copy2(binary, exe)
    env = {k: v for k, v in os.environ.items() if k.upper() in
           ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "LC_ALL")}
    if sys.platform == "win32":
        env["PATH"] = str(Path(env["SYSTEMROOT"]) / "System32")

    def run(*slots):
        return subprocess.run([exe, *slots], cwd=cwd, env=env, capture_output=True,
                              text=True, timeout=15)

    events = "events=[Play, Bot(1), Settled { advanced: true }, ReplayReady]"
    outcomes = {
        "0": "slot=0 credits=1 strengths=[3, 6] places=[2, 1] replay=[3, 6]",
        "2": "slot=2 credits=0 strengths=[9, 6] places=[1, 2] replay=[9, 6]",
    }
    for args in ((), ("2", "0")):
        result = run(*args)
        expected = [f"game={i} {outcomes[slot]} {events}"
                    for i, slot in enumerate(args or ("0", "2"), 1)]
        if result.returncode or result.stdout.splitlines() != expected:
            raise AssertionError(f"Unexpected standalone result {result!r}")
        print(result.stdout, end="")
    for slot in ("1", "42", "bad"):
        result = run(slot)
        if result.returncode != 1 or result.stdout:
            raise AssertionError(f"Expected rejection of slot {slot}")
    if list(folder.iterdir()) != [exe] or any(cwd.iterdir()):
        raise AssertionError("Detached run wrote unexpected state")
    print("Detached core passed. One crate, zero dependencies, no host or catalog.")


def check(output=None):
    if output is not None and output.exists():
        raise FileExistsError("Choose a new output directory")
    with TemporaryDirectory(prefix="detached-core-") as tmp:
        work = Path(tmp).resolve()
        source, binary = detached_build(work)
        probe(binary, work)
        if output is not None:
            output.mkdir(parents=True, exist_ok=False)
            shutil.copytree(source, output / "core")
            (output / "bin").mkdir()
            shutil.copy2(binary, output / "bin" / EXE)
            for name in ("LICENSE", "NOTICE", "LICENSE-ADDITIONAL-PERMISSION.md",
                         "LICENSES/CC-BY-4.0.txt"):
                dst = output / name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, dst)
            shutil.copyfile(CORE / "README.md", output / "README.md")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Keep a local test copy in a new directory")
    check(parser.parse_args().out)
