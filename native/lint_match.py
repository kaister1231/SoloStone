"""Offline Battlegrounds effect checks. Python 3.10+. No network, no input or account writes."""
import argparse, re, sys, json, time
from collections import Counter, defaultdict
from pathlib import Path

PHASE = {'0':'招募','1':'战斗'}
STATS = {'ATK':'攻击','HEALTH':'生命','ARMOR':'护甲','DAMAGE':'受伤'}
FLAGS = set('REBORN DIVINE_SHIELD TAUNT MAGNETIC MAGNETIC_TO_RACE WINDFURY MEGA_WINDFURY VENOMOUS POISONOUS STEALTH BATTLECRY DEATHRATTLE BACON_RALLY'.split())
FIELD = re.compile(r'(\w+)=([^\s\]]+)')
RECORD = re.compile(r'(\d\d:\d\d:\d\d(?:\.\d+)?) (GameState|PowerTaskList)\.DebugPrint(Power|Game|EntityChoices)\(\) -\s*(.*)')
def entity(s,key='Entity='):
    x=s.split(key,1)[-1]
    # The client sometimes prints UNKNOWN ENTITY [cardType=INVALID] before
    # the id. Don't let this inner bracket truncate the outer entity.
    m=re.match(r'(?:\[(?:[^\[\]]|\[[^\[\]]*\])*?\bid=)?(\d+)\b',x)
    return int(m[1]) if m else 0
def number(x):
    return int(x) if str(x).lstrip('-').isdigit() else 0
def blank(kind='root',src=0):
    return dict(kind=kind,src=src,events=[],effects=[],damage=[],damage_lines=[],attack=[],direct=[],meta=None)

