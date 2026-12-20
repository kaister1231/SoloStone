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
