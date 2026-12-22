"""Akakce'den gunluk alis fiyati taramasi. python3 -I maliyet_tara.py"""
import json,sys,time,datetime,os
BASE=os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,BASE)
from akakce import ara
U=json.load(open(f'{BASE}/urunler.json'))
# Alis fiyatlari ozeldir ve git'e girmez: {"KART-KODU": 123.45}
MAL=f'{BASE}/maliyetler.json'
M=json.load(open(MAL)) if os.path.exists(MAL) else {}
if not M: print('UYARI: maliyetler.json yok veya bos, maliyet_tl null yazilacak',file=sys.stderr)
GEC=f'{BASE}/fiyat_gecmisi.json'
gec=json.load(open(GEC)) if os.path.exists(GEC) else {}
bugun=datetime.date.today().isoformat()
sonuc={}
for k,v in U.items():
    if k.startswith('_'): continue
    r=ara(v['arama'])
    if r.get('hata'):
        sonuc[k]={"hata":r['hata']}; time.sleep(5); continue
    cand=[]
    for p in r['urunler']:
        ad=(p['ad'] or '')
        if v['eslesme'].lower() not in ad.lower(): continue
        if any(h.lower() in ad.lower() for h in v.get('hatali',[])): continue
        cand.append(p)
    if not cand:
        sonuc[k]={"hata":"eslesme yok","sonuc_sayisi":r['bulunan']}
    else:
        b=min(cand,key=lambda p:p['en_ucuz_tl'] or 9e9)
        sonuc[k]={"ad":b['ad'],"piyasa_tl":b['en_ucuz_tl'],"satici":b['satici_sayisi'],
                  "link":b['link'],"maliyet_tl":M.get(k),"dogrulandi":v['dogrulandi'],
                  "aday_sayisi":len(cand)}
    time.sleep(5)
gec[bugun]=sonuc
json.dump(gec,open(GEC,'w'),ensure_ascii=False,indent=1)
print(json.dumps({"tarih":bugun,"sonuc":sonuc},ensure_ascii=False,indent=1))