class Scan:
    def __init__(self):
        self.turn=0
        self.phase='招募'
        self.data=defaultdict(dict)
        self.stack=[blank()]
        self.fx=[]
        self.alerts=[]
        self.changes=[]
        self.anim=Counter()
        self.samples=Counter()
        self.current=0
        self.blocks=Counter()
        self.total=0
        self.shop=False
        self.feeds={}
        self.spawn={}
        self.line=0
        self.clock=''
        self.source=0
    def card(self,i):
        return self.data.get(i,{}).get('id','?')+'#'+str(i)
    def site(self,src,dest,line=None):
        return dict(turn=self.turn,phase=self.phase,line=line or self.line,time=self.clock,source=self.card(src),target=self.card(dest))
    def alert(self,level,code,msg,src=0,dest=0,site=None):
        self.alerts.append(dict(site or self.site(src,dest),level=level,rule=code,detail=msg))
    def inspect(self,b):
        if 'preview' in b:
            shown,target,casts=b['preview']
            gains=[delta for tag,i,delta,_ in b['events'] if tag=='HEALTH' and i==target and delta>0]
            if gains:
                self.samples['战吼生命预览']+=1
                # A repeated Battlecry can legitimately apply the same value
                # more than once. Compare each visible application or pair.
                actual=max(gains)
                if not shown or actual not in {shown*k for k in range(1,casts+1)}:
                    self.alert('复查' if shown and actual in (2*shown,3*shown,3*casts*shown) else '高',
                               'PREVIEW_HEALTH',f'战吼每次预览 +{shown}，目标单次记录 +{actual}，核对动态字段及重复次数',
                               b['src'],target)
        # Never let a sibling block or an unrelated target mask a missing effect.
        # Check the order inside a single closed block. The same source and
        # target may legitimately repeat in a later strike or battlecry.
        hits=[e for e in b['events'] if e[0]=='DAMAGE' and e[2]>0]
        for victim,site in b.get('armor_spent',{}).items():
            if not any(x[1]==victim for x in hits) and not any(i==victim for i,_ in b['damage']):
                self.alert('复查','ARMOR_EVENT','招募中仅扣护甲，未找到同目标伤害事件，核对支付方式',site=site)
        if b['kind']=='ATTACK' and hits and b['attack'] and b['attack'][0]>hits[0][3]['line']:
            self.alert('高','ATTACK_ORDER','攻击标记晚于第一次扣血',site=hits[0][3])
        if b['kind']=='ATTACK':
            for (dest,val),count in Counter(b['damage']).items():
                matching=[e for e in hits if e[1]==dest]
                if val>0 and count>1 and len(matching)==1:
                    self.alert('复查','DAMAGE_DUP','一次扣血对应了多条相同伤害事件',site=matching[0][3])
        previous=None
        for a in b['effects']:
            key=(a['name'],a['src'],tuple(a['targets']))
            if a['targets'] and previous and previous[0]==key and previous[1]+1==a['index']:
                self.alert('复查','FX_DUP','同一块内紧邻的两次同源同目标特效，核对触发次数',site=a['site'])
            previous=(key,a.get('end',-2))
        used=set()
        combined={}
        for e in b['events']:
            tag,i,delta,site=e
            damaged=tag=='DAMAGE' and delta>0
            typ='伤害' if damaged else ('治疗' if tag=='DAMAGE' else ('加成' if delta>0 else '减益'))
            match=[a for a in b['effects'] if (i in a['targets'] or (i==a['src'] and 'BuffHeroAttack' in a['name'])) and
                   not any(w in a['name'] for w in ('CoinThrow','SpawnToHand','MinionSwap'))]
            evidence='同目标特效' if match else ''
            if tag in ('ATK','HEALTH') and delta>0 and match and b['kind']!='root' and all(
                    'BuffImpact' in a['name'] and a['site']['line']>site['line'] for a in match):
                if not any(x[1]==i and x[0] in ('ATK','HEALTH') and x[3]['line']<site['line'] for x in b['events']):
                    self.alert('复查','FX_ORDER','同目标加成先于特效起点，核对客户端播放顺序',site=site)
            if damaged:
                split=b.get('split_hits',{}).get(site['line'])
                for n,(dest,val) in enumerate(b['damage']):
                    if n not in used and i==dest and (val==delta or split==(n,val-delta)):
                        if b['damage_lines'][n]>site['line']:
                            self.alert('高','DAMAGE_ORDER','伤害事件晚于受击者扣血',site=site)
                        evidence='伤害事件'
                        used.add(n)
                        break
            key=(i,typ,evidence) if not damaged else (i,typ,evidence,site['line'])
            if key not in combined:combined[key]=dict(site,kind=typ,evidence=evidence,detail=[],block=b['kind'])
            combined[key]['detail'].append(STATS[tag]+f'{delta:+d}')
        for e in combined.values():
            e['detail']=' '.join(e['detail'])
            self.changes.append(e)
        if b['kind']=='ATTACK' and (b['events'] or b['damage']) and not b['attack']:
            self.alert('复查','ATTACK_START','有结算但未见攻击开始标记',b['src'])
    def flush(self):
        self.inspect(self.stack[0]);self.stack[0]=blank()
    def read(self,s,line,clock,kind='Power'):
        self.line,self.clock=line,clock
        if kind=='EntityChoices':
            if s.startswith('id='):self.source=0
            if s.startswith('Source='):self.source=entity(s,'Source=')
            if s.startswith('Entities['):
                i=entity(s,']=')
                obj=self.data[i]
                if obj.get('CARDTYPE')=='MINION' and obj.get('ZONE')=='SETASIDE':
                    self.samples['发现随从']+=1
                    if number(obj.get('TECH_LEVEL'))<1:
                        self.alert('复查','TIER','发现随从缺少星级，检查是否为无星衍生物',self.source,i)
                    if 'DarkGift' in self.card(self.source) and not number(obj.get('DARK_GIFT_ENTITY')):
                        self.alert('高','GIFT','黑暗之赐候选牌无关联赐福',self.source,i)
            return
        self.total+=1
        f=dict(FIELD.findall(s))
        if s.startswith(('FULL_ENTITY','SHOW_ENTITY','CHANGE_ENTITY')):
            i=self.current=number(f.get('ID')) or number(f.get('id')) or entity(s)
            if not i:return
            if s.startswith('FULL_ENTITY'):self.spawn[i]=line
            prev=self.data.get(i,{})
            self.data[i]={'id':f.get('CardID','?')}
            if s.startswith('CHANGE_ENTITY'):
                self.data[i]['old']={k for k,v in prev.items() if (k in FLAGS or k.startswith('BACON_SUBSET_')) and number(v)}
            return
        if s.startswith('tag='):
            if self.current:
                obj=self.data[self.current]
                obj[f['tag']]=f.get('value','0')
                if f['tag']=='ZONE_POSITION' and number(f.get('value'))>0 and self.feeds:
                    for food,flow in self.feeds.items():
                        if not flow['refill'] and flow['slot']==number(f['value']) and food!=self.current and obj.get('CONTROLLER')=='2':
                            flow['refill']=self.spawn.get(self.current,line)
            return
        if self.current:
            obj=self.data[self.current]
            old=obj.pop('old',set())-obj.keys()
            if old and obj.get('CARDTYPE')=='MINION':
                self.alert('复查','STALE','换牌未明确覆盖旧标签 '+' '.join(sorted(old)),dest=self.current)
            self.current=0
        b=self.stack[-1]
        if s.startswith('BLOCK_START'):
            if len(self.stack)==1:self.flush()
            block=blank(f.get('BlockType','?'),entity(s))
            food=block['src']
            source=self.data.get(food,{})
            if block['kind']=='POWER' and source.get('id') in ('BG26_814','BG26_814_G') and 'Target=' in s:
                block['preview']=(number(source.get('TAG_SCRIPT_DATA_NUM_2')),entity(s,'Target='),
                                  2 if source['id'].endswith('_G') else 1)
            if block['kind']=='TRIGGER' and self.data.get(food,{}).get('BACON_FODDER')=='1':
                slot=number(self.data[food].get('ZONE_POSITION'))
                self.feeds[food]=dict(slot=slot,trigger=line,leave=0,hit=0,refill=0,site=self.site(food,0))
                self.samples['饲料触发']+=1
            self.blocks[block['kind']]+=1
            self.stack.append(block)
            return
        if s.startswith('BLOCK_END'):
            if len(self.stack)==1:self.alert('高','BLOCK','出现孤立的事件结束')
            else:self.inspect(self.stack.pop())
            return
        if s.startswith('SUB_SPELL_START'):
            a=dict(name=f.get('SpellPrefabGUID','').split(':')[0],src=number(f.get('Source')),targets=[],count=number(f.get('TargetCount')))
            a.update(site=self.site(a['src'],0),index=self.total,resource=f.get('SpellPrefabGUID',''))
            self.fx.append(a);b['effects'].append(a)
            return
        if s.startswith('Targets[') and self.fx:
            self.fx[-1]['targets'].append(entity(s,']=') or entity(s,'] = '))
            return
        if s.startswith('SUB_SPELL_END'):
            if not self.fx:self.alert('高','FX_END','出现孤立的特效结束')
            else:
                a=self.fx.pop()
                a['end']=self.total
                if a['count']!=len(a['targets']):self.alert('高','TARGET','特效目标数不符',a['src'])
                self.anim[(a['resource'],a['src'],tuple(a['targets']))]+=1
                if a['src'] in self.feeds and a['targets']:
                    dest=number(self.data[a['src']].get('CARD_TARGET'))
                    if dest in a['targets']:self.feeds[a['src']]['hit']=line
            return
        if s.startswith('META_DATA'):
            b.pop('armor_loss',None)
            b.pop('health_loss',None)
            b['meta']=number(f.get('Data')) if f.get('Meta')=='DAMAGE' else None
            return
        if s.startswith('Info[') and b['meta'] is not None:
            b['damage'].append((entity(s,'] = '),b['meta']))
            b['damage_lines'].append(line)
            return
        if not s.startswith('TAG_CHANGE'):return
        i=entity(s)
        tag,v=f.get('tag',''),f.get('value','0')
        if tag=='TURN':
            self.turn=number(v)
        if tag=='BACON_IN_COMBAT_PHASE':self.phase=PHASE.get(v,'招募')
        if tag=='BACON_ALT_TAVERN_IN_PROGRESS':
            self.shop=v=='1'
            if self.shop:
                self.samples['时空进店']+=1
                for other,obj in self.data.items():
                    if obj.get('ZONE')=='PLAY' and obj.get('HAS_DRAG_TO_BUY')=='1':
                        self.alert('高','OVERLAP','进时空酒馆仍有可拖动的普通商品',dest=other)
        if not i:return
        obj=self.data[i]
        old=obj.get(tag)
        obj[tag]=v
        if i in self.feeds and tag=='ZONE' and v!='PLAY':
            self.feeds[i]['leave']=line
        if tag=='ATTACKING' and v=='1':b['attack'].append(line)
        if tag not in STATS or obj.get('ZONE') not in ('HAND','PLAY') or obj.get('CARDTYPE') not in ('HERO','MINION'):return
        delta=number(v)-number(old)
        if not delta or (old is None and tag in ('ATK','HEALTH') and obj['CARDTYPE']=='MINION'):return
        if obj['CARDTYPE']=='HERO' and old is not None and self.phase=='招募' and b['kind'] in ('PLAY','POWER'):
            if tag=='ARMOR' and delta<0 and obj.get('BACON_DUMMY_PLAYER')!='1':
                b.setdefault('armor_spent',{})[i]=self.site(b['src'],i)
        if obj['CARDTYPE']=='HERO' and b['damage']:
            # The metadata holds the full hit, but only the unabsorbed part is DAMAGE.
            if tag=='ARMOR' and delta<0 and b['damage'][-1][0]==i:
                b['armor_loss']=(i,-delta)
            # For a hero crossing 30 from above, HeroVitals projects the
            # excess as HEALTH before applying the remaining DAMAGE.
            if (tag=='HEALTH' and number(old)>30 and number(v)==30 and
                    b['kind']=='ATTACK' and b['damage'][-1][0]==i):
                b['health_loss']=(i,-delta)
            if tag=='DAMAGE' and delta>0:
                victim,loss=b.pop('armor_loss',(None,0))
                dest,hit=b['damage'][-1]
                absorbed=loss if victim==i else 0
                victim,loss=b.pop('health_loss',(None,0))
                if victim==i:absorbed+=loss
                # A lethal hero hit may be capped at the remaining HP. Keep
                # the same target, same metadata index and one-use rule.
                if dest==i and number(v)==number(obj.get('HEALTH')) and hit>=delta+absorbed:
                    absorbed=hit-delta
                if dest==i and absorbed:b.setdefault('split_hits',{})[line]=(len(b['damage'])-1,absorbed)
        if obj['CARDTYPE']=='HERO' and (tag in ('ARMOR','HEALTH') or (tag=='ATK' and delta<0) or (tag=='DAMAGE' and v=='0' and self.phase=='战斗')):return
        if (tag=='HEALTH' and number(v)<=0) or obj.get('BACON_DUMMY_PLAYER')=='1':return
        b['events'].append((tag,i,delta,self.site(b['src'],i)))
    def finish(self):
        if self.current:self.read('',self.line,self.clock)
        for food,f in self.feeds.items():
            if not (self.spawn.get(food,0) < f['trigger'] and f['hit'] and f['leave'] and
                    (not f['refill'] or max(f['hit'],f['leave'])<f['refill'])):
                self.alert('复查','FEED','饲料、目标特效、离场与同格补位顺序不完整',site=f['site'])
            elif f['refill']:self.samples['饲料补位已配对']+=1
        self.flush()
        if len(self.stack)>1 or self.fx:self.alert('复查','TAIL','日志尾部尚未闭合，完整结算后重跑')
        return self

