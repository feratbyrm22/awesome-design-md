# Ozon sabah görevleri

İki zamanlanmış görevin tarifi ve betikleri. İkisi de salt okunurdur: fiyat, stok, kart veya sipariş değiştirmez, mesaj göndermez.

| Dosya | İşi |
|---|---|
| `gorev.md` | "Ozon günlük kontrol" tarifi |
| `gorev-maliyet.md` | "Ozon maliyet takibi" tarifi |
| `oz.sh` | Ozon API istemcisi, yalnız okuyan uç noktalar |
| `akakce.py`, `maliyet_tara.py` | Akakçe'den piyasa fiyatı okuma |
| `urunler.json` | Takip edilen ürünler ve eşleşme kuralları |
| `test/test.sh` | Sahte yanıtlı testler: `bash ozon/test/test.sh` |

## Kurulum

Kapsayıcı diski silinebildiği için dosyalar her çalışmada depodan yeniden konur:

```bash
mkdir -p /root/.claude
git -C /home/user/awesome-design-md fetch -q origin main
git -C /home/user/awesome-design-md archive origin/main ozon | tar -x -C /root/.claude
mkdir -p /root/.claude/ozon/rapor
```

## Depoya girmeyen özel dosyalar

Depo herkese açık. Şunlar yalnız `/root/.claude/ozon/` altında durur:

- `ozel.env`: `OZON_CLIENT_ID=…`, `OZON_API_KEY=…`, `OZON_KARA_LISTE=no1,no2`
- `maliyetler.json`: `{"KART-KODU": 123.45}`
- `fiyat_gecmisi.json` ve `rapor/`: görevlerin ürettiği kayıtlar. Disk silinirse kaybolurlar; raporun kalıcı kopyası sohbettedir.
