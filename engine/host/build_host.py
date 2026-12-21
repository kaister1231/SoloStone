"""Build a private, statically linked session process from a pinned local source tree."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def compile_host(engine, reference, output, *, experimental_bots=False):
    sys.path.insert(0, str(engine))
    import candidate
    import code_stage
    import release_audit
    from legacy import stage
    raw = code_stage.code_inputs(reference / "observed")
    files = code_stage.adapt(raw)
    stage.check("Pinned code-only provider", files, code_stage.PREPARED)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tv-host-", dir=output) as temp:
        work = Path(temp)
        source = work / "engine"
        preset = Path("policies/presets/separate.json")
        (work / preset).parent.mkdir(parents=True)
        shutil.copyfile(engine.parent / preset, work / preset)
        for name in ("crates", "core", "src"):
            shutil.copytree(engine / name, source / name, ignore=shutil.ignore_patterns(
                "target", "__pycache__", ".git", "private", "*.pdb", "*.exe", "*.dll", "cards.json"))
        for path in engine.glob("*.rs"):
            shutil.copyfile(path,source/path.name)
        provider = work / "private/tavern/candidate" / code_stage.CODE.name
        for rel, data in files.items():
            path = provider / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        code_stage.check_code(provider)
        import compat
        compat.install(provider, code_stage.CRATE, raw)
        project = source / "crates"
        catalog = project / "tavern-catalog/src"
        constants = re.findall(r'^const (?:LENGTH: usize = [\d_]+|DIGEST: &str = "[a-f0-9]{64}");$',
                               (catalog / "fixture.rs").read_text("utf8"), re.M)
        if len(constants) != 2:
            raise ValueError("Catalog fingerprint missing")
        (catalog / "lib.rs").write_text((HERE / "catalog.rs").read_text("utf8")
                                        + "\n" + "\n".join(constants) + "\n", "utf8")
        board = project / "practice_board/src"
        shutil.copyfile(HERE / "host.rs",board / "host.rs")
        # Reuse the same ABI implementation, with no dynamic library or plugin loader.
        main = (board / "lib.rs").read_text("utf8")
        (board / "main.rs").write_text(main + """
mod host;
fn main() {
    if let Err(e) = host::start() {
        eprintln!("{e}");
        std::process::exit(2);
    }
}
""", "utf8")
        env = candidate.build_env(output)
        env["CARGO_ENCODED_RUSTFLAGS"] += "\x1f--remap-path-prefix=" + str(work) + "=/work-src"
        env["CARGO_TARGET_DIR"] = str(output / "host-target")
        env["CARGO_NET_OFFLINE"] = "true"
        features = "tavern-catalog/qa-fixture"
        if experimental_bots:
            features += ",tavern-session/experimental-bots"
        subprocess.run(["cargo","build","--release","--locked","--offline","--bin","practice_board",
                        "-p","practice_board","--features",features],
                       env=env,cwd=project,check=True)
        suffix = ".exe" if sys.platform == "win32" else ""
        binary = output / "host-target/release" / ("practice_board" + suffix)
        data = binary.read_bytes()
        hits = release_audit.inspect(binary.name, data)
        if set(hits) - {"qa_provider"}:
            raise ValueError(f"Unexpected binary markers: {hits}")
        for term in ["solostone", "reference-0626", "verified-pair.json", "LocalLobby.dll",
                     "BepInEx", "practice_board.dll", "NativeUIProbe", "NativeHiddenEntries",
                     "UnityPlayer.dll", "Assembly-CSharp.dll"]:
            if any(term.lower().encode(enc) in data.lower() for enc in ("utf-8","utf-16le")):
                raise ValueError(f"Unexpected runtime dependency: {term}")
        name = "TavernSession-bot-lab" if experimental_bots else "TavernSession"
        out = output / (name + suffix)
        staged = work / out.name
        staged.write_bytes(data)
        shutil.copymode(binary,staged)
        staged.replace(out)
        print("host", sha256(data).hexdigest(), "provider", code_stage.PREPARED)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--engine", type=Path, default=HERE.parent)
    parser.add_argument("--experimental-bots",action="store_true",
                        help="Opt into adaptive leveling and scouted-board search for offline QA")
    args = parser.parse_args()
    compile_host(args.engine.resolve(), args.from_stage.resolve(), args.output.resolve(),
                 experimental_bots=args.experimental_bots)
