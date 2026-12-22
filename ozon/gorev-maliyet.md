# GÖREV: Günlük alış maliyeti takibi

## AMAÇ
Mağazada satılan ve satılması düşünülen ürünlerin Türkiye piyasasındaki EN UCUZ
alış fiyatını her gün ölç; bizim alış fiyatımızdan ucuza bulunan ürünleri
ve ciddi fiyat düşüşlerini sabah raporunda bildir.

## GİRDİ
- /root/.claude/ozon/urunler.json  → takip listesi (arama terimi, eşleşme kuralı)
- /root/.claude/ozon/maliyetler.json → bizim alış fiyatlarımız (ÖZEL, git'e girmez; yoksa maliyet "veri yok")
- /root/.claude/ozon/akakce.py     → Akakçe ayrıştırıcı
- /root/.claude/ozon/maliyet_tara.py → tarama betiği
- /root/.claude/ozon/fiyat_gecmisi.json → günlük geçmiş (otomatik birikir)

## YAPILACAKLAR
1. `cd /root/.claude/ozon && python3 -I maliyet_tara.py` çalıştır (yaklaşık 2 dakika sürer).
2. Sonucu fiyat_gecmisi.json'daki ÖNCEKİ günle karşılaştır.
3. Raporda şu üç listeyi ayrı ayrı ver:
   A) PAHALIYA ALIYORUZ: piyasa fiyatı < bizim maliyetimiz. Fark TL ve % olarak.
   B) FİYAT DÜŞTÜ: piyasa fiyatı önceki güne göre %5+ düşmüş ürünler.
   C) EŞLEŞME SORUNU: "hata" dönen veya dogrulandi=false olan ürünler.
4. A listesindeki her ürün için yıllık etkiyi hesapla: fark × son 30 günün satış adedi.
5. Satış adedi için Ozon API'sini kullan (bash /root/.claude/ozon/oz.sh POST /v4/posting/fbs/list, iptaller hariç).
   API çalışmıyorsa yıllık etkiye "veri yok" yaz, taramanın kalanına devam et.

## ÇIKTI BİÇİMİ
Her satırda: kart kodu | bizim maliyet | piyasa en ucuz | fark | satıcı sayısı | akakçe linki
Rapor /root/.claude/ozon/rapor/maliyet-YYYY-AA-GG.md dosyasına da yazılır.

## YASAKLAR
- Alış fiyatlarını veya raporu GitHub'a gönderme; depo herkese açık.
- SİPARİŞ VERME, hiçbir siteye kayıt olma, forma bir şey yazma. Sadece fiyat OKU.
- dogrulandi=false olan ürünü kesin bilgi gibi sunma; "eşleşme teyit edilmedi" yaz.
- Maliyeti null olan ürün için "pahalıya alıyoruz" deme, sadece piyasa fiyatını yaz.
- Ozon'da fiyat/stok/kart DEĞİŞTİRME.
- Akakçe dışında bir siteyi denemeden ekleme (cimri ve epey 403 veriyor, botu engelliyor).

## KABUL ÖLÇÜTÜ (evet/hayır)
- [ ] Takip listesindeki her ürün için ya fiyat ya da açık bir hata satırı var
- [ ] Her fiyatın yanında satıcı sayısı ve akakçe linki var
- [ ] dogrulandi=false olan her satır "teyit edilmedi" diye işaretli
- [ ] A listesindeki her üründe fark hem TL hem % olarak yazılı
- [ ] Önceki günle karşılaştırma yapıldı (ilk çalıştırmada "geçmiş yok" yazılır)
- [ ] Hiçbir sipariş verilmedi, hiçbir Ozon kaydı değiştirilmedi

## TAKILIRSAN
- "sayfa alinamadi" hatası: Türkçe karakter URL kodlaması bozulmuş olabilir,
  akakce.py içindeki quote() çağrısını kontrol et. 5 sn bekleyip 3 kez dene.
- Akakçe 403 vermeye başlarsa: raporun üstüne "AKAKÇE ENGELLEDİ" yaz ve dur,
  başka siteye geçmeye çalışma.
- Tahminle fiyat uydurma. Veri yoksa "veri yok" yaz.
