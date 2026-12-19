"""Run against a trusted local build. No client, profile or game files are written."""
import ctypes as c
from collections import Counter
from pathlib import Path
import sys

lib = c.CDLL(str(Path(sys.argv[1]).resolve()))
buf = c.create_string_buffer(65536)
for fn, args in [(lib.lobby_custom, [c.c_uint64, c.c_uint]),
                 (lib.lobby_step, [c.c_uint64, c.c_int]),
                 (lib.lobby_grant, [c.c_uint]), (lib.lobby_pool, [])]:
    fn.argtypes = args + [c.c_void_p, c.c_size_t]

def read(fn, *args):
    n = fn(*args, buf, len(buf))
    assert 0 < n <= len(buf), (fn.__name__, args, n)
    return [s.split('|') for s in buf.raw[:n].decode().splitlines()]

def step(action):
    return read(lib.lobby_step, 722, action)

def group(r, name):
    return [a for a in r if a[0] == name]

def act(r, key):
    move = next(a[1] for a in group(r, 'A') if a[2] == key)
    return step(int(move))

def reject(dbid, cap=len(buf)):
    old = step(-2)
    assert lib.lobby_grant(dbid, buf, cap) == -1 and old == step(-2)

baseline = step(-4)
assert read(lib.lobby_custom, 722, 0) == baseline
assert lib.lobby_custom(722, 16, buf, len(buf)) == -1 and step(-2) == baseline
for flags in range(16):
    r = read(lib.lobby_custom, 722, flags)
    assert len(group(r, 'C')) == 4 and len(group(r, 'A')) == 4
    assert [x[4] for x in group(r,'Q')] == ['1']*4
    assert [x[3] for x in group(r,'A') if x[2]=='pick'] == list('0123')
    pool = read(lib.lobby_pool)
    races, = group(r, 'RACES')
    assert races[1] == pool[0][1] and not races[3]
    assert len(set(races[1].split(','))) == 5 and set(races[1].split(',')) < set(races[2].split(','))
    ids = [int(t[1]) for t in pool[1:]]
    assert len(ids) == len(set(ids)) and max(int(t[3]) for t in pool[1:]) == (7 if flags & 1 else 6)
    reject(ids[0])
    r = act(r, 'pick')
    assert r[0][1:4] == ['1', '99' if flags & 8 else '3', '1']
    reject(0)
    reject(99999999)
    if flags & 4:
        reject(ids[0], 2)
        for kind in ('M', 'S'):
            t = group(pool, kind)[-1]
            r = read(lib.lobby_grant, int(t[1]))
            assert group(r, 'H')[-1][2] == t[2]
        assert r[0][2] == ('99' if flags & 8 else '3')
    else:
        reject(ids[0])
    if flags & 8:
        for tier in range(2, 8 if flags & 1 else 7):
            r = act(r, 'up')
            assert r[0][2:4] == ['99', str(tier)]
        assert not any(a[2] == 'up' for a in group(r, 'A'))
        r = act(r, 'buy')
        tiers = set()
        for _ in range(40):
            r = act(r, 'roll')
            assert r[0][2] == '99'
            tiers.update(a[4] for a in group(r, 'S'))
        assert ('7' in tiers) == bool(flags & 1)

print('16 setting combinations OK. Gallery:', Counter(t[0] for t in pool))
r = act(read(lib.lobby_custom, 722, 4), 'pick')
pool = read(lib.lobby_pool)
minion = group(pool, 'M')[0]
for _ in range(3):
    r = read(lib.lobby_grant, int(minion[1]))
assert len(group(r, 'H')) == 1 and group(r, 'H')[0][2] != minion[2]
spell = int(group(pool, 'S')[0][1])
for _ in range(9):
    r = read(lib.lobby_grant, spell)
assert len(group(r, 'H')) == 10
reject(spell)
print('Free triple and full hand OK')

protected = act(read(lib.lobby_custom, 722, 6), 'pick')
r = protected
hits = 0
for _ in range(45):
    if int(r[0][1]) > 10:
        break
    if group(r, 'T'):
        reject(spell)
        r = step(-3)
    else:
        r = act(r, 'end')
        hits += int(group(r, 'L')[0][-1])
    assert r[0][4:6] == protected[0][4:6] and r[0][-1] == '0'
assert hits > 0 and int(r[0][1]) > 10
print('HP and armor after combat and pending choices OK, combat damage:', hits)
assert step(-4) == baseline
r = act(baseline, 'pick')
assert r[0][2:4] == ['3', '1'] and not group(r, 'H')
reject(spell)
assert all(int(t[3]) <= 6 for t in read(lib.lobby_pool)[1:])
print('Normal match isolation OK')

# This spell changes the tier but preserves the two stats. Explicitly
# check the card identity and tier, even if the old and new stats match.
r = act(read(lib.lobby_custom, 1892366853, 13), 'pick')
pool = read(lib.lobby_pool)
for _ in range(6):
    r = act(r, 'up')
for card in ('BG31_835', 'BG30_804'):
    granted = read(lib.lobby_grant, int(next(t[1] for t in pool[1:] if t[2] == card)))
    r = act(granted, 'play')
before = group(r, 'B')[0]
assert before[2] == 'BG31_835' and before[4] == '6'
after = act(r, 'pick')
upgraded = group(after, 'B')[0]
assert upgraded[4] == '7' and upgraded[2] != before[2] and upgraded[5] == before[5]
assert group(after, 'S') == group(r, 'S') and not group(after, 'H')
print('Tier-relative spell 6 -> 7, preserved stats and untouched shop OK')

# Shop drops are native-only, not purchases or training actions. A round trip
# must preserve the whole snapshot and the next random draw on normal gold.
def normal_shop():
    return act(step(-4), 'pick')

before = normal_shop()
expected = act(before, 'roll')
r = normal_shop()
slots = group(r, 'SLOT')
assert len(slots) == 4 and len({s[2] for s in slots}) == len(slots)
stride = int(slots[0][3]) - int(slots[1][3])
for invalid in (int(slots[0][3]) - len(slots), int(slots[-1][3]) - stride, -2147483648):
    assert lib.lobby_step(722, invalid, buf, len(buf)) == -1 and step(-2) == before
for source, dest in [(3, 0), (0, 0), (0, 3)]:
    r = step(int(slots[source][3]) - dest)
    assert group(r, 'M') == group(before, 'M')
assert r == before and act(r, 'roll') == expected
print('Shop positions, invalid indices, gold and next refresh OK')
