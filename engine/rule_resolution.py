"""Attach independent merge and discover resolution to their actual typed registrations."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re

# Exact reviewed signatures. A changed callback must be audited again.
CASES = {
    "974881e19a06c9ebcb1fc4": "progress_below",
    "7da0491623fc24622db1d7": "progress_max",
    "de7e92abd2cd675a934af9": "ordered_slots",
    "3f8dd0df8d78ae16dac6e8": "mark",
    "7b82b32efd5b495c297490": "form_keep",
    "40a0a89d084f724d108448": "form_replace",
    "b668b541aea505ad50aecd": "stats",
}

def handler(action, original):
    if action.startswith("progress"):
        limit = re.search(r"\*c\s*<\s*(\d+)", original)
        bound = "None" if not limit else f"Some({int(limit[1])})"
        return f"g.counter = core_rule::carry_progress(parts.iter().map(|m| m.counter), {bound});"
    if action == "ordered_slots":
        return "g.counter = core_rule::combine_slots(g.counter, parts.iter().map(|m| m.counter), CREW_BITS);"
    if action == "mark":
        return """
        if let Item::Minion(pick) = item
            && let Some(eid) = core_rule::marked_source(pick.gift_data)
            && let Some(host) = c.minion_mut(eid)
        {
            host.counter = core_rule::append_slot(host.counter, i32::from(pick.card.0) + 1, CREW_BITS);
            c.emit(Event::Discovered { side, card: pick.card, hid: 0 });
        }
        None"""
    if action in ("form_keep", "form_replace"):
        keep = str(action=="form_keep").lower()
        return """
        let kind = db().normal_of(source);
        let available = c.friendly_where(side, |unit| {
            unit.counter == WAIT && db().normal_of(unit.card) == kind
        });
        let pick = match item { Item::Minion(m) => Some(m), _ => None };
        if let Some((eid, mut form, preserve)) = core_rule::choose_form(available, pick, KEEP) {
            c.take_pool_copy(&mut form);
            transform_into(c, side, eid, form, preserve);
        }
        None""".replace("KEEP",keep)
    if action == "stats":
        base = re.findall(r"(\d+)i32\.saturating_add",original)
        if len(base)!=2 or base[0]!=base[1]:
            raise ValueError("Review replacement amounts")
        return """
        let target = c.player(side).and_then(|owner| {
            core_rule::pop_choice(&mut owner.discover_targets, &source)
        });
        if let Some(eid) = target {
            trinkets_p8::transform_any(c, side, eid, db().normal_of(item.card()));
            let (atk, hp) = core_rule::replacement_stats(BASE, c.spell_extra(side));
            c.set_stats(eid, atk, hp);
        }
        None""".replace("BASE",base[0])
    raise ValueError("Unknown resolution")

def migrate_resolutions(files,prefix,sites,bindings,close_at):
    groups=[]
    seen=Counter()
    types = """
#[cfg(feature = "rule-checks")]
pub type MergeFn = fn(&mut crate::state::Minion, &[crate::state::Minion]);
#[cfg(feature = "rule-checks")]
#[derive(Clone, Copy)]
pub enum ResolutionCheck {
    Merge(MergeFn, MergeFn),
    Pick(crate::script::FxPick, crate::script::FxPick),
}
"""
    for key in sorted(files):
        if not key.startswith(prefix) or not key.endswith(".rs") or key==prefix+"mod.rs":
            continue
        text=files[key].decode()
        end=re.search(r"pub\(super\) const (?:RULE|FLOW|LATE_FLOW)_ROWS:",text)
        live=text[:end.start()] if end else text
        changes=[]
        functions=[]
        tests=[]
        for match in re.finditer(r"\b(discover_pick|on_merge): Some\(",live):
            left=match.end()
            right=close_at(live,left-1)
            original=live[left:right]
            digest=sha256(" ".join(original.split()).encode()).hexdigest()[:22]
            if digest not in CASES:
                raise ValueError("Unexpected typed callback")
            action=CASES[digest]
            seen[action]+=1
            module=Path(key).stem
            index=len(sites)
            hook=match[1]
            sites.append((hook,"resolution "+action))
            bindings.append(dict(slot=index,module=module,hook=hook,action="resolution"))
            wrapper=f"__flow_{index}"
            changes.append((left,right,wrapper))
            if hook=="on_merge":
                variant="Merge"
                signature="(g: &mut crate::state::Minion, parts: &[crate::state::Minion])"
            else:
                variant="Pick"
                signature=("(c: &mut crate::engine::Ctx, side: crate::types::Side, "
                           "source: crate::cards::CardId, item: crate::state::Item) -> Option<crate::state::Item>")
                if action=="mark":
                    signature=signature.replace("source:", "_source:")
            impl=handler(action,original)
            functions.append(f"#[inline(never)] fn {wrapper}{signature} {{ use tavern_core::resolution as core_rule; {impl} }}")
            tests.append(f'    crate::content::compiled::ResolutionCheck::{variant}({original}, {wrapper}),')
        if not changes:
            continue
        groups.append(module)
        for left,right,name in reversed(changes):
            text=text[:left]+name+text[right:]
        text+='\n#[cfg(feature = "rule-checks")]\npub(super) const RESOLUTION_TESTS: &[crate::content::compiled::ResolutionCheck] = &[\n'
        text+="\n".join(tests)+"\n];\n"+"\n".join(functions)+"\n"
        files[key]=text.encode()
    if seen!=Counter(CASES.values()):
        raise ValueError("Missing or repeated resolution")
    registry=", ".join(f"crate::content::{name}::RESOLUTION_TESTS" for name in groups)
    return groups,types+f"""
#[cfg(feature = "rule-checks")]
pub fn resolution_checks() -> Vec<ResolutionCheck> {{
    [{registry}].iter().flat_map(|rows| rows.iter().copied()).collect()
}}
"""
