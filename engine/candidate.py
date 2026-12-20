"""Build the standard candidate offline. Historical rules require an explicit QA request."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

from legacy import stage
from release_audit import inspect, CARD_ID, WIDE_ID

HERE = Path(__file__).resolve().parent
ROOT = stage.REPO / "private/tavern/candidate/isolated"
ORACLE = ROOT / "oracle-0626-v1.json"
ORACLE_SCRIPT = HERE / "tests/oracle.py"
CATALOG = "SOLOSTONE_TAVERN_TEST_CATALOG"
LIBRARY = {"win32": "practice_board.dll", "darwin": "libpractice_board.dylib"}.get(
    sys.platform, "libpractice_board.so")


def build_env(workspace=stage.REPO, cargo_home=None):
    """Map build roots in rustc diagnostics and panic locations, too."""
    env = os.environ.copy()
    env.pop(CATALOG, None)
    env.pop("TAVERN_REFERENCE_ROOT", None)
    env.pop("PYTHONOPTIMIZE", None)
    if cargo_home is not None:
        env["CARGO_HOME"] = str(cargo_home)
    cargo = Path(env.get("CARGO_HOME", Path.home() / ".cargo")).resolve()
    flags = []
    for folder, label in ((Path.home(), "home"), (workspace, "workspace"), (cargo, "cargo")):
        for prefix in sorted({str(folder), folder.as_posix()}):
            flags.append(f"--remap-path-prefix={prefix}=/{label}-src")
    env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(flags)
    return env


def check_graph(workspace, env):
    raw = subprocess.check_output(
        ["cargo", "metadata", "--format-version", "1", "--offline", "--locked", "--all-features"],
        cwd=workspace, env=env)
    graph = json.loads(raw)
    expected = {"practice_board": workspace / "Cargo.toml",
                "tavern-core": workspace / "core/Cargo.toml"}
    packages = graph["packages"]
    if (len(packages) != len(expected) or
            any(p["source"] is not None for p in packages) or
            {p["name"]: Path(p["manifest_path"]).resolve() for p in packages} != expected):
        raise SystemExit("The standard workspace must contain only the ABI and local core.")
    print("Standard graph verified: two local packages, no external dependencies.", flush=True)


def run_cargo(command, env, *, qa=False, workspace=HERE, output=ROOT):
    target = output / ("qa-target" if qa else "target")
    scope = "--tests" if command == "test" and not qa else "--lib"
    args = ["cargo", command, "--workspace", scope, "--locked", "--offline",
            "--release", "--quiet", "--target-dir", target]
    if qa:
        features = "tavern-catalog/qa-fixture"
        # Only the comparison DLL replays the frozen 0.6.26 decision stream.
        # Library tests and the separately built playable session use current bots.
        if command == "build":
            features += ",tavern-session/classic-replay"
        args.extend(["--features", features])
    else:
        args.append("--all-features")
    subprocess.run(args, cwd=workspace / "crates" if qa else workspace, check=True, env=env)
    if command == "build":
        path = target / "release" / LIBRARY
        data = path.read_bytes()
        hits = inspect(path.name, data, [str(Path.home()), str(stage.REPO), str(workspace), str(output)])
        if not qa and (CARD_ID.search(data) or WIDE_ID.search(data)):
            hits["game_identifier"] = 1
        if hits != ({"qa_provider": 1} if qa else {}):
            raise SystemExit(f"Unexpected candidate markers: {sorted(hits)}")
        return path


def regress(standard):
    """All local and hosted checks that work in a fresh checkout without M0."""
    env = build_env()
    tests = HERE / "tests"
    native = HERE.parent / "native"
    scripts = [
        tests / "test_isolated_core.py",
        tests / "test_session_probe.py",
        tests / "test_driver_faults.py",
        tests / "test_trace_buffs.py",
        tests / "test_effect_stream.py",
        tests / "test_life_audit.py",
        tests / "test_rules_audit.py",
        tests / "test_rule_import.py",
        tests / "test_rule_inventory.py",
        tests / "test_effects_audit.py",
        tests / "test_release_audit.py",
        tests / "test_compare.py",
        tests / "test_oracle.py",
        tests / "test_switch.py",
        native / "test_qa.py",
        native / "test_effect_review.py",
        native / "test_local_slot.py",
        native / "test_play_local.py",
        native / "test_playable.py",
        native / "check_boundary.py",
        native / "test_boundary.py",
    ]
    if sys.platform == "win32":
        scripts.append(tests / "test_binding.py")
        scripts.append(native / "test_gallery_control.py")
    for script in scripts:
        print("Checking", script.name, flush=True)
        args = [standard] if script.name == "test_binding.py" else []
        subprocess.run([sys.executable, "-B", "-X", "utf8", script, *args],
                       cwd=script.parent, check=True, env=env)
    print(f"Fixture-free regression passed ({len(scripts)} scripts).", flush=True)


def compare_frozen(candidate, env, reference=None):
    """Only full local verification may create the immutable control file."""
    def call(*args):
        subprocess.run([sys.executable, "-B", "-X", "utf8", ORACLE_SCRIPT, *args],
                       cwd=ORACLE_SCRIPT.parent, check=True, env=env)

    if not ORACLE.exists():
        if reference is None:
            raise SystemExit("Missing private oracle. Run --from-stage <root> --verify once.")
        call("capture", reference, ORACLE)
    # Full verification includes the Windows C# host contract. The standalone
    # replay mode keeps its previous Rust-only toolchain requirements.
    call("check", ORACLE, candidate, *(["--managed"] if reference is not None else []))


def replay(catalog):
    """Build only the new QA candidate, away from the playable pair."""
    from code_stage import prepare
    if sys.platform != "win32":
        raise SystemExit("The frozen oracle covers the Windows artifact only.")
    if not ORACLE.is_file():
        raise SystemExit("Missing private oracle. Run --from-stage <root> --verify once.")
    if not catalog.is_file() or catalog.is_symlink():
        raise SystemExit("Supply the pinned private QA catalog.")
    prepare(None)
    candidate = run_cargo("build", build_env(), qa=True, output=ROOT / "replay")
    env = build_env()
    env[CATALOG] = str(catalog.absolute())
    compare_frozen(candidate, env)


def verify(source, standard):
    """Keep v1 compatibility and the independent QA assertions as separate gates."""
    import engine_pair

    name = LIBRARY
    reference = source / "target/release" / name
    candidate = ROOT / "qa-target/release" / name
    run = uuid4().hex[:12]
    env = build_env()
    env[CATALOG] = str(source / "observed/crates/taverngym/data/cards.json")
    stage.verify(source, reference)
    run_cargo("build", build_env(), qa=True)
    old_hash = engine_pair.digest(reference)
    new_hash = engine_pair.digest(candidate)
    run_cargo("test", env, qa=True)

    def check(script, *args):
        print("Checking", script.name, flush=True)
        subprocess.run([sys.executable, "-B", "-X", "utf8", script, *args],
                       cwd=script.parent, check=True, env=env)

    compare = HERE / "tests/compare.py"
    check(HERE / "notices.py")
    check(HERE / "migration_report.py", "--from-stage", source, "--out", ROOT / f"migration-{run}")
    check(HERE / "trace_buffs.py", "--from-stage", source, "--matrix")
    check(HERE / "trace_lifecycle.py", "--from-stage", source, "--matrix")
    check(HERE / "trace_buffs.py", "--from-stage", source, "--verify", "--effects")
    check(HERE / "trace_buffs.py", "--from-stage", source, "--verify")
    check(HERE / "rules_audit.py", "--from-stage", source)
    check(HERE / "effects_audit.py", "--from-stage", source)
    check(HERE / "tests/test_catalog_boundary.py", standard, candidate)
    check(HERE / "tests/test_compare.py", reference)
    check(compare, reference, reference, "--control", "--report", f"control-{run}")
    check(compare, reference, candidate, "--report", f"pair-{run}")
    if sys.platform == "win32":
        compare_frozen(candidate, env, reference)
    check(HERE / "tests/test_slots_abi.py", reference, candidate)
    check(HERE / "tests/test_queries_abi.py", reference, candidate)
    native = HERE.parent / "native"
    check(native / "check.py", candidate)
    check(native / "check_custom.py", candidate)
    if sys.platform == "win32":
        from switch import recovery, smoke
        pair = engine_pair.from_reports(source, run, old_hash, new_hash)
        smoke(pair)
        recovery(pair)
        engine_pair.save(pair)
        print("Local QA pair verified and saved.", flush=True)
    else:
        print("No switch receipt. Requires Windows.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, help="Import verified external rules once")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Check inputs only")
    mode.add_argument("--verify-clean", action="store_true", help="Rebuild twice without private inputs")
    mode.add_argument("--regression", action="store_true", help="Clean build and fixture-free regression suite")
    mode.add_argument("--replay", type=Path, metavar="CATALOG",
                      help="Build a separate QA candidate and check the private oracle without the old DLL")
    mode.add_argument("--verify", action="store_true", help="Also build the private fixture variant and run QA")
    args = parser.parse_args()
    if args.verify and not args.from_stage:
        parser.error("--verify needs --from-stage pointing to a built M0 reference")
    if (args.verify_clean or args.regression) and args.from_stage:
        parser.error("Clean and fixture-free runs never use --from-stage")
    if args.replay and args.from_stage:
        parser.error("--replay does not read a reference stage")
    check_graph(HERE, build_env())
    if args.replay:
        replay(args.replay)
        return
    if args.from_stage:
        import engine_pair
        from code_stage import prepare
        os.environ[engine_pair.REFERENCE_ROOT] = str(args.from_stage.absolute())
        args.from_stage = engine_pair.reference_root(args.from_stage.name)
        prepare(args.from_stage)
    if args.check:
        return
    # The pinned historical toolchain can run in parallel with --verify-clean
    # using a different compiler. Never replace that run's reference DLL.
    output = ROOT / "qa-standard" if args.verify else ROOT
    run_cargo("test", build_env(), output=output)
    library = run_cargo("build", build_env(), output=output)
    print("Default build has no game data provider.", flush=True)
    if args.verify_clean or args.regression or args.verify:
        subprocess.run([sys.executable, "-B", "-X", "utf8", HERE / "tests/test_clean_build.py",
                        library], check=True, env=build_env())
    if args.regression or args.verify:
        regress(library)
    if args.verify:
        verify(args.from_stage, library)


if __name__ == "__main__":
    main()
