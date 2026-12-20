"""Count distinct registrations and populated callbacks in the pinned QA source.

Only aggregate numbers leave the process. The isolated registration probe
requires the private offline toolchain and verified QA fixture. No client runs.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

import code_stage
from legacy import stage
import rule_import


HELPERS = {"sp": "spell", "tsp": "spell", "plain": "spell", "target_spell": "spell", "sc_spell": "spell",
           "active": "hero_power", "each_turn": "start_of_turn", "every_turn!": "on_attach"}
FLOW_DIRECT = re.compile(r"\b__flow_(\d+)\b")
DIRECT = re.compile(
    r"(?:\|c, me(?:, \w+)?\| crate::content::compiled::fire\(c, me, [0t], "
    r"|\|m\| crate::content::compiled::initialize\(m, )(\d+)\)")
SHOWN = re.compile(r"\|c, sh\| crate::content::compiled::shown\(c, sh, \d+, "
                   r"crate::content::compiled::Preview::(?:Attack|Health|Both)\)")
TYPES = {"Fx": 2, "FxT": 3, "FxE": 3, "FxPick": 4, "FxShown": 2}

# Pinned population only. A port may change how a callback is implemented,
# never improve its coverage by silently dropping an old registration.
POPULATION = {
    "battlecry": 84, "deathrattle": 107, "start_of_combat": 92, "rally": 46,
    "avenge": 26, "on_sell": 22, "hand_start_of_combat": 1, "start_of_turn": 146,
    "end_of_turn": 87, "activate": 28, "persistent_event": 7, "on_fill_shop": 15,
    "on_event": 320, "on_attach": 192, "spell": 251, "hero_power": 57,
    "scheduled": 6, "on_create": 14, "followup": 1, "after_attack": 1,
    "on_stats": 1, "on_merge": 3, "discover_pick": 4, "offer_ok": 4, "shown": 197,
}


def require(value):
    if not value:
        raise ValueError("Inventory invariant failed")


def schema(script):
    body = script.split("pub struct Script {", 1)[1].split("\n}", 1)[0]
    pairs = re.findall(r"^    pub (\w+): Option<(.+)>,", body, re.M)
    require(len(pairs) == body.count("Option<") == len(dict(pairs)))
    return dict(pairs)


def rust(fields, template):
    columns, markers = [], []
    for name, signature in fields.items():
        member = ""
        if signature.startswith("("):
            signature = signature[:-1].rsplit(", ", 1)[-1]
            member = ".2"
        n = TYPES.get(signature)
        if not n:
            require(signature.startswith("fn("))
            n = signature.split(")", 1)[0].count(",") + 1
        signature = signature.replace("&mut Ctx", "&mut crate::engine::Ctx")
        args = ", ".join("_" for _ in range(n))
        markers.append(f'marker!({name}, {signature}, TAG, |{args}| panic!("tag {{TAG}}"));')
        columns.append(f"s.{name}.map(|callback| callback{member} as usize),")
    return template.replace("/*FIELDS*/", "\n".join(columns)).replace("/*MARKERS*/", "\n".join(markers))


# Count only explicit block closures with known destination fields. A block
# is a syntactic category, not a prediction of migration cost. Helpers and
# indirect function pointers with no recognized shape stay unclassified.
TRIVIA = rule_import.TRIVIA


def materialize_flow_constants(live):
    """Use temporary probe factories so each pass can evaluate marker calls."""
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), live)
    declarations = re.compile(
        r"^const (?P<name>\w+): Script = (?P<body>Script \{\n.*?^\});",
        re.M | re.S,
    )
    marked = [item for item in declarations.finditer(masked)
              if FLOW_DIRECT.search(item["body"])]
    if not marked:
        return live
    # Reject aliases, nonliteral registrations and otherwise ambiguous names
    # before changing any expression in the private probe copy.
    flow_builder_slots(live)
    replacements = []
    for declaration in marked:
        name = declaration["name"]
        factory = "__inventory_const_" + name.lower()
        require(not re.search(rf"\b{factory}\b", masked))
        body = live[declaration.start("body"):declaration.end("body")]
        replacements.append((declaration.start(), declaration.end(),
                             f"fn {factory}() -> Script {{ {body} }}"))
        for use in re.finditer(rf"\b{name}\b", masked):
            if use.start() != declaration.start("name"):
                replacements.append((use.start(), use.end(), factory + "()"))
    for left, right, text in sorted(replacements, reverse=True):
        live = live[:left] + text + live[right:]
    return live


def tag_source(text, fields, bindings, found):
    live, sep, probes = text.partition("pub(super) const RULE_ROWS:")
    if not sep:
        live, sep, probes = text.partition("pub(super) const FLOW_ROWS:")
    live = materialize_flow_constants(live)
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), live)
    changes = []
    for match in (*DIRECT.finditer(masked), *FLOW_DIRECT.finditer(masked)):
        slot = int(match[1])
        hook = bindings[slot]["hook"]
        field = HELPERS.get(hook, hook)
        require(field in fields)
        found.append(slot)
        changes.append((match.start(), match.end(), field, slot + 1))
    for match in SHOWN.finditer(masked):
        changes.append((match.start(), match.end(), "shown", -2))
    pattern = re.compile(r"\b(" + "|".join(fields) +
                         r")\s*:\s*Some\(\s*(?:\([^|()\n]*?,\s*)?(\|[^|\n]*\|\s*\{)")
    for match in pattern.finditer(masked):
        depth = 1
        for i in range(match.end(), len(masked)):
            if masked[i] == "{":
                depth += 1
            elif masked[i] == "}":
                depth -= 1
                if depth == 0:
                    changes.append((match.start(2), i + 1, match[1], -1))
                    break
        require(depth == 0)
    end = len(live)
    for left, right, field, tag in sorted(changes, reverse=True):
        require(right <= end)
        live = live[:left] + f"crate::inventory::{field}::<{tag}>(" + live[left:right] + ")" + live[right:]
        end = left
    return live + sep + probes


def prepare(files, bindings, fields, *, catalog_slots=None, upgrade_slots=None):
    from rule_upgrade import catalog_upgrade_checks
    prefix = f"{code_stage.CRATE}/src/"
    scripts = {k[len(prefix):]: v.decode("utf-8") for k, v in files.items()
               if k.startswith(prefix) and k.endswith(".rs")}
    found = []
    for name in scripts:
        if name.startswith("content/") and name != "content/mod.rs":
            scripts[name] = tag_source(scripts[name], fields, bindings, found)
    require(sorted(found) == list(range(len(bindings))))
    template = Path(__file__).with_suffix(".rs").read_text(encoding="utf-8")
    catalog_checks = []
    for slot, prefix in (catalog_slots or {}).items():
        require(re.fullmatch(rule_import.LITERAL, prefix))
        catalog_checks.append(
            f"assert_eq!(calls.contains(&({list(fields).index('spell')}, {slot + 1})), "
            f"key.starts_with({prefix}) && crate::cards::db().get(crate::cards::cid(key)).kind "
            "== crate::cards::CardKind::TavernSpell);"
        )
    catalog_checks.extend(catalog_upgrade_checks(upgrade_slots or {}, fields))
    template = template.replace("/*CATALOG_CHECKS*/", "\n".join(catalog_checks))
    scripts["inventory.rs"] = rust(fields, template)
    scripts["main.rs"] = scripts.pop("lib.rs") + "\nmod inventory;\nfn main() { inventory::run(); }\n"
    return scripts


def isolated_lock(pinned):
    """Keep the existing provider dependency closure, including registry checksums."""
    entries = pinned.split("[[package]]")
    packages = tomllib.loads(pinned)["package"]
    lookup = {p["name"]: p.get("dependencies", []) for p in packages}
    require(len(lookup) == len(packages) == len(entries) - 1)
    needed = set()
    queue = ["taverngym"]
    while queue:
        name = queue.pop()
        if name not in needed:
            needed.add(name)
            queue.extend(lookup[name])
    return entries[0] + "".join("[[package]]" + entry
                               for package, entry in zip(packages, entries[1:])
                               if package["name"] in needed)


def probe(scripts, workspace, catalog):
    engine = Path(code_stage.__file__).resolve().parent
    manifest = """[package]
