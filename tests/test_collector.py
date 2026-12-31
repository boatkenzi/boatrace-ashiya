import unittest
from itertools import permutations
from collector import number,st,ability_rows,last10_rows,odds_rows,merge,COMBOS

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

if __name__=='__main__': unittest.main()
