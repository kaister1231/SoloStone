"""Compare only observable Battlegrounds client events. No account data or raw lines are exported."""
from collections import Counter, defaultdict
from pathlib import Path
import re
import json
import sys

def read(file, allowed):
    games=[]
    calls=re.compile(r'\b(GameState|PowerTaskList|PowerProcessor|ChoiceCardMgr)\.([A-Za-z0-9_]+)\(\) -\s*(.*)')
    def flush():
        if game_type in allowed:
            games.append(counts)
    game_type=''
    counts=Counter()
    def add(group, name):
        if re.fullmatch(r'[a-zA-Z_0-9.]+',name):
            counts[group+'|'+name]+=1
    def field(key, default='UNKNOWN'):
        m=re.search(r'\b'+key+r'=([-A-Za-z0-9_]+)',s)
        return m[1] if m else default
    with file.open(encoding='utf-8-sig',errors='replace') as f:
        for raw in f:
            m=calls.search(raw)
            if not m: continue
            obj,kind,s=m.groups()
            s=s.strip()
            if obj=='GameState' and kind=='DebugPrintPower' and s=='CREATE_GAME':
                flush()
                game_type=''
                counts=Counter()
                opts={}
                stage='选将'
            if obj=='GameState' and kind=='DebugPrintGame' and s.startswith('GameType='):
                game_type=field('GameType')
            if game_type and game_type not in allowed:continue
            if obj!='GameState':
                if obj=='PowerTaskList' and kind=='DebugPrintPower':continue
                add('客户端调用行',obj+'.'+kind)
                continue
            if kind=='DebugPrintPower':
                k=re.split(r'[\[ =:]',s)[0]
                if k in ('GameEntity','Player','tag','Info','Source','Targets'):
                    add('附属行',k)
                else:add('历史事件',k)
                if k=='BLOCK_START':
                    add('事件块',field('BlockType'))
                    if field('BlockType')=='TRIGGER':add('触发关键字',field('TriggerKeyword'))
                if k in ('TAG_CHANGE','tag','HIDE_ENTITY'):
                    name=field('tag')
                    add('初始标签' if k=='tag' else '变化标签',name)
                    if name in ('STEP','NEXT_STEP','BOARD_VISUAL_STATE','BACON_IN_COMBAT_PHASE','STATE','MULLIGAN_STATE'):
                        add('阶段变化',name+'.'+field('value'))
                    if name=='BACON_IN_COMBAT_PHASE':
                        stage='战斗' if field('value')=='1' else '招募'
                    if name=='STEP' and field('value')=='MAIN_ACTION':stage='招募'
                if k=='META_DATA':add('元数据',field('Meta'))
                if k=='SUB_SPELL_START':
                    fx=field('SpellPrefabGUID').split(':')[0]
                    add('具名特效',fx if not re.fullmatch('[0-9a-fA-F]{32}',fx) else 'anonymous_'+fx[:12])
            elif kind=='DebugPrintOptions':
                if s.startswith('id='):
                    add('下发记录','Options')
                    opts={}
                elif s.startswith('option '):
                    name=field('type')
                    add('可选操作',name)
                    card=field('cardId','')
                    role={'TB_BaconShop_DragSell':'Sell','TB_BaconShop_DragBuy':'Buy','TB_BaconShop_DragBuy_Spell':'BuySpell',
                          'TB_BaconShop_8p_Reroll_Button':'Roll','TB_BaconShopLockAll_Button':'Freeze'}.get(card)
                    if card.startswith('TB_BaconShopTechUp'):role='Upgrade'
                    opts[s.split()[1]]=role or name
                elif s.startswith('target '):add('操作附属行','target')
                elif s.startswith('subOption '):add('操作附属行','subOption')
                if 'error=' in s:add('操作可用性',field('error'))
            elif kind=='SendOption' and s.startswith('selectedOption='):
                add('上行请求',kind)
                add('操作提交分类',opts.get(field('selectedOption'),'UNMATCHED'))
                for key in ['selectedPosition','selectedTarget','selectedSubOption']:
                    add('操作参数',key+('.set' if field(key) not in ('0','-1','UNKNOWN') or key=='selectedSubOption' and field(key)=='0' else '.none'))
            elif kind in ('SendChoices','DebugPrintEntitiesChosen','DebugPrintEntityChoices') and s.startswith('id='):
                if kind=='SendChoices':
                    add('上行请求',kind)
                    add('选择提交分类',field('ChoiceType'))
                else:
                    add('下发记录',kind.removeprefix('DebugPrint'))
                    if kind=='DebugPrintEntityChoices':add('选择请求分类',field('ChoiceType'))
            elif kind=='DebugPrintPowerList' and s.startswith('Count='):add('下发记录','PowerHistory')
            elif kind=='DebugPrintGame':
                if s.startswith('GameType='):add('下发记录','GameInfo')
            else:
                add('附属行',kind+'.'+re.split(r'[\[ =:]',s)[0])
    flush()
    return games