def parse(path, *, scan=Scan):
    games=[]
    game=None
    with Path(path).open(encoding='utf-8-sig',errors='replace') as fp:
        for n,line in enumerate(fp,1):
            m=RECORD.search(line)
            if not m:continue
            clock,obj,kind,s=m.groups()
            if s=='CREATE_GAME' and obj=='GameState':
                game={'mode':'','GameState':scan(),'PowerTaskList':scan()}
                games.append(game)
            if not game:continue
            if kind=='Game':
                if s.startswith('GameType='):game['mode']=s.split('=',1)[1].split()[0]
                continue
            if game['mode'] and 'BATTLEGROUNDS' not in game['mode']:continue
            game[obj].read(s,n,clock,kind)
    return [(g['GameState'].finish(),g['PowerTaskList'].finish()) for g in games if 'BATTLEGROUNDS' in g['mode']]

def profile(games):
    base=defaultdict(Counter)
    for g,_ in games:
        for e in g.changes:
            key=(e['kind'],e['block'],e['source'].split('#')[0])
            base[key][bool(e['evidence'])]+=1
    return base

def check(g,t,base):
    alerts=list(g.alerts)
    queued=Counter((e['kind'],e['target'],e['detail'],e['evidence']) for e in t.changes)
    for e in g.changes:
        k=(e['kind'],e['target'],e['detail'],e['evidence'])
        key=(e['kind'],e['block'],e['source'].split('#')[0])
        stat=base.get(key,Counter())
        if not e['evidence']:
            code='DAMAGE' if e['kind']=='伤害' else 'STAT'
            evidence=f'同来源原版有对应事件 {stat[True]}/{sum(stat.values())}' if stat else '无同源参照'
            high=(code=='DAMAGE' or (stat[True]>=2 and not stat[False]))
            alerts.append(dict(e,level='高' if high else '复查',rule=code,detail=e['detail']+'，未见同目标表现事件。'+evidence))
        elif t.total and not queued[k]:
            alerts.append(dict(e,level='复查',rule='TASK',detail=e['detail']+'，任务日志未配对，检查是否仍在播放'))
        if queued[k]:queued[k]-=1
    if t.total:
        # A clean GameState can still lose or reorder events during playback.
        # Don't count the same fault in both streams twice.
        key=lambda a:(a['rule'],a['turn'],a['source'],a['target'])
        incoming=Counter(map(key,g.alerts))
        for a in t.alerts:
            if a['rule'] not in ('ATTACK_START','ATTACK_ORDER','DAMAGE_ORDER','DAMAGE_DUP','FX_ORDER','FX_DUP','TARGET'):
                continue
            if incoming[key(a)]:
                incoming[key(a)]-=1
            else:
                alerts.append(dict(a,rule='TASK_'+a['rule'],detail='任务队列中'+a['detail']))
        for (name,src,targets),count in (t.anim-g.anim).items():
            alerts.append(dict(t.site(src,targets[0] if targets else 0),level='复查',rule='FX_EXTRA',detail=f'{name} 任务比下发多 {count} 次，行号为样本末尾'))
        for (name,src,targets),count in (g.anim-t.anim).items():
            alerts.append(dict(g.site(src,targets[0] if targets else 0),level='复查',rule='FX_TASK',detail=f'{name} 有 {count} 次未在任务日志配对，行号为样本末尾'))
    return alerts

