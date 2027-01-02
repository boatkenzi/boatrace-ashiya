"""芦屋公式スマホ優先。未確認値は補完せず、時点と出典を保存する。"""
import argparse, json, re, unicodedata, time, shutil
from datetime import datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs
import extras, form, recent, scoring, scratch, stats, tips, wind

JST=timezone(timedelta(hours=9))
BASE='https://www.boatrace-ashiya.com/sp/index.php'
NATIONAL='https://www.boatrace.jp/owpc/pc/race/'
LANES=set(str(i) for i in range(1,7))
COMBOS={'-'.join(x) for x in permutations('123456',3)}
EARLY=('entry','racer_stats','motor_rate','comments','motor_history','motor_previous_evaluation','ability','meeting_results','reporter_prediction','course_last10','course_stats','score_rate','qualification_scenarios')
LATER=('meeting_st','exhibition_st','entry_order','exhibition_time','lap_time','turn_time','straight_time','tilt','parts','exhibition_weather','start_exhibition_evaluation','odds','result','payout','race_weather')
FREEZE={'comments','leg_evaluation'}  # 得点率早見は、公式が対象レースの直前時点で止めるので新しい値に更新する。leg_evaluationは大村に準じて凍結
WIND=('venue_wind_stats','wind_match')  # 風と波ごとの芦屋の傾向。wind_matchは展示の風と突き合わせた結果
ADDED=('period_stats','recent_national','recent_local','qualification_battle','expert_prediction','pit_condition')  # 過去3節・勝負駆け・日刊スポーツの直前予想
# 大村にあって芦屋になかった項目。項目の顔ぶれをそろえるためALLに入れる
VENUE_EARLY=('pre_inspection_time','leg_evaluation')
VENUE_LATER=('exhibition_rating','latest_comments')
ALL=EARLY+LATER+extras.EXTRA+WIND+('scratched',)+ADDED+VENUE_EARLY+VENUE_LATER
# 芦屋公式に欄がなく取れない項目。推測で埋めず、missingのまま理由を記録する(2027-01-02実測)
UNAVAILABLE={
 'leg_evaluation':('yosou-yosou','芦屋公式に足の評価(出足・伸び足・回り足)とモーター評価の欄がない。出走表のモーター・選手コメント表、直前情報、日刊スポーツ直前予想を確認した(2027-01-02実測)'),
 'exhibition_rating':('yosou-yosou','芦屋公式の直前情報表に展示評価列がない(展示タイム・一周・まわり足・直線のみ)。日刊スポーツの直前気配(A〜E)はpit_conditionとして収集する(2027-01-02実測)'),
 'latest_comments':('raceinfo-racer_comment','芦屋公式の選手コメントは前日のもののみで当日コメント欄がない。選手コメントページに「コメントは前日のものになります」と明記されている(2027-01-02実測)'),
}
RANKING='raceinfo-tokutenrank'
# 出走表など朝までに出る項目だけを集めるモード。prefetchは前日の先取りで、朝の値で更新できる。
EARLY_PHASES=('prefetch','morning')

def now(): return datetime.now(JST).isoformat(timespec='seconds')
def clean(v): return unicodedata.normalize('NFKC',str(v or '')).strip()
def compact(v): return re.sub(r'\s+','',clean(v))
def number(v,low,high):
    s=compact(v).replace(',','')
    if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)',s): return None
    n=float(s)
    return n if low<=n<=high else None

def st(v):
    s=compact(v)
    if re.fullmatch(r'[FL]\.\d{2}',s): return s
    n=number(s,0,1)
    return n

def source_url(page, **q): return BASE+'?'+urlencode({'page':page,**q})
def national_url(page, day, race): return NATIONAL+page+'?'+urlencode({'hd':day.replace('-',''),'jcd':'21','rno':race})
def lane_map(rows, index=0):
    d={}
    for row in rows:
        if len(row)>index and row[index]['text'] in LANES:
            k=row[index]['text']
            if k in d: raise ValueError('duplicate lane '+k)
            d[k]=row
    if set(d)!=LANES: raise ValueError('six lanes not verified')
    return d

def cell(row,i): return row[i]['text']
def series(row,i): return row[i]['lines']
def table_rows(page,sel):
    loc=page.locator(sel).first
    loc.wait_for(state='attached',timeout=12000)
    return loc.evaluate('''t=>Array.from(t.querySelectorAll('tbody tr')).map(r=>Array.from(r.cells).map(c=>({text:c.textContent.trim().normalize('NFKC').replace(/\\s+/g,' ').trim(),lines:c.innerText.trim().normalize('NFKC').split(/\\n+/).map(x=>x.trim()).filter(Boolean),cls:c.className,href:c.querySelector('a')?.getAttribute('href')||'',name:c.querySelector('.com-rname')?.textContent.trim()||'',reg:c.querySelector('.com-toban')?.textContent.trim()||'',items:Array.from(c.querySelectorAll('li')).map(x=>x.textContent.trim()),rowspan:c.rowSpan})))''')

def field(d,name,value,url,phase,detail=None,status='verified'):
    d[name]={'status':status,'value':value,'source':url,'collected_at':now(),'phase':phase}
    if detail: d[name]['detail']=detail

def failure(d, names, url, phase, exc):
    for n in names:
        if n not in d: field(d,n,None,url,phase,str(exc)[:250],'missing')

def check_names(page, entry, root=''):
    items=page.locator((root+' ' if root else '')+'li.item_border').evaluate_all("xs=>xs.map(x=>[x.querySelector('.item-tei')?.textContent.trim(),x.querySelector('.item-name')?.textContent.trim()])")
    pairs={compact(k):compact(v) for k,v in items if k and v}
    if set(pairs)!=LANES or any(pairs[k]!=compact(entry[k]['name']) for k in LANES): raise ValueError('lane/name mismatch')

