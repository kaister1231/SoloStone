"""Compile attachment logic that changes inventory or queues a delayed effect."""

import re


def compose_program(body, emitter):
    plain = " ".join(body.split())
    if "let lb = cid(LOCKBOX); let mut open = 0;" in plain:
        counter = "*data -= 1;"
        check = "if let Item::Spell { card, data } = &mut h.item && *card == lb"
        if plain.count(counter) == 1 and check in plain and "for _ in 0..open { open_lockbox(c, me.side); }" in plain:
            recipe, ports = emitter().emit(body.replace(counter, "slot_data -= 1;"), False)
            return recipe, ports.replace("slot_data -= 1;", counter)
    delayed = re.fullmatch(
        r"schedule\( c, me\.side, Scheduled \{ turns_left: (?P<turns>\d+), "
        r"script: me\.card, target: 0, a: (?P<a>\d+), b: (?P<b>\d+), "
        r"if_won: (?P<guard>true|false), \}, \);?",
        plain,
    )
    if delayed is None or max(map(int, (delayed["turns"], delayed["a"], delayed["b"]))) > 255:
        return None
    flags = "1" if delayed["guard"] == "true" else "0"
    return (
        f"flow 0 read1_set {delayed['turns']}_{delayed['a']}_{delayed['b']}_{flags}",
        "let __read = __plan.start(__event_key).next().expect(\"scheduled payload\"); "
        "assert_eq!(__read.operation(), tavern_core::rule::Operation::Read); "
        "let (turns_left, a, b, if_won) = __plan.deferred_payload(); "
        "let __write = __read.body().next().expect(\"schedule insertion\"); "
        "assert_eq!(__write.operation(), tavern_core::rule::Operation::State); "
        "schedule(c, me.side, Scheduled { turns_left, script: me.card, target: 0, a, b, if_won });",
    )
