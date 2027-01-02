import unittest
from itertools import permutations
from collector import number,st,ability_rows,last10_rows,odds_rows,merge,COMBOS,reporter_blocks,national_tables,weather_reference,sync_pit_report,ALL

def c(text='',cls=''): return {'text':str(text),'cls':cls}

class Validation(unittest.TestCase):
    def test_numbers(self):
        self.assertIsNone(number('--',0,100)); self.assertIsNone(number('101',0,100)); self.assertEqual(number('０.０',0,10),0)
        self.assertEqual(st('F.02'),'F.02'); self.assertIsNone(st('未定'))
    def test_ability_segments(self):
        rows=[[c(k),c(55)]+[c('',f'cpLevel {color}_color {"colored" if i<3 else "non-colored"}') for i,color in enumerate(['blue','blue','blue','yellow','green'])]+[c('',f'spLevel green_color {"colored" if i<4 else "non-colored"}') for i in range(8)] for k in range(1,7)]
        x=ability_rows(rows); self.assertEqual(x['1']['lane_compatibility']['filled'],3); self.assertEqual(x['1']['start_power']['segments'][0]['color'],'green_color')
        rows[0][2]['cls']='cpLevel green_color'; self.assertRaises(ValueError,ability_rows,rows)
    def test_short_history_no_fabrication(self):
        rows=[]
        for k in range(1,7):
            rows.append([c(k,'waku')]+[c('') for i in range(10)]+[c('5.00'),c('.15'),c('3.0')]);rows.append([c('-')]*8+[c('1'),c('欠')])
        x=last10_rows(rows); self.assertEqual(x['5']['count'],2); self.assertEqual(x['5']['runs'][0]['course'],5);self.assertIsNone(x['5']['runs'][1]['course'])
    def test_odds_complete(self):
        rows=[]
        for i in range(20):
            r=[]
            for j in range(1,7):
                s=[k for k in range(1,7) if k!=j][i//4]; t=[k for k in range(1,7) if k not in (j,s)][i%4]
                if i%4==0:r.append(c(s))
                r.extend([c(t),c('10.1')])
            rows.append(r)
        self.assertEqual(set(odds_rows(rows)),COMBOS);self.assertRaises(ValueError,odds_rows,rows[:-1])
    def test_freeze_and_missing(self):
        old={'comments':{'phase':'morning','value':'first','status':'verified'},'tilt':{'phase':'archive','value':0,'status':'verified'}}
        merge(old,{'comments':{'phase':'archive','value':'later','status':'verified'},'tilt':{'phase':'night','value':None,'status':'missing'}},'night')
        self.assertEqual(old['comments']['value'],'first');self.assertEqual(old['tilt']['value'],0)
        old={'payout':{'value':[4110],'status':'verified'}}
        merge(old,{'payout':{'value':[4110],'status':'local_only'}},'night')
        self.assertEqual(old['payout']['status'],'verified')
    def test_reporter_copies(self):
        b={'heading':'記者予想（前日）','entry':'１２３/４５６','focus2':['４=１','４-６'],'focus3':['４=１-６','４-１-５']}
        self.assertEqual(reporter_blocks([b,b])['focus_3ren'],['4=1-6','4-1-5'])
        self.assertRaises(ValueError,reporter_blocks,[b,dict(b,focus3=['4-1-2'])])
    def test_pit_alias(self):
        original={'status':'verified','value':{'1':'ok'},'phase':'morning','collected_at':'08:00','source':'official'}
        fields={'comments':original}
        sync_pit_report(fields)
        self.assertEqual(fields['pit_report']['alias_of'],'comments')
        self.assertEqual(fields['pit_report']['status'],'derived')
        self.assertEqual(fields['pit_report']['collected_at'],'08:00')
        self.assertEqual(fields['pit_report']['value'],original['value'])
        self.assertNotIn('pit_report',ALL)
        self.assertEqual(len(ALL),48)
        self.assertEqual(len(ALL),len(set(ALL)))
        fields={'comments':{'status':'missing','value':None}}
        sync_pit_report(fields)
        self.assertEqual(fields['pit_report']['status'],'missing')
    def test_weather_reference(self):
        self.assertEqual(weather_reference('水面気象状況（11R終了時点）',12)[0],'verified')
        self.assertEqual(weather_reference('水面気象状況（12R終了時点）',12)[0],'partial')
        self.assertEqual(weather_reference('水面気象状況（展示時点）',12)[0],'verified')
        self.assertEqual(weather_reference('展示時点不明',12)[0],'partial')
    def test_national_yen_and_finish(self):
        entry={'1':{'registration':'4544','name':'松田 大志郎'}}
        t=[{'headers':['着','枠','ボートレーサー','レースタイム'],'rows':[['１','1','4544　松田　大志郎',"1'47\"8"]]}, {'headers':['勝式','組番','払戻金','人気'],'rows':[['3連単','1-4-5','¥4,110','13'],['3連複','1=4=5','¥1,240','5']]}]
        a,b=national_tables(t,entry);self.assertEqual(a['1']['finish'],'1');self.assertEqual(b,[{'combination':'1-4-5','yen':4110}])
        t[0]['rows'][0][2]='4545 松田 大志郎';self.assertRaises(ValueError,national_tables,t,entry)

class ReliabilityTests(unittest.TestCase):
    def test_odds_retry_then_success(self):
        from unittest import mock
        import collector as c
        with mock.patch.object(c,'read_national_odds',side_effect=[ValueError('odds rows not 20'),None]) as m, mock.patch.object(c.time,'sleep'):
            c.national_odds(None,{},'2026-12-31',1,'live',{})
        self.assertEqual(m.call_count,2)

    def test_odds_retry_gives_up(self):
        from unittest import mock
        import collector as c
        with mock.patch.object(c,'read_national_odds',side_effect=ValueError('x')) as m, mock.patch.object(c.time,'sleep'):
            with self.assertRaises(ValueError): c.national_odds(None,{},'2026-12-31',1,'live',{})
        self.assertEqual(m.call_count,3)

    def test_prefetch_is_frozen_against_after_race_values(self):
        import collector as c
        v=lambda x,ph,s='verified':{'status':s,'value':x,'phase':ph}
        old=c.merge({'comments':v('前日','prefetch')},{'comments':v('レース後','archive')},'archive')
        self.assertEqual(old['comments']['value'],'前日')
        old=c.merge({'score_rate':v(None,'prefetch','missing')},{'score_rate':v('当日','archive')},'archive')
        self.assertEqual(old['score_rate']['value'],'当日')

    def test_morning_replaces_prefetch_but_stays_frozen(self):
        import collector as c
        v=lambda x,ph:{'status':'verified','value':x,'phase':ph}
        old=c.merge({'comments':v('先取り','prefetch')},{'comments':v('朝','morning')},'morning')
        self.assertEqual(old['comments']['value'],'朝')
        old=c.merge(old,{'comments':v('夕方','archive')},'archive')
        self.assertEqual(old['comments']['value'],'朝')


K="""21KBGN
   1R       サンライズＶ                 H1800m  雨　  風  無風　 0m  波　  1cm
  着 艇 登番 　選　手　名　　ﾓｰﾀｰ ﾎﾞｰﾄ 展示 進入 ｽﾀｰﾄﾀｲﾐﾝｸ ﾚｰｽﾀｲﾑ 差し　　　
  01  2 4709 岡　村　　将　也 23  120  6.72   2    0.10     1.47.0
  02  1 5382 山　下　　心　一 51  114  6.82   1    0.18     1.49.2
  F   3 5271 杉　山　　太　陽 56  125  6.75   3   F0.01      .  . 
21KEND
"""

class ExtraItemTests(unittest.TestCase):
    def test_parse_results_and_techniques(self):
        import stats
        rows=stats.parse_results(K,'2026-12-30')
        self.assertEqual(rows,[['2026-12-30','21','1','差し','5382:2:0.18','4709:1:0.10','5271:F:F0.01','','','']])
        v=stats.venue_stats(rows,'2026-12-31')
        self.assertEqual(v['courses']['2']['winning_techniques'],{'差し':1}); self.assertEqual(v['courses']['3']['starts'],0)
        r=stats.racer_stats(rows,'2026-12-31',['5382','5271'])
        self.assertEqual(r['5382']['1']['lost_to'],{'差し':1}); self.assertEqual(r['5271']['3']['fl'],1)
    def test_no_result_lookahead(self):
        import stats
        rows=stats.parse_results(K,'2026-12-31')
        self.assertEqual(stats.venue_stats(rows,'2026-12-31')['races'],0)
        self.assertEqual(stats.racer_stats(rows,'2026-12-31',['5382']),{'5382':{}})
    def test_history_round_trip(self):
        import stats,tempfile
        rows=stats.parse_results(K,'2026-12-30')
        with tempfile.TemporaryDirectory() as d:
            stats.save(rows,d); self.assertEqual(stats.load(d),rows)
    def test_program_line(self):
        import extras
        t='21BBGN\n　１Ｒ  サンライズＶ          Ｈ１８００ｍ\n1 4566塩田北斗39福岡54A1 6.69 43.10 6.77 47.89 40 25.60151 31.33 1 5522      10\n21BEND'
        self.assertEqual(extras.parse_program(t)['1']['1'],{'registration':'4566','weight':54.0,'motor_no':40,'boat_no':151,'boat_2rate':31.33})
    def test_rank_ties_and_missing(self):
        import extras
        self.assertEqual(extras.rank({'1':6.7,'2':6.6,'3':6.7,'4':None},False),{'1':2,'2':1,'3':2})
    def test_roster_mismatch_rejected(self):
        import extras
        with self.assertRaises(ValueError): extras.extra_rates({'program':{'1':{'1':{'registration':'1'}}},'open_api':None},1,{'1':{'registration':'2'}})


class RetryTest(unittest.TestCase):
    def setUp(self):
        import collector
        self.m=collector;self.orig=collector.local_early
        self.page=type('P',(),{'goto':lambda *a,**k:None})()
    def tearDown(self): self.m.local_early=self.orig
    def start(self):
        d={}
        self.m.field(d,'entry',{'1':'a'},'u','live');self.m.field(d,'comments','first','u','live')
        self.m.failure(d,['ability','course_last10'],'u','live','Locator.wait_for: Timeout 12000ms exceeded.')
        return d
    def fake(self,names,entry={'1':'a'}):
        def f(page,d,day,race,phase,*args):
            self.m.field(d,'comments','second','u',phase)
            for n in names: self.m.field(d,n,{'1':1},'u',phase)
            return entry
        self.m.local_early=f
    def test_only_timed_out_fields_replaced(self):
        d=self.start();self.fake(['ability','course_last10'])
        self.assertEqual(self.m.retry_early(self.page,d,'2027-01-01',3,'live'),[])
        self.assertEqual(d['ability']['status'],'verified');self.assertEqual(d['comments']['value'],'first')
    def test_still_missing_is_reported(self):
        d=self.start();self.fake(['ability'])
        self.assertEqual(self.m.retry_early(self.page,d,'2027-01-01',3,'live'),['course_last10'])
    def test_other_roster_rejected(self):
        d=self.start();self.fake(['ability'],{'1':'b'})
        with self.assertRaises(ValueError): self.m.retry_early(self.page,d,'2027-01-01',3,'live')
        self.assertEqual(d['ability']['status'],'missing')
    def test_non_timeout_not_retried(self):
        d={};self.m.failure(d,['ability'],'u','live','ability index missing')
        self.assertEqual(self.m.timed_out(d),[])

def api_doc(course=None):
    ks='123456'
    return {'programs':{'stadiums':{'21':{'races':{'1':{'racers':{k:{'number':4000+int(k)} for k in ks},'preview':{'racers':{k:{'course_number':int(k),'start_timing_source':'F.01' if k=='2' else '.1'+k,'exhibition_time':6.7,'tilt_adjustment':0,'parts':[]} for k in ks}}}}}}}}

class BackupTests(unittest.TestCase):
    entry={k:{'registration':str(4000+int(k)),'name':'x'} for k in '123456'}
    def run_backup(self,f):
        import collector as c,extras
        return extras.backup_exhibition(f,{'open_api':api_doc()},1,'archive',c.field,st)
    def test_fills_only_gaps(self):
        f={'entry':{'value':self.entry},'exhibition_time':{'status':'verified','value':'公式'},'tilt':{'status':'missing','value':None}}
        done=self.run_backup(f)
        self.assertNotIn('exhibition_time',done);self.assertEqual(f['exhibition_time']['value'],'公式')
        self.assertEqual(f['tilt']['status'],'backup');self.assertEqual(f['exhibition_st']['value']['2'],st('F.01'));self.assertIn('Open API',f['tilt']['detail'])
    def test_official_value_replaces_backup(self):
        f={'entry':{'value':self.entry}};self.run_backup(f)
        merge(f,{'tilt':{'status':'verified','value':'公式','phase':'archive'}},'archive');self.assertEqual(f['tilt']['value'],'公式')
        merge(f,{'exhibition_time':{'status':'missing','value':None,'phase':'archive'}},'archive');self.assertEqual(f['exhibition_time']['status'],'backup')
    def test_roster_mismatch_not_used(self):
        e=dict(self.entry,**{'1':{'registration':'9999','name':'x'}});self.assertEqual(self.run_backup({'entry':{'value':e}}),[])
    def test_fixed_races(self):
        import extras
        t='21BBGN\n　３Ｒ  サンライズＸ          Ｈ１８００ｍ\n　４Ｒ  サンライズＹ 進入固定 Ｈ１８００ｍ\n21BEND'
        self.assertEqual(extras.fixed_races(t),{'3':False,'4':True})
    def test_propeller_marks(self):
        import collector as c
        rows=[{'reg':str(4000+int(k)),'head':'枠 プロペラ','cells':[k,'','名','52.0kg','6.70','0.0','新' if k=='3' else ' ','','']} for k in '123456']
        m=c.propeller_marks(rows,self.entry);self.assertEqual([k for k in m if m[k]['mark']=='新'],['3'])
        with self.assertRaises(ValueError): c.propeller_marks(rows[:5],self.entry)


class WindTests(unittest.TestCase):
    def test_relation_matches_official_labels(self):
        import wind
        self.assertEqual([wind.RELATION[k] for k in ('北西','東','南')],['追い風','向い風','右横風']);self.assertEqual(len(wind.RELATION),9)
    def test_parse(self):
        import wind
        t="21KBGN\n   1R       予選　　　　                 H1800m  晴　  風  北西　 6m  波　  6cm\n  12R       優勝戦　　　                 H1200m  曇り  風  無風　 0m  波　  0cm\n21KEND"
        self.assertEqual(wind.parse(t,'2026-12-31'),[['2026-12-31','1','晴','北西','6','6'],['2026-12-31','12','曇り','無風','0','0']])
    def test_label_mismatch_rejected(self):
        import wind
        t=wind.table([['2026-12-01','21',str(i),'逃げ']+[f'{4000+c}:{c}:0.10' for c in range(1,7)] for i in range(1,13)],[['2026-12-01',str(i),'晴','北西','6','3'] for i in range(1,13)],'2027-01-01')
        self.assertEqual(wind.match(t,{'direction':'北西(追い風)','wind':'6m'})['relation'],'追い風');self.assertEqual(wind.match(t,{'direction':'無風(無 風)','wind':'0m'})['relation'],'無風')
        with self.assertRaises(ValueError): wind.match(t,{'direction':'北西(向い風)','wind':'6m'})

class ScratchTests(unittest.TestCase):
    def f(self,blank='',empty='',hole=None):
        c={k:(None if set(k.split('-'))&set(empty) else 10.0) for k in COMBOS}
        if hole: c[hole]=None
        return {'exhibition_time':{'value':{k:None if k in blank else 6.8 for k in '123456'}},'odds':{'value':{'combinations':c}}}
    def test_found_and_none(self):
        import scratch
        self.assertEqual(scratch.find(self.f('6','6'))[0],['6']);self.assertEqual(scratch.find(self.f())[0],[])
    def test_unclear_is_not_guessed(self):
        import scratch
        for x in (self.f('123456'),self.f('2',''),self.f('','2'),self.f('','','1-2-3'),{}):
            with self.assertRaises(ValueError): scratch.find(x)
    def test_result_wins(self):
        import scratch,collector as c
        f=self.f('2','');f['result']={'value':{k:{'finish':'欠' if k=='2' else k} for k in '123456'}};c.set_scratched(f,'archive');self.assertEqual((f['scratched']['value'],f['scratched']['status']),(['2'],'derived'))

class Added(unittest.TestCase):
    ENTRY={str(i):{'registration':str(4000+i),'name':'選手'+str(i)} for i in range(1,7)}
    def tok(self,s,wide=()):
        out=[];x=0
        for i,ch in enumerate(s):
            if ch==' ': x+=20;continue
            out.append([ch,x,x+18,0] if ch.isdigit() else [ch,0,0,0]);x+=18
        return out
    def test_picks(self):
        import tips
        self.assertEqual(tips.picks(self.tok('1-34-23456 34-1-23456')),['1-34-23456','34-1-23456']);self.assertEqual(tips.picks(self.tok('1=2-3 4-5-6')),['1=2-3','4-5-6'])
        with self.assertRaises(ValueError): tips.picks(self.tok('1-2-34-5-6'))
    def test_tips_refuse_other_race_or_racer(self):
        import tips
        rows=[{'c':['A','72',k,e['name']],'reg':e['registration']} for k,e in self.ENTRY.items()];raw={'title':'12R あしや特選','rows':rows,'tok':self.tok('1-3-4')}
        self.assertEqual(tips.parse(raw,12,self.ENTRY),({k:'A' for k in self.ENTRY},['1-3-4']))
        with self.assertRaises(ValueError): tips.parse(raw,11,self.ENTRY)
        rows[0]['reg']='9999'
        with self.assertRaises(ValueError): tips.parse(raw,12,self.ENTRY)
    def test_meeting_days(self):
        import collector as c
        d=c.meeting_days([[12,29],[12,30],[12,31],[1,1],[1,2],[1,3]],'2027-01-01');self.assertEqual((d[0],d[-1]),('2026-12-29','2027-01-03'))
        with self.assertRaises(ValueError): c.meeting_days([[12,29],[12,30]],'2027-01-01')
    def test_recent_sessions(self):
        import recent
        row=lambda d,v,r,f:[d,v,str(r),'逃げ',f'4001:{f}:0.10','','','','','']
        rows=[['2026-11-01','01','1','逃げ','4009:1:0.10','','','','',''],row('2026-12-01','21',3,1),row('2026-12-03','21',2,'K'),row('2026-12-10','24',1,6),row('2026-12-11','24',1,'S'),row('2026-12-29','21',1,2)]
        a,b=recent.fields(rows,{'1':self.ENTRY['1']},'2026-12-29')
        self.assertEqual(a['1'],[{'venue':'大村','period':'2026-12-10~2026-12-11','results':'6失'},{'venue':'芦屋','period':'2026-12-01~2026-12-03','results':'1欠'}]);self.assertEqual([x['venue'] for x in b['1']],['芦屋'])
    def test_recent_drops_session_cut_by_start_of_records(self):
        import recent
        rows=[['2025-12-31','21','1','逃げ','4001:1:0.10','','','','',''],['2026-02-01','24','1','逃げ','4001:2:0.10','','','','','']]
        self.assertEqual([x['venue'] for x in recent.fields(rows,{'1':self.ENTRY['1']},'2026-12-29')[0]['1']],['大村'])
    def test_pre_inspection_rows_and_entry_match(self):
        import collector as c
        # 2027-01-02の芦屋公式「モーター抽選結果・前検タイムランキング」の行の形
        rows=[['順位','登番 / 級別 選手名','モーター','ボート','前検 タイム'],['番号','2連対率','番号','2連対率']]
        rows+=[[str(i),f'{4000+i} / A1 選手{i}',str(10+i),'40.0%',str(100+i),'30.0%','6.7'+str(i)] for i in range(1,25)]
        pairs=[[12,29],[12,30],[12,31],[1,1],[1,2],[1,3]]
        pre=c.pre_inspection_rows(rows,pairs,'2027-01-02')
        self.assertEqual(pre['4001'],{'rank':1,'name':'選手1','motor_no':11,'motor_2rate':40.0,'boat_no':101,'boat_2rate':30.0,'time':6.71})
        entry={str(i):{'registration':str(4000+i),'name':'選手'+str(i)} for i in range(1,7)}
        motors={str(i):{'no':10+i} for i in range(1,7)}
        self.assertEqual(c.pre_for_entry(pre,entry,motors)['6']['time'],6.76)
        motors['6']['no']=99
        with self.assertRaises(ValueError): c.pre_for_entry(pre,entry,motors)
        with self.assertRaises(ValueError): c.pre_for_entry(None,entry,motors,'前検表がない')
        # 表示中の開催期間に対象日がない表は使わない
        with self.assertRaises(ValueError): c.pre_inspection_rows(rows,pairs,'2027-01-10')
    def test_unavailable_items_stay_missing_with_reason(self):
        import collector as c
        f={}
        c.set_unavailable(f,'archive')
        for name in ('leg_evaluation','exhibition_rating','latest_comments'):
            self.assertEqual(f[name]['status'],'missing');self.assertIsNone(f[name]['value']);self.assertIn('2027-01-02実測',f[name]['detail'])
            self.assertIn(name,c.ALL)
        f['leg_evaluation']={'status':'verified','value':{'1':1},'phase':'morning'}
        c.set_unavailable(f,'archive');self.assertEqual(f['leg_evaluation']['status'],'verified')
        # leg_evaluationは大村に準じて、レース前に取れた値をレース後の値で上書きしない
        old=c.merge({'leg_evaluation':{'status':'verified','value':'朝','phase':'morning'}},{'leg_evaluation':{'status':'verified','value':'後','phase':'archive'}},'archive')
        self.assertEqual(old['leg_evaluation']['value'],'朝')
    def test_battle_is_not_made_after_the_race(self):
        import collector as c
        doc={'date':'2027-01-01','races':{'1':{'fields':{'result':{'value':{'1':1}}}}}};c.set_battle(doc,1,{},[],'live');self.assertEqual(doc['races']['1']['fields']['qualification_battle']['status'],'missing')

class Form(unittest.TestCase):
    def test_period_stats(self):
        import form
        row=lambda d,v,t,a,b:[d,v,'1',t,f'4001:{a}',f'4002:{b}','4003:3:0.20','','','']
        rows=[row('2026-12-20','21','逃げ','1:0.10','2:0.15'),row('2026-10-20','24','差し','2:0.20','1:0.10'),row('2026-10-21','24','まくり','F:F.01','K:'),row('2026-12-31','21','逃げ','1:0.10','2:0.15')]
        e={str(i):{'registration':str(4000+i)} for i in range(1,7)};t=form.table(rows,e,'2026-12-31','21')
        a=t['1'];self.assertEqual((a['1か月']['starts'],a['1か月']['escape_rate'],a['3か月']['starts'],a['3か月']['fl'],a['3か月']['escape_rate'],a['3か月']['lost_to']),(1,100.0,2,1,50.0,{'差し':50.0}))
        b=t['2']['3か月'];self.assertEqual((b['starts'],b['win_rate'],b['let_inner_escape_rate'],b['average_st'],b['st_rank']),(2,50.0,50.0,.125,1.5));self.assertEqual(t['2']['当地1年']['starts'],1)
        self.assertEqual(form.table(rows,e,'2026-12-31','21',list('213456'))['1']['1年']['starts'],0);self.assertEqual(t['6']['1年']['win_rate'],None)

if __name__=='__main__': unittest.main()
