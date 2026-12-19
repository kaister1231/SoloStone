"""Compare simulated state with packet roundtrips, without inventing a task stream."""
import argparse
from bisect import bisect_right
from collections import Counter
import json
from pathlib import Path
import re
import lint_match as lint


def inspect(seed, lines):
    scan=lint.Scan()
    counts=Counter()
    old={}
    state={}
    issues=[]
    actions=[(0,0,'draft','-')]
    prev_vitals=None
    hero=pending=''
    place=0
    damage=[]
    step_fx=set()
    decisions=[]
    state_count=0
    active_buff=[]
    no=0
    error=''
    def add(rule,line,detail,target='',source='',phase='招募',turn=None):
        idx=bisect_right(actions,(line+1,))-1
        start,at,cmd,card=actions[idx]
        issues.append(dict(seed=seed,turn=at if turn is None else turn,step=idx,action=cmd,card=card,
                           phase=phase,rule=rule,line=line,source=source,target=target,detail=detail))
    for no,s in enumerate(lines,1):
        if s.startswith('! Session '):
            decisions.append(int(re.search(r'action=(-?\d+)',s)[1]))
        elif s.startswith('! Fight '):
            counts['fights']+=1
            values=dict(lint.FIELD.findall(s))
            for k in ('strikes','skipped','rallies'):
                counts[k]+=int(values[k])
            if int(values['skipped']):
                add('SKIPPED_ATTACK',no,'攻击未进入消息',phase='战斗')
        elif s.startswith('@ action '):
            _,_,turn,cmd,card,*extra=s.split()
            actions.append((no,int(turn),cmd,card))
            counts['actions']+=1
            counts['action_'+cmd]+=1
        elif s.startswith('@ hero '):
            hero=s.split()[-1]
        elif s.startswith('@ pending '):
            pending=s[10:]
        elif s.startswith('@ error '):
            error=s[8:]
            add('STOP',no,error+' '+pending,source=hero)
        elif s.startswith('@ done '):
            place=int(s.split()[2])
        elif s.startswith('= '):
            _,i,zone,card,stats=s.split()
            i=int(i)
            atk,hp=map(int,stats.split('/'))
            state[i]=(zone,card,atk,hp)
            counts['snapshot_units']+=1
            obj=scan.data.get(i,{})
            wire=(obj.get('id'),lint.number(obj.get('ATK')),lint.number(obj.get('HEALTH')))
            if wire!=(card,atk,hp):
                add('STATE',no,f'{zone} {card} {atk}/{hp} vs {wire}',scan.card(i))
            if i in old and state[i][:2]==old[i][:2]:
                da,dh=atk-old[i][2],hp-old[i][3]
                if da>0 or dh>0:
                    counts['stable_buffs']+=1
                    if i not in step_fx:
                        counts['stable_without_fx']+=1
                        add('SNAP_BUFF',no,f'{zone} {da:+d}/{dh:+d}',scan.card(i))
        elif s.startswith('@ state '):
            _,_,turn,gold,rank,life,armor,i=s.split()
            current=(int(life),int(armor))
            state_count+=1
            if prev_vitals and actions[-1][2]!='end':
                delta=sum(prev_vitals)-sum(current)
                if delta>0:
                    counts['recruit_loss']+=1
                    if (int(i),delta) not in damage:
                        add('VITALS',no,f'{prev_vitals} -> {current}',scan.card(int(i)))
                        if current[0]==prev_vitals[0]:
                            counts['armor_only']+=1
            prev_vitals=current
            old,state=state,{}
            damage.clear()
            step_fx.clear()
        elif s.startswith('@ packet '):
            counts['packets']+=1
        elif not s.startswith(('!','@')):
            scan.read(s,no,'')
            if s.startswith('Info['):
                amount=scan.stack[-1]['meta']
                if amount is not None:
                    damage.append((lint.entity(s,'] = '),amount))
            if s=='SUB_SPELL_END':
                # The scan tracks all named effects. Only directed buff effects
                # count as candidates for an engine-side positive stat delta.
                step_fx.update(active_buff)
                active_buff=[]
            elif s.startswith('SUB_SPELL_START'):
                active_buff=[]
            elif s.startswith('Targets[') and scan.fx:
                name=scan.fx[-1]['name']
                if 'Buff' in name and 'BuffHeroAttack' not in name:
                    active_buff.append(scan.fx[-1]['targets'][-1])
    if not error and (not place or not state_count):
        add('INCOMPLETE',no,'未走完结算')
    scan.finish()
    for item in lint.check(scan,lint.Scan(),{}):
        add(item['rule'],item['line'],item['detail'],item['target'],item['source'],item['phase'],item['turn'])
    counts['changes']=len(scan.changes)
    counts['effects']=sum(scan.anim.values())
    counts['attacks']=scan.blocks['ATTACK']
    return dict(seed=seed,hero=hero,place=place,counts=counts,decisions=decisions,issues=issues)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('paths',nargs='+',type=Path)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    runs=[]
    seen=set()
    for folder in args.paths:
        files=sorted(folder.glob('*.trace'))
        if not files:
            ap.error('Missing packet probes')
        for path in files:
            seed=int(path.stem)
            if seed in seen:
                ap.error('Repeated seed in experiment')
            runs.append(inspect(seed,path.read_text(encoding='utf-8-sig').splitlines()))
            seen.add(seed)
    counts=Counter()
    all_issues=[]
    for r in runs:
        counts.update(r['counts'])
        all_issues.extend(r['issues'])
    rules=Counter(x['rule'] for x in all_issues)
    complete=sum(1 for r in runs if r['place'])
    print('complete',complete,'/',len(runs),'actions',counts['actions'],'fights',counts['fights'],'packets',counts['packets'])
    print('findings',rules)
    args.out.write_text(json.dumps(dict(completed=complete,attempted=len(runs),counts=counts,
                         rules=rules,runs=runs),ensure_ascii=False,indent=2),encoding='utf-8')
    return int(complete!=len(runs) or any(rules[k] for k in ('STATE','SKIPPED_ATTACK','INCOMPLETE','STOP')))


if __name__=='__main__':
    raise SystemExit(main())
