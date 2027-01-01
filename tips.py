"""芦屋公式の「直前予想」からつながる日刊スポーツのページ。

転載が禁じられているため、記者の文章は保存せず、直前気配の評価と買い目だけを残す。
"""
import re, unicodedata
BASE='https://nikkansports.raceyosou.jp/boatrace/ashiya/sp/'
NAMES=['expert_prediction','pit_condition']

READ='''()=>{const t=e=>e.textContent.normalize('NFKC').replace(/\\s+/g,' ').trim();
 const title=[...document.querySelectorAll('dt')].map(t).find(x=>/^\\d{1,2}R/.test(x))||'';
 const table=[...document.querySelectorAll('table')].find(x=>/直前\\s*気配/.test(x.textContent)&&/選手名/.test(x.textContent));
 const rows=table?[...table.querySelectorAll('tr')].map(r=>({c:[...r.cells].map(t),reg:(r.querySelector('a[href*="toban="]')?.href.match(/toban=(\\d{4})/)||[])[1]||''})):[];
 const h=[...document.querySelectorAll('h3')].find(x=>/直前予想コメント/.test(x.textContent));let tok=[];
 if(h){const box=h.parentElement,leaf=[...box.querySelectorAll('*')].filter(e=>!e.children.length&&/^[1-6]$/.test(t(e)));
  if(leaf.length){let p=leaf[0].parentElement;while(!leaf.every(e=>p.contains(e)))p=p.parentElement;
   const w=document.createTreeWalker(p,NodeFilter.SHOW_TEXT);let n,r=document.createRange();
   while(n=w.nextNode()){const x=n.textContent.normalize('NFKC').replace(/[−–—―ー－]/g,'-').trim();
    if(/^[1-6]$/.test(x)){r.selectNodeContents(n);const b=n.parentElement.getBoundingClientRect();tok.push([x,b.left,b.right,b.top])}
    else if(/^[-=]$/.test(x))tok.push([x,0,0,0])}}}
 return {title,rows,tok}}'''

def picks(tok):
    """「1-34-23456」のような買い目に区切る。区切れないときは例外。"""
    out=[];cur=[['']];last=None
    def close():
        if cur[0][0]: out.append(cur[0][:])
        cur[0]=['']
    for x,l,r,top in tok:
        if x in '-=': cur[0]+=[x,''];last=None;continue
        full=len(cur[0])==5
        if last and full and (l-last[1]>6 or top-last[2]>6 and x<=last[0] or x<=last[0]): close()
        cur[0][-1]+=x;last=(x,r,top)
    close()
    for p in out:
        g=p[::2]
        if len(g) not in (2,3) or any(not a or list(a)!=sorted(set(a)) for a in g): raise ValueError('買い目の区切りが読めない')
    return [''.join(p) for p in out]

def parse(raw, race, entry):
    m=re.match(r'(\d{1,2})R',raw['title'])
    if not m or int(m[1])!=int(race): raise ValueError('更新待ち: 直前予想がまだない')
    grade={}
    for r in raw['rows']:
        if len(r['c'])<4 or r['c'][2] not in entry: continue
        if r['reg']!=entry[r['c'][2]]['registration']: raise ValueError('直前予想の選手が出走表と違う')
        g=r['c'][0];grade[r['c'][2]]=g if re.fullmatch(r'[A-E]|[◎○△▲×]',g) else None
    if set(grade)!=set(entry): raise ValueError('直前気配の6艇がそろわない')
    return grade,picks(raw['tok'])

def collect(page, f, day, race, phase, field, failure, early):
    entry=(f.get('entry') or {}).get('value')
    if phase in early:
        failure(f,NAMES,BASE,phase,'レース直前に出る項目');return
    if phase=='night' or not entry or all((f.get(n) or {}).get('status')=='verified' for n in NAMES): return
    url=f"{BASE}{day.replace('-','')}/{race}"
    for n in NAMES:
        if (f.get(n) or {}).get('value') is None: f.pop(n,None)
    try:
        page.goto(url,wait_until='load',timeout=30000)
        if not re.search(f"/{day.replace('-','')}/{race}/?$",page.url): raise ValueError('更新待ち: 直前予想のページがない')
        raw=page.evaluate(READ);grade,_=parse({**raw,'tok':[]},race,entry)
    except Exception as e: failure(f,NAMES,url,phase,e);return
    field(f,'pit_condition',grade,url,phase,detail='日刊スポーツ記者の直前気配。A が上',status='verified' if all(grade.values()) else 'partial')
    try:
        p=picks(raw['tok'])
        if not p: raise ValueError('更新待ち: 買い目がない')
        field(f,'expert_prediction',{'focus':p},url,phase,detail='日刊スポーツ記者の直前予想の買い目だけ。「34」は3か4。文章は転載できないため url で読む')
    except Exception as e: failure(f,['expert_prediction'],url,phase,f"{e} {''.join(x[0] for x in raw['tok'])}")
