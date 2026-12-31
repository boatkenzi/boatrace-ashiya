import base64,gzip,re,sys,time
from playwright.sync_api import sync_playwright
B='https://www.boatrace-karatsu.jp/sp/index.php?page='
P={}
for t in ['yosou-motorsoukatsu', 'yosou-nouryoku', 'yosou-tokuhayami', 'yosou-touchi', 'yosou-zenjitsuyosou', 'yosou-zenkoku']:
    k=t.split('-')[1];P[k]=t+'&nthday=20261231&race=12';P['n_'+k]=t+'&nthday=20270101&race=1'
for t in ('syussou','comment','waku10','result'): P['q_'+t]=f'yosou-{t}&nthday=20261229&race=9'
P['q_sttenji']='yosou-sttenji&nthday=20261229&race=9'
with sync_playwright() as pw:
    b=pw.chromium.launch(channel='chrome');pg=b.new_context(viewport={'width':390,'height':844},locale='ja-JP',timezone_id='Asia/Tokyo').new_page()
    for n,u in P.items():
        try:
            pg.goto(B+u,wait_until='load',timeout=30000);pg.wait_for_timeout(1200)
            h=pg.content();h=re.sub(r'<(script|style|svg|noscript|iframe)\b.*?</\1>','',h,flags=re.S);h=re.sub(r'<(header|footer)\b.*?</\1>','',h,flags=re.S);h=re.sub(r'[ \t]+',' ',h)
            z=base64.b64encode(gzip.compress(h.encode())).decode()
            for i in range(0,len(z),8000): print('@@',n,i//8000,z[i:i+8000])
        except Exception as e: print('@!',n,str(e)[:100])
        time.sleep(1)