def pick(page, day, race, req, table):
    date=day.replace('-','')
    page.locator('a.tab_race[data-day][data-race]').first.wait_for(state='attached',timeout=20000)
    sel=f'a.tab_race[data-day="{date}"][data-race="{race}"]'
    if page.locator(sel).count()!=1: raise ValueError('requested date/race not on local page; do not substitute')
    current=page.locator(sel)
    if 'selected' not in (current.get_attribute('class') or '').split():
        current.evaluate('e=>e.click()')
        page.locator(sel+'.selected').wait_for(state='attached',timeout=15000)
    if current.get_attribute('data-req')!=req:
        page.locator(f'a.par-tab_item[data-day="{date}"][data-race="{race}"][data-req="{req}"]').evaluate('e=>e.click()')
    page.locator(sel+f'.selected[data-req="{req}"]').wait_for(state='attached',timeout=15000)
    page.locator(table).first.wait_for(state='attached',timeout=15000)
    # AJAX response updates both the race tabs and the content. Wait for the loading fade to finish.
    page.wait_for_function("()=>{let e=document.querySelector('#js-ajaxYosouTable');return e&&getComputedStyle(e).opacity==='1'}",timeout=15000)
    time.sleep(.2)
    if page.locator(sel+f'.selected[data-req="{req}"]').count()!=1: raise ValueError('local date/race/tab mismatch')

ROOT='#js-ajaxYosouTable '

def parse_entry(page):
    rows=lane_map(table_rows(page,ROOT+'.syussou1 table'),1)
    entry={}; stats={}
    for k,r in rows.items():
        reg=compact(r[3]['reg']); name=clean(r[3]['name']); href=r[3]['href']
        if not re.fullmatch(r'\d{4}',reg) or not name or parse_qs(urlparse(href).query).get('toban')!=[reg]: raise ValueError('registration mismatch')
        entry[k]={'registration':reg,'name':name,'grade':cell(r,2),'early_race':cell(r,8)}
        # innerText on hidden slider slides can lack line breaks; use HTML-independent text splits via cells' child text nodes below.
        a=series(r,6); b=series(r,7)
        if len(a)!=2 or len(b)!=2:
            a,b=page.locator(ROOT+'.syussou1 table').first.evaluate('''(t,k)=>{let r=Array.from(t.querySelectorAll('tbody tr')).find(x=>x.cells[1]?.textContent.trim()===k);return [6,7].map(i=>Array.from(r.cells[i].childNodes).filter(n=>n.nodeType===3).map(n=>n.textContent.trim()).filter(Boolean))}''',k)
        if len(a)!=2 or len(b)!=2: raise ValueError('win-rate layout mismatch')
        stats[k]={'average_st':st(cell(r,5)),'national_win':number(a[0],0,10),'national_2rate':number(a[1],0,100),'local_win':number(b[0],0,10),'local_2rate':number(b[1],0,100),'f_l':cell(r,4)}
    if len({x['registration'] for x in entry.values()})!=6: raise ValueError('duplicate registration')
    return entry,stats

def grouped(rows):
    result={}; lane=None
    for row in rows:
        if row and 'waku' in row[0]['cls'].split() and cell(row,0) in LANES:
            lane=cell(row,0)
            if lane in result: raise ValueError('duplicate lane')
            result[lane]=[]
        if lane: result[lane].append(row)
    if set(result)!=LANES: raise ValueError('grouped lanes missing')
    return result

def ability_rows(rows):
    out={}
    for lane,r in lane_map(rows).items():
        v=number(cell(r,1),0,100)
        if v is None: raise ValueError('ability index missing')
        bars={}
        for key,n in [('cpLevel',5),('spLevel',8)]:
            cells=[c for c in r if key in c['cls'].split()]
            if len(cells)!=n: raise ValueError('ability bar length')
            raw=[c['cls'].split() for c in cells]
            if any(('colored' in x)==('non-colored' in x) for x in raw): raise ValueError('unknown bar class')
            colors=[next((s for s in x if s.endswith('_color')),None) for x in raw]
            if any(x is None for x in colors): raise ValueError('unknown color')
            bars[key]={'filled':sum('colored' in x for x in raw),'max':n,'segments':[{'color':c,'filled':'colored' in x} for c,x in zip(colors,raw)]}
        out[lane]={'index':v,'lane_compatibility':bars['cpLevel'],'start_power':bars['spLevel']}
    return out

def last10_rows(rows):
    out={}
    for lane,g in grouped(rows).items():
        if len(g)!=2 or len(g[0])!=14 or len(g[1])!=10: raise ValueError('last10 table layout')
        runs=[]; a,b=g
        for i in range(10):
            finish=cell(b,i); raw_course=cell(a,i+1)
            if finish in ('','-','--','―','—'): continue
            if not re.fullmatch(r'[1-6FL欠妨転落沈不失エ]+',finish): raise ValueError('unknown finish symbol '+finish)
            course=int(raw_course) if raw_course in LANES else (int(lane) if not raw_course and finish!='欠' else None)
            runs.append({'runs_ago':10-i,'course':course,'finish':finish})
        out[lane]={'runs':runs,'count':len(runs),'reason':None if len(runs)==10 else 'official table lists fewer than ten; reason for short history unverified','win_rate':number(cell(a,11),0,10),'average_st':st(cell(a,12)),'start_rank':number(cell(a,13),1,6)}
    return out

def reporter_blocks(blocks):
    values=[]
    for b in blocks:
        entry=compact(b['entry']); f2=[compact(x) for x in b['focus2']]; f3=[compact(x) for x in b['focus3']]
        if '記者予想' not in b['heading'] or sorted(re.findall(r'[1-6]',entry))!=list('123456') or not f2 or not f3:
            raise ValueError('reporter section incomplete')
        if any(not re.fullmatch(r'[1-6][=-][1-6]',x) for x in f2) or any(not re.fullmatch(r'[1-6][=-][1-6][=-][1-6]',x) for x in f3):
            raise ValueError('unrecognized reporter focus')
        values.append({'entry':entry,'focus_2ren':f2,'focus_3ren':f3})
    if not values or any(v!=values[0] for v in values): raise ValueError('reporter section missing or inconsistent copies')
    return values[0]

