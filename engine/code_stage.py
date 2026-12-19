"""One-time code-only import from the hash-checked M0 simulator sources.

Never traverse the data or examples folders. The result is in the ignored
workspace. Only explicit QA requests use this module.
"""
from pathlib import Path
from tempfile import TemporaryDirectory

from legacy import stage

ROOT = stage.REPO / "private/tavern/candidate"
CRATE = "crates/taverngym"
SOURCE = "28767d57ab986f2982c17c936fd882f9bec604acc8bedd2698a7d64a39157eb8"
PREPARED = "71c65fdfbc31fa9d57116f316df1cfca3f70d0fbee30f2a1bbb8a13930efd1f0"
CODE = ROOT / ("rules-" + PREPARED[:12])
# This is the only replacement at the old parser boundary. Store one parsed
# database per loaded library, including a failed initialization. No fallback.
ADAPTER = b"""static DB: OnceLock<Option<CardDb>> = OnceLock::new();

pub fn try_db() -> Option<&'static CardDb> {
    DB.get_or_init(|| {
        let text = tavern_catalog::read_verified()?;
        Some(CardDb::parse(&text))
    }).as_ref()
}

pub fn db() -> &'static CardDb {
    try_db().expect("verified private test catalog required")
}

"""


def read_code(root):
    files = {key: stage.read(root / key) for key in
             ("Cargo.toml", "LICENSE", "NOTICE", f"{CRATE}/Cargo.toml")}
    for path in (root / CRATE / "src").rglob("*.rs"):
        files[path.relative_to(root).as_posix()] = stage.read(path)
    return files


def code_inputs(root):
    files = read_code(root)
    stage.check("Pinned M0 code", files, SOURCE)
    return files


def adapt(files):
    files = files.copy()
    key = f"{CRATE}/src/cards.rs"
    before, marker, tail = files[key].partition(b"const CARDS_JSON:")
    _, impl, after = tail.partition(b"impl CardDb {")
    if not marker or not impl:
        raise ValueError("Missing M0 database boundary")
    files[key] = before + ADAPTER + impl + after
    files[f"{CRATE}/Cargo.toml"] += (
        b'\ntavern-catalog = { path = "../../../../../../engine/crates/tavern-catalog" }\n'
    )
    # Patch only exact anchors of the hash-verified private source. The original
    # fixture remains byte-identical, including its legacy catalog loader.
    def insert(file, anchor, replacement):
        key = f"{CRATE}/src/{file}.rs"
        if files[key].count(anchor) != 1:
            raise ValueError(f"Unexpected observer boundary in {file}")
        files[key] = files[key].replace(anchor, replacement)

    insert("engine", b"pub struct Game {",
           b"pub struct Game {\n    #[serde(skip)]\n    pub observed_buffs: crate::observation::Journal,")
    insert("flow", b"let mut g = Game {",
           b"let mut g = Game {\n            observed_buffs: Default::default(),")
    insert("engine", b"let (got_atk, got_hp);",
           b"let observed = self.observe_buff(eid);\n        let (got_atk, got_hp);")
    label = b"// The kept copy saturates on its own:"
    insert("engine", label,
           b"if let Some(entry) = observed { self.finish_buff(entry); }\n        " + label)
    observer = stage.read(Path(__file__).with_name("observation.rs"))
    files[f"{CRATE}/src/lib.rs"] += b"\npub mod observation {\n" + observer + b"\n}\n"
    return files


def check_code(root):
    if not root.is_dir():
        raise SystemExit("Supply the verified M0 stage via --from-stage for the first import.")
    for path in (root, *root.rglob("*")):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise SystemExit("Linked code input refused.")
        if path.name.casefold() in ("data", "cards.json"):
            raise SystemExit("Data found in the code-only dependency.")
    files = stage.sources(root)
    stage.check("Code-only dependency", files, PREPARED)
    return files


def prepare(source):
    manifest = stage.read(Path(__file__).with_name("crates") / "Cargo.toml")
    expected = f'path = "../../private/tavern/candidate/{CODE.name}/{CRATE}"'
    if manifest.count(expected.encode()) != 1:
        raise SystemExit("QA manifest and pinned provider directory disagree")
    if source is not None:
        files = adapt(code_inputs(source / "observed"))
        stage.check("Imported code", files, PREPARED)
    if not CODE.exists() and source is not None:
        ROOT.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=ROOT) as tmp:
            dest = Path(tmp) / "code"
            for key, data in files.items():
                target = dest / key
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            check_code(dest)
            dest.rename(CODE)
    check_code(CODE)
    print("Code-only dependency verified:", PREPARED, flush=True)
