import ctypes as ct,sys,os,collections
lib=ct.CDLL(os.path.abspath(sys.argv[1]))
step=lib.board_step
step.argtypes=[ct.c_uint64,ct.c_int,ct.c_void_p,ct.c_size_t]
buf=ct.create_string_buffer(65536)
counts=collections.Counter()
def run(a,seed=722):
    n=step(seed,a,buf,len(buf))
    assert n>0,(a,n,seed)
    return [s.split('|') for s in buf.raw[:n].decode().splitlines()]
def act(r,k):
    a=next(int(t[1]) for t in r if t[0]=='A' and t[2]==k)
    return run(a)
r=run(-1)
heroes=[a for a in r if a[0]=="C"]
assert heroes and all(any(x[0]=="D" and x[1]==a[2] and x[2]!=a[2] and x[3] for x in r) for a in heroes)
if any(t[0]=='T' for t in r): r=act(r,'pick')
shop=[a for a in r if a[0]=="S"]
assert shop and all(any(x[0]=="D" and x[1]==a[2] and x[3] for x in r) for a in shop)
assert step(722,99999,buf,len(buf))==-1 and run(-2)==r
r=act(r,'buy')
assert any(t[0]=='H' for t in r)
r=act(r,'play')
assert any(t[0]=='B' for t in r)
assert all(len(t)>=9 and int(t[7])>=-1 and int(t[8])>=0 for t in r if t[0]=="B"), "Rebuild bridge.rs with activation state"
while any(t[0]=='T' for t in r):r=run(-3)
r=act(r,'end')
assert any(t[0]=='L' for t in r)
print('manual OK',r[0],next(t for t in r if t[0]=='L'))
for seed in range(722,752):
    r=run(-1,seed)
    for _ in range(900):
        if r[0][-1]=='1':break
        counts.update(t[1].split()[0] for t in r if t[0]=='T')
        assert any(t[0]=='A' for t in r)
        r=run(-3,seed)
    assert 1<=int(r[0][9])<=8,(seed,r[0])
print('30 sessions OK',counts)

# Repeat on the same thread, exactly as both in-process views do.
practice=run(-2)
step=lib.lobby_step
step.argtypes=lib.board_step.argtypes
lobby=run(-1,722)
assert run(-2)==lobby
for choice in [0,1]:
    r=run(-1,722)
    pick=next(int(a[1]) for a in r if a[0]=="A" and a[2]=="pick" and int(a[3])==choice)
    r=run(pick)
    assert r[0][1]=="1" and any(a[0]=="S" for a in r)
    r=act(r,"buy")
    assert any(a[0]=="H" for a in r)
    r=act(r,"play")
    assert any(a[0]=="B" for a in r)
    while any(a[0]=="T" for a in r):r=run(-3)
    r=act(r,"end")
    assert r[0][1]=="2" and any(a[0]=="L" for a in r)
    assert step(722,99999,buf,len(buf))==-1 and run(-2)==r
step=lib.board_step
assert run(-2)==practice
run(-1,731)
step=lib.lobby_step
assert run(-2)==r
print("Both hero choices and session isolation OK")
# Four actual offline offers, four independent reserves. Reject repeats and
# out-of-range actions without advancing another slot or the next game.
for slot in range(4):
    opening=run(-4,851)
    visible=lambda rows:[x[2] for x in rows if x[0]=='C']
    assert len(set(visible(opening)))==4
    assert [int(x[1]) for x in opening if x[0]=='A']==[30,31,32,33]
    r=opening
    for i in (slot,slot^1,slot^2,slot^3):
        r=run(-10-i,851)
        for invalid in (-10-i,-14,34):
            assert step(851,invalid,buf,len(buf))==-1 and run(-2,851)==r
    assert len(set(visible(opening)+visible(r)))==8
    assert run(-4,851)==opening
    hero=visible(opening)[slot]
    assert next(x[2] for x in run(30+slot,851) if x[0]=='I')==hero
    assert step(851,-10-slot,buf,len(buf))==-1
assert len(visible(run(-1,722)))==2
print("Four slots, repeat rejection and legacy deal OK")

# Preview a targeted battlecry on either side of the same board entity.
# Reads must not consume the card, mutate the shop or advance the RNG.
preview=lib.lobby_targets
preview.argtypes=[ct.c_int,ct.c_void_p,ct.c_size_t]
for pos in (0,1):
    r=act(run(-1,999),"pick")
    for action in [8,54,0,3,0,8]:
        r=run(action)
    for _ in range(2):
        n=preview(70+pos,buf,len(buf))
        assert n>0 and buf.raw[:n].decode().splitlines()==["B|0|0"]
        assert run(-2)==r
    assert preview(70+pos,buf,1)==-1 and run(-2)==r
    r=act(run(70+pos),"pick")
    assert any(t[0]=="B" and t[2]=="BG31_330" and t[5]=="3 / 2" for t in r)
print("Target previews are read-only and position safe")