def local_early(page,d,day,race,phase,pre=None,pre_error=''):
    url=source_url('yosou-yosou')
    pick(page,day,race,'syussou',ROOT+'.syussou1 table')
    entry,stats=parse_entry(page)
    field(d,'entry',entry,url,phase);field(d,'racer_stats',stats,url,phase)
    if any(v is None for row in stats.values() for k,v in row.items() if k!='f_l'): d['racer_stats']['status']='partial'
    motors={}
    try:
        comments={}
        for k,g in grouped(table_rows(page,ROOT+'.syussou2 table')).items():
            a,b=g
            if compact(a[2]['reg'])!=entry[k]['registration']: raise ValueError('motor roster mismatch')
            motors[k]={'no':number(cell(a,3),1,999),'two_rate':number(cell(b,0),0,100)};comments[k]=cell(a,4)
        field(d,'motor_rate',motors,url,phase,status='verified' if all(all(v is not None for v in x.values()) for x in motors.values()) else 'partial')
        field(d,'comments',comments,url,phase,status='verified' if all(v not in ('','-','--') for v in comments.values()) else 'partial')
    except Exception as e: failure(d,['motor_rate','comments'],url,phase,e)
    try:
        v=pre_for_entry(pre,entry,motors,pre_error)
        field(d,'pre_inspection_time',v,source_url('raceinfo-timerank'),phase,detail='モーター抽選結果・前検タイムランキング。登録番号・選手名・モーター番号を出走表と照合',status='verified' if all(x['time'] is not None for x in v.values()) else 'partial')
    except Exception as e: failure(d,['pre_inspection_time'],source_url('raceinfo-timerank'),phase,e)
    for name,selector,parser in [('motor_history','.motor_history1 table',lambda rows:{k:[[c['text'] for c in x] for x in g] for k,g in grouped(rows).items()}),('motor_previous_evaluation','.motor_history2 table',lambda rows:{k:{'grade':cell(g[0],1),'previous_racer':cell(g[0],2),'previous_results':cell(g[0],3),'evaluation':cell(g[1],0)} for k,g in grouped(rows).items()}),('ability','.nouryoku table',ability_rows),('meeting_results','.setsukan table',lambda rows:{k:[[c['text'] for c in x] for x in g] for k,g in grouped(rows).items()})]:
        try:
            value=parser(table_rows(page,ROOT+selector)); field(d,name,value,url,phase)
        except Exception as e: failure(d,[name],url,phase,e)
    try:
        # CSS selection is scoped to the heading and classes verified on the official page, not an assumed sibling relationship.
        loc=page.locator(ROOT+'.zenjitsu_yosou_area .zyosou_area')
        loc.first.wait_for(state='attached',timeout=12000)
        blocks=loc.evaluate_all('''xs=>xs.map(x=>({heading:x.querySelector('h4')?.textContent||'',entry:x.querySelector('.z_sinnyu')?.textContent||'',focus2:Array.from(x.querySelectorAll('.z_focus_2ren li')).map(z=>z.textContent),focus3:Array.from(x.querySelectorAll('.z_focus_3ren li')).map(z=>z.textContent)}))''')
        field(d,'reporter_prediction',reporter_blocks(blocks),url,phase,detail='記者予想（前日）の進入・二連単・三連単フォーカス')
    except Exception as e: failure(d,['reporter_prediction'],url,phase,e)
    try:
        pick(page,day,race,'waku10',ROOT+'.category-waku10 table'); check_names(page,entry,ROOT.strip())
        value=last10_rows(table_rows(page,ROOT+'.category-waku10 table'))
        field(d,'course_last10',value,url,phase,status='verified' if all(v['count']==10 for v in value.values()) else 'partial')
    except Exception as e: failure(d,['course_last10'],url,phase,e)
    try:
        pick(page,day,race,'tokuhayami',ROOT+'.category-tokuten table'); check_names(page,entry,ROOT.strip())
        rows=lane_map(table_rows(page,ROOT+'.category-tokuten table')); scores={}; scenarios={}
        points={int(a):int(b) for a,b in re.findall(r'([1-6])着:(\d+)点',compact(page.locator(ROOT).first.text_content()))}
        for k,r in rows.items():
            if len(r)!=10: raise ValueError('score table layout')
            scores[k]={'rate':number(cell(r,1),-20,20),'rank':number(cell(r,2),1,100),'early_race':cell(r,9)}
            scenarios[k]=[{'finish':i,'points':points.get(i),'rate':number(cell(r,i+2),-20,20),'official_class':r[i+2]['cls']} for i in range(1,7)]
        # フライングや帰郷で得点率のない選手は、公式の早見も全部空になる
        whole=all(all(x['rate'] is not None for x in v) or (scores[k]['rate'] is None and all(x['rate'] is None for x in v)) for k,v in scenarios.items())
        note='対象レースの直前までの得点で計算された公式の値。空欄は公式に得点率がない選手'
        for n,v in (('score_rate',scores),('qualification_scenarios',scenarios)): field(d,n,v,url,phase,detail=note,status='verified' if whole else 'partial')
    except Exception as e: failure(d,['score_rate','qualification_scenarios'],url,phase,e)
    return entry

RETRY=('ability','course_last10')
def timed_out(d): return [n for n in RETRY if d.get(n,{}).get('status')=='missing' and 'Timeout' in (d[n].get('detail') or '')]

def retry_early(page,d,day,race,phase,pre=None,pre_error=''):
    """時間切れの項目だけ、ページを開き直して1回取り直す。ほかの項目には触らない。残った項目名を返す。"""
    names=timed_out(d)
    if not names: return []
    again={}
    page.goto(source_url('yosou-yosou'),wait_until='domcontentloaded',timeout=30000)
    entry=local_early(page,again,day,race,phase,pre,pre_error)
    if entry!=d['entry']['value']: raise ValueError('roster changed on retry')
    for n in names:
        if again.get(n,{}).get('value') is not None: d[n]=again[n]
    return timed_out(d)

def get_weather(rows):
    if len(rows)!=1 or len(rows[0])!=6: raise ValueError('weather layout')
    r=rows[0]; out=dict(zip(('weather','direction','wind','wave','air_temp','water_temp'),[cell(r,i) for i in range(6)]))
    if any(v in ('','-','--','―') for v in out.values()): raise ValueError('weather unavailable')
    return out

def weather_reference(label,race):
    # Official weather displayed with start exhibition: previous-race observation is accepted
    # as the reference, not as an observation made at the actual exhibition instant.
    label=compact(label)
    if re.search(r'展示(?:時点|時)(?!点不明|不明)',label):
        return 'verified','公式展示欄の気象'
    m=re.search(r'(\d{1,2})R(?:終了)?時点',label)
    if m and int(m.group(1))==race-1 and race>1:
        return 'verified','公式展示欄の直前レース時点の気象（実際の展示時刻の測定値とは区別）'
    return 'partial','観測時点が対象レースの展示前と確認できない'

