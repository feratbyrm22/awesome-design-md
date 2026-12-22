"""Akakce arama sonuclarindan gercek fiyat cikarir. Kullanim: python3 -I akakce.py "arama terimi" """
import sys,re,html,json,subprocess,time
from urllib.parse import quote

def unwrap(x):
    # Astro serilestirmesi: [0, deger] / [1, [liste]]
    if isinstance(x,list) and len(x)==2 and isinstance(x[0],int):
        t,v=x
        if t==1 and isinstance(v,list): return [unwrap(i) for i in v]
        return unwrap(v)
    if isinstance(x,dict): return {k:unwrap(v) for k,v in x.items()}
    if isinstance(x,list): return [unwrap(i) for i in x]
    return x

def ara(terim, timeout=30):
    url="https://www.akakce.com/arama/?q="+quote(terim)   # Turkce karakterler icin URL kodlama SART
    UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    for _ in range(3):
        r=subprocess.run(["curl","-sS","-m",str(timeout),"-A",UA,"-H","Accept-Language: tr-TR,tr;q=0.9",url],
                         capture_output=True,text=True)
        if r.returncode==0 and len(r.stdout)>20000: break
        time.sleep(4)
    else:
        return {"hata":"sayfa alinamadi","terim":terim}
    h=r.stdout
    m=re.search(r'component-export="SearchWrapper"[^>]*?props="(.*?)"\s', h, re.S)
    if not m: return {"hata":"veri blogu bulunamadi","terim":terim}
    try:
        data=unwrap(json.loads(html.unescape(m.group(1))))
    except Exception as e:
        return {"hata":f"json cozulemedi: {e}","terim":terim}
    prods=(data.get('searchData') or {}).get('productList',{}).get('products',[]) or []
    out=[]
    for p in prods:
        out.append({"ad":p.get('name'),"en_ucuz_tl":p.get('price'),"birim_tl":p.get('unitPrice'),
                    "birim":p.get('unit'),"satici_sayisi":p.get('countOfPrices'),
                    "marka":p.get('mkName'),
                    "link":"https://www.akakce.com"+(p.get('url') or "")})
    return {"terim":terim,"bulunan":len(out),"urunler":out}

if __name__=="__main__":
    print(json.dumps(ara(" ".join(sys.argv[1:])),ensure_ascii=False,indent=1))
