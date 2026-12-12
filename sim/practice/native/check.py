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
