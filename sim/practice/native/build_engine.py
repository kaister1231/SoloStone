"""Build a local Windows x64 simulator + private table outside the checkout."""
import argparse
import hashlib
import json
import zipfile
import os
from pathlib import Path
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("autotavern", type=Path, help="clean AutoTavern 1c2086a checkout or pinned source ZIP")
parser.add_argument("output", type=Path, help="new directory outside this repository")
parser.add_argument("--try-older-rust", action="store_true",
                    help="explicit local compatibility probe below upstream's declared MSRV")
args = parser.parse_args()
src, out = args.autotavern.resolve(), args.output.resolve()
if out.is_relative_to(here.parents[2]) or out.is_relative_to(src) or out.exists():
    parser.error("Use a new directory outside both source trees")
revision = "1c2086a997afde46d68c6c5992cab194ddcfce88"
work = out / "build"
if src.is_file():
    expected = json.loads((here/"setup_inputs.json").read_text(encoding="utf8"))["auto.zip"][1]
    with src.open("rb") as stream:
        if hashlib.sha256(stream.read()).hexdigest() != expected:
            parser.error("Simulator source archive checksum mismatch")
        with zipfile.ZipFile(stream) as archive:
            archive.extractall(work)
    src = work/("AutoTavern-" + revision)
else:
    if subprocess.check_output(["git", "-C", src, "rev-parse", "HEAD"], text=True).strip() != revision:
        parser.error("Unexpected simulator revision")
    subprocess.run(["git", "-C", src, "diff", "--quiet", "HEAD", "--", "Cargo.lock", "Cargo.toml", "crates/taverngym"], check=True)
    work.mkdir(parents=True)
observed = work / "observed"
subprocess.run([sys.executable, "-B", "-X", "utf8", here/"prepare_replay.py", src, observed], check=True)
shutil.copyfile(here/"bridge.rs", work/"bridge.rs")
policies = here.parent/"policies"
policy = (policies/"policy_probe.rs").read_text(encoding="utf8")
(work/"policy.inc").write_text(policy[policy.index("fn intervene("):policy.index("fn trial(")], encoding="utf8")
shutil.copyfile(policies/"presets/separate.json", work/"preset.json")
shutil.copyfile(src/"Cargo.lock", work/"Cargo.lock")
(work/"Cargo.toml").write_text("""[package]
name = "practice_board"
version = "0.1.0"
edition = "2024"
[lib]
path = "bridge.rs"
crate-type = ["cdylib"]
[dependencies]
taverngym = { path = "observed/crates/taverngym" }
[profile.release]
strip = "symbols"
""", encoding="utf8")
env = dict(os.environ)
cargo = Path(env.get("CARGO_HOME", Path.home()/".cargo")).resolve()
# rustc chooses the last matching prefix, so the narrowest roots go last.
roots = [(Path.home(), "/home"), (cargo, "/cargo"), (work, "/src")]
env["CARGO_ENCODED_RUSTFLAGS"] = "\x1f".join(f"--remap-path-prefix={root}={alias}" for root, alias in roots)
env["CARGO_TARGET_DIR"] = str(work/"target")
target = work/"target/release"
data = observed/"crates/taverngym/data/cards.json"
(target/"deps").mkdir(parents=True)
shutil.copyfile(data, target/"deps/cards.json")
options = ["--ignore-rust-version"] if args.try_older_rust else []
for command in ("build", "test"):
    subprocess.run(["cargo", command, "--release", *options], cwd=work, env=env, check=True)
shutil.copyfile(target/"practice_board.dll", out/"practice_shop.dll")
shutil.copyfile(data, out/"cards.json")
print("Private local pair ready. Never distribute the output directory.")
