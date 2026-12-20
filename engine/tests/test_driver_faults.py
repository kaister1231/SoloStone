"""Negative controls for the core tests. Only mutate disposable clean copies."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from test_clean_build import HERE, INPUTS, build_env


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise AssertionError("The core changed. Review the negative control before using it.")
    return source.replace(old, new)


def check():
    with TemporaryDirectory(prefix="driver-negative-") as tmp:
        root = Path(tmp) / "probe"
        for rel in INPUTS:
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE / rel, path)
        driver = root / "core/src/driver.rs"
        lobby = root / "core/src/lobby.rs"
        original = driver.read_text(encoding="utf-8")
        env = build_env(root, Path(tmp) / "empty")

        def run(source, expected=None, module=driver, suite=None):
            saved = module.read_bytes()
            module.write_text(source, encoding="utf-8")
            result = subprocess.run(
                ["cargo", "test", "--offline", "--locked", "-p", "tavern-core",
                 "--release", "--lib", "--color", "never"],
                cwd=root, capture_output=True, env=env, encoding="utf-8", errors="replace")
            module.write_bytes(saved)
            if expected is None:
                if result.returncode:
                    raise AssertionError(result.stderr + result.stdout)
                print("Unmodified core passed.")
                return
            # Reject compiler errors and failures in unrelated tests as evidence.
            failed = f"test {suite or module.stem}::tests::{expected} ... FAILED"
            if result.returncode == 0 or failed not in result.stdout.splitlines():
                raise AssertionError(f"Expected {failed}\n{result.stderr}\n{result.stdout}")
            print("Detected by", expected)

        run(original)
        run(replace_once(original, "let advanced = !matches!(command, Command::MoveOffer { .. });",
                         "let advanced = true;"),
            "moving_skips_automatic_work_then_read_advances_without_replacing_records")
        run(replace_once(original, "observer.end_bot(next.view(), decision)?;",
                         "let _ = observer.end_bot(next.view(), decision);"),
            "failed_second_bot_record_leaves_the_entire_turn_retryable")
        run(replace_once(original, "if self.snapshot()?.revision != expected {", "if false {"),
            "checked_actions_reject_other_sessions_and_duplicate_requests")
        run(replace_once(original, "trace.push(TraceEvent::ReplayReady);", ""),
            "failed_second_bot_record_leaves_the_entire_turn_retryable")
        run(replace_once(original, "trace.push(TraceEvent::Buff(row))", "drop(row)"),
            "buff_writes_publish_only_with_their_transaction")
        run(replace_once(original, "other => trace.push(TraceEvent::Effect(other)),", "_ => (),"),
            "mixed_effects_preserve_order_even_when_reply_is_unchanged")
        commit = root / "core/src/commit.rs"
        ledger = commit.read_text(encoding="utf-8")
        run(replace_once(ledger, "self.read = Some((revision, trace));", "self.read = None;"),
            "moving_skips_automatic_work_then_read_advances_without_replacing_records", commit, "driver")
        release = "next.release_replay(capture);"
        replay = "observer.replay(next.view())?;"
        run(replace_once(replace_once(original, release, ""), replay, release + " " + replay),
            "automatic_seat_is_observed_without_an_explicit_choice")
        layout = lobby.read_text(encoding="utf-8")
        run(replace_once(layout, "seen.push(next);", ""),
            "later_visible_ids_and_duplicate_tails_never_become_reserves", lobby)
        run(replace_once(layout, "offers[from..=to].rotate_left(1);", "offers.swap(from, to);"),
            "moving_a_slot_preserves_attachments_and_relative_order", lobby)
        query = root / "core/src/query.rs"
        preview = query.read_text(encoding="utf-8")
        run(replace_once(preview, "slots.push((choice, target));", "slots.push((slots.len(), target));"),
            "preview_uses_original_slots_and_unfiltered_choice_indexes", query, "driver")
        run(replace_once(preview, "locate(current, id) else {\n                return Some(Vec::new());",
                         "locate(current, id) else {\n                continue;"),
            "unmapped_or_fully_masked_targets_produce_no_partial_list", query, "driver")
        run(replace_once(original, "&& observer.capture_policy_replay()", "&& false"),
            "policy_capture_is_transactional_and_opt_in")
        practice = root / "core/src/practice.rs"
        settings = practice.read_text(encoding="utf-8")
        run(replace_once(settings, "u8::try_from(raw).ok()?", "raw as u8"),
            "settings_are_independent_and_validated_before_truncation", practice)
        run(replace_once(settings, "hand < limit", "hand <= limit"),
            "moves_and_grants_share_only_the_recruit_gate", practice)
        rule = root / "core/src/rule.rs"
        code = rule.read_text(encoding="utf-8")
        for old, new in (
            ("Action::Give { item, count }", "Action::Give { item, count: count.saturating_add(1) }"),
            ('"target" => Action::BuffTarget', '"target" => Action::BuffSelf'),
            ('"next_gold" => Gold::NextTurn', '"next_gold" => Gold::Now'),
            ("golden: copy,", "golden: !copy,"),
            ("positive(first)?.map(Action::PlayerEffect)", "positive(first)?.map(Action::SetData)"),
            ("Action::RandomGive { pool, count }", "Action::RandomGive { pool, count: count.saturating_add(1) }"),
            ('"direct" => Action::DirectBuff', '"direct" => Action::BuffTarget'),
            ('"left" => Action::BuffLeft', '"left" => Action::BuffRight'),
            ('recruit_only: first == "recruit"', 'recruit_only: first != "recruit"'),
            ('"target_taunt" => Action::TauntTarget', '"target_taunt" => Action::BuffTarget'),
        ):
            run(replace_once(code, old, new), "frozen_0626_primitives", rule)
        for old, new in (
            ("let index = hand.below(pool.len());", "let index = 0;"),
            ("if !hand.due(every)", "if hand.due(every)"),
            ("!recruit_only || !hand.in_combat()", "!recruit_only || hand.in_combat()"),
            ("hand.stack();", ""),
        ):
            run(replace_once(code, old, new), "hand_observes_order_capacity_and_guards", rule)
        run(replace_once(code, "tier != DrawTier::UpToOwn", "tier == DrawTier::UpToOwn"),
            "hand_executes_frozen_rows_against_old_writes", rule)


if __name__ == "__main__":
    check()