def gap_report(real,local):
    """Compare structure rather than requiring the same random actions or counts."""
    ref, observed=(sum((Counter(s) for s in group),Counter()) for group in (real,local))
    categories="上行请求 下发记录 操作提交分类 选择请求分类 选择提交分类 阶段变化 事件块 触发关键字 元数据 历史事件 初始标签 变化标签 可选操作 具名特效".split()
    def norm(key):
        kind,name=key.split('|',1)
        if kind in ('变化标签','初始标签'):kind='实体标签'
        return kind,name
    def family(key):
        kind,name=key
        for pattern,label in [
            ('MULLIGAN|REROLL|HERO_REFRESH','选将及重掷'),
            ('ALT_TAVERN|TIMEWARP|SHOP_CHOICE|CARD_ALTERNATE_COST|OVERRIDE_BG_COST','特殊酒馆'),
            ('HERO_?POWER|EVOLUTION_CARD|EXHAUSTED','英雄技能和关联提示'),
            ('REFRESH|COSTS_HEALTH|RESOURCES|SPEND_HEALTH','费用与刷新'),
            ('RALLY|DEATHRATTLE|AVENGE|REBOR[N]|DAMAGE|ATTACK|END_OF_TURN|COMBAT|SHIELD|PAUSE','战斗和回合结束'),
            ('FINAL_|COMPLETE|PLAYSTATE','结算与退出')]:
            if re.search(pattern,name):return label
        return kind
    def collect(source):
        out=Counter()
        for key,count in source.items():
            if key.split('|')[0] in categories:out[norm(key)]+=count
        return out
    expected,got=map(collect,(ref,observed))
    lines=['# 战棋日志自动核查','',
           f'官方样本 {len(real)} 局，离线样本 {len(local)} 段。只对照日志能观察到的结构。同名标签的初始化和后续变化合并计算。','',
           '离线未观察到的项目需要用相同局面验证。仅凭出现次数不能证明交互或动画正确。免费重掷等权益依账号而异。','',
           '|类别|项目|官方次数|离线次数|样本结论|','|---|---|---:|---:|---|']
    keys=sorted(expected,key=lambda k:(bool(got[k]),family(k),k))
    for k in keys:
        lines.append(f'|{family(k)}|{k[0]} · {k[1]}|{expected[k]}|{got[k]}|'+('两侧有记录' if got[k] else '离线未观察到')+'|')
    return '\n'.join(lines)+'\n',sum(not got[k] for k in keys)


if __name__=='__main__':
    real=read(Path(sys.argv[1]),{'GT_BATTLEGROUNDS'})
    local=[g for f in sys.argv[3:] for g in read(Path(f),{'GT_BATTLEGROUNDS_PLAYER_VS_AI'})]
    if not real:raise SystemExit('No Battlegrounds game found')
    combined=sum(real,Counter())
    for group in ['上行请求','下发记录','历史事件','事件块','操作提交分类','触发关键字','选择请求分类','选择提交分类','附属行']:
        print(group,[(k.split('|')[1],v) for k,v in combined.most_common() if k.startswith(group+'|')])
    print('games',len(real),len(local),'keys',len(combined))
    Path(sys.argv[2]).write_text(json.dumps(dict(real=real,local=local),ensure_ascii=False),encoding='utf8')

    report,remaining=gap_report(real,local)
    dest=Path(sys.argv[2]).with_suffix('.gaps.md')
    dest.write_text(report,encoding='utf8')
    print('Reference entries absent from this local sample:',remaining)
