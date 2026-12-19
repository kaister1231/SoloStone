"""Mutation test on a local replay. Only keep rule IDs, never replay text or names."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import tempfile

import lint_match as lint

# A fixture needs a paired first attack and a multi-target buff pulse. Refuse
# to score a transformation if the anchor in either stream was not found.
CASES = {
    'remove_damage': {'DAMAGE'}, 'wrong_amount': {'DAMAGE'},
    'late_damage_meta': {'DAMAGE_ORDER'}, 'repeat_damage_meta': {'DAMAGE_DUP'},
    'remove_attack': {'ATTACK_START'}, 'late_attack': {'ATTACK_ORDER'},
    'remove_buff': {'STAT'}, 'wrong_buff_target': {'STAT'},
    'repeat_buff': {'FX_DUP'}, 'late_buff': {'FX_ORDER'},
    'task_missing_damage': {'TASK'}, 'task_missing_buff': {'FX_TASK','TASK'},
    'task_extra_buff': {'FX_EXTRA'}, 'task_missing_attack': {'TASK_ATTACK_START'},
    'task_late_attack': {'TASK_ATTACK_ORDER'}, 'task_late_damage': {'TASK_DAMAGE_ORDER'},
}
CONTROLS=('unchanged','clock_offset','extra_spaces','non_power_line')
# Changing an asset identifier in BOTH streams is a deliberate blind spot:
# agreement alone cannot establish whether the client can load that resource.
BOUNDARY=('task_buff_resource','both_buff_resource')


def mutate(records, case):
    lines=list(records)
    if case=='unchanged':
        return lines
    if case=='clock_offset':
        return [re.sub(r'^\w \d\d:', 'D 19:',s) for s in lines]
    if case=='extra_spaces':
        return [s.replace('DebugPrintPower() - ', 'DebugPrintPower() -    ') for s in lines]
    if case=='non_power_line':
        return lines[:1]+['D 00:00:00.000 QA marker\n']+lines[1:]
    streams=['PowerTaskList'] if case.startswith('task_') else ['GameState','PowerTaskList']
    anchors=[]
    for stream in streams:
        def find(pattern, start=0, limit=None):
            for j in range(start, min(len(lines),limit or len(lines))):
                if stream+'.DebugPrintPower()' in lines[j] and re.search(pattern,lines[j]):
                    return j
            raise ValueError(f'No matching {stream} fixture for {case} ({pattern})')
        if 'buff' in case:
            start=find(r'SUB_SPELL_START .*BuffImpact.*TargetCount=[2-9]\b')
            target=find(r'Targets\[0\]', start+1,start+4)
            end=find('SUB_SPELL_END',target+1,start+15)
            change=find(r'TAG_CHANGE .*tag=(?:ATK|HEALTH) ',end+1,end+4)
            group=lines[start:end+1]
            if not all(stream+'.DebugPrintPower()' in x for x in group) or any('TAG_CHANGE' in x for x in group):
                raise ValueError('Need a stand-alone buff pulse')
            first=lint.entity(lines[target],'] = ')
            if not first or lint.entity(lines[change])!=first:
                raise ValueError('First buff target does not own the first stat change')
            anchors.append((first,lint.FIELD.findall(lines[start])))
            if case in BOUNDARY:
                current=dict(lint.FIELD.findall(lines[start]))['SpellPrefabGUID'].split(':')[-1]
                other=find(r'SUB_SPELL_START .*SpellPrefabGUID=[^ ]+:(?!'+re.escape(current)+r')[0-9a-fA-F]{32}',end+1)
                suffix=dict(lint.FIELD.findall(lines[other]))['SpellPrefabGUID'].split(':')[-1]
                old=lines[start]
                lines[start]=re.sub(r':[0-9a-fA-F]{32}\b',':'+suffix,old,count=1)
                if old==lines[start]:
                    raise ValueError('Need a second distinct effect resource')
            elif case=='wrong_buff_target':
                # Replace with the known source, retaining the correct count.
                src=int(dict(lint.FIELD.findall(lines[start]))['Source'])
                if not src or any(lint.entity(x,'] = ')==src for x in group if 'Targets[' in x):
                    raise ValueError('Need a distinct source')
                lines[target]=lines[target].split('] = ')[0]+'] = '+str(src)+'\n'
            elif case in ('repeat_buff','task_extra_buff'):
                lines[end+1:end+1]=group
            elif case=='late_buff':
                after=find(r'BLOCK_END',change+1)
                lines[after:after]=group
                del lines[start:end+1]
            else:
                del lines[start:end+1]
        else:
            begin=find('BLOCK_START BlockType=ATTACK ')
            attack=find(r'tag=ATTACKING value=1\b',begin+1)
            meta=find(r'Meta=DAMAGE Data=[1-9]\d* InfoCount=1',attack+1)
            info=find(r'Info\[0\]',meta+1,meta+2)
            hit=find(r'TAG_CHANGE .*tag=DAMAGE value=[1-9]',info+1,info+6)
            amount=int(dict(lint.FIELD.findall(lines[meta]))['Data'])
            victim=lint.entity(lines[info],'] = ')
            if not victim or lint.entity(lines[hit])!=victim or find('BLOCK_END',attack+1)<hit:
                raise ValueError('Need one simple attack')
            anchors.append((lint.entity(lines[attack]),victim,amount))
            if 'attack' in case:
                if 'late' in case:
                    lines.insert(hit+1,lines[attack])
                del lines[attack]
            elif case=='wrong_amount':
                lines[meta]=lines[meta].replace('Data='+str(amount)+' ','Data='+str(amount+1)+' ')
            elif case=='repeat_damage_meta':
                lines[info+1:info+1]=lines[meta:info+1]
            else:
                if 'late' in case:
                    lines[hit+1:hit+1]=lines[meta:info+1]
                del lines[meta:info+1]
    if anchors[0]!=anchors[-1] or lines==records:
        raise ValueError('Unpaired or ineffective mutation '+case)
    return lines


def evaluate(path, engine=lint):
    records=[s for s in Path(path).read_text(encoding='utf-8-sig').splitlines(keepends=True) if lint.RECORD.search(s)]
    with tempfile.TemporaryDirectory() as folder:
        copy=Path(folder)/'sample.log'
        def alerts(lines):
            copy.write_text(''.join(lines),encoding='utf-8')
            games=engine.parse(copy)
            if len(games)!=1 or not games[0][1].total:
                raise ValueError('Provide one paired Battlegrounds game per file')
            return Counter((a['rule'],a['turn'],a['source'],a['target']) for a in engine.check(*games[0],{}))
        baseline=alerts(records)
        results={}
        for case in [*CASES,*CONTROLS,*BOUNDARY]:
            now=alerts(mutate(records,case))
            new=sorted({key[0] for key in now-baseline})
            if case in BOUNDARY:
                results[case]={'added':new,'detected':bool(set(new)&{'FX_TASK','FX_EXTRA'})}
                continue
            results[case]={'added':new,'pass':bool(set(new)&CASES[case]) if case in CASES else now==baseline}
        return results


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('logs',type=Path,nargs='+')
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    failed=False
    results=[]
    for i,path in enumerate(args.logs,1):
        rows=evaluate(path)
        missed=[k for k in CASES if not rows[k]['pass']]
        noise=[k for k in CONTROLS if not rows[k]['pass']]
        failed|=bool(missed or noise)
        print('sample',i,'caught',len(CASES)-len(missed),'/',len(CASES),'missed',missed,'control failures',noise)
        print('resource probes', {k:rows[k]['detected'] for k in BOUNDARY})
        results.append(rows)
    args.out.write_text(json.dumps(results,indent=2),encoding='utf-8')
    return int(failed)


if __name__=='__main__':
    raise SystemExit(main())
