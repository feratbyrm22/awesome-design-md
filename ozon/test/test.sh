#!/usr/bin/env bash
# Sahte curl ile testler. Ağa çıkmaz, gerçek anahtar kullanmaz.
set -u
kok="$(cd "$(dirname "$0")/.." && pwd)"
t="$(mktemp -d)"; trap 'rm -rf "$t"' EXIT
mkdir "$t/bin" "$t/ozon"
cp "$kok"/{oz.sh,akakce.py,maliyet_tara.py} "$t/ozon/"
cat > "$t/bin/curl" <<'S'
#!/usr/bin/env bash
echo x >> "$SAHTE/sayac"
printf '%s\n' "$@" > "$SAHTE/argumanlar"
for a in "$@"; do case "$a" in @/*) cat "${a#@}" > "$SAHTE/basliklar" ;; esac; done
n=$(wc -l < "$SAHTE/sayac")
f="$SAHTE/yanit.$n"; [ -f "$f" ] || f="$SAHTE/yanit"
cat "$f"
S
chmod +x "$t/bin/curl"
export PATH="$t/bin:$PATH" SAHTE="$t" OZON_BEKLEME_SN=0
unset OZON_API_KEY OZON_CLIENT_ID
hatali=0
bekle() { if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "KALDI $1: beklenen [$2], gelen [$3]"; hatali=1; fi; }
icerir() { case "$3" in *"$2"*) echo "ok    $1";; *) echo "KALDI $1: [$2] yok: $3"; hatali=1;; esac; }
sifirla() { rm -f "$t"/sayac "$t"/yanit* "$t"/basliklar; }
cagri() { cikti="$(bash "$t/ozon/oz.sh" "$@" 2>"$t/err")"; kod=$?; err="$(cat "$t/err")"; }
istek() { [ -f "$t/sayac" ] && wc -l < "$t/sayac" | tr -d ' ' || echo 0; }
L=/v4/posting/fbs/list

sifirla; cagri POST $L '{}'
bekle "anahtar yok: çıkış 3" 3 $kod; icerir "anahtar yok: açık mesaj" "OZON_API_KEY tanımlı değil" "$err"; bekle "anahtar yok: istek gitmez" 0 "$(istek)"

export OZON_API_KEY=sahte-anahtar; sifirla; cagri POST $L '{}'
bekle "mağaza numarası yok: çıkış 3" 3 $kod; icerir "mağaza numarası yok: mesaj" "OZON_CLIENT_ID tanımlı değil" "$err"

export OZON_CLIENT_ID=111; sifirla; printf '{"postings":[]}\n200' > "$t/yanit"; cagri POST $L '{"limit":5}'
bekle "başarılı: çıkış 0" 0 $kod; bekle "başarılı: gövde aynen" '{"postings":[]}' "$cikti"
bekle "başlıklar gider" $'Client-Id: 111\nApi-Key: sahte-anahtar' "$(cat "$t/basliklar")"
bekle "anahtar komut satırında yok" 0 "$(grep -c sahte-anahtar "$t/argumanlar")"
bekle "istek gövdesi" 1 "$(grep -cxF '{"limit":5}' "$t/argumanlar")"

for y in /v1/product/import/prices /v2/products/stocks /v2/posting/fbs/cancel /v4/posting/fbs/ship /v1/chat/send/message "$L/../../../x"; do
  sifirla; cagri POST "$y" '{}'; bekle "yazan uç reddedilir: $y" "4 0" "$kod $(istek)"; done
cagri GET $L; bekle "GET reddedilir" 2 $kod

sifirla; printf '{"code":7,"message":"Api-key is deactivated"}\n403' > "$t/yanit"; cagri POST $L '{}'
bekle "kapalı anahtar: çıkış 5, tek deneme" "5 1" "$kod $(istek)"; icerir "kapalı anahtar: mesaj" "yeni anahtar" "$err"; bekle "kapalı anahtar: stdout boş" "" "$cikti"

sifirla; printf 'upstream request failed\n503' > "$t/yanit.1"; printf '{"code":8}\n429' > "$t/yanit.2"; printf '{"ok":1}\n200' > "$t/yanit"
cagri POST $L '{}'; bekle "geçici hatada tekrar dener" '0 3 {"ok":1}' "$kod $(istek) $cikti"
sifirla; printf 'upstream request failed\n503' > "$t/yanit"; cagri POST $L '{}'; bekle "7 denemeden sonra durur" "7 7" "$kod $(istek)"
sifirla; printf '404 page not found\n404' > "$t/yanit"; cagri POST /v2/warehouse/list '{}'; bekle "404 başarı sayılmaz" "6 1" "$kod $(istek)"

unset OZON_API_KEY OZON_CLIENT_ID; printf 'OZON_CLIENT_ID=222\nOZON_API_KEY=dosyadan\n' > "$t/ozon/ozel.env"
sifirla; printf '{}\n200' > "$t/yanit"; cagri POST $L; bekle "ozel.env okunur" $'0 Client-Id: 222\nApi-Key: dosyadan' "$kod $(cat "$t/basliklar")"

# Maliyet taraması: sahte Akakçe sayfası, beklemesiz
printf '{"_aciklama":"x","A":{"arama":"a","eslesme":"Urun A","hatali":["Set"],"dogrulandi":true},"B":{"arama":"b","eslesme":"Yok","dogrulandi":false}}' > "$t/ozon/urunler.json"
echo '{"A":50.5}' > "$t/ozon/maliyetler.json"
python3 -I - "$t/yanit" <<'P'
import html,json,sys
p=lambda ad,f:[0,{"name":[0,ad],"price":[0,f],"countOfPrices":[0,3],"url":[0,"/x.html"]}]
d={"searchData":[0,{"productList":[0,{"products":[1,[p("Urun A",40),p("Urun A Set",10),p("Urun A",45)]]}]}]}
open(sys.argv[1],"w").write('<x component-export="SearchWrapper" props="%s" >'%html.escape(json.dumps(d))+" "*21000)
P
rm -f "$t/sayac"; sed -i 's/time.sleep(5)/time.sleep(0)/g' "$t/ozon/maliyet_tara.py"
(cd / && python3 -I "$t/ozon/maliyet_tara.py" > "$t/tara.json"); bekle "tarama çalışır" 0 $?
bekle "en ucuz doğru ürün ve maliyet" "40 50.5 eslesme yok" "$(python3 -I -c '
import json,sys; s=json.load(open(sys.argv[1]))["sonuc"]; print(s["A"]["piyasa_tl"],s["A"]["maliyet_tl"],s["B"]["hata"])' "$t/tara.json")"
rm "$t/ozon/maliyetler.json"; m="$(python3 -I "$t/ozon/maliyet_tara.py" 2>&1 >"$t/tara.json")"; icerir "maliyet dosyası yoksa uyarır" "maliyetler.json yok" "$m"
bekle "maliyet uydurulmaz" 1 "$(grep -c '"maliyet_tl": null' "$t/tara.json")"

[ $hatali = 0 ] && echo "TÜM TESTLER GEÇTİ" || { echo "TEST KALDI"; exit 1; }