def adapter(text):
    rev=gold=turn=0
    names={}
    costs={}
    ability={}
    rows=[]
    mismatches={}
    total=0
    session=0
    queued_result=placement=None
    gains=set()
    seen=Counter()
    observed={0:seen}
    gift_sample=None
    opening_rev=None
    waits=0
    for n,s in enumerate(text.splitlines(),1):
        # BG-011. The adapter samples every two seconds only BEFORE delivery.
        # Never count the time a player spends thinking about a visible choice.
        if any(event in s for event in ('Mulligan submit ', 'Opening choice sent ', 'Table closed destination=')):
            opening_rev=None
            waits=0
        waiting=re.search(r'Opening choice waiting rev=(\d+) step=(\w+)',s)
        if waiting:
            waits=waits+1 if opening_rev==waiting[1] else 1
            opening_rev=waiting[1]
            if waits==12:
                rows.append(dict(line=n,turn=0,rule='OPENING_CHOICE_STALL',level='复查',target='开局选择',
                                 detail=f'选将后连续 12 次等待，尚未下发选择。检查八人英雄绑定与选将退场，当前阶段 {waiting[2]}'))
        if 'Session ' in s or 'Native revision=' in s or 'Table closed destination=' in s:
            gift_sample=None
        if re.search(r'Session \d+ action=-(?:1|4) ',s):
            session+=1
            names.clear();costs.clear()
            rev=gold=turn=0
            queued_result=placement=None
            gains.clear()
            seen=observed[session]=Counter()
        m=re.search(r'Trinket refresh card=(\S+) targets=(\d+) changed=(\d+) animated=(\d+) plusTwo=(\d+)',s)
        if m:
            targets,changed,animated,plus_two=map(int,m.groups()[1:])
            seen['trinket']+=1
            seen['targets']+=targets
            seen['fx']+=animated
            if changed!=animated:
                rows.append(dict(line=n,turn=turn,rule='TRINKET_FX',level='复查',target=m[1],detail=f'{changed} 个属性变化，{animated} 个特效目标'))
            if m[1]=='BG35_MagicItem_150' and targets!=plus_two:
                rows.append(dict(line=n,turn=turn,rule='TRINKET_BUFF',level='复查',target=m[1],detail=f'{targets} 个目标中 {plus_two} 个获得 +2/+2，检查属性限制和增幅'))
        if 'Trinket missing card=' in s:
            rows.append(dict(line=n,turn=turn,rule='TRINKET_ENTITY',level='高',target='饰品',detail='未找到对应的已装备饰品实体'))
        m=re.search(r'Fight turn=(\d+).*? skipped=(\d+)',s)
        if m and int(m[2]):
            rows.append(dict(line=n,turn=int(m[1]),rule='SKIPPED_ATTACK',level='高',target='战斗回放',
                             detail=f'跳过 {m[2]} 次攻击，核对攻击者与目标是否在前一帧出现'))
        m=re.search(r'Leaderboard layout turn=(\d+) aligned=(True|False) tiles=(\d+) corrected=(True|False)',s)
        if m:
            seen['layout']+=1
            if m[2]=='False' and (m[4]=='True' or m[3]!='8'):
                rows.append(dict(line=n,turn=int(m[1]),rule='TILE_LAYOUT',level='高' if m[4]=='True' else '复查',
                                 target='左栏',detail=f'读到 {m[3]} 个头像，检查名次与头像间距'))
        m=re.search(r'Combat gain source=(\S+) via=(\S+) card=(\S+) entity=(\d+)',s)
        if m:
            seen[m[2]]+=1
            if m[4] in gains:
                rows.append(dict(line=n,turn=turn,rule='DUPLICATE_GAIN',level='高',target=m[1],detail='同一张战斗奖励重复进手'))
            gains.add(m[4])
        elif 'Combat gain deferred hand=' in s:
            rows.append(dict(line=n,turn=turn,rule='LATE_GAIN',level='复查',target='战斗入手',detail='未能把入手事件关联到触发者，检查手牌上限、消耗或合成'))
        m=re.search(r'(Result queued|Native result) turn=(\d+) place=(\d+)',s)
        if m:
            stamp=(int(m[2]),int(m[3]))
            if m[1]=='Result queued':
                seen['queue']+=1
                queued_result=placement=stamp
            else:
                seen['result']+=1
                if stamp!=queued_result:
                    rows.append(dict(line=n,turn=stamp[0],rule='RESULT_ORDER',level='高',target='结算顺序',detail='终局回调缺少同回合、同名次的结算消息'))
                queued_result=None
        # A native end-game callback only confirms the game is over. The
        # displayed rank and the actual return to the lobby are separate.
        m=re.search(r'Result screen turn=(\d+).*? tag=(\d+) rank=(\d+)',s)
        if m:
            seen['screen']+=1
            t,tag,rank=map(int,m.groups())
            if placement and ((t,tag)!=placement or tag!=rank):
                rows.append(dict(line=n,turn=t,rule='RESULT_RANK',level='高',target='结算名次',
                                 detail=f'应为第 {placement[1]} 名，实体名次 {tag}，实时名次 {rank}'))
        m=re.search(r'Result panel turn=(\d+) place=(\d+) loaded=True shown=True root=True kind=(first|win|lost)\b',s)
        if m:
            t,place=int(m[1]),int(m[2])
            kind='first' if place==1 else 'win' if place<=4 else 'lost'
            if (placement and (t,place)!=placement) or not 1<=place<=8 or m[3]!=kind:
                rows.append(dict(line=n,turn=t,rule='RESULT_KIND',level='高',target='名次页',
                                 detail=f'第 {place} 名与结算消息或画面类型 {m[3]} 不符'))
            else:
                seen['panel']+=1
        m=re.search(r'Result continue turn=(\d+)(?: visible=(True|False))?',s)
        if m:
            seen['continue']+=1
            if m[2]=='False' or (m[2] and not seen['panel']):
                rows.append(dict(line=n,turn=int(m[1]),rule='RESULT_HIDDEN',level='高',target='名次页',
                                 detail='继续时没有读到匹配名次的原生面板'))
            elif not m[2] and not seen['panel']:
                rows.append(dict(line=n,turn=int(m[1]),rule='RESULT_UNOBSERVED',level='复查',target='名次页',
                                 detail='旧日志只有继续事件，无法确认是否显示名次'))
        m=re.search(r'Table closed destination=(\w+)',s)
        if m and placement:
            if m[1]=='BACON':
                seen['return']+=1
            else:
                rows.append(dict(line=n,turn=placement[0],rule='RESULT_RETURN',level='高',target='战棋大厅',
                                 detail='结算后返回了 '+m[1]))
            if seen['screen'] and not seen['panel'] and not seen['continue']:
                rows.append(dict(line=n,turn=placement[0],rule='RESULT_HIDDEN',level='高',target='名次页',
                                 detail='离开对局前未见原生名次页'))
            placement=None
        m=re.search(r'Leaderboard history=(\d+) turn=(\d+) hp=(-?\d+) expected=(-?\d+)',s)
        if m:
            count,finished,hp,expect=map(int,m.groups())
            seen['history']+=1
            if finished and not count:
                rows.append(dict(line=n,turn=turn,rule='HISTORY',level='高',target='左侧战斗记录',detail=f'已结算 {finished} 轮，未读到记录'))
            if hp!=max(0,expect):
                rows.append(dict(line=n,turn=turn,rule='HP',level='复查',target='己方英雄',detail=f'读回生命 {hp}，规则值 {expect}'))
        m=re.search(r'Gift range=(\d+)-(\d+) remaining=(\d+) text=(.+)',s)
        if m:
            low,high,remaining=map(int,m.groups()[:3])
            tiers=re.search(r'等级(.+?)的随从',m[4])
            left=re.search(r'还剩(\d+)次',m[4])
            key=(session,rev,turn,low,high,remaining)
            # Keep the last readback of the same choice in the same revision.
            if rev and tiers and gift_sample and gift_sample[0]==key:
                rows.remove(gift_sample[1])
            gift_sample=None
            if tiers and (list(map(int,re.findall(r'\d+',tiers[1])))!=list(range(low,high+1)) or
                    (left and int(left[1])!=remaining) or remaining and '已完成' in m[4]):
                rows.append(dict(line=n,turn=turn,rule='GIFT_RANGE',level='高',target='黑暗之赐',detail=f'预期 {low}–{high} 星，剩余 {remaining} 次，卡面为 {m[4]}'))
                gift_sample=(key,rows[-1])
        m=re.search(r'Token frame shown=(\w+) active=(\w+) model=(\w+) balance=(\d+)(?: display=(\S*))?',s)
        if m:
            seen['token_model']+=1
            if m[5] is not None:seen['token_text']+=1
            if m[3]!='BG_TOKEN' or (m[5] is not None and m[4]!=m[5]):
                rows.append(dict(line=n,turn=turn,rule='TOKEN_TEXT',level='高',target='选将代币',detail=f'余额 {m[4]}，绑定文字 {m[5] or "空"}，币种 {m[3]}'))
        m=re.search(r'Readback preview card=(\w+) zone=(\w+) entity=(\d+) slot=(\d+) expected=(-?\d+) got=(-?\d+) digits=([\d,]*)',s)
        if m:
            rows.append(dict(line=n,turn=turn,rule='PREVIEW_READBACK',level='高' if m[5]!=m[6] else '复查',
                             target=f'{m[1]}#{m[3]} / {m[2]}',
                             detail=f'字段 {m[4]} 预期 {m[5]}，读回 {m[6]}，卡面数字 {m[7]}'))
        m=re.search(r'(Stale|Unbound) preview card=(\w+) zone=(\w+) (.*)',s)
        if m:
            stale=m[1]=='Stale'
            rows.append(dict(line=n,turn=turn,rule='PREVIEW_STALE' if stale else 'PREVIEW_SLOT',
                             level='高' if stale else '复查',target=m[2]+' / '+m[3],
                             detail=('模拟值改变但卡面字段未变化 ' if stale else '动态值无法匹配卡面字段 ')+m[4]))
        m=re.search(r'Activation (?:mismatch|definition) (\w+) display=(\d+) rule=(-?\d+)',s)
        if m:
            name,face,rule=m.groups()
            if face!=rule:mismatches[name]=(int(face),int(rule))
        m=re.search(r'Activation audit checked=(\d+)',s)
        if m:total=int(m[1])
        m=re.search(r'Session \d+ action=-?\d+ turn=(\d+)',s)
        if m:turn=int(m[1])
        m=re.search(r'Native revision=(\d+).*gold=(\d+)',s)
        if m:rev,gold=map(int,m.groups())
        m=re.search(r'State B\d+ (\w+) #(\d+) .*?text=.*?发动\s*[（(](\d+)',s)
        if m:
            name,i,price=m.groups()
            names[i]=name;costs[i]=int(price)
        elif (board:=re.search(r'State B\d+ (\w+) #(\d+) ',s)) and names.get(board[2])!=board[1]:
            names.pop(board[2],None)
        m=re.search(r'Ability id=(\d+) active=(True|False) ready=(\w*)',s)
        if m and m[1] in names:
            i,active,ready=m.groups()
            reason=re.search(r'reason=([^\s]+)',s)
            result=('可用' if ready=='True' else '客户端未就绪') if active=='True' else ('费用不足' if gold<costs[i] else '不可用，需核对使用次数和目标')
            if reason:result=reason[1]
            ability[session,turn,rev,i]=dict(session=session,turn=turn,line=n,card=names[i],id=i,cost=costs[i],gold=gold,result=result)
        m=re.search(r'Removed flags \w+ #(\d+) checked=\d+ residual=(\S+)',s)
        if m:rows.append(dict(line=n,turn=turn,rule='RESIDUAL',level='高',target='#'+m[1],detail='客户端仍保留 '+m[2]))
        if re.search(r'Timewarp remaining=\d+ regular=[1-9]',s):
            rows.append(dict(line=n,turn=turn,rule='OVERLAP',level='高',target='商店',detail='普通商品与时空商品同时存在'))
    return dict(checked=total,mismatch=mismatches,abilities=list(ability.values()),alerts=rows,
                observed={k:v for k,v in observed.items() if k or v})