def local_later(page,d,day,race,phase,entry):
    url=source_url('yosou-yosou')
    pick(page,day,race,'cyokuzen',ROOT+'.oriten table')
    try:
        r=grouped(table_rows(page,ROOT+'.cyokuzen table'))
        for k,g in r.items():
            if compact(g[0][2]['reg'])!=entry[k]['registration']: raise ValueError('exhibition roster mismatch')
        rows=grouped(table_rows(page,ROOT+'.oriten table'))
        for name,i,low,high in [('exhibition_time',3,5,9),('lap_time',4,20,60),('turn_time',5,3,15),('straight_time',6,3,15),('tilt',2,-2,4)]:
            v={k:number(cell(g[0],i),low,high) for k,g in rows.items()}
            field(d,name,v,url,phase,status='verified' if all(x is not None for x in v.values()) else 'partial')
    except Exception as e: failure(d,['exhibition_time','lap_time','turn_time','straight_time','tilt'],url,phase,e)
    try:
        rows=lane_map(table_rows(page,ROOT+'.zenso table')); field(d,'parts',{k:cell(r,5) or '公式欄空白' for k,r in rows.items()},url,phase)
    except Exception as e: failure(d,['parts'],url,phase,e)
    try:
        groups=table_rows(page,ROOT+'table.tenji'); meeting={}; order=[]
        for r in groups:
            if len(r)>=3 and cell(r,0) in LANES and cell(r,1) in LANES:
                order.append(cell(r,1));meeting[cell(r,1)]={'average_st':st(cell(r,2))}
        if len(order)!=6 or set(order)!=LANES: raise ValueError('start course order invalid')
        starts=page.locator(ROOT+'table.tenji').first.evaluate('''t=>Array.from(t.querySelectorAll('td.com-yosou-suimen .suimen_div')).map(x=>[x.querySelector('img.boat')?.getAttribute('src'),x.querySelector('.st_area')?.textContent.trim()])''')
        values={}
        for img,raw in starts:
            m=re.search(r'icon_boat_([1-6])\.png',img or '')
            if m: values[m.group(1)]=st(raw)
        if list(values)!=order or any(v is None for v in values.values()): raise ValueError('exhibition lane/ST mismatch')
        field(d,'meeting_st',meeting,url,phase,status='verified' if all(x['average_st'] is not None for x in meeting.values()) else 'partial')
        field(d,'entry_order',order,url,phase);field(d,'exhibition_st',values,url,phase)
        field(d,'start_exhibition_evaluation',{'order':order,'st':values,'method':'official measured data only; no invented grade'},url,phase,status='derived')
    except Exception as e: failure(d,['meeting_st','entry_order','exhibition_st','start_exhibition_evaluation'],url,phase,e)
    try:
        w=get_weather(table_rows(page,ROOT+'table.suimen'))
        label=page.locator(ROOT+'.tenji_content h2').evaluate_all('xs=>xs.map(x=>x.textContent.trim())')
        label=next((x for x in label if '気象' in x),'時点不明')
        status,description=weather_reference(label,race)
        field(d,'exhibition_weather',w,url,phase,detail=label+'；'+description,status=status)
        d['exhibition_weather']['observation_label']=label
        d['exhibition_weather']['reference_only']=('展示時' not in compact(label))
    except Exception as e: failure(d,['exhibition_weather'],url,phase,e)

    try:
        pick(page,day,race,'odds_result',ROOT+'.seiseki_area table')
        result={}
        for r in table_rows(page,ROOT+'.seiseki_area table'):
            if len(r)<3 or cell(r,1) not in LANES: raise ValueError('result lane')
            result[cell(r,1)]={'finish':cell(r,0),'name_time':cell(r,2)}
        if set(result)!=LANES or any(compact(entry[k]['name']) not in compact(v['name_time']) for k,v in result.items()): raise ValueError('result roster mismatch')
        payouts=[]
        for r in table_rows(page,ROOT+'.harai_area table'):
            if len(r)>=3 and compact(cell(r,0))=='3連勝単式':
                combo=compact(cell(r,1)); amount=number(cell(r,2).replace('円',''),0,100000000)
                if combo in COMBOS and amount is not None: payouts.append({'combination':combo,'yen':int(amount)})
        if not payouts: raise ValueError('trifecta payout missing')
        field(d,'result',result,url,phase,status='local_only');field(d,'payout',payouts,url,phase,status='local_only')
        field(d,'race_weather',get_weather(table_rows(page,ROOT+'.suimen_area table')),url,phase)
    except Exception as e: failure(d,['result','payout','race_weather'],url,phase,e)

def course_stats(page,d,day,race,phase,entry):
    url=source_url('raceinfo-racecourse',race=race)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    page.locator('.shinnyu table').wait_for(state='attached',timeout=10000)
    if page.locator('select.par-select01_box').input_value()!=str(race): raise ValueError('course stats race mismatch')
    if compact(page.locator('dd.day.current .item_day').inner_text())!=str(int(day[-2:])): raise ValueError('course stats date mismatch')
    check_names(page,entry)
    groups=table_rows(page,'.shinnyu table'); out={}; k=None
    for r in groups:
        if len(r)==10: k=cell(r,0);out[k]=[];r=r[1:]
        if not k or len(r)!=9 or cell(r,0) not in LANES: raise ValueError('course stats layout')
        out[k].append({'course':cell(r,0),'entry_rate':number(cell(r,1),0,100),'average_st':st(cell(r,2)),'finish_rates':[number(cell(r,i),0,100) for i in range(3,9)]})
    if set(out)!=LANES or any(len(v)!=6 for v in out.values()): raise ValueError('course stats incomplete')
    field(d,'course_stats',out,url,phase,status='verified' if all(x['entry_rate'] is not None and x['average_st'] is not None and all(v is not None for v in x['finish_rates']) for a in out.values() for x in a) else 'partial')

def odds_rows(rows):
    if len(rows)!=20: raise ValueError('odds rows not 20')
    out={};second=[]
    for i,row in enumerate(rows):
        step=3 if i%4==0 else 2
        if len(row)!=step*6: raise ValueError('odds matrix shape')
        if step==3: second=[cell(row,j*step) for j in range(6)]
        for j in range(6):
            third=cell(row,j*step+step-2); raw=cell(row,j*step+step-1)
            k=f'{j+1}-{second[j]}-{third}'
            if k not in COMBOS or k in out: raise ValueError('odds combination mismatch')
            out[k]=number(raw,1,100000000)
    if set(out)!=COMBOS: raise ValueError('odds 120 combinations mismatch')
    return out

