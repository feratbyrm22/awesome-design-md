# GÖREV: Ozon günlük kontrol (Client-Id: [ÇIKARILDI: OZON_CLIENT_ID ortam değişkeni])

## AMAÇ
Mağaza sahibinin Ozon rFBS mağazasında para kaybettiren veya ceza doğuran durumları
her sabah 5 dakikada okunacak tek bir raporda topla.

## GİRDİ (hepsi Ozon API'sinden canlı, tahmin yok)
- POST /v4/posting/fbs/list  → siparişler (filter.status ÇALIŞMIYOR, istemci tarafında filtrele)
- POST /v3/product/info/list → stok, kart durumu
- POST /v5/product/info/prices → fiyat, min_price, price_indexes (rakip fiyatı)
- POST /v2/finance/realization {year,month} → aylık satış aktı
- Kara liste: /root/.claude/CLAUDE.md içindeki numaralar

## YAPILACAKLAR
1. Son 5 günün siparişlerini çek. posting_number'ın ilk parçasını kara listeyle karşılaştır.
2. BEKLEYEN SİPARİŞLERİ AYRI TARA. Kara listenin 5 günlük penceresini KULLANMA.
   En az 20 günlük pencere çek, awaiting_packaging ve awaiting_deliver olanları
   istemci tarafında süz, shipment_date'e GÖRE SIRALA, en kısa süreliyi EN SIKIŞIK işaretle.
   SEBEP: 13.11.2026'da 5 günlük pencere yüzünden 8 Kasım'da düşen [ÇIKARILDI: gönderi no]
   kaçırıldı; o siparişin son gönderimi O GÜN doluyordu.
   shipment_date UTC'dir: 13:00Z = İstanbul 16:00. Saat dilimini raporda yaz.
3. Satış hızını hesapla: max(Ekim adedi/31, Kasım adedi/geçen gün).
   Satış adetlerinin kaynağını raporda YAZ: Ekim /v2/finance/realization,
   Kasım /v4/posting/fbs/list (iptaller hariç). 7 günden az stoğu olanları listele.
4. price_indexes.color_index == RED olanları say. Hem TOPLAM kırmızı sayısını hem
   "satışı olan" sayısını ayrı yaz ve "satışı olan" filtresinin ne olduğunu belirt.
   En kötü 3'ü indeks değerine göre seç; her birinde fiyat, rakip fiyatı ve hangi
   indeks (ozon_index_data mı external_index_data mı) kullanıldığını yaz.
5. Dünün sipariş sayısını [ÇIKARILDI: günlük ortalama] ortalamasıyla karşılaştır.
6. Yaklaşan vergi/ödeme tarihlerini hatırlat.

## ÇIKTI BİÇİMİ
Başlıklar: Kara liste | Bekleyen sipariş | Stok | Fiyat indeksi | Dün | Ödemeler
Her sayısal iddianın yanında kaynağı olmalı (hangi uç nokta, kaç kayıt).

## YASAKLAR
- Fiyat, stok, kart, sipariş durumu DEĞİŞTİRME. Sadece oku ve raporla.
- İptal, kargo, paketleme işlemi YAPMA. Kara liste eşleşmesinde bile sadece bildir.
- Müşteriye, Ozon'a, kimseye mesaj gönderme.
- Hiçbir rakamı tahmin etme. Veri yoksa "veri yok" yaz.
- Maliyeti CLAUDE.md'de yazmayan ürün için kâr hesabı yapma.
- CLAUDE.md'deki hatalı eski değerleri (%23,3 kesinti, 97 ₽/$) kullanma.

## KABUL ÖLÇÜTÜ (hepsi evet/hayır)
- [ ] Altı başlığın hepsi raporda var
- [ ] Kara liste kontrolü son 5 günün TÜM siparişlerinde yapıldı (sayı yazılı)
- [ ] Her bekleyen siparişte posting_number + ürün + kalan saat var
- [ ] Her stok uyarısında adet ve günlük hız var
- [ ] Kırmızı indeks sayısı ve en kötü 3 kart fiyat+rakip fiyatıyla yazılı
- [ ] Raporda kaynağı olmayan tek bir rakam yok
- [ ] Hiçbir değişiklik yapılmadı

## TAKILIRSAN
Raporun en üstüne "TAKILDIM: [neden]" yaz ve dur. Boşluğu tahminle doldurma.
API 'upstream request failed' veya code 8 verirse 5 sn bekleyip en fazla 7 kez dene.

## KONTROL KAPISI
Rapor bittikten sonra AYRI bir alt-ajan çalıştır (Agent, subagent_type general-purpose).
Görevi sadece kusur bulmak: raporu ve kabul ölçütünü oku, her maddeye geçti/kaldı yaz,
kaynağı olmayan rakamları listele. Raporu DEĞİŞTİRMESİN.
Kaldı varsa en fazla 1 kez düzelt; yine kalırsa raporun üstüne "KONTROLDEN GEÇMEDİ" yaz.
