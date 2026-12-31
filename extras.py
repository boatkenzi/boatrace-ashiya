"""予想用の追加項目: 場の傾向、選手の決まり手、締切前オッズ、体重・ボート・3連率、6艇内の順位。"""
import json, re, urllib.request
import stats

EXTRA=('venue_course_stats','racer_techniques','extra_rates','field_ranks')
OPTIONAL=('odds_before',)  # 締切前に手動収集したレースだけに入る。欠損率には数えない。
PROGRAM=re.compile(r'^([1-6]) (\d{4})\S*?(\d\d)\D{2}(\d\d)([AB][12])\s*(\d+\.\d\d)\s*(\d+\.\d\d)\s*(\d+\.\d\d)\s*(\d+\.\d\d)\s*(\d+)\s+(\d+\.\d\d)\s*(\d{1,3})\s+(\d+\.\d\d)')

def parse_program(text, code='21'):
    """公式番組表テキスト -> {レース: {艇番: 値}}"""
    m=re.search(code+r'BBGN(.*?)'+code+'BEND',text,re.S);out={};race=None
    for line in (m.group(1).splitlines() if m else []):
        head=re.match(r'^　?\s*([０-９0-9]{1,2})Ｒ',line)
        if head: race=stats.nfkc(head.group(1));out[race]={};continue
        x=PROGRAM.match(re.sub(r'　','',line))
        if x and race:
            g=x.groups();out[race][g[0]]={'registration':g[1],'weight':float(g[3]),'motor_no':int(g[9]),'boat_no':int(g[11]),'boat_2rate':float(g[12])}
    return out

def open_api(day):
    d=day.replace('-','')
    with urllib.request.urlopen(f'{stats.OPEN_API}{d[:4]}/{d}.json',timeout=40) as r: return json.load(r)

def from_open_api(doc, race, code='21'):
    x=doc['programs']['stadiums'][code]['races'][str(race)];prev=((x.get('preview') or {}).get('racers') or {});out={}
    for k,r in x['racers'].items():
        p=prev.get(k) or {}
        out[k]={'registration':str(r['number']),'weight':p.get('weight') or r.get('weight'),'weight_adjustment':p.get('weight_adjustment'),
            'national_3rate':r.get('national_top_3_percent'),'local_3rate':r.get('local_top_3_percent'),'motor_no':r.get('motor_number'),'motor_3rate':r.get('motor_top_3_percent'),
            'boat_no':r.get('boat_number'),'boat_2rate':r.get('boat_top_2_percent'),'boat_3rate':r.get('boat_top_3_percent')}
    return out

def load_sources(day, code='21'):
    """1日につき各1回だけ取得する。取れない出典は None のまま進める。"""
    src={'program':None,'open_api':None}
    try: src['program']=parse_program(stats.download('B',day),code)
    except Exception as e: print('番組表取得失敗',str(e)[:100])
    try: src['open_api']=open_api(day)
    except Exception as e: print('Open API取得失敗',str(e)[:100])
    return src

def extra_rates(src, race, entry):
    """艇番と登録番号が出走表と一致した値だけを返す。"""
    match=lambda v: v and set(v)==set(entry) and all(v[k]['registration']==entry[k]['registration'] for k in entry)
    base=(src['program'] or {}).get(str(race));base=base if match(base) else None
    api=None
    if src['open_api']:
        try: api=from_open_api(src['open_api'],race)
        except (KeyError,TypeError): api=None
        if not match(api): api=None
    if not base and not api: raise ValueError('program roster unavailable or mismatch')
    out={k:{**((base or {}).get(k) or {}),**{a:b for a,b in ((api or {}).get(k) or {}).items() if b is not None}} for k in entry}
    return out,('公式番組表' if base else '')+('+' if base and api else '')+('Open API(非公式)' if api else ''),bool(api)

def rank(values, high):
    """同じ値は同順位。値のない艇は順位を付けない。"""
    v={k:x for k,x in values.items() if isinstance(x,(int,float))}
    return {k:1+sum((y>x) if high else (y<x) for y in v.values()) for k,x in v.items()}

def field_ranks(f):
    val=lambda n:(f.get(n) or {}).get('value') or {}
    spec={'exhibition_time':(val('exhibition_time'),False),'lap_time':(val('lap_time'),False),'turn_time':(val('turn_time'),False),'straight_time':(val('straight_time'),False),
        'national_win':({k:x.get('national_win') for k,x in val('racer_stats').items()},True),'local_win':({k:x.get('local_win') for k,x in val('racer_stats').items()},True),
        'average_st':({k:x.get('average_st') for k,x in val('racer_stats').items()},False),'motor_2rate':({k:x.get('two_rate') for k,x in val('motor_rate').items()},True),
        'boat_2rate':({k:x.get('boat_2rate') for k,x in val('extra_rates').items()},True),'ability':({k:x.get('index') for k,x in val('ability').items()},True)}
    return {n:r for n,(v,h) in spec.items() if (r:=rank(v,h))}

def apply(f, race, phase, src, venue, rows, target, field):
    entry=(f.get('entry') or {}).get('value')
    if venue and venue['races']:
        field(f,'venue_course_stats',venue,stats.OD2,phase,detail='公式競走成績から自作集計。対象日より前の過去365日',status='derived')
    if entry:
        if rows:
            t=stats.racer_stats(rows,target,[x['registration'] for x in entry.values()])
            field(f,'racer_techniques',{k:t[x['registration']] for k,x in entry.items()},stats.OD2,phase,detail='全国24場の公式競走成績から自作集計。進入コース別。対象日より前の過去365日',status='derived')
        try:
            v,detail,full=extra_rates(src,race,entry);old=f.get('extra_rates') or {}
            if full or old.get('status')!='verified': field(f,'extra_rates',v,stats.OPEN_API if full else stats.OD2,phase,detail=detail,status='verified' if full else 'partial')
        except Exception as e:
            if 'extra_rates' not in f: field(f,'extra_rates',None,stats.OD2,phase,str(e)[:200],'missing')
    r=field_ranks(f)
    if r: field(f,'field_ranks',r,'保存済みの各項目',phase,detail='6艇内の順位。同じ値は同順位',status='derived')
    for n in EXTRA:
        if n not in f: field(f,n,None,'',phase,'元データ未取得','missing')