def national_odds(page,d,day,race,phase,entry,tries=3):
    # 表の描き替え中に読むと行数が欠けるため、間を置いて読み直す。
    for attempt in range(tries):
        try: return read_national_odds(page,d,day,race,phase,entry)
        except Exception:
            if attempt==tries-1: raise
            time.sleep(2*(attempt+1))

def read_national_odds(page,d,day,race,phase,entry):
    url=national_url('odds3t',day,race)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    if parse_qs(urlparse(page.url).query)!={'hd':[day.replace('-','')],'jcd':['21'],'rno':[str(race)]}: raise ValueError('national odds date/race mismatch')
    page.locator('table').first.wait_for(state='attached',timeout=12000)
    candidates=page.locator('table').evaluate_all('''ts=>ts.map((t,i)=>({i,h:t.querySelector('thead')?.textContent.trim()||'',n:t.querySelectorAll('tbody tr').length}))''')
    matches=[x for x in candidates if x['n']==20 and all(compact(v['name']) in compact(x['h']) for v in entry.values())]
    if len(matches)!=1: raise ValueError('national odds roster/matrix not unique')
    rows=page.locator('table').nth(matches[0]['i']).evaluate('''t=>Array.from(t.querySelectorAll('tbody tr')).map(r=>Array.from(r.cells).map(c=>({text:c.textContent.trim().normalize('NFKC').replace(/\\s+/g,' ').trim()})))''')
    value=odds_rows(rows)
    closed=page.get_by_text('締切時オッズ',exact=True).count()>0
    field(d,'odds',{'type':'closing' if closed else 'snapshot','combinations':value},url,phase,detail='全国公式補助。取得時点を記録',status='verified' if all(v is not None for v in value.values()) else 'partial')

def national_tables(tables,entry):
    finish={}; payouts=[]
    for table in tables:
        heads=[compact(x) for x in table['headers']]
        for row in table['rows']:
            r=[compact(x) for x in row]
            if {'着','枠','ボートレーサー','レースタイム'}.issubset(heads) and len(r)>=4 and r[1] in LANES:
                k=r[1]; e=entry[k]; ident=e['registration']+compact(e['name'])
                if k in finish or r[2]!=ident or not r[0]: raise ValueError('national result identity mismatch')
                finish[k]={'finish':r[0],'name_time':compact(e['name'])+r[3]}
            if {'勝式','組番','払戻金'}.issubset(heads) and len(r)>=3 and r[0]=='3連単':
                combo=r[1]; amount=re.fullmatch(r'¥?([0-9,]+)円?',r[2])
                if combo not in COMBOS or amount is None: raise ValueError('national payout layout mismatch')
                payouts.append({'combination':combo,'yen':int(amount.group(1).replace(',',''))})
    return finish,payouts

def national_check(page,d,day,race,phase,entry):
    if not any(d.get(k,{}).get('value') for k in ('result','payout')): return
    url=national_url('raceresult',day,race)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    if parse_qs(urlparse(page.url).query)!={'hd':[day.replace('-','')],'jcd':['21'],'rno':[str(race)]}: raise ValueError('national result date/race mismatch')
    tables=page.locator('table').evaluate_all('''ts=>ts.map(t=>({headers:Array.from(t.querySelectorAll('thead th')).map(x=>x.innerText.trim()),rows:Array.from(t.querySelectorAll('tbody tr')).map(r=>Array.from(r.cells).map(c=>c.innerText.trim()))}))''')
    finishes,payouts=national_tables(tables,entry)
    local=d.get('result',{}).get('value') or {}
    if set(finishes)==LANES and set(local)==LANES and all(compact(local[k]['finish'])==finishes[k]['finish'] and compact(local[k]['name_time'])==finishes[k]['name_time'] for k in LANES):
        d['result'].update(status='verified',crosscheck=url,crosschecked_at=now(),detail='全6艇の艇番・登録番号・氏名・着順・タイムを全国公式と照合')
    elif 'result' in d: d['result']['crosscheck_note']='全国公式の全着順照合未完了'
    localp=d.get('payout',{}).get('value') or []
    if payouts and sorted((p['combination'],p['yen']) for p in payouts)==sorted((p['combination'],p['yen']) for p in localp):
        d['payout'].update(status='verified',crosscheck=url,crosschecked_at=now(),detail='全国公式の三連単組番・払戻金と一致')
    elif 'payout' in d: d['payout']['crosscheck_note']='全国公式の三連単払戻照合未完了'

def before_info(page,d,day,race,phase,entry):
    """全国公式の直前情報から、安定板の使用と新プロペラへの交換を読む。"""
    url=national_url('beforeinfo',day,race)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    if parse_qs(urlparse(page.url).query)!={'hd':[day.replace('-','')],'jcd':['21'],'rno':[str(race)]}: raise ValueError('beforeinfo date/race mismatch')
    page.locator('a[href*="toban="]').first.wait_for(state='attached',timeout=12000)
    rows=page.locator('table tbody').evaluate_all('''bs=>bs.filter(b=>b.querySelector('a[href*="toban="]')).map(b=>({reg:(b.querySelector('a[href*="toban="]').href.match(/toban=(\\d{4})/)||[])[1],head:b.closest('table').querySelector('thead')?.textContent||'',cells:Array.from(b.querySelectorAll('td')).map(c=>c.textContent.trim())}))''')
    marks=propeller_marks(rows,entry)
    field(d,'stabilizer','安定板使用' in compact(page.locator('body').text_content()),url,phase,detail='全国公式の直前情報に「安定板使用」の表示があるか')
    # 展示タイム欄が空なら展示前。空欄を「交換なし」と決めつけない。
    if any(marks[k]['exhibition'] for k in LANES): field(d,'new_propeller',{k:v['mark']=='新' for k,v in marks.items()},url,phase)
    else: field(d,'new_propeller',None,url,phase,'展示前のため未確定','missing')

def propeller_marks(rows,entry):
    regs={e['registration']:k for k,e in entry.items()};out={}
    for r in rows:
        if r['reg'] in regs and 'プロペラ' in compact(r['head']) and len(r['cells'])>7:
            out[regs[r['reg']]]={'exhibition':clean(r['cells'][4]),'mark':clean(r['cells'][6])}
    if set(out)!=LANES or any(v['mark'] not in ('','新') for v in out.values()): raise ValueError('beforeinfo propeller layout mismatch')
    return out

