"""No game, logs, simulator, network, or third party dependencies required."""
import unittest
import tempfile
from pathlib import Path
import lint_match as lint
import check_lobby
from check_handoff import sessions, status
from scan_activation import compare
from template_slots import shape
from accept_match import preview_coverage

def scan(*lines):
    g=lint.Scan()
    for n,s in enumerate(lines,1):
        g.read(s,n,'13:22:01')
    return g.finish()

def unit(n):
    return [f'FULL_ENTITY - Creating ID={n} CardID=TEST_{n}','tag=CARDTYPE value=MINION',
            'tag=ZONE value=PLAY','tag=ATK value=3','tag=HEALTH value=4','tag=DAMAGE value=0']

def effects(n):
    return ['SUB_SPELL_START - SpellPrefabGUID=Buff:test Source=5 TargetCount=1',
            f'Targets[0] = [entityName=测试 id={n} zone=PLAY]', 'SUB_SPELL_END']

def rules(g,t=None,ref=None):
    return {a['rule'] for a in lint.check(g,t or lint.Scan(),ref or {})}

TRIGGER='BLOCK_START BlockType=TRIGGER Entity=5'
HIT='TAG_CHANGE Entity=7 tag=DAMAGE value=2'
BUFF='TAG_CHANGE Entity=7 tag=ATK value=6'
END='BLOCK_END'
class LogTests(unittest.TestCase):
    def test_unrevealed_task_entity_and_resource(self):
        src=effects(7)
        task=[src[0],'Targets[0] = [entityName=UNKNOWN ENTITY [cardType=INVALID] id=7 zone=SETASIDE]',src[2]]
        def feed(xs):
            return scan(*unit(7),TRIGGER,*xs,BUFF,END)
        self.assertFalse(rules(feed(src),feed(task)))
        task[0]=src[0].replace('Buff:test','Buff:other')
        self.assertIn('FX_TASK',rules(feed(src),feed(task)))
    def test_damage_order_and_repeats(self):
        attack='BLOCK_START BlockType=ATTACK Entity=5'
        engage='TAG_CHANGE Entity=5 tag=ATTACKING value=1'
        meta=['META_DATA - Meta=DAMAGE Data=2','Info[0] = 7']
        def sample(*events):
            return scan(*unit(7),attack,*events,END)
        good=sample(engage,*meta,HIT)
        late=sample(*meta,HIT,engage)
        self.assertFalse(rules(good,good))
        self.assertIn('ATTACK_ORDER',rules(late,late))
        self.assertIn('TASK_ATTACK_ORDER',rules(good,late))
        self.assertIn('DAMAGE_ORDER',rules(sample(engage,HIT,*meta)))
        self.assertIn('DAMAGE_DUP',rules(sample(engage,*meta,*meta,HIT)))
        self.assertNotIn('DAMAGE_DUP',rules(sample(engage,*meta,HIT,*meta,HIT[:-1]+'4')))
    def test_buff_order_and_extra_tasks(self):
        fx=[s.replace('Buff:test','BuffImpact:test') for s in effects(7)]
        def sample(*events):
            return scan(*unit(7),TRIGGER,*events,END)
        good=sample(*fx,BUFF)
        dup=sample(*fx,*fx,BUFF)
        self.assertIn('FX_EXTRA',rules(good,dup))
        self.assertIn('FX_DUP',rules(dup))
        self.assertIn('FX_ORDER',rules(sample(BUFF,*fx)))
        self.assertNotIn('FX_DUP',rules(sample(*fx,BUFF,*fx,BUFF[:-1]+'9')))
    def test_armor_only_payment(self):
        hero=unit(7)+['tag=ARMOR value=3']
        hero[1]='tag=CARDTYPE value=HERO'
        def pay(*events):
            return scan(*hero,'BLOCK_START BlockType=PLAY Entity=5',*events,'TAG_CHANGE Entity=7 tag=ARMOR value=0',END)
        self.assertIn('ARMOR_EVENT',rules(pay()))
        self.assertFalse(rules(pay('META_DATA - Meta=DAMAGE Data=3','Info[0] = 7')))
    def test_hero_crossing_thirty(self):
        hero=unit(7)+['tag=HEALTH value=33']
        hero[1]='tag=CARDTYPE value=HERO'
        def strike(value):
            return scan(*hero,'BLOCK_START BlockType=ATTACK Entity=5','TAG_CHANGE Entity=5 tag=ATTACKING value=1',
                        'META_DATA - Meta=DAMAGE Data=10','Info[0] = 7',
                        'TAG_CHANGE Entity=7 tag=HEALTH value=30',HIT[:-1]+str(value),END)
        self.assertFalse(rules(strike(7)))
        self.assertIn('DAMAGE',rules(strike(6)))
    def test_independent_snapshot_and_pending_hero(self):
        from probe_match import inspect
        s=['@ hero 0 TEST_5','@ state 1 3 0 30 3 5','@ action 1 buy CARD 0 0',
           *unit(7),'= 7 B TEST_7 3/4','@ state 1 3 0 30 0 5','@ action 1 play CARD 0 0',
           '= 7 B TEST_7 5/4','@ state 1 3 0 30 0 5','@ done 1']
        self.assertEqual({x['rule'] for x in inspect(1,s)['issues']},{'VITALS','STATE','SNAP_BUFF'})
        self.assertEqual(inspect(1,['@ hero 0 TEST','@ pending 发现','@ error Unexpected hero commit'])['issues'][0]['rule'],'STOP')
        self.assertEqual(inspect(1,[])['issues'][0]['rule'],'INCOMPLETE')
    def test_skipped_attack_is_not_covered_by_other_strikes(self):
        line='Fight turn=11 frames=10 rallies=0 strikes=8 skipped=1 deaths=10'
        alerts=lint.adapter(line)['alerts']
        self.assertEqual([(a['rule'],a['turn']) for a in alerts],[('SKIPPED_ATTACK',11)])
        self.assertFalse(lint.adapter(line.replace('skipped=1','skipped=0'))['alerts'])

    def test_leaderboard_readback_after_layout(self):
        first='Leaderboard layout turn=7 aligned=False tiles=8 corrected=False'
        final=first.replace('corrected=False','corrected=True')
        self.assertFalse(lint.adapter(first+'\n'+final.replace('aligned=False','aligned=True'))['alerts'])
        self.assertEqual(lint.adapter(first+'\n'+final)['alerts'][0]['rule'],'TILE_LAYOUT')
        self.assertEqual(lint.adapter(first.replace('tiles=8','tiles=6'))['alerts'][0]['level'],'复查')

    def test_lethal_hero_hit_can_be_capped(self):
        hero=unit(7)
        hero[1]='tag=CARDTYPE value=HERO'
        hit=[TRIGGER,'META_DATA - Meta=DAMAGE Data=15','Info[0] = 7']
        lethal='TAG_CHANGE Entity=7 tag=DAMAGE value=4'
        self.assertNotIn('DAMAGE',rules(scan(*hero,*hit,lethal,END)))
        self.assertIn('DAMAGE',rules(scan(*hero,*hit,HIT,END)))
        self.assertIn('DAMAGE',rules(scan(*hero,*hit[:2],'Info[0] = 8',lethal,END)))

    def test_hero_armor_can_absorb_part_of_one_hit(self):
        hero=unit(7)
        hero[1]='tag=CARDTYPE value=HERO'
        hero.append('tag=ARMOR value=4')
        hit=[TRIGGER,'META_DATA - Meta=DAMAGE Data=6','Info[0] = 7','TAG_CHANGE Entity=7 tag=ARMOR value=0']
        self.assertNotIn('DAMAGE',rules(scan(*hero,*hit,HIT,END)))
        self.assertIn('DAMAGE',rules(scan(*hero,*hit,HIT[:-1]+'3',END)))
        self.assertIn('DAMAGE',rules(scan(*hero,*hit,END,TRIGGER,HIT,END)))
        self.assertIn('DAMAGE',rules(scan(*hero,*hit,HIT,HIT[:-1]+'4',END)))

    def test_only_same_revision_can_settle_gift_preview(self):
        a='Native revision=11 events=4 options=0 gold=3\n'
        b='Gift range=2-3 remaining=2 text=等级2的随从（还剩2次）\n'
        c=b.replace('等级2','等级2 或 3')
        self.assertFalse(lint.adapter(a+b+c)['alerts'])
        for trace in (a+b,a+c+b,a+b+a.replace('11','12')+c,a+b+'Session 2 action=-4 turn=0\n'+c):
            self.assertEqual([r['rule'] for r in lint.adapter(trace)['alerts']],['GIFT_RANGE'])

    def test_token_amount_needs_bound_text(self):
        raw='Token frame shown=True active=True model=BG_TOKEN balance=91'
        self.assertNotIn('token_text',lint.adapter(raw)['observed'][0])
        self.assertFalse(lint.adapter(raw+' display=91')['alerts'])
        for t in ('','92'):
            self.assertEqual(lint.adapter(raw+' display='+t)['alerts'][0]['rule'],'TOKEN_TEXT')

    def test_missing_observations_are_not_carried_to_next_session(self):
        start='Session 12 action=-4 turn=0'
        trigger='Trinket refresh card=BG35_MagicItem_150 targets=6 changed=6 animated=0 plusTwo=6'
        result=lint.adapter('\n'.join([start,trigger,start]))['observed']
        self.assertEqual(result[1]['targets'],6)
        self.assertIn('fx',result[1])
        self.assertEqual(result[1]['fx'],0)
        self.assertNotIn('fx',result[2])
        self.assertNotIn('trinket',result[2])

    def test_preview_coverage_rejects_missing_or_stale_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)
            (path/'previews.tsv').write_text('A\t1\t2\t24\nB\t0\t1\t1\n',encoding='utf8')
            first='A\tmapped\tchanged\tn=2\tn=24\n'
            other='B\treview\tsteady\ta=1\ta=1\n'
            out=path/'coverage.tsv'
            out.write_text(first+other,encoding='utf8')
            self.assertIn('B',preview_coverage(path)[-1])
            for broken in (first,first+first+other,first.replace('n=24','n=2')+other):
                out.write_text(broken,encoding='utf8')
                with self.assertRaises(ValueError):preview_coverage(path)

    def test_trinket_rules_and_presentation_are_separate(self):
        prefix='Trinket refresh card=BG35_MagicItem_150 targets=6 changed='
        self.assertFalse(lint.adapter(prefix+'6 animated=6 plusTwo=6')['alerts'])
        broken=prefix+'5 animated=4 plusTwo=5\nTrinket missing card=BG35_MagicItem_150'
        self.assertEqual({x['rule'] for x in lint.adapter(broken)['alerts']},
                         {'TRINKET_BUFF','TRINKET_FX','TRINKET_ENTITY'})

    def test_combat_gains_and_result_order(self):
        gain='Combat gain source=X via=rally card=Y entity=42'
        result='Native result turn=13 place=1'
        queued='Result queued turn=13 place=1'
        self.assertFalse(lint.adapter('\n'.join([gain,queued,result]))['alerts'])
        broken=[gain,gain,'Combat gain deferred hand=7 source=8',queued,result.replace('place=1','place=4')]
        self.assertEqual({x['rule'] for x in lint.adapter('\n'.join(broken))['alerts']},
                         {'DUPLICATE_GAIN','LATE_GAIN','RESULT_ORDER'})

    def test_results_require_a_matching_visible_panel_before_return(self):
        for rank,kind in [(1,'first'),(2,'win'),(4,'win'),(5,'lost'),(8,'lost')]:
            lines=['Session 721 action=-1 turn=1',f'Result queued turn=9 place={rank}',
                   f'Native result turn=9 place={rank}', f'Result screen turn=9 tag={rank} rank={rank}',
                   f'Result panel turn=9 place={rank} loaded=False shown=False root=False kind=none ms=2',
                   f'Result panel turn=9 place={rank} loaded=True shown=True root=True kind={kind} ms=900',
                   'Result continue turn=9 visible=True','Table closed destination=BACON']
            report=lint.adapter('\n'.join(lines))
            self.assertFalse(report['alerts'])
            self.assertEqual(report['observed'][1]['panel'],1)
            self.assertEqual(report['observed'][1]['return'],1)
        hidden=lines[:5]+['Result continue turn=9 visible=False',lines[-1]]
        self.assertEqual([a['rule'] for a in lint.adapter('\n'.join(lines+hidden))['alerts']],['RESULT_HIDDEN'])
        bad='\n'.join(lines).replace('rank=8','rank=7').replace('kind=lost','kind=first').replace('BACON','HUB')
        self.assertEqual({a['rule'] for a in lint.adapter(bad)['alerts']},
                         {'RESULT_RANK','RESULT_KIND','RESULT_HIDDEN','RESULT_RETURN'})
        old='Result queued turn=13 place=1\nNative result turn=13 place=1\nResult continue turn=13'
        self.assertEqual(lint.adapter(old)['alerts'][0]['rule'],'RESULT_UNOBSERVED')

    def test_template_shape(self):
        self.assertEqual(shape('生命+{1}@+{0}/+{1}'),'{1} @ {0} {1}')
        self.assertEqual(shape('#ALT(@2,@2,0)'), '# @2 @2 0')
        self.assertEqual(shape('每4次，剩余@次'), '4 @')

    def test_packet_checks_share_rule_implementation(self):
        import re
        source=Path(__file__).parent
        if not (source/'TableState.cs.in').is_file():
            self.skipTest('C# sources not installed with the standalone log tools')
        common=(source/'TableState.cs.in').read_text(encoding='utf-8-sig')
        for name in ('DropSlot','EffectDefinition','SyncEffects','RemoveEffects','IsBattlecry','ApplyNumbers','NumberSlots'):
            method=r'(?m)^\s*(?:static\s+)?(?:void|bool|int|int\[\]|string)\s+'+name+r'\('
            self.assertEqual(len(re.findall(method,common)),1)
            for f in ('LobbySession.cs.in','TableChecks.cs.in'):
                self.assertNotRegex((source/f).read_text(encoding='utf-8-sig'),method)
    def test_preview_checks_the_target_and_the_per_cast_value(self):
        def play(shown,card='BG26_814',dest=7):
            return scan(f'FULL_ENTITY - Creating ID=5 CardID={card}',
                        f'tag=TAG_SCRIPT_DATA_NUM_2 value={shown}',*unit(7),
                        f'BLOCK_START BlockType=POWER Entity=5 Target={dest}',*effects(7),
                        'TAG_CHANGE Entity=7 tag=HEALTH value=204',END)
        self.assertIn('PREVIEW_HEALTH',rules(play(2)))
        self.assertFalse(rules(play(200)))
        self.assertFalse(rules(play(100,'BG26_814_G')))
        self.assertFalse(rules(play(2,dest=8)))
    def test_preview_mismatch_without_play(self):
        rows=lint.adapter('Unbound preview card=OTHER zone=S values=2\n'
                          'Stale preview card=OTHER zone=H entity=5 old=2 new=4')['alerts']
        self.assertEqual([(r['rule'],r['level']) for r in rows],[('PREVIEW_SLOT','复查'),('PREVIEW_STALE','高')])
    def test_preview_readback(self):
        prefix='Readback preview card=OTHER zone=H entity=11 slot=2 expected=142 got='
        rows=lint.adapter(prefix+'2 digits=2\n'+prefix+'142 digits=2')['alerts']
        self.assertEqual([r['level'] for r in rows],['高','复查'])
    def test_damage_only_counts_once_and_on_same_target(self):
        def hit(target,value):
            return scan(*unit(7),TRIGGER,'META_DATA - Meta=DAMAGE Data='+str(value),
                        f'Info[0] = [entityName=甲 id={target} zone=PLAY]',HIT,END)
        self.assertFalse(rules(hit(7,2)))
        self.assertIn('DAMAGE',rules(hit(8,2)))
        self.assertIn('DAMAGE',rules(hit(7,1)))
        self.assertIn('DAMAGE',rules(scan(*unit(7),TRIGGER,'META_DATA - Meta=DAMAGE Data=2',
                    'Info[0] = 7',HIT,HIT[:-1]+'4',END)))
    def test_buff_scope(self):
        good=scan(*unit(7),TRIGGER,*effects(7),BUFF,END)
        self.assertFalse(rules(good))
        self.assertIn('STAT',rules(scan(*unit(7),TRIGGER,*effects(8),BUFF,END)))
        bad=scan(*unit(7),TRIGGER,*effects(7),END,TRIGGER,BUFF,END)
        self.assertIn('STAT',rules(bad))
        ref=lint.profile([(good,None),(good,None)])
        self.assertEqual(lint.check(bad,lint.Scan(),ref)[0]['level'],'高')
    def test_task_truncation(self):
        good=scan(*unit(7),TRIGGER,*effects(7),BUFF,END)
        self.assertFalse(rules(good,good))
        self.assertIn('TASK',rules(good,scan(*unit(7))))
        self.assertIn('TAIL',rules(scan(TRIGGER)))
    def test_turnover(self):
        initial=unit(7)+['tag=REBORN value=1','CHANGE_ENTITY Entity=7 CardID=NEW','tag=CARDTYPE value=MINION']
        self.assertIn('STALE',rules(scan(*initial)))
        self.assertFalse(rules(scan(*initial,'tag=REBORN value=0')))
    def test_warp(self):
        tags=unit(7)+['tag=HAS_DRAG_TO_BUY value=1']
        warp='TAG_CHANGE Entity=1 tag=BACON_ALT_TAVERN_IN_PROGRESS value=1'
        self.assertIn('OVERLAP',rules(scan(*tags,warp)))
        self.assertFalse(rules(scan(*tags,'TAG_CHANGE Entity=7 tag=ZONE value=SETASIDE',warp)))
    def test_fodder(self):
        start=unit(5)+['tag=BACON_FODDER value=1','tag=ZONE_POSITION value=2',TRIGGER,'TAG_CHANGE Entity=5 tag=CARD_TARGET value=7']
        finish=['TAG_CHANGE Entity=5 tag=ZONE value=REMOVEDFROMGAME',END,*unit(9),'tag=CONTROLLER value=2','tag=ZONE_POSITION value=2']
        ok=scan(*start,*effects(7),*finish)
        self.assertEqual(ok.samples['饲料补位已配对'],1)
        self.assertIn('FEED',rules(scan(*start,*effects(2),*finish)))
    def test_adapter(self):
        a=lint.adapter('Native revision=6 gold=0\nState B3 BG36_621 #7 text=发动（1）\nAbility id=7 active=False ready=False\n'
            'Gift range=4-6 remaining=1 text=等级1、2、3、4、5 或 6的随从（还剩1次）\n'
            'Leaderboard history=0 turn=5 hp=30 expected=8\n')
        self.assertEqual(a['abilities'][0]['result'],'费用不足')
        self.assertEqual({r['rule'] for r in a['alerts']},{'HISTORY','HP','GIFT_RANGE'})
        self.assertFalse(lint.adapter('Gift range=4-5 remaining=2 text=等级4 或 5的随从（还剩2次）')['alerts'])
    def test_opening_choice_stall(self):
        wait='Opening choice waiting rev=2 step=MAIN_NEXT busy=True manager=True local=True ready=True\n'
        sent='Opening choice sent rev=2 step=MAIN_START_TRIGGERS turn=0\n'
        self.assertFalse(lint.adapter(wait*6+sent+wait*6)['alerts'])
        self.assertFalse(lint.adapter(wait*6+wait.replace('rev=2','rev=3')*6)['alerts'])
        self.assertFalse(lint.adapter(wait*6+'Table closed destination=BACON\n'+wait*6)['alerts'])
        alerts=lint.adapter(wait*30)['alerts']
        self.assertEqual([(a['rule'],a['line']) for a in alerts],[('OPENING_CHOICE_STALL',12)])
    def test_displayed_cost_vs_pool(self):
        text='Activation definition A_G display=1 rule=-1\nActivation definition B display=2 rule=-1\nActivation audit checked=2'
        total,rows=compare(text,lambda _: -1,{'A':{'pools':['minion']},'A_G':{'normal':'A'},'B':{'pools':[]}})
        self.assertEqual((total,[r[-1] for r in rows]),(2,['池内差异','未列入卡池']))
    def test_two_games(self):
        good=['Session 1 action=-4 turn=0 choices=4','Mulligan id=1 dealt=4 selectable=2',
              'Mulligan submit 1 n=1','Session 1 action=31 turn=1 choices=0','Native revision=2 options=15 gold=3']
        self.assertEqual(status(sessions([x.replace('selectable=2','selectable=4') for x in good])[0])[0],0)
        again=good+['Table closed destination=BACON']
        self.assertEqual(status(sessions(again+good)[-1],True)[0],0)
        self.assertEqual(status(sessions(good[:-1])[0])[0],2)
        self.assertEqual(status(sessions(again+['Session 1 action=-1 turn=0 choices=2',
             'Session 1 action=0 turn=6 choices=5','Entered Timewarp shop visit=1 funds=2','Native revision=3 options=0 gold=10'])[-1],True)[0],1)
    def test_lobby_handoff(self):
        log=("Leaving local match for Battlegrounds lobby\nTable closed destination=BACON\n"
             "Lobby display loader completed\nOffline lobby scene loaded\n"+
             "Renderers total/active/visible 12/5/4 waiting=finished\n"*2)
        self.assertEqual(check_lobby.check(log,True,False),4)
        with self.assertRaises(ValueError):
            check_lobby.check(log+"Session 4 action=-1 turn=0 choices=2\n",True,False)
    def test_only_battlegrounds(self):
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/'Power.log'
            file.write_text(''.join(f'D 02:03:04.0 GameState.DebugPrintPower() - CREATE_GAME\nD 02:03:04.0 GameState.DebugPrintGame() - GameType=GT_{s}\n'
                for s in ['RANKED','BATTLEGROUNDS']),encoding='utf8')
            self.assertEqual(len(lint.parse(file)),1)
if __name__=='__main__':unittest.main()
