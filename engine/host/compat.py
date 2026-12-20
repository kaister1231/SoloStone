"""Apply the 37.2 presentation correction to an isolated session build only."""
from pathlib import Path
import re


def install(provider, crate, original):
    # Bind to the reviewed zero-cost FriendlyOther handler, never a localized name or row number.
    key = f"{crate}/src/content/demons.rs"
    match = re.findall(
        r'\(\s*"([a-zA-Z0-9_]+)",\s*Script\s*\{\s*'
        r'activate:\s*Some\(\(0,\s*TargetSpec::FriendlyOther,\s*\|c, me, t\|\s*\{\s*'
        r'if c\.consume_friendly\(me\.side, me\.eid, t, me\.g\(\)\)\.is_some\(\) \{\s*'
        r'c\.gain_gold\(me\.side, 3 \* me\.g\(\)\);',
        original[key].decode("utf8"),
    )
    if len(match) != 1:
        raise ValueError("Review the version-specific activation handler")
    path = provider / crate / "src/cards.rs"
    code = path.read_text("utf8")
    anchor = 'let raw: RawDb = serde_json::from_str(json).expect("cards.json parses");'
    if code.count(anchor) != 1:
        raise ValueError("Review the parser boundary")
    patch = Path(__file__).with_name("compat.rs").read_text("utf8")
    body = anchor.replace("let raw:", "let mut raw:") + """
        if tavern_catalog::upstream_input() {
            correct_active_consume(&mut raw.cards, "__NORMAL__");
        }"""
    path.write_bytes((code.replace(anchor, body.replace("__NORMAL__", match[0])) + "\n" + patch).encode())
    observe_wheels(provider / crate / "src")


def observe_wheels(src):
    """Publish the committed wheel roll in the session build, never in the reference path."""
    anchor = 'let __switch = __read.body().next().expect("wheel outcome"); match __bucket {'
    emit = """if c.owner[side] == Some(0) {
        if let Some(report) = crate::WHEEL_OBSERVER.get() {
            report(me.eid, &crate::cards::db().get(me.card).id, __bucket as usize);
        }
    } """
    for module in ("buddies_b", "quests", "trinkets_p2", "tw_murlocs_mechs"):
        path = src / "content" / (module + ".rs")
        code = path.read_text("utf8")
        if code.count(anchor) != 1:
            raise ValueError(f"Review the wheel outcome boundary in {module}")
        path.write_bytes(code.replace(anchor, emit + anchor).encode())
    with (src / "lib.rs").open("ab") as stream:
        stream.write(b"""
thread_local! {
    pub static WHEEL_OBSERVER: std::cell::Cell<Option<fn(u32, &str, usize)>> =
        const { std::cell::Cell::new(None) };
}
""")
