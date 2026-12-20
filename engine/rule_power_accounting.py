"""Compile the active use-accounting step through the existing action boundary."""

from pathlib import Path
import re

def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Unexpected provider accounting boundary")
    return source.replace(old, new)


def accounting_source(files, crate):
    prefix = crate + "/src/"
    content = prefix + "content/"
    empty = r"hero_power: Some\((\|_, _, _\| \{\})\),\s+end_of_turn: Some\("
    found = []
    for key, data in files.items():
        if key.startswith(content) and key.endswith(".rs") and not key.endswith("/mod.rs"):
            for match in re.finditer(empty, data.decode()):
                found.append((key, match.span(1)))
    site, = found
    return site


def install(files, crate, slot):
    prefix = crate + "/src/"
    content = prefix + "content/"
    key, (begin, end) = accounting_source(files, crate)
    module = Path(key).stem
    name = f"__flow_{slot}"
    source = files[key].decode()
    source = source[:begin] + name + source[end:]
    files[key] = (source + f"""
pub(super) const ACCOUNTING_FLOW_ROWS: &[(&str, crate::content::compiled::Port)] = &[
    ("flow 0 with4_set_set_if1_set 1", |c, me, _, _, plan, event| {{
        let resets = crate::script::script(me.card)
            .is_some_and(|s| s.has_flag(crate::script::flag::HP_DISCOUNT_RESETS));
        for root in plan.start(event) {{
            if let Some((power, steps)) = root.first(
                c.player(me.side).and_then(|p| p.powers.get_mut(me.data as usize))
            ) {{
                for step in steps {{
                    match (step.port(), step.operation()) {{
                        (1, tavern_core::rule::Operation::State) => power.uses_turn += u32::from(plan.value(0)),
                        (2, tavern_core::rule::Operation::State) => power.uses_game += u32::from(plan.value(0)),
                        (3, tavern_core::rule::Operation::When) => {{
                            for reset in step.branch(resets && power.cost_mod < 0) {{
                                assert_eq!(reset.operation(), tavern_core::rule::Operation::State);
                                power.cost_mod = 0;
                            }}
                        }}
                        _ => unreachable!("unexpected hero-power accounting operation"),
                    }}
                }}
            }}
        }}
    }}),
];

#[inline(never)]
pub(super) fn {name}(c: &mut crate::engine::Ctx, me: crate::script::Me, t: crate::content::EntityId) {{
    crate::content::compiled::run_flow(c, me, t, None, {slot});
}}

#[cfg(feature = "rule-checks")]
pub(super) const ACCOUNTING_FLOW_TESTS: &[(&str, crate::content::compiled::FlowCheck)] = &[
    ("hero_power", crate::content::compiled::FlowCheck::PowerAccounting({name})),
];
""").encode()

    recruit_key = prefix + "recruit.rs"
    recruit = files[recruit_key].decode()
    begin = recruit.index("                // Pay and count the use only now")
    end = recruit.index("                // Sous Chef Sticker: after you use your Hero Power", begin)
    original = recruit[begin:end]
    repeat = re.search(r'has_trinket_id\(crate::cardid!\(("[a-zA-Z0-9_]+")\)\)', original)
    if repeat is None:
        raise ValueError("Missing power-repeat source")
    native_begin = original.index("                let resets =")
    native_end = original.index("                self.g.log", native_begin)
    native = original[native_begin:native_end]
    dispatch = (
        "                let accounting = crate::content::compiled::accounts_power_use(fx);\n"
        "                if accounting && !crate::content::compiled::reference_power_accounting() {\n"
        "                    fx(self, Me { side, eid: 0, card: hp, golden: false, opt,\n"
        "                                  pos: 0, data: slot as i32 }, target);\n"
        "                } else {\n"
        + "".join("    " + line for line in native.splitlines(keepends=True))
        + "                }\n"
    )
    changed = original[:native_begin] + dispatch + original[native_end:]
    changed = replace(changed, "                    fx(self, me, target);\n",
                       "                    if !accounting { fx(self, me, target); }\n")
    files[recruit_key] = (recruit[:begin] + changed + recruit[end:]).encode()

    bridge_key = content + "mod.rs"
    bridge = files[bridge_key].decode()
    begin = bridge.index("const FLOW_GROUPS:")
    end = bridge.index("];", begin)
    bridge = bridge[:end] + f"    crate::content::{module}::ACCOUNTING_FLOW_ROWS,\n" + bridge[end:]
    begin = bridge.index("pub fn flow_checks()")
    end = bridge.index("];", begin)
    bridge = bridge[:end] + f"    crate::content::{module}::ACCOUNTING_FLOW_TESTS,\n" + bridge[end:]
    bridge = replace(bridge, "pub enum FlowCheck {\n",
                     "pub enum FlowCheck {\n    PowerAccounting(crate::script::FxT),\n")
    helper = f"""
pub(crate) fn accounts_power_use(effect: crate::script::FxT) -> bool {{
    std::ptr::fn_addr_eq(effect, crate::content::{module}::{name} as crate::script::FxT)
}}

#[cfg(feature = "rule-checks")]
std::thread_local! {{
    static NATIVE_POWER_ACCOUNTING: std::cell::Cell<bool> = const {{ std::cell::Cell::new(false) }};
}}

pub(crate) fn reference_power_accounting() -> bool {{
    #[cfg(feature = "rule-checks")]
    {{ return NATIVE_POWER_ACCOUNTING.get(); }}
    #[cfg(not(feature = "rule-checks"))]
    {{ false }}
}}

#[cfg(feature = "rule-checks")]
pub fn with_reference_power_accounting<T>(run: impl FnOnce() -> T) -> T {{
    struct Restore(bool);
    impl Drop for Restore {{
        fn drop(&mut self) {{ NATIVE_POWER_ACCOUNTING.set(self.0); }}
    }}
    let _restore = Restore(NATIVE_POWER_ACCOUNTING.replace(true));
    run()
}}

#[cfg(feature = "rule-checks")]
pub fn power_accounting_fixture() -> (crate::cards::CardId, crate::cards::CardId) {{
    let power = crate::cards::db().iter().find(|d| {{
        crate::script::script(d.cid).and_then(|s| s.hero_power).is_some_and(accounts_power_use)
    }}).expect("accounting source").cid;
    (power, crate::cards::cid({repeat[1]}))
}}
"""
    at = bridge.rindex("}")
    files[bridge_key] = (bridge[:at] + helper + bridge[at:]).encode()
