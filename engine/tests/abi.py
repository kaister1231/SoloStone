"""ABI v1 test transport. Each worker owns one trusted local library on one thread."""
from contextlib import contextmanager
import ctypes as ct
from dataclasses import dataclass
from multiprocessing import get_context
from time import monotonic

U64, U32, I32 = ct.c_uint64, ct.c_uint32, ct.c_int32
RECORDS = ("lobby_history", "lobby_end_steps", "lobby_replay")
BUFFERED = {
    "board_step": (U64, I32), "lobby_step": (U64, I32), "lobby_custom": (U64, U32),
    "lobby_grant": (U32,), "lobby_targets": (I32,), "lobby_pool": (),
    **{name: () for name in RECORDS},
}
COST = "lobby_activation_cost"
CLOCK = "lobby_time_ns"
LIMIT = 16 << 20


@dataclass(frozen=True)
class Call:
    op: str
    args: tuple = ()
    cap: int = 65536

    def __post_init__(self):
        if type(self.cap) is not int or not 0 <= self.cap <= LIMIT:
            raise ValueError("Invalid buffer capacity")
        if self.op == COST:
            if (len(self.args) != 1 or not isinstance(self.args[0], str)
                    or len(self.args[0]) > 256 or "\0" in self.args[0]):
                raise ValueError("Invalid activation name")
            return
        types = (U32,) if self.op == CLOCK else BUFFERED.get(self.op)
        if types is None or len(types) != len(self.args) or any(
                type(x) is not int or t(x).value != x for x, t in zip(self.args, types)):
            raise ValueError(f"Invalid ABI request {self.op}")

    def wire(self):
        return [self.op, list(self.args), self.cap]

    @classmethod
    def parse(cls, fields):
        op, args, cap = fields
        if not isinstance(args, list):
            raise ValueError("Expected an argument list")
        return cls(op, tuple(args), cap)


class Library:
    def __init__(self, path):
        self.lib = ct.CDLL(str(path))
        for op, types in BUFFERED.items():
            fn = getattr(self.lib, op)
            fn.argtypes = [*types, ct.c_void_p, ct.c_size_t]
            fn.restype = I32
        self.lib.lobby_activation_cost.argtypes = [ct.c_char_p]
        self.lib.lobby_activation_cost.restype = I32
        self.lib.lobby_time_ns.argtypes = [U32]
        self.lib.lobby_time_ns.restype = U64
        self.buf = ct.create_string_buffer(LIMIT)

    def run(self, call):
        if call.op == COST:
            return self.lib.lobby_activation_cost(call.args[0].encode("utf8")), b""
        if call.op == CLOCK:
            return self.lib.lobby_time_ns(*call.args), b""
        buf = self.buf if call.cap else None
        n = getattr(self.lib, call.op)(*call.args, buf, call.cap)
        if n > LIMIT or (n > call.cap and call.op not in RECORDS):
            raise RuntimeError(f"{call.op} returned {n} for capacity {call.cap}")
        # The record APIs return required size without copying on a short read.
        return n, ct.string_at(buf, n) if 0 < n <= call.cap else b""


def worker(pipe, path):
    try:
        engine = Library(path)
        pipe.send((True, None))
        while (calls := pipe.recv()) is not None:
            pipe.send((True, [engine.run(c) for c in calls]))
    except (EOFError, BrokenPipeError):
        pass
    except Exception as exc:
        pipe.send((False, f"{type(exc).__name__}: {exc}"))
    finally:
        pipe.close()


@contextmanager
def engines(reference, candidate, timeout):
    """Return one batch per worker. Pass reference=None for frozen-oracle checks."""
    ctx = get_context("spawn")
    workers = []

    def receive():
        deadline = monotonic() + timeout
        for label, proc, pipe in workers:
            if not pipe.poll(max(0, deadline - monotonic())):
                raise TimeoutError(f"{label} exceeded {timeout:g}s")
            try:
                ok, payload = pipe.recv()
            except EOFError as exc:
                raise RuntimeError(f"{label} exited unexpectedly ({proc.exitcode})") from exc
            if not ok:
                raise RuntimeError(f"{label} worker failed: {payload}")
            yield payload

    def exchange(calls):
        for _, _, pipe in workers:
            pipe.send(calls)
        return tuple(receive())

    try:
        targets = [("candidate", candidate)]
        if reference is not None:
            targets.insert(0, ("reference", reference))
        for label, path in targets:
            conn, child = ctx.Pipe()
            proc = ctx.Process(target=worker, args=(child, path), daemon=True)
            proc.start()
            child.close()
            workers.append((label, proc, conn))
        tuple(receive())
        yield exchange
    finally:
        for _, proc, pipe in workers:
            if proc.is_alive():
                try:
                    pipe.send(None)
                except OSError:
                    pass
            pipe.close()
            proc.join(1)
            if proc.is_alive():
                proc.terminate()
                proc.join(2)