name = "taverngym"
version = "1.1.0"
edition = "2024"
publish = false

[workspace]

[features]
rule-checks = []

[dependencies]
serde = { version = "=1.0.229", features = ["derive", "rc"] }
serde_json = "=1.0.151"
"""
    for package, rel in (("tavern-core", "core"), ("tavern-catalog", "crates/tavern-catalog")):
        feature = ', features = ["qa-fixture"]' if package == "tavern-catalog" else ""
        manifest += f"{package} = {{ path = {json.dumps((engine / rel).as_posix())}{feature} }}\n"
    (workspace / "Cargo.toml").write_text(manifest, encoding="utf8")
    pinned = (engine / "crates/Cargo.lock").read_text(encoding="utf8")
    (workspace / "Cargo.lock").write_text(isolated_lock(pinned), encoding="utf8")
    for name, source in scripts.items():
        path = workspace / "src" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(source, encoding="utf8")
    env = dict(os.environ, CARGO_NET_OFFLINE="true", CARGO_TARGET_DIR=str(workspace / "target"),
               CARGO_PROFILE_DEV_DEBUG="0", CARGO_PROFILE_DEV_CODEGEN_UNITS="1")
    for key in ("SOLOSTONE_TAVERN_TEST_CATALOG", "TAVERN_REFERENCE_ROOT", "RUSTFLAGS",
                "CARGO_ENCODED_RUSTFLAGS", "RUSTC_WRAPPER", "RUSTC_WORKSPACE_WRAPPER"):
        env.pop(key, None)
    env["SOLOSTONE_TAVERN_TEST_CATALOG"] = str(catalog.absolute())

    # Diagnostics from compiler or registration failures can contain private
    # paths and names. The CLI presents only a short error on failure.
    p = subprocess.run(["cargo", "run", "--locked", "--offline", "--quiet"],
                       env=env, cwd=workspace, stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL, timeout=300, check=True)
    return json.loads(p.stdout)


def stats():
    return dict(total=0, v1=0, complex=0, unclassified=0, previews=0, remaining=0)


def count(fields, rows, tags, recipes, modules):
    require(rows and tags and len(tags) == len(recipes))
    require(len(fields) == len(set(fields)) > 0)
    hooks = {name: stats() for name in fields}
    scripts = dict(total=len(rows), with_callbacks=0, without_callbacks=0,
                   with_v1=0, fully_v1=0, partly_v1=0)
    bindings = Counter()
    for row in rows:
        scripts["with_callbacks" if row else "without_callbacks"] += 1
        seen = set()
        marked = 0
        for index, tag in row:
            require(type(index) is int and type(tag) is int and 0 <= index < len(fields))
            require(index not in seen and -2 <= tag <= len(tags))
            seen.add(index)
            key = fields[index]
            hook = hooks[key]
            hook["total"] += 1
            if tag > 0:
                declared = tags[tag - 1]
                require(key == HELPERS.get(declared, declared)
                        or (declared == "every_turn!" and key == "start_of_turn"))
                bindings[tag - 1] += 1
                marked += 1
                hook["v1"] += 1
            else:
                require(tag != -2 or key == "shown")
                hook[{-2: "previews", -1: "complex", 0: "unclassified"}[tag]] += 1
                hook["remaining"] += 1
        if marked:
            scripts["with_v1"] += 1
            scripts["fully_v1" if marked == len(row) else "partly_v1"] += 1
    callbacks = {label: sum(values[label] for values in hooks.values()) for label in stats()}
    actions = Counter(recipe.split()[0] for recipe in recipes)
    return dict(schema=1, scripts=scripts, callbacks=callbacks, hooks=hooks,
                source=dict(modules=modules, v1_slots=len(tags), v1_recipes=len(set(recipes)),
                            unbound_slots=len(tags) - len(bindings),
                            multi_bound_slots=sum(n > 1 for n in bindings.values())),
                actions=dict(actions))


def builder_slots(live):
    """Count the reviewed Script builders independently of the marker pass.

    Only direct fields in a pinned free function can be shared this way.
    Do not infer expected multiplicity from the registrations under test.
    """
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), live)
    builders = re.compile(r"^fn (\w+)\([^\n]*\) -> Script \{\n    Script \{\n"
                          r"(.*?)^    \}\n\}", re.M | re.S)
    members = re.compile(r"^        (spell|on_attach|start_of_turn|on_create): Some\(", re.M)
    slots = {}
    for builder in builders.finditer(masked):
        name, body = builder.groups()
        # Exclude the definition itself. One call site means an ordinary slot.
        count = len(re.findall(r"\b" + name + r"\(", masked)) - 1
        for member in members.finditer(body):
            direct = DIRECT.match(body, member.end())
            if count <= 1 or not direct:
                continue
            slot = int(direct[1])
            require(slot not in slots)
            slots[slot] = (member[1], count)
    return slots


def flow_builder_slots(live):
    """Derive flow multiplicities from the explicit source registrations."""
    live = live.replace("\r\n", "\n")
    masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), live)
    builders = re.compile(
        r"^fn (?P<function>\w+)\(\) -> Script \{\n    Script \{\n(?P<fn_body>.*?)^    \}\n\}"
        r"|^const (?P<constant>\w+): Script = Script \{\n(?P<const_body>.*?)^\};",
        re.M | re.S,
    )
    members = re.compile(
        r"^ +(?P<field>\w+): Some\((?P<tuple>\([^,\n]+, [^,\n]+, )?"
        r"__flow_(?P<slot>\d+)(?(tuple)\))\),$",
        re.M,
    )
    registry = re.compile(r"^(?:pub )?fn scripts\(\) -> Vec<\(&'static str, Script\)> \{", re.M)
    ranges = [(m.end(), rule_import.close_at(masked, m.end() - 1)) for m in registry.finditer(masked)]
    literal = rule_import.LITERAL
    slots = {}
    for builder in builders.finditer(masked):
        name_group = "function" if builder["function"] else "constant"
        body = builder["fn_body"] if builder["function"] else builder["const_body"]
        found = list(members.finditer(body))
        require(len(found) == len(FLOW_DIRECT.findall(body)))
        if not found:
            continue

        name = builder[name_group]
        call = rf"\b{re.escape(name)}\b"
        uses = {m.start() for m in re.finditer(call, masked)} - {builder.start(name_group)}
        if name_group == "function":
            call += r"\(\)"
        keys = []
        tuples = re.compile(rf"^        \((?P<key>[^,\n]+), (?P<call>{call})\),[ \t]*$", re.M)
        for match in tuples.finditer(masked):
            require(any(start <= match.start() < end for start, end in ranges))
            key = live[match.start("key"):match.end("key")]
            require(re.fullmatch(literal, key))
            keys.append(key)
            uses.remove(match.start("call"))
        loops = re.compile(rf"^    for (?P<id>\w+) in \[(?P<keys>[^\]]+)\] \{{\n"
                           rf"        v\.push\(\((?P=id), (?P<call>{call})\)\);\n    \}}$",
                           re.M)
        for match in loops.finditer(masked):
            require(any(start <= match.start() < end for start, end in ranges))
            source_keys = live[match.start("keys"):match.end("keys")]
            require(re.fullmatch(rf"(?:\s*{literal}\s*,)+\s*", source_keys))
            keys.extend(re.findall(literal, source_keys))
            uses.remove(match.start("call"))
        require(not uses and len(keys) == len(set(keys)) > 1)
        for member in found:
            field = member["field"]
            slot = int(member["slot"])
            require(field in POPULATION and slot not in slots)
            slots[slot] = (field, len(keys))
    return slots


def check_slots(fields, rows, tags, shared=None):
    """Every slot must match its own source binding, even for shared helpers."""
    actual = Counter((tag - 1, fields[index]) for row in rows for index, tag in row if tag > 0)
    expected = Counter((slot, HELPERS.get(hook, hook)) for slot, hook in enumerate(tags))
    expected.update((slot, "start_of_turn") for slot, hook in enumerate(tags) if hook == "every_turn!")
    for slot, (field, uses) in (shared or {}).items():
        require(0 <= slot < len(tags) and tags[slot] == field and uses > 1)
        expected[slot, field] += uses - 1
    require(actual == expected)
    multiplicity = Counter(slot for slot, _ in actual.elements())
    return {str(k): v for k, v in Counter(multiplicity.values()).items()}


def check_population(report):
    require(report["scripts"]["total"] == 1353)
    require(report["scripts"]["without_callbacks"] == 98)
    require({k: row["total"] for k, row in report["hooks"].items()} == POPULATION)


def inventory(root):
    from rule_shared import catalog_spell_factory
    from rule_upgrade import catalog_upgrade_expectations, catalog_upgrade_slots

    old = code_stage.code_inputs(root / "observed")
    coverage = {}
    compiled = code_stage.adapt(old, audit=coverage)
    stage.check("Pinned provider", compiled, code_stage.PREPARED)
    info = coverage["declarative"]
    tags = info["bindings"]
    require([entry["slot"] for entry in tags] == list(range(info["total"])))
    prefix = code_stage.CRATE + "/src/"
    fields = schema(compiled[prefix + "script.rs"].decode())
    recipes = []
    programs = []
    shared = {}
    shared_flows = {}
    catalog_slots = {}
    upgrade_slots = {}
    modules = 0
    for name in sorted(compiled):
        if name.startswith(prefix + "content/") and name.endswith(".rs") and not name.endswith("/mod.rs"):
            modules += 1
            for marker in ("FLOW_ROWS", "LATE_FLOW_ROWS", "ACCOUNTING_FLOW_ROWS"):
                flow = compiled[name].decode().split(f"pub(super) const {marker}:", 1)
                if len(flow) == 2:
                    programs.extend(re.findall(r'^    \("(flow [a-z0-9_/ ]+)",', flow[1].split("\n];", 1)[0], re.M))
            live = compiled[name].decode().split("pub(super) const RULE_ROWS:", 1)
            code = live[0].split("pub(super) const FLOW_ROWS:", 1)[0].split("pub(super) const LATE_FLOW_ROWS:", 1)[0]
            local_flows = flow_builder_slots(code)
            masked = TRIVIA.sub(lambda m: re.sub("[^\n]", " ", m[0]), code)
            catalog_shared = catalog_spell_factory(masked, code)
            require(not catalog_slots.keys() & catalog_shared.keys())
            catalog_slots.update(catalog_shared)
            upgrade_shared = catalog_upgrade_slots(masked, code)
            require(not upgrade_slots.keys() & upgrade_shared.keys())
            upgrade_slots.update(upgrade_shared)
            require(not shared_flows.keys() & local_flows.keys())
            shared_flows.update(local_flows)
            if len(live) == 2:
                local = builder_slots(live[0])
                require(not shared.keys() & local.keys())
                shared.update(local)
                table = live[1].split("\n];", 1)[0]
                recipes.extend(re.findall(r'^    \("([a-z0-9_/ ]+)",', table, re.M))
    require(len(programs) == rule_import.FLOW_COUNT)
    recipes.extend(programs)
    from rule_resolution import CASES
    typed = [tag for tag in tags if tag["action"] == "resolution"]
    require(len(typed)==len(CASES) and typed==tags[-len(typed):])
    require(Counter(row["hook"] for row in typed)=={"on_merge":3,"discover_pick":4})
    recipes.extend("resolution " + name for name in CASES.values())
    require(len(fields) == 25)
    names = [m["hook"] for m in tags]
    require(Counter(shared.values()) == Counter({("spell", 2): 1, ("spell", 3): 1,
                                                 ("on_attach", 2): 1, ("start_of_turn", 2): 2,
                                                 ("on_create", 2): 2, ("on_attach", 5): 1,
                                                 ("on_attach", 3): 1, ("start_of_turn", 3): 1}))
    catalog_path = root / "observed" / code_stage.CRATE / "data/cards.json"
    catalog = json.loads(catalog_path.read_bytes())["cards"]
    for slot, literal in catalog_slots.items():
        prefix = json.loads(literal)
        keys = [card["id"] for card in catalog
                if card["id"].startswith(prefix) and card["kind"] == "tavern_spell"]
        require(len(keys) == len(set(keys)) > 1 and slot not in shared_flows)
        shared_flows[slot] = ("spell", len(keys))
    upgrade_expected = catalog_upgrade_expectations(upgrade_slots, catalog)
    require(not shared_flows.keys() & upgrade_expected.keys())
    shared_flows.update(upgrade_expected)
    require(Counter(shared_flows.values()) == Counter({
        ("on_attach", 2): 3, ("on_attach", 3): 1, ("on_attach", 5): 1, ("on_event", 3): 1, ("on_event", 4): 1, ("on_event", 5): 1, ("on_event", 8): 1, ("activate", 5): 1,
        ("start_of_turn", 2): 2, ("hero_power", 2): 1,
        ("start_of_combat", 7): 1, ("rally", 7): 1, ("deathrattle", 7): 1, ("end_of_turn", 3): 1,
        ("spell", 2): 1, ("spell", 3): 1, ("spell", 4): 1, ("spell", 12): 1, ("spell", 46): 1,
    }))
    require(not shared.keys() & shared_flows.keys())
    source = prepare(compiled, tags, fields, catalog_slots=catalog_slots, upgrade_slots=upgrade_slots)
    with TemporaryDirectory(prefix="rules-census-") as temp:
        rows = probe(source, Path(temp), root / "observed" / code_stage.CRATE / "data/cards.json")
    result = count(list(fields), rows, names, recipes, modules)
    check_population(result)
    result["source"]["binding_histogram"] = check_slots(list(fields), rows, names, shared | shared_flows)
    result["source"]["v1_modules"] = info["modules"]
    require(result["actions"] == rule_import.EXPECTED == info["actions"])
    require(result["callbacks"]["previews"] == info["previews"])
    require(result["source"]["v1_slots"] == 437 + rule_import.FLOW_COUNT + rule_import.EXPECTED["resolution"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-stage", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = inventory(args.from_stage)
    except (Exception, SystemExit):
        sys.exit("Registration inventory failed. Check the pinned inputs and cached offline toolchain.")
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