def merge(old,new,phase):
    for key,v in new.items():
        existing=old.get(key,{})
        # Never erase successfully collected values or morning snapshots with a later failure.
        # レース前に取れた値は、レース後の値で上書きしない。前日の先取りは当日朝の値でだけ更新できる。
        if key in FREEZE and existing.get('value') is not None and (existing.get('phase')=='morning' or (existing.get('phase')=='prefetch' and phase not in EARLY_PHASES)): continue
        if existing.get('status') in ('verified','derived') and v['status'] in ('missing','partial','local_only'): continue
        if phase=='morning' or v['status'] not in ('missing','partial') or existing.get('value') is None:
            old[key]=v
        elif existing.get('status')!='verified' and v.get('value') is not None: old[key]=v
    return old

def sync_pit_report(fields):
    # User-confirmed Ashiya equivalence. Retain the legacy field as an alias, not a second independent source.
    comment=fields.get('comments')
    if comment is None:
        fields.pop('pit_report',None)
        return
    alias=comment.copy()
    alias['alias_of']='comments'
    alias['detail']='芦屋では選手コメントをピットレポートとして扱う（ユーザー指定。同一情報は欠損率の分母に重複計上しない）'
    if alias['status']=='verified': alias['status']='derived'
    fields['pit_report']=alias

def meeting_status(page, day):
    url=NATIONAL+'index?'+urlencode({'hd':day.replace('-','')})
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    expected=f'{int(day[5:7])}月{int(day[8:10])}日のレース情報'
    if not page.get_by_text(expected,exact=True).count(): return 'unknown'
    links=page.locator('a[href*="/race/racelist"]').evaluate_all('xs=>xs.map(x=>x.href)')
    dates=[parse_qs(urlparse(x).query) for x in links]
    venues={q['jcd'][0] for q in dates if q.get('hd')==[day.replace('-','')] and q.get('jcd')}
    return 'held' if '21' in venues else ('not_held' if venues else 'unknown')

def results_with_weather(day):
    """競走成績を1回だけ取り、風と波も一緒に保存する。"""
    text=stats.download('K',day)
    try: wind.add(text,day)
    except Exception as e: print('風と波の保存失敗:',day,str(e)[:100])
    return text

def set_wind(f, table, phase):
    if not table: failure(f,WIND,stats.OD2,phase,'風と波の記録がない');return
    field(f,'venue_wind_stats',table,stats.OD2,phase,detail='公式競走成績から自作集計。対象日より前の過去365日。風と波は各レースの公式記録',status='derived')
    w=f.get('exhibition_weather') or {}
    if not w.get('value'): failure(f,['wind_match'],stats.OD2,phase,'展示前のため未確定');return
    try: field(f,'wind_match',wind.match(table,w['value']),stats.OD2,phase,detail='展示時の風(レース中の風ではない)に合う過去の傾向。course1_range は1コース1着率の95%区間',status='derived')
    except (ValueError,KeyError) as e:
        f.pop('wind_match',None);failure(f,['wind_match'],stats.OD2,phase,e)

def set_scratched(f, phase):
    source=(f.get('odds') or {}).get('source') or ''
    try: boats,why=scratch.find(f)
    except ValueError as e:
        if (f.get('scratched') or {}).get('value') is None: f.pop('scratched',None);failure(f,['scratched'],source,phase,e)
        return
    field(f,'scratched',boats,source,phase,detail=f'根拠: {why}。空なら欠場なし',status='derived')

DAYS='''()=>{const t=e=>e.textContent.normalize('NFKC').replace(/\\s+/g,'');let m=0,o=[];
  for(const e of document.querySelectorAll('dt,dd')){const x=t(e),h=e.tagName==='DT'&&x.match(/^(\\d{1,2})\\/?$/),v=x.match(/^(\\d{1,2})[日月火水木金土祝]/);
    if(h)m=+h[1];else if(v&&m)o.push([m,+v[1]]);else if(o.length)break}
  return o}'''

def meeting_days(pairs, day):
    """開催日程の帯 [[月,日],…] -> 日付の一覧。年は対象日に近いほうを選ぶ"""
    t=datetime.strptime(day,'%Y-%m-%d');out=[]
    for m,d in pairs: out.append(min((datetime(y,m,d) for y in (t.year-1,t.year,t.year+1) if not (m==2 and d==29 and y%4)),key=lambda x:abs(x-t)).date().isoformat())
    if day not in out or out!=sorted(set(out)): raise ValueError(f'開催日程が読めない {pairs}')
    return out

def ranking(page):
    page.goto(source_url(RANKING),wait_until='domcontentloaded',timeout=30000);out={}
    page.locator('table').first.wait_for(state='attached',timeout=12000)
    rows=page.locator('table').evaluate_all('''ts=>{const t=ts.find(t=>/得点率/.test(t.textContent)&&/減点/.test(t.textContent)&&/出走/.test(t.textContent));return t?[...t.querySelectorAll('tr')].map(r=>[...r.cells].map(c=>c.textContent.normalize('NFKC').trim())):[]}''')
    for r in rows:
        m=re.search(r'(?<!\d)(\d{4})(?!\d)',compact(r[1])) if len(r)>=6 else None
        m=m or (re.search(r'(\d{4})$|[AB][12](\d{4})',compact(r[1])) if len(r)>=6 else None)
        if m: out[next(x for x in m.groups() if x)]={'rate':number(r[2],-20,20),'rank':number(r[0],1,99)}
    if len(out)<18: raise ValueError('得点率ランキングが読めない')
    return out

def pre_inspection_rows(rows, pairs, day):
    """モーター抽選結果・前検タイムランキングの行 -> {登録番号: 値}。表示中の開催期間に対象日がない表は使わない。"""
    meeting_days(pairs,day)
    out={}
    for r in rows:
        if len(r)!=7: continue
        m=re.match(r'(\d{4})\s*/\s*([AB][12])\s+(.+)',clean(r[1]))
        if not m: continue
        out[m[1]]={'rank':number(r[0],1,100),'name':clean(m[3]),'motor_no':number(r[2],1,999),'motor_2rate':number(compact(r[3]).rstrip('%'),0,100),'boat_no':number(r[4],1,999),'boat_2rate':number(compact(r[5]).rstrip('%'),0,100),'time':number(r[6],5,9)}
    if len(out)<18: raise ValueError('前検タイムが読めない')
    return out