# Hatch accepts a spell or a minion in hand, never a shop instance. A cancelled
# prompt must not spend gold, use the power or advance the reward RNG.
for purchase in (8,11):
    for a in (-4,30,8,46,0):
        r=run(a,383063730)
    assert ["K","P","0","CAN_TARGET_CARDS_IN_HAND","0"] in r
    assert not any(x[:3]==["A","4","power"] for x in r)
    r=run(purchase)
    assert preview(4,buf,len(buf))==6 and buf.raw[:6]==b"H|0|0\n"
    assert run(-2)==r
    choice=run(4)
    assert next(x for x in choice if x[0]=="C")[6]=="手牌 1"
    assert act(choice,"cancel")==r
    r=act(run(4),"pick")
    assert int(r[0][2])==int(choice[0][2])-1 and [x[5] for x in r if x[:2]==["K","H"]]==["ABERRATION"]
print("Hand power preview, cancel and one discard OK")

# Compare identical actions against the unserialized practice session.
# Enabling combat replay must not change choices, stats, RNG or combat results.
def rule_rows(view):
    # Only the native observer emits temporary events. Validate their schema
    # separately, then compare every persistent row to the independent run.
    for e in view:
        if e[0]!='FEED':continue
        assert len(e)==13 and int(e[1])>=0 and int(e[2])>0 and int(e[3])>0 and e[2]!=e[3],e
        assert e[9] and all(int(e[i])>=0 for i in (4,5,6,7,8,10,11,12)),e
    gains=[e for e in view if e[0]=='SIGIL']
    if gains:
        assert all(len(e)==5 and int(e[1])>=0 and (int(e[1]) or e[2]) and
                   int(e[3])>=0 and int(e[4])>0 for e in gains)
        assert gains[-1][3:5]==next(e[4:6] for e in view if e[0]=='DEITY')
    return [e for e in view if e[0] not in ('FEED','SIGIL')]
replay=lib.lobby_replay
replay.argtypes=[ct.c_void_p,ct.c_size_t]
seen=set()
fights=strikes=0
for testseed in (720,722,725,741,780,999):
    for action in [-1]+[-3]*500:
        step=lib.board_step
        oracle=run(action,testseed)
        step=lib.lobby_step
        mirror=run(action,testseed)
        assert oracle==rule_rows(mirror),(testseed,action,oracle[0],mirror[0])
        for x in mirror:
            if x[0]=='K':seen.update(x[3].split(','))
        if oracle[0][-1]=='1':break
for seed,moves in [(720,[9,46,0,1,9,46,0,8,46,0]),(780,[10,46,0,3,0,0,3,0,1,9,1,0,30,30,1,8,86,11,1,0,1,1,1,9,104,9,94,31,170,63,17,78,32,0])]:
    for a in [-1,30]+moves:
        step=lib.board_step
        oracle=run(a,seed)
        step=lib.lobby_step
        assert rule_rows(run(a,seed))==oracle,(seed,a)
        size=replay(None,0)
        if a!=0:assert size==0;continue
        assert 0<size<=16*1024*1024
        b=ct.create_string_buffer(size)
        assert replay(b,size)==size
        frames=b.raw.decode().splitlines()
        assert frames[0].startswith('R|') and frames[1]=='F'
        assert run(-2,seed)==oracle and replay(b,size)==size
        fights+=1
        strikes+=sum(line.startswith('A|') for line in frames)
print('Action parity and read-only replay OK',fights,'fights',strikes,'attacks',len(seen-{""}),'status names')

# Side-channel timings must not enter deterministic views or follow another
# thread. Reading a view, a rejected move or a board session cannot replace them.
from concurrent.futures import ThreadPoolExecutor
timer=lib.lobby_time_ns
timer.argtypes=[ct.c_uint]
timer.restype=ct.c_uint64
def timings():
    return tuple(timer(i) for i in range(7))

step=lib.lobby_step
def sigil_run():
    views=[run(a,3169066071) for a in (-4,30,9,46,0)]
    assert [next(e[4:6] for e in v if e[0]=='DEITY') for v in views]==[['1','1']]*3+[['3','2']]*2
    assert [e[2:] for e in views[3] if e[0]=='SIGIL']==[['BG36_110','3','2']]
    return views
views=sigil_run()
clock=timings()
assert clock[0]>=clock[1]>0 and all(n>0 for n in clock[2:]),clock
assert run(-2)==views[-1] and step(722,99999,buf,len(buf))==-1 and timings()==clock
with ThreadPoolExecutor(max_workers=1) as pool:
    assert pool.submit(timings).result()==(0,)*7
    assert pool.submit(sigil_run).result()==views and timings()==clock
step=lib.board_step
run(-1)
assert timings()==clock
step=lib.lobby_step
assert sigil_run()==views
assert not any(e[0] in ('DEITY','SIGIL') for e in run(-4,720)) and timings()[:4]==(0,)*4
print('Sigil sequence and per-thread timing isolation OK')
