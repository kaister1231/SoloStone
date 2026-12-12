import ctypes as ct, pathlib, sys
dll=ct.CDLL(str(pathlib.Path(sys.argv[1]).resolve()))
f=dll.lab_decision
f.argtypes=[ct.c_uint64,ct.c_uint32,ct.POINTER(ct.c_int32)]
def run(i,j):
 a=(ct.c_int32*16)()
 r=f(i,j,a)
 assert r>=0
 return list(a) if r else None
n=0
for i in range(721,821):
 r=[run(i,j) for j in (0,1,2)]
 if not all(r):continue
 assert r[0][:9]==r[1][:9]==r[2][:9] and all(1<=a[12]<=8 for a in r[1:])
 assert run(i,1)==r[1] and run(i,2)==r[2]
 if n<3:print(i,r[0][:9],r[1][9:14],r[2][9:14])
 n+=1
print('pairs',n)

