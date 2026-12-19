"""Switch verified local ABI test sessions. No plugin installation or client launch."""
import argparse
from contextlib import AbstractContextManager
from dataclasses import dataclass
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from candidate import CATALOG, HERE
import engine_pair

LABELS = ("局面", "对战记录", "回合结束", "回放")
TIMEOUT = 15


@dataclass(frozen=True)
class Reply:
    hashes: tuple
    state: tuple
    actions: tuple

    @property
    def status(self):
        return int(self.hashes[0].split(":")[0])

    @classmethod
    def parse(cls, line):
        fields = line.split()
        if len(fields) < 4 or (len(fields) != 4 and len(fields) < 11):
            raise ValueError("Incomplete response")
        return cls(tuple(fields[:4]), tuple(map(int, fields[4:11])), tuple(fields[11:]))


class Worker(AbstractContextManager):
    """Each role owns one process and one lifetime-bound C# module handle."""
    def __init__(self, pair, role):
        path, expected, fixture = pair.resolve(role)
        self.tmp = TemporaryDirectory(prefix="tavern-probe-")
        self.proc = None
        try:
            home = Path(self.tmp.name)
            src, exe = home / "Probe.cs", home / "Probe.exe"
            binding = (HERE.parent / "native/EngineBinding.cs.in").read_text(encoding="utf-8-sig")
            harness = (HERE / "tests/EngineProbe.cs").read_text(encoding="utf-8-sig")
            src.write_text("#define TAVERN_QA\nusing System;\nusing System.IO;\n"
                           "using System.Runtime.InteropServices;\n"
                           + binding.replace("__HASH__", expected.upper()) + "\n" + harness,
                           encoding="utf-8-sig")
            env = os.environ.copy()
            env.pop(CATALOG, None)
            compiler = Path(env["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
            subprocess.run([compiler, "/nologo", "/platform:x64", f"/out:{exe}", src],
                           env=env, check=True, cwd=home, timeout=60)
            if fixture is not None:
                env[CATALOG] = str(fixture)
            self.proc = subprocess.Popen([exe, path], env=env, cwd=home, text=True,
                                         encoding="ascii", stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.lines = Queue()
            self.reader = Thread(target=self._read, daemon=True)
            self.reader.start()
            if self.receive() != "READY":
                raise RuntimeError("Unexpected engine handshake")
        except BaseException:
            self.close()
            raise

    def _read(self):
        try:
            for line in self.proc.stdout:
                self.lines.put(line.strip())
        finally:
            self.lines.put(None)

    def receive(self):
        try:
            line = self.lines.get(timeout=TIMEOUT)
        except Empty as exc:
            raise TimeoutError("Engine reply timed out") from exc
        if not line or line.startswith("ERROR "):
            raise RuntimeError(line or "Engine process stopped")
        return line

    def request(self, seed, action):
        self.proc.stdin.write(f"{seed} {action}\n")
        self.proc.stdin.flush()
        return Reply.parse(self.receive())

    def close(self):
        if self.proc is not None:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            if hasattr(self, "reader") and self.reader.is_alive():
                self.reader.join(1)
            self.proc.stdout.close()
            self.proc = None
        self.tmp.cleanup()

    def __exit__(self, *_):
        self.close()


def compare(old, new, step):
    if old != new:
        for label, left, right in zip(LABELS, old.hashes, new.hashes):
            if left != right:
                raise ValueError(f"第 {step} 步的{label}不一致")
        raise ValueError(f"第 {step} 步的摘要字段不一致")


class Session(AbstractContextManager):
    """Keep the old process current. No raw snapshots, saved profiles or extra writes."""
    def __init__(self, pair, seed, worker=Worker):
        self.pair, self.seed, self.worker = pair, seed, worker
        self.old = worker(pair, "old")
        self.new = None
        self.trace = []
        self.view = None
        self.fallback = None

    @property
    def role(self):
        return "new" if self.new is not None else "old"

    def select(self, role):
        if role == "old":
            current, self.new = self.new, None
            if current is not None:
                current.close()
        elif role == "new":
            if self.new is not None:
                return
            fresh = self.worker(self.pair, "new")
            try:
                for i, (action, expected) in enumerate(self.trace, start=1):
                    compare(expected, fresh.request(self.seed, action), i)
            except BaseException:
                fresh.close()
                raise
            self.new = fresh
        else:
            raise ValueError("Unknown engine")

    def try_select(self, role):
        """Keep the reference usable even if startup with --engine new fails."""
        try:
            self.select(role)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
            detail = str(error) if isinstance(error, (ValueError, RuntimeError)) else type(error).__name__
            print(f"切换未完成，保留旧版。{detail}")

    def step(self, action):
        # Never retry a command after the reference has already accepted it.
        result = self.old.request(self.seed, action)
        if result.status <= 0 or len(result.state) != 7:
            raise RuntimeError(f"旧版未接受请求，状态 {result.status}")
        self.trace.append((action, result))
        self.fallback = None
        if self.new is not None:
            try:
                other = self.new.request(self.seed, action)
                compare(result, other, len(self.trace))
                result = other
            except (OSError, ValueError, RuntimeError) as error:
                self.select("old")
                self.fallback = "候选进程未响应" if isinstance(error, OSError) else str(error)
        self.view = result
        return result

    def __exit__(self, *_):
        try:
            self.select("old")
        finally:
            self.old.close()


def smoke(pair):
    """Cross a recorded turn, roll back, catch up a second time and continue."""
    with Session(pair, 720) as session:
        for move in (-1, 30, 9, 46):
            session.step(move)
        session.select("new")
        combat = session.step(0)
        if session.fallback or combat.hashes[3].startswith("0:"):
            raise RuntimeError(session.fallback or "Expected a nonempty replay")
        session.select("old")
        session.step(1)
        session.select("new")
        session.step(9)
        if session.fallback:
            raise RuntimeError(session.fallback)
        session.select("old")
        session.step(46)
        session.step(0)
    print("C# ABI switch OK: old -> new -> old -> new -> old, replay and continuation verified.")

    # Catch up with one hidden reserve spent, use a second one, then
    # resume after freezing and moving the first offer to the last slot.
    with Session(pair, 722) as session:
        session.step(-4)
        session.step(-12)
        session.select("new")
        session.step(-11)
        if session.fallback:
            raise RuntimeError(session.fallback)
        session.select("old")
        for move in (30, 2, -103):
            session.step(move)
        session.select("new")
        session.step(11)
        if session.fallback:
            raise RuntimeError(session.fallback)
    print("Slot recovery OK: reroll, freeze, move and purchase.")


def recovery(pair):
    """Close just the test child's input. Verify fallback and catch-up against a fresh process."""
    with Session(pair, 720) as session:
        session.step(-4)
        session.select("new")
        session.step(30)
        if session.fallback:
            raise RuntimeError(session.fallback)
        session.new.proc.stdin.close()
        session.new.proc.wait(TIMEOUT)
        session.step(9)
        if session.role != "old" or not session.fallback or len(session.trace) != 3:
            raise RuntimeError("Reference did not survive candidate exit")
        session.select("new")
        session.step(46)
        session.step(0)
        if session.role != "new" or session.view.state[0] != 2:
            raise RuntimeError("Candidate did not rejoin the same session")
    print("Recovery OK: child exit, reference continuation, verified catch-up.")


def display(session):
    turn, gold, tier, hp, armor, place, done = session.view.state
    mode = "new · 双跑一致" if session.role == "new" else "old · 0.6.26"
    print(f"[{mode}] 种子 {session.seed} · 步骤 {len(session.trace)} · 回合 {turn} · "
          f"金币 {gold} · 等级 {tier} · 生命 {hp} · 护甲 {armor}")
    print(f"名次 {place}" if done else "编号/动作/来源/目标  " + "  ".join(session.view.actions))


def interactive(pair, seed, role):
    print("本地引擎验收   old 单跑 0.6.26，new 双跑并比对。仅切换当前验收会话，客户端不变。")
    print(f"验收批次 {pair.run}   old {pair.old[:12]}   new {pair.new[:12]}")
    print("输入动作编号执行一步，auto 代走一步，auto 10 代走十步，new 切换，old 回退，q 退出。")
    with Session(pair, seed) as session:
        session.step(-4)
        session.try_select(role)
        while True:
            display(session)
            try:
                command = input("> ").strip().lower()
            except EOFError:
                break
            if command in ("q", "quit"):
                break
            if command in ("new", "old", "rollback"):
                session.try_select("old" if command == "rollback" else command)
            elif session.view.state[-1]:
                print("本局已结束。")
            else:
                if command in {a.split("/")[0] for a in session.view.actions}:
                    action, count = int(command), 1
                elif command == "auto":
                    action, count = -3, 1
                elif (command.startswith("auto ") and command[5:].isdecimal()
                      and len(command) <= 8 and 1 <= int(command[5:]) <= 900):
                    action, count = -3, int(command[5:])
                else:
                    print("请选择上方的动作编号或切换命令。自动步数范围为 1 到 900。")
                    continue
                for _ in range(count):
                    session.step(action)
                    if session.fallback:
                        print(f"已自动退回旧版，本步只执行一次。{session.fallback}")
                        break
                    if session.view.state[-1]:
                        break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("old", "new"), default="old")
    parser.add_argument("--seed", type=int, default=720)
    parser.add_argument("--check", action="store_true", help="Test a round trip without a client")
    args = parser.parse_args()
    if not 0 <= args.seed < 2**64:
        parser.error("Seed must be an unsigned 64-bit integer")
    if sys.platform != "win32":
        parser.error("The native binding check requires Windows x64")
    pair = engine_pair.load()
    if args.check:
        smoke(pair)
        recovery(pair)
    else:
        interactive(pair, args.seed, args.engine)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, TypeError, RuntimeError, OSError, subprocess.SubprocessError) as error:
        sys.exit(f"引擎验收失败。{error}")
    except KeyboardInterrupt:
        sys.exit(130)
