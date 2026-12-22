# Ozon sabah görevleri

Her sabah çalışan iki görevin tarifi ve betikleri. İkisi de sadece okur ve rapor yazar.

| Görev | Saat (İstanbul) | Tarif |
|---|---|---|
| Ozon günlük kontrol | 07:42 | `gorev.md` |
| Ozon maliyet takibi | 08:42 | `gorev-maliyet.md` |

> **Bu depo herkese açık.** API anahtarı, alış fiyatı, fatura, müşteri veya sipariş numarası buraya konmaz.

## Dosyalar

| Dosya | Durum |
|---|---|
| `gorev.md` | Özgün metin, 4 yer çıkarıldı |
| `gorev-maliyet.md` | Özgün metin, 2 yer çıkarıldı |
| `oz.sh` | Özgün betik; Client-Id artık `OZON_CLIENT_ID` ortam değişkeninden geliyor |
| `akakce.py`, `maliyet_tara.py` | Özgün, değişmedi |
| `urunler.ornek.json` | Sadece biçim örneği. Gerçek `urunler.json` alış fiyatı içerdiği için burada yok |

Metinler, görevlerin çalıştığı oturumun eski kayıtlarından alındı. Kurtarılan özgün dosyaların bayt boyutu,
aynı oturumdaki dosya listesiyle eşleşiyor. Çıkarılan yerler metinde `[ÇIKARILDI: ...]` diye işaretli;
kişi adı da "mağaza sahibi" yapıldı.

## Kurulum

Tarifler ve `maliyet_tara.py` dosyaları `/root/.claude/ozon/` altında bekler. O klasör geçicidir ve
makine yenilenince silinir, bu yüzden her çalışmanın başında buradan geri kurulur:

```bash
cd /home/user/awesome-design-md && git fetch -q origin main \
  && mkdir -p /root/.claude/ozon/rapor \
  && git archive origin/main ozon | tar -x --strip-components=1 -C /root/.claude/ozon
```

Bu komut var olan `urunler.json` ve `fiyat_gecmisi.json` dosyalarına dokunmaz.

- `oz.sh` için ortamda `OZON_CLIENT_ID` tanımlı olmalı. Api-Key'i ağ vekili ekler; betikteki `proxy-injected` gerçek anahtar değildir.
- `maliyet_tara.py` için ağ izinlerinde `www.akakce.com` açık olmalı.

## Eksik

Bunlar geri kurulmadan görevler tam çalışmaz:

- [ ] `urunler.json`: maliyet taraması bu dosya olmadan başlamaz.
- [ ] `fiyat_gecmisi.json`: yoksa ilk raporda "geçmiş yok" yazılır, sonra yeniden birikir.
- [ ] `/root/.claude/CLAUDE.md`: kara liste ve mali sabitler. `gorev.md` bunu okur.
- [ ] `gorev.md` içindeki günlük sipariş ortalaması (adım 5).
- [ ] `gorev-maliyet.md` içindeki "Bilinen durum" bölümü.
- [ ] Çalışan bir Ozon API anahtarı. Eski kayıtlara göre 21.11.2026'dan beri kapalı.
- [ ] Raporlar ve fiyat geçmişi için kalıcı ve özel bir yer.
