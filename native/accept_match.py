"""Run the selected offline checks, preserve evidence and report missing coverage."""
from pathlib import Path
import argparse
import subprocess
import sys

HERE=Path(__file__).resolve().parent

def preview_coverage(folder):
    def rows(name,width):
        data={}
        for line in (folder/name).read_text(encoding='utf-8-sig').splitlines():
            r=line.split('\t')
            if len(r)!=width or not r[0] or r[0] in data:
                raise ValueError(f'{name} 行不完整或编号重复')
            data[r[0]]=r[1:]
        return data
    inputs=rows('previews.tsv',4)
    outputs=rows('coverage.tsv',5)
    if not inputs or inputs.keys()!=outputs.keys():
        raise ValueError('卡面脚本与消息验收结果不齐，请重新运行带 -Definitions 的消息检查')
    changed=[]
    review=[]
    for card,(_,a,b) in inputs.items():
        status,kind,x,y=outputs[card]
        if status not in ('review','mapped') or kind!=('steady' if a==b else 'changed'):
            raise ValueError(f'{card} 的验收标记与输入不符')
        if status=='review':review.append(card)
        if a!=b:
            if status!='mapped' or x==y:
                raise ValueError(f'{card} 数值改变，消息未反映变化')
            changed.append(card)
    if not changed:raise ValueError('两次探测未产生任何数值变化')
    return [f'动态脚本共 {len(inputs)} 条，已匹配 {len(inputs)-len(review)} 条。两组输入中有 {len(changed)} 条发生变化，其余脚本仍需构造触发条件。',
            '已观察到变化的编号有 '+ '、'.join(sorted(changed))+'。',
            '待原生核对的编号有 '+ '、'.join(sorted(review))+'。' if review else '没有标记为待核对的模板。']

def main():
    p=argparse.ArgumentParser(description="对局验收，只读输入。在指定目录生成报告，不关闭或启动游戏。")
    p.add_argument('power',nargs='+',type=Path,help="Power.log 或 Logs 目录")
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--adapter',type=Path,help="与当前测试对应的 LogOutput.log")
    p.add_argument('--reference',type=Path)
    p.add_argument('--library',type=Path,help="本地已验证的模拟库")
    p.add_argument('--cards',type=Path)
    p.add_argument('--definitions',type=Path,help='同一次卡面扫描和消息验收的输出目录')
    p.add_argument('--handoff',action='store_true',help="核对两次普通开局与最终返回战棋大厅")
    p.add_argument('--strict',action='store_true',help="遇到高优先级告警（含动态数值）或池内费用差异时返回非零")
    a=p.parse_args()
    if a.handoff and not a.adapter:p.error("--handoff 需要 --adapter")
    if (a.library or a.cards) and not (a.library and a.cards and a.adapter):
        p.error("费用扫描需要 --library、--cards 和 --adapter")
    a.out.mkdir(parents=True,exist_ok=True)
    log=[]
    def execute(name,script,*args):
        cmd=[sys.executable,'-B','-X','utf8',str(HERE/script)]+list(map(str,args))
        r=subprocess.run(cmd,encoding='utf8',errors='replace',capture_output=True)
        log.append((name,r.returncode))
        print(name,r.returncode,flush=True)
        if r.stdout:print(r.stdout.strip())
        if r.stderr:print(r.stderr.strip(),file=sys.stderr)
    execute("验收脚本自检","test_qa.py")
    opts=['--out',a.out]
    if a.reference:opts+=['--reference',a.reference]
    if a.adapter:opts+=['--adapter',a.adapter]
    strict=['--strict'] if a.strict else []
    # When the catalog is available, use the pool-aware audit for cost differences.
    execute("事件与表现","lint_match.py",*a.power,*opts,*([] if a.library else strict))
    if a.library:
        if a.strict and log[-1][1]==0:
            import json
            data=json.loads((a.out/'验收明细.json').read_text(encoding='utf8'))
            log.append(("高优先级事件",int(any(e['level']=='高' for e in data['alerts']))))
        execute("发动费用","scan_activation.py",a.adapter,a.library,a.cards,'--out',a.out/'发动费用扫描.md',*strict)
    if a.handoff:
        execute("两次普通开局","check_handoff.py",a.adapter,"--reopened")
        execute("返回战棋大厅","check_lobby.py",a.adapter,"--returned")
    preview=['未提供卡面扫描与消息验收结果。']
    if a.definitions:
        try:
            preview=preview_coverage(a.definitions)
            log.append(('卡面覆盖核对',0))
        except (OSError,ValueError) as e:
            preview=[str(e)]
            log.append(('卡面覆盖核对',1))
        print(*preview,sep='\n')
    lines=['# 验收摘要','','只列本次运行的检查。告警明细见同目录的验收报告。','',
           '|检查|退出码|','|---|---:|']+[f'|{name}|{code}|' for name,code in log]
    lines+=['','零表示对应命令执行成功。未指定严格模式时，事件和费用差异仅写报告。脚本无法判定画面是否被遮挡。']
    lines+=['','## 卡面字段','',*preview]
    (a.out/'验收摘要.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    return max([code if code>=0 else 2 for _,code in log])

if __name__=='__main__':sys.exit(main())
