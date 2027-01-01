"""選手の過去3節。公式サイトに表示がないため、全国24場の公式競走成績(stats/history)から自作する。"""
from datetime import date, timedelta

VENUES={f'{i:02}':n for i,n in enumerate('桐生 戸田 江戸川 平和島 多摩川 浜名湖 蒲郡 常滑 津 三国 びわこ 住之江 尼崎 鳴門 丸亀 児島 宮島 徳山 下関 若松 芦屋 福岡 唐津 大村'.split(),1)}
MARK={'K':'欠','S':'失'}  # Sは転覆・落水・妨害など。F・Lはそのまま
GAP=3  # 同じ場で、この日数以内に続けて走っていれば同じ節とみなす

def sessions(rows, regs, start):
    """start(今節の初日)より前の節を新しい順に返す -> {登録番号: [{venue, code, period, results}]}"""
    runs={g:[] for g in regs}
    for r in rows:
        if r[0]>=start: continue
        for c,x in enumerate(r[4:10],1):
            g,_,rest=x.partition(':')
            if g in runs: runs[g].append((r[0],int(r[2]),r[1],MARK.get(f:=rest.split(':')[0],f)))
    out={};edge=set();first=date.fromisoformat(min((r[0] for r in rows),default=start))  # 記録の始まりにかかる節は途中からなので捨てる
    for g,v in runs.items():
        s=[]
        for d,n,code,f in sorted(v):
            if (date.fromisoformat(d)-first).days<=GAP and not s: edge.add(g)
            if s and s[-1]['code']==code and (date.fromisoformat(d)-date.fromisoformat(s[-1]['last'])).days<=GAP: s[-1]['last']=d;s[-1]['results']+=f
            else: s.append({'code':code,'first':d,'last':d,'results':f})
        if g in edge: s=s[1:]
        out[g]=[{'venue':VENUES[x['code']],'code':x['code'],'period':x['first']+'~'+x['last'],'results':x['results']} for x in reversed(s)]
    return out

def fields(rows, entry, start, code='21', n=3):
    s=sessions(rows,{e['registration'] for e in entry.values()},start);pick=lambda v:[{k:y for k,y in x.items() if k!='code'} for x in v[:n]]
    return ({k:pick(s[e['registration']]) for k,e in entry.items()},{k:pick([x for x in s[e['registration']] if x['code']==code]) for k,e in entry.items()})