def pre_inspection(page, day):
    page.goto(source_url('raceinfo-timerank'),wait_until='domcontentloaded',timeout=30000)
    page.locator('table').first.wait_for(state='attached',timeout=12000)
    rows=page.locator('table').evaluate_all('''ts=>{const t=ts.find(t=>/前検/.test(t.textContent)&&/順位/.test(t.textContent));return t?[...t.querySelectorAll('tr')].map(r=>[...r.cells].map(c=>c.textContent.normalize('NFKC').replace(/\\s+/g,' ').trim())):[]}''')
    return pre_inspection_rows(rows,page.evaluate(DAYS),day)

def pre_for_entry(pre, entry, motors, pre_error=''):
    """前検表を出走表に突き合わせる。登録番号・選手名・モーター番号が合わない値は使わない。"""
    if not pre: raise ValueError(pre_error or '前検タイム未取得')
    out={}
    for k,e in entry.items():
        v=pre.get(e['registration'])
        if not v: raise ValueError('対象選手が前検表にいない')
        if compact(v['name'])!=compact(e['name']): raise ValueError('前検表の選手名が出走表と違う')
        no=(motors.get(k) or {}).get('no')
        if no is not None and v['motor_no']!=no: raise ValueError('前検表のモーター番号が出走表と違う')
        out[k]=v
    return out

def set_unavailable(f, phase):
    """公式に欄がない項目を、missingのまま理由つきで記録する。値があるときは消さない。"""
    for name,(page_name,why) in UNAVAILABLE.items():
        if (f.get(name) or {}).get('value') is None:
            f.pop(name,None);failure(f,[name],source_url(page_name),phase,why)

def set_battle(doc, race, points, days, phase):
    """勝負駆け。レースより前に集めた得点率だけを使い、レース後は計算しない。"""
    f=doc['races'][str(race)]['fields'];val=lambda x,n:(x['fields'].get(n) or {}).get('value');url=source_url(RANKING)
    if phase not in EARLY_PHASES+('live',) or (f.get('result') or {}).get('value'):
        if not (f.get('qualification_battle') or {}).get('value'): f.pop('qualification_battle',None);failure(f,['qualification_battle'],url,phase,'レース前に集めていないため計算しない')
        return
    try:
        if not val(doc['races'][str(race)],'qualification_scenarios'): raise ValueError('予選ではない、または得点率早見がない')
        if not points or not days: raise ValueError('得点率ランキングまたは開催日程が未取得')
        got={int(n):x for n,x in doc['races'].items() if val(x,'entry')}
        if len(got)!=12: raise ValueError('当日の全レースの出走表がそろっていない')
        plans={n:v for n,x in got.items() if (v:=val(x,'qualification_scenarios'))};rates={n:val(got[n],'score_rate') for n in plans}
        entries={n:{k:e['registration'] for k,e in val(got[n],'entry').items()} for n in plans}
        out=scoring.battle(race,entries,rates,plans,points,days.index(doc['date'])==len(days)-3,phase in EARLY_PHASES)
    except Exception as e: f.pop('qualification_battle',None);failure(f,['qualification_battle'],url,phase,e);return
    field(f,'qualification_battle',out,url,phase,detail='公式の早見・得点表・得点率ランキングから計算。18位を準優の線とみなす。線は他の選手の結果で動く',status='derived')

def set_recent(f, history, days, phase):
    names=['recent_national','recent_local'];entry=(f.get('entry') or {}).get('value')
    if all((f.get(n) or {}).get('status')=='derived' for n in names): return
    try:
        if not entry or not history or not days: raise ValueError('出走表・競走成績・開催日程のどれかが未取得')
        a,b=recent.fields(history,entry,days[0])
    except Exception as e:
        for n in names: f.pop(n,None)
        failure(f,names,stats.OD2,phase,e);return
    note='公式競走成績から自作集計。今節より前、記録のある約1年分。失は転覆・落水・妨害など'
    field(f,'recent_national',a,stats.OD2,phase,detail='全国の過去3節。'+note,status='derived');field(f,'recent_local',b,stats.OD2,phase,detail='芦屋の過去3節。'+note,status='derived')

