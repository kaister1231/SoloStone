"""Build a private CPU arena. No model, upstream code or catalog is added to the game."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parent
INPUTS = {
    "autotavern-observe2.patch": "5af7730b5a67374ac41f932f565b892c5c2a1d09ede2918d0d24b53b5004f643",
    "pybind.rs": "f62f5e043135b81042386497fbc13be4c29b5f29ffedc06f254641b4de6f7f7b",
    "model.py": "1076d2ac2e85a014b718ec3287607105a296275f0ef34fb2787d9bb259cb707d",
    "recurrent.py": "54614f01af48b253c2af2870e732e4341c1dfb17e03bdf46c896498dd6c321c1",
    "policy-0750.pt": "eb2cb3de029705beaa278f079a676999e17b43a2c789fc36da7a2b2547b844b8",
}


def checked(root, name):
    path = root / name
    with path.open("rb") as src:
        digest = sha256()
        for block in iter(lambda: src.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() != INPUTS[name]:
        raise ValueError(f"Unexpected version of {name}")
    return path


def bindings(inputs, provider):
    # Use the upstream numeric layout and static card encodings verbatim.
    patch = checked(inputs, "autotavern-observe2.patch").read_text("utf8")
    block = patch.split("+++ b/crates/taverngym/src/obs2.rs\n")[1].split("\ndiff --git")[0]
    obs = "\n".join(line[1:] for line in block.splitlines() if line.startswith("+"))
    (provider / "obs2.rs").write_text(obs + "\n", "utf8")
    with (provider / "lib.rs").open("a", encoding="utf8") as f:
        f.write("\npub mod obs2;\n")
    source = checked(inputs, "pybind.rs").read_text("utf8")
    layout = source.split("fn layout()")[1].split("\n}")[0]
    extra = "\n".join(line[1:] for line in patch.splitlines() if re.match(r'^\+\s+\("\w+", o2::', line))
    layout = layout.replace("vec![", "use taverngym::obs2 as o2;\n    vec![\n" + extra)
    static = source.split("fn card_static<'py>")[1].split("{", 1)[1].split("(F, f32_bytes")[0]
    return "fn layout()" + layout + "\n}\nfn table() -> (usize, Vec<f32>) {" + static + "(F, out)\n}\n"


def build(stage, inputs, out):
    sys.path[:0] = [str(ENGINE), str(ENGINE / "host")]
    import code_stage
    import compat
    from legacy import stage as reference
    raw = code_stage.code_inputs(stage / "observed")
    data = code_stage.adapt(raw)
    reference.check("Pinned code-only provider", data, code_stage.PREPARED)
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="arena-", dir=out) as folder:
        root = Path(folder)
        provider = root / "private/tavern/candidate" / code_stage.CODE.name
        for name, body in data.items():
            file = provider / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(body)
        code_stage.check_code(provider)
        compat.install(provider, code_stage.CRATE, raw)
        name = "arena" if inputs is not None else "duel"
        glue = bindings(inputs, provider / code_stage.CRATE / "src") if inputs is not None else ""
        preset = Path("policies/presets/separate.json")
        (root / preset).parent.mkdir(parents=True)
        shutil.copyfile(ENGINE.parent / preset, root / preset)
        for tree in ("core", "crates", "src"):
            shutil.copytree(ENGINE / tree, root / "engine" / tree,
                            ignore=shutil.ignore_patterns("target", ".git", "private", "cards.json"))
        for file in ENGINE.glob("*.rs"):
            shutil.copyfile(file, root / "engine" / file.name)
        crates = root / "engine/crates"
        cat = crates / "tavern-catalog/src"
        constants = re.findall(r'^const (?:LENGTH: usize = [\d_]+|DIGEST: &str = "[a-f0-9]{64}");$',
                               (cat / "fixture.rs").read_text("utf8"), re.M)
        (cat / "lib.rs").write_text((ENGINE / "host/catalog.rs").read_text("utf8")
                                    + "\n" + "\n".join(constants) + "\n", "utf8")
        session = crates / "tavern-session/src"
        with (session / "policy.rs").open("a", encoding="utf8") as f:
            f.write(f'\n#[path="{name}.rs"] pub mod {name};\n')
        with (session / "lib.rs").open("a", encoding="utf8") as f:
            f.write(f'\npub use policy::{name};\n')
        (session / f"{name}.rs").write_text((HERE / f"{name}.rs").read_text("utf8") + glue, "utf8")
        entry = crates / f"practice_board/src/bin/{name}.rs"
        entry.parent.mkdir(exist_ok=True)
        entry.write_text("""fn main() {
    let path = std::env::args_os().nth(1).expect("catalog path");
    tavern_catalog::from_file(std::path::Path::new(&path)).expect("catalog mismatch");
    taverngym::cards::try_db().expect("catalog not installed");
    tavern_session::arena::run();
}
""".replace("::arena::", f"::{name}::"), "utf8")
        env = dict(os.environ, CARGO_TARGET_DIR=str(out / "target"))
        subprocess.run(["cargo", "build", "--release", "--locked", "--offline", "--bin", name,
                        "-p", "practice_board", "--features", "tavern-catalog/qa-fixture"],
                       cwd=crates, env=env, check=True)
        binary = name + (".exe" if os.name == "nt" else "")
        shutil.copyfile(out / "target/release" / binary, out / binary)
        (out / binary).chmod(0o755)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    for name in ("stage", "inputs", "out"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    args = p.parse_args()
    build(args.stage, args.inputs, args.out)
