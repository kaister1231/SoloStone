"""Reproduce BG-001 in the supplied trusted local simulator, without loading the game."""
import argparse
from pathlib import Path
import ctypes as ct
import sys

MOVES=[-1,30,0,0,4,32,30,3,11,2,0,4,32,30,11,54,16,11,54,2,0,4,32,30,10,54,11,1,54,46,30,0,30,30,55,48,3,4,33,30,11,48,11,46,30,0,11,64,1,4,31,31,9,63,58,1,12,54,6,30,20,57,30,21,49,19,49,1,21,9,50,235,243,237,29,35,9,51,30,0,3,29,31,49,1,1,12,46,30,225,238,1,4,33,32,12,46,6,30,1,22,52,13,46,0,34,3,21,20,56,1,12,57,2,20,26,23,32,9,56,0,13,13,73,19,1,57,19,11,64,26,23,31,210,57,26,8,1,19,11,65,19,9,54,54,33,219,0,23,56,32,3,4,33,30,18,49,19,12,49,24,34]
def main():
    p=argparse.ArgumentParser(description="复查种子 722 第 11 回合的吞食判定")
    p.add_argument('library',type=Path)
    p.add_argument('--legacy',action='store_true',help='使用 0.6.11 调整额外恶魔站位前的购买序号')
    args=p.parse_args()
    steps=MOVES.copy()
    if not args.legacy:
        # Same three cards, now displayed on the right.
        for i,j in [(111,14),(128,14),(139,13)]:steps[i]=j
    lib=ct.CDLL(str(args.library.resolve(strict=True)))
    step=lib.lobby_step
    step.argtypes=[ct.c_uint64,ct.c_int,ct.c_void_p,ct.c_size_t]
    buf=ct.create_string_buffer(65536)
    for i,a in enumerate(steps):
        n=step(722,a,buf,len(buf))
        if n<=0:raise ValueError(f'第 {i+1} 步已偏离历史局面，动作 {a}。请核对库版本或 --legacy')
        rows=[s.split('|') for s in buf.raw[:n].decode().splitlines()]
        if i<159:continue
        board=[x for x in rows if x[0]=='B']
        hand=[x for x in rows if x[0]=='H']
        if i==159:
            if not (rows[0][1:3]==['11','0'] and len(board)==7 and not hand and
                    board[1][2]=='BG34_Giant_583' and board[5][2]=='BG34_Giant_584'):
                raise ValueError('吞食前局面不匹配，本次不能作比较')
            print('第 11 回合，第二位吞噬者选择第六位亡语随从，7 个随从，0 手牌，0 金')
    print(f'结算后 {len(board)} 个随从，{len(hand)} 手牌，{rows[0][2]} 金')
    if len(board)!=6 or rows[0][2]!='3' or any(x[2]=='BG34_Giant_584' for x in board):
        raise ValueError('吞食结算已改变，请核对目标、技能及引擎版本')
    if hand:
        print('与历史样本不同，需复核手牌来源', [x[2] for x in hand])
        return 1
    print('与历史离线结果相符。原版该组合的亡语判定仍待核实。')
    return 0

if __name__=='__main__':
    try:sys.exit(main())
    except (ValueError,OSError,AttributeError) as e:
        print(e,file=sys.stderr)
        sys.exit(2)
