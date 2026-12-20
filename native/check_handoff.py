"""Read the offline adapter log. Never touch a client process or game files."""
import argparse
import os
import re
import sys
from pathlib import Path

TEST_VARS = tuple(prefix + name for prefix in ("TAVERN_LOBBY_", "SOLOSTONE_LOBBY_")
                  for name in ("TEST", "TEST_MOVES", "SEED", "PREVIEW_ONCE"))
START = re.compile(r"Session (\d+) action=(-?\d+) turn=(\d+) choices=(\d+)")
DRAFT = re.compile(r"Mulligan id=\d+ dealt=(\d+) selectable=(\d+)")
OPEN = re.compile(r"Native revision=\d+ .*?gold=(\d+)")

def sessions(lines):
    games = []
    g = None
    returned = False
    for n,line in enumerate(lines,1):
        if 'Table closed destination=' in line:
            returned = 'Table closed destination=BACON' in line
            g = None
            continue
        match = START.search(line)
        if match and int(match[2]) in (-1,-4):
            g = dict(game=len(games)+1, line=n, seed=match[1], initial=int(match[2]),
                     turn=int(match[3]), draft=None, gold=None, warp=False, moves=0,
                     returned=returned, submitted=False, first_line=None)
            games.append(g)
            returned=False
            continue
        if g is None or g["gold"] is not None:
            continue
        if match:
            g["turn"]=int(match[3])
            g["moves"]+=1
        d=DRAFT.search(line)
        if d:
            g["draft"]=(int(d[1]),int(d[2]))
        if "Mulligan submit " in line:
            g["submitted"]=True
        if "Entered Timewarp shop" in line:
            g["warp"]=True
        m=OPEN.search(line)
        if m:
            g["gold"]=int(m[1])
            g["first_line"]=n
    return games

def status(g, need_return=False):
    reasons=[]
    if need_return and not g["returned"]:
        reasons.append("没有返回战棋大厅的证据")
    if g["initial"]==-1:
        reasons.append("专项测试入口 action=-1")
    if g["warp"]:
        reasons.append("首屏即为时空酒馆")
    if g["turn"]>1:
        reasons.append(f"首屏前已推进至第 {g['turn']} 回合")
    if g["draft"] is not None and g["draft"] not in ((4,2),(4,4)):
        reasons.append("选将数量与离线版本不符")
    if g["gold"] is not None:
        if not g["draft"] or not g["submitted"]:
            reasons.append("缺少原生选将或提交记录")
        if g["turn"]!=1 or g["gold"]!=3:
            reasons.append("首回合或金币不符合本项目普通开局")
    if reasons:
        return 1,"，".join(reasons)
    if g["gold"] is None:
        return 2,"尚无完整首屏，请等待选将结束"
    return 0,"已选将，首回合 3 金"

def main():
    p=argparse.ArgumentParser(description="检查普通开局。专项测试日志按预期会被拦截。")
    p.add_argument("log",type=Path,nargs="?")
    p.add_argument("--preflight",action="store_true",help="只检查当前启动环境，不能代表其他进程")
    p.add_argument("--reopened",action="store_true",help="要求最后两局均为普通开局，且中间回到战棋大厅")
    a=p.parse_args()
    if not a.log and not a.preflight:p.error("需要日志或 --preflight")
    if a.reopened and not a.log:p.error("--reopened 需要日志")
    codes=[]
    if a.preflight:
        active=[k for k in TEST_VARS if os.environ.get(k) not in (None,"","0") or
                (k.endswith(("_SEED", "_TEST_MOVES")) and os.environ.get(k)=="0")]
        print("当前启动环境", "有测试设置 "+" ".join(active) if active else "未见测试变量")
        codes.append(int(bool(active)))
    if a.log:
        try:
            with a.log.open(encoding="utf-8-sig",errors="replace") as f:
                games=sessions(f)
        except OSError as e:
            print(e,file=sys.stderr)
            return 2
        if len(games)<(2 if a.reopened else 1):
            print("开局样本不足")
            codes.append(2)
        for g in games[-2 if a.reopened else -1:]:
            code,reason=status(g, a.reopened and g["game"]==len(games) and len(games)>1)
            print(f"第 {g['game']} 局  行 {g['line']}–{g['first_line'] or '…'}  种子 {g['seed']}  "
                  f"首屏前 {g['moves']} 步  {reason}")
            codes.append(code)
    return 1 if 1 in codes else max(codes)

if __name__=="__main__":
    sys.exit(main())
