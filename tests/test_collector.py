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
        self.assertEqual(len(ALL),28)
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
        old=c.merge({'score_rate':v('前日','prefetch')},{'score_rate':v('レース後','archive')},'archive')
        self.assertEqual(old['score_rate']['value'],'前日')
        old=c.merge({'score_rate':v(None,'prefetch','missing')},{'score_rate':v('当日','archive')},'archive')
        self.assertEqual(old['score_rate']['value'],'当日')

    def test_morning_replaces_prefetch_but_stays_frozen(self):
        import collector as c
        v=lambda x,ph:{'status':'verified','value':x,'phase':ph}
        old=c.merge({'comments':v('先取り','prefetch')},{'comments':v('朝','morning')},'morning')
        self.assertEqual(old['comments']['value'],'朝')
        old=c.merge(old,{'comments':v('夕方','archive')},'archive')
        self.assertEqual(old['comments']['value'],'朝')


if __name__=='__main__': unittest.main()
