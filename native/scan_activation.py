"""Compare observed card definition costs to a specific trusted practice build."""
import argparse, ctypes, json, re, sys
from pathlib import Path

def compare(text,cost,cards):
    defs={}
    checked=0
    for line in text.splitlines():
        m=re.search(r'Activation (?:definition|mismatch) (\w+) display=(\d+) rule=(-?\d+)',line)
        if m:defs[m[1]]=int(m[2])
        m=re.search(r'Activation audit checked=(\d+)',line)
        if m:checked=int(m[1])
    results=[]
    for card,display in sorted(defs.items()):
        rule=cost(card.encode('ascii'))
        info=cards.get(card,{})
        base=cards.get(info.get('normal'),info)
        pools=base.get('pools',[])
        state="匹配" if rule==display else ("未找到" if not info or rule==-2 else ("池内差异" if pools else "未列入卡池"))
        results.append([card,info.get('name_zh',card),display,rule,','.join(pools) or '—',state])
    return checked,results

def main():
    p=argparse.ArgumentParser(description="核对原生卡面发动费用，普通和金色分别列出")
    p.add_argument("adapter",type=Path)
    p.add_argument("library",type=Path)
    p.add_argument("cards",type=Path)
    p.add_argument("--out",type=Path)
    p.add_argument("--strict",action="store_true")
    a=p.parse_args()
    db={c['id']:c for c in json.loads(a.cards.read_text(encoding='utf-8-sig'))['cards']}
    lib=ctypes.CDLL(str(a.library.resolve(strict=True)))
    cost=lib.lobby_activation_cost
    cost.argtypes=[ctypes.c_char_p]
    cost.restype=ctypes.c_int
    checked,rows=compare(a.adapter.read_text(encoding='utf-8-sig',errors='replace'),cost,db)
    missing=sum(r[-1] in ('未找到','池内差异') for r in rows)
    excluded=sum(r[-1]=='未列入卡池' for r in rows)
    detail=f'日志声明检查 {checked} 条，具备费用明细 {len(rows)} 条，池内差异或缺定义 {missing} 条，差异中未列入卡池 {excluded} 条。'
    print(detail)
    if not rows or checked!=len(rows):print("定义记录不完整，请用开启诊断的同一版本日志复查。")
    if a.out:
        lines=['# 发动费用扫描','',detail,'','仅比较日志实际列出的卡面与模拟库费用。金色按原卡查找卡池。未列入卡池的牌仍可能由特殊效果生成。费用一致不能验证目标、时机或效果内容。','',
               '|编号|名称|卡面|模拟|卡池|核对结果|','|---|---|---:|---:|---|---|']
        if checked!=len(rows):lines.insert(3,'明细不完整，本报告不能用于全量通过判定。')
        lines.extend('|'+'|'.join(map(str,row))+'|' for row in sorted(rows,key=lambda r:r[-1]=='匹配'))
        a.out.parent.mkdir(parents=True,exist_ok=True)
        a.out.write_text('\n'.join(lines)+'\n',encoding='utf8')
    if not rows or (a.strict and checked!=len(rows)):return 2
    return int(a.strict and missing>0)

if __name__=='__main__':
    try:sys.exit(main())
    except (OSError,AttributeError,KeyError,ValueError) as e:
        print(e,file=sys.stderr)
        sys.exit(2)