def run(paths,reference,adapter_path,output):
    basegames=parse(reference) if reference else []
    if reference and not basegames:raise ValueError('参照文件没有战棋记录')
    base=profile(basegames)
    out=Path(output);out.mkdir(parents=True,exist_ok=True)
    report=dict(games=[],reference=len(basegames),alerts=[])
    lines=['# 对局动画与规则验收','',f'原版参照 {len(basegames)} 局。只读 Power.log 和可选的离线调试日志，不读取账号或联网。','',
    '高优先级包括缺失的伤害事件、普通商品重叠和确认残留的状态。复查项可能由客户端自动表现，也可能是日志未写完。任务日志只能确认客户端处理了事件，无法证明画面完整播放。','',
    '## 样本','','|文件序号.局|属性与伤害记录|有对应表现事件|具名特效下发 / 任务|高|复查|','|---|---:|---:|---:|---:|---:|']
    for index,path in enumerate(paths,1):
        for num,(g,t) in enumerate(parse(path),1):
            game=str(index)+'.'+str(num)
            alerts=check(g,t,base)
            report['alerts'] += [dict(a,game=game) for a in alerts]
            counts=Counter(a['level'] for a in alerts)
            covered=sum(bool(e['evidence']) for e in g.changes)
            lines.append(f"|{game}|{len(g.changes)}|{covered}|{sum(g.anim.values())} / {sum(t.anim.values()) if t.total else '无'}|{counts['高']}|{counts['复查']}|")
            report['games'].append(dict(game=game,counts=counts,blocks=g.blocks,samples=g.samples,events=g.changes))
    if not report['games']:raise ValueError('没有可分析的战棋场次，请检查日志类型和路径')
    if adapter_path:
        audit=adapter(Path(adapter_path).read_text(encoding='utf-8-sig',errors='replace'))
        report['adapter']=audit
        report['alerts'] += [dict(a,game='插件') for a in audit['alerts']]
    ordered=sorted(report['alerts'],key=lambda a:(a['level']!='高',a['game'],a['line']))
    lines+=['','## 重点复查','','|级别|规则|局|回合|阶段|日志行|时间|来源|目标|原因|','|---|---|---|---:|---|---:|---|---|---|---|']
    for a in ordered:lines.append('|'+'|'.join(str(a.get(k,'')).replace('|','/') for k in 'level rule game turn phase line time source target detail'.split())+'|')
    if not ordered:lines+=['','未命中当前规则。']
    if adapter_path:
        lines+=['','## 插件日志覆盖','','按插件启动对局的顺序分组。0 号段缺少开局标记。未观测可能是条件未触发、旧版本缺字段或记录截断。特效目标数只反映消息，画面仍需核对。','',
                '|局段|饰品触发组|目标|特效目标|进击入手|亡语入手|历史读回|布局读回|代币数字|代币文字|结算入队|结算回调|名次页读回|点击继续|回战棋大厅|','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
        for section,counts in audit['observed'].items():
            keys=('trinket','targets','fx','rally','deathrattle','history','layout','token_model','token_text','queue','result','panel','continue','return')
            lines.append(f"|{section}|"+'|'.join(str(counts.get(k,'未观测')) for k in keys)+'|')
        if not audit['observed']:lines+=['','未观测到可识别的对局或专项事件。']
        lines+=['','## 发动扫描','',f"客户端与模拟器可对照 {audit['checked']} 条，差异 {len(audit['mismatch'])} 条。普通与金色分别统计。负数代表缺少对应脚本或卡牌。",'','|卡牌编号|卡面费用|规则费用|','|---|---:|---:|']
        for c,(cost,rule) in sorted(audit['mismatch'].items()):lines.append(f'|{c}|{cost}|{rule}|')
        lines+=['','### 本局可用性变化','','|回合|日志行|卡牌|费用|铸币|结果|','|---:|---:|---|---:|---:|---|']
        prev={}
        for a in audit['abilities']:
            i=(a['session'],a['id'])
            if prev.get(i)==(a['turn'],a['result']):continue
            prev[i]=(a['turn'],a['result'])
            lines.append("|{turn}|{line}|{card} #{id}|{cost}|{gold}|{result}|".format(**a))
    lines+=['','## 专项样本','']
    for game in report['games']:
        counts='，'.join(f'{k} {v}' for k,v in game['samples'].items()) or '本次未记录专项动作'
        lines.append(f"- {game['game']}　{counts}")
    if basegames:
        lines+=['','## 原版对照','','按事件块、来源卡牌和效果类型合并。至少两个同源样本全部有表现事件时，离线相同效果缺事件将提高优先级。','','|效果|事件块|来源|带表现事件|总数|','|---|---|---|---:|---:|']
        for k,c in sorted(base.items()):lines.append('|'+ '|'.join(k)+f'|{c[True]}|{sum(c.values())}|')
    for filename,body in [('验收报告.md','\n'.join(lines)+'\n'),('验收明细.json',json.dumps(report,ensure_ascii=False,indent=2))]:
        p=out/filename
        tmp=p.with_suffix(p.suffix+'.tmp')
        tmp.write_text(body,encoding='utf8')
        tmp.replace(p)
    print('games',len(report['games']),'findings',Counter(x['rule'] for x in ordered),'high',sum(a['level']=='高' for a in ordered))
    return report

def cli():
    p=argparse.ArgumentParser(description='离线对局验收。可传多份 Power.log 或一个 Logs 目录。')
    p.add_argument('inputs',type=Path,nargs='+')
    p.add_argument('--reference',type=Path)
    p.add_argument('--adapter',type=Path)
    p.add_argument('--out',type=Path,default=Path('acceptance'))
    p.add_argument('--watch',type=int,default=0,metavar='SECONDS')
    p.add_argument('--strict',action='store_true',help='出现高优先级或发动规则差异时返回 1')
    args=p.parse_args()
    previous=None
    while True:
        try:
            paths=[max((x for x in f.rglob('Power.log') if x.stat().st_size),key=lambda x:x.stat().st_mtime_ns) if f.is_dir() else f for f in args.inputs]
            now=tuple((str(f),f.stat().st_mtime_ns) for f in paths+[x for x in (args.adapter,args.reference) if x])
            if previous!=now:
                result=run(paths,args.reference,args.adapter,args.out)
                previous=now
            if not args.watch:
                fail=any(a['level']=='高' for a in result['alerts']) or result.get('adapter',{}).get('mismatch')
                return int(bool(args.strict and fail))
        except (OSError,ValueError) as e:
            print(str(e),file=sys.stderr)
            if not args.watch:return 2
        time.sleep(max(2,args.watch))
if __name__=='__main__':
    try:sys.exit(cli())
    except KeyboardInterrupt:pass