def main():
    from playwright.sync_api import sync_playwright
    p=argparse.ArgumentParser();p.add_argument('--date',default=datetime.now(JST).date().isoformat());p.add_argument('--phase',choices=['prefetch','morning','archive','night','live'],default='live');p.add_argument('--race',type=int,choices=range(1,13));a=p.parse_args()
    datetime.strptime(a.date,'%Y-%m-%d'); path=Path('data')/(a.date+'.json'); path.parent.mkdir(exist_ok=True)
    doc=json.loads(path.read_text()) if path.exists() else {'schema':1,'venue':'芦屋','venue_code':'21','date':a.date,'races':{},'not_applicable':{'tide':'プール水面のため潮位なし'}}
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True, **({'channel':'chrome'} if shutil.which('google-chrome') else {})); context=browser.new_context(viewport={'width':390,'height':844},locale='ja-JP',timezone_id='Asia/Tokyo');page=context.new_page();other=context.new_page()
        local_ready=False;url=source_url('yosou-yosou');days=[]
        try: status=meeting_status(other,a.date)
        except Exception: status='unknown'
        doc['meeting_status']=status
        if status=='not_held' and not doc['races']:
            doc['updated_at']=now();path.write_text(json.dumps(doc,ensure_ascii=False,indent=2));print('非開催日: 欠損率の対象外');browser.close();return
        if a.phase!='night':
            try:
                page.goto(url,wait_until='domcontentloaded',timeout=30000)
                page.locator('a.tab_race[data-day]').first.wait_for(state='attached',timeout=20000)
                local_ready=page.locator(f'a.tab_race[data-day="{a.date.replace("-","")}"]').count()==12
                if local_ready:
                    try: days=meeting_days(page.evaluate(DAYS),a.date)
                    except Exception as e: print('開催日程:',str(e)[:160],page.evaluate("()=>[...document.querySelectorAll('dt,dd')].slice(0,14).map(e=>e.tagName+':'+e.textContent.trim().replace(/\\s+/g,' ').slice(0,20))"))
                    # Dismiss the site's informational swipe overlay only if it is visible.
                    ok=page.get_by_text('OK',exact=True)
                    if ok.count() and ok.first.is_visible(): ok.first.click(timeout=2000)
            except Exception as e: print('local init:',str(e)[:200])
        if a.phase=='prefetch' and not local_ready:
            print('先取り: 芦屋公式がまだ翌日分に切り替わっていないため保存しない');browser.close();return
        if days: doc['meeting_days']=days
        else: days=doc.get('meeting_days') or []
        # 追加項目の元データは1回だけ用意する。失敗しても本体の収集は続ける。
        history=[];venue=None;src={'program':None,'fixed':{},'open_api':None}
        try: history=stats.update(datetime.now(JST).date().isoformat(),fetch=results_with_weather);venue=stats.venue_stats(history,a.date)
        except Exception as e: print('統計更新失敗:',str(e)[:200])
        breeze=None
        try: breeze=wind.table(history,wind.load(),a.date)
        except Exception as e: print('風の傾向の計算失敗:',str(e)[:200])
        try: src=extras.load_sources(a.date)
        except Exception as e: print('追加データ取得失敗:',str(e)[:200])
        pre=None;pre_error=''
        if local_ready:
            try: pre=pre_inspection(other,a.date)
            except Exception as e: pre_error=str(e)[:200];print('前検タイムの取得失敗:',pre_error)
        retries_left=2
        for race in ([a.race] if a.race else range(1,13)):
            rec=doc['races'].setdefault(str(race),{'fields':{},'attempts':[]});old=rec['fields'];new={};entry=old.get('entry',{}).get('value')
            if local_ready:
                try: entry=local_early(page,new,a.date,race,a.phase,pre,pre_error)
                except Exception as e: failure(new,EARLY+VENUE_EARLY,url,a.phase,e)
                if entry and retries_left and timed_out(new):
                    try: left=retry_early(page,new,a.date,race,a.phase,pre,pre_error)
                    except Exception as e: left=timed_out(new);print(f'{race}R 取り直し失敗: {str(e)[:180]}')
                    print(f'{race}R 取り直し:','残り '+', '.join(left) if left else '成功')
                    # 公式がまだ載せていないときに全レースで待ち続けないよう、失敗は1回の実行で2レースまで。
                    if left: retries_left-=1
                if entry:
                    try: course_stats(other,new,a.date,race,a.phase,entry)
                    except Exception as e: failure(new,['course_stats'],source_url('raceinfo-racecourse',race=race),a.phase,e)
                if a.phase not in EARLY_PHASES and entry:
                    try: local_later(page,new,a.date,race,a.phase,entry)
                    except Exception as e: failure(new,LATER,url,a.phase,e)
            elif a.phase!='night': failure(new,EARLY+LATER+VENUE_EARLY+VENUE_LATER,url,a.phase,'local current day differs or source unavailable; no substitution')
            if a.phase not in EARLY_PHASES and entry:
                try: national_odds(other,new,a.date,race,a.phase,entry)
                except Exception as e: failure(new,['odds'],national_url('odds3t',a.date,race),a.phase,e)
                try: before_info(other,new,a.date,race,a.phase,entry)
                except Exception as e: failure(new,['stabilizer','new_propeller'],national_url('beforeinfo',a.date,race),a.phase,e)
                try:
                    for k in ('result','payout'):
                        if k not in new and k in old: new[k]=old[k].copy()
                    national_check(other,new,a.date,race,a.phase,entry)
                except Exception as e: print(f'{race}R result crosscheck: {str(e)[:180]}')
            rec['fields']=merge(old,new,a.phase);sync_pit_report(rec['fields'])
            # 締切前のオッズは、確定オッズで消えないよう別に残す。
            if (new.get('odds',{}).get('value') or {}).get('type')=='snapshot': rec['fields']['odds_before']=new['odds'].copy()
            try:
                if a.phase not in EARLY_PHASES:
                    filled=extras.backup_exhibition(rec['fields'],src,race,a.phase,field,st)
                    if filled: print(f'{race}R Open APIで補完:',', '.join(filled))
            except Exception as e: print(f'{race}R 展示の予備: {str(e)[:180]}')
            try: extras.apply(rec['fields'],race,a.phase,src,venue,history,a.date,field)
            except Exception as e: print(f'{race}R 追加項目: {str(e)[:180]}')
            set_wind(rec['fields'],breeze,a.phase);set_scratched(rec['fields'],a.phase);set_recent(rec['fields'],history,days,a.phase);form.apply(rec['fields'],history,a.date,'21',a.phase,field,failure);set_unavailable(rec['fields'],a.phase)
            tips.collect(other,rec['fields'],a.date,race,a.phase,field,failure,EARLY_PHASES)
            rec['attempts'].append({'at':now(),'phase':a.phase,'statuses':{k:v['status'] for k,v in new.items()}})
            rec['missing']=[k for k in ALL if rec['fields'].get(k,{}).get('status') not in ('verified','derived','backup')]
            rec['missing_rate']=round(len(rec['missing'])/len(ALL),4)
            print(f'{race}R: {len(ALL)-len(rec["missing"])}/{len(ALL)} verified; missing/partial: {", ".join(rec["missing"])}')
            doc['updated_at']=now();tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2));tmp.replace(path)
            time.sleep(.6)
        points=None
        if a.phase in EARLY_PHASES+('live',) and local_ready:
            try: points=ranking(other)
            except Exception as e: print('得点率ランキングの取得失敗:',str(e)[:120])
        for race in ([a.race] if a.race else range(1,13)):
            rec=doc['races'][str(race)];set_battle(doc,race,points,days,a.phase)
            rec['missing']=[k for k in ALL if rec['fields'].get(k,{}).get('status') not in ('verified','derived','backup')];rec['missing_rate']=round(len(rec['missing'])/len(ALL),4)
            print(f'{race}R 追加分:',{k:(rec['fields'].get(k) or {}).get('status','missing') for k in ADDED+VENUE_EARLY+VENUE_LATER})
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2));tmp.replace(path)
        browser.close()
    if not any(r.get('fields',{}).get('entry',{}).get('value') for r in doc['races'].values()):
        print('No verified roster; do not use this day for predictions.')
    print(path)

if __name__=='__main__': main()
