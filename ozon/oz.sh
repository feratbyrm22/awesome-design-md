#!/usr/bin/env bash
# Ozon Seller API, SALT OKUNUR istemci.
# Kullanım: bash oz.sh POST /uç/nokta '{json}'
#
# Ortam değişkenleri (değerleri bu depoya YAZMA, depo herkese açık):
#   OZON_CLIENT_ID  mağaza numarası
#   OZON_API_KEY    API anahtarı. Anahtar bulut ortamında "network secret" olarak
#                   kayıtlıysa buraya "proxy-injected" yaz; gerçek anahtarı ağ ekler.
# İkisi ortamda yoksa bu betiğin yanındaki ozel.env dosyası okunur (git'e girmez).
#
# Çıkış kodları: 0 tamam | 2 yanlış kullanım | 3 anahtar/numara yok |
#   4 izin verilmeyen uç nokta | 5 anahtar kapalı/geçersiz | 6 Ozon hatası | 7 yanıt alınamadı
set -uo pipefail

dizin="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
hata() { echo "HATA: $2" >&2; exit "$1"; }

[ $# -ge 2 ] || hata 2 "kullanım: bash oz.sh POST /uç/nokta '{json}'"
yontem="$1"; yol="$2"; govde="${3:-}"
[ -n "$govde" ] || govde='{}'
[ "$yontem" = "POST" ] || hata 2 "yalnız POST desteklenir, gelen: $yontem"

# Yalnız okuyan uç noktalar. Fiyat, stok, kart, sipariş, iptal ve mesaj uçları bilerek yok.
case "$yol" in
  /v4/posting/fbs/list|/v3/posting/fbs/get|/v3/posting/fbs/unfulfilled/list) ;;
  /v3/product/list|/v3/product/info/list|/v5/product/info/prices) ;;
  /v2/finance/realization|/v2/warehouse/list) ;;
  *) hata 4 "$yol izin listesinde yok. Bu betik salt okunur; istek gönderilmedi." ;;
esac

if { [ -z "${OZON_API_KEY:-}" ] || [ -z "${OZON_CLIENT_ID:-}" ]; } && [ -f "$dizin/ozel.env" ]; then
  . "$dizin/ozel.env"
fi
[ -n "${OZON_API_KEY:-}" ] || hata 3 "OZON_API_KEY tanımlı değil. Ozon'a istek gönderilmedi."
[ -n "${OZON_CLIENT_ID:-}" ] || hata 3 "OZON_CLIENT_ID tanımlı değil. Ozon'a istek gönderilmedi."

for deneme in 1 2 3 4 5 6 7; do
  # Anahtar komut satırında değil, dosya tanıtıcısından geçer; ps çıktısında görünmez.
  yanit="$(curl -sS -m 60 -X POST "https://api-seller.ozon.ru$yol" \
    -H @<(printf 'Client-Id: %s\nApi-Key: %s\n' "$OZON_CLIENT_ID" "$OZON_API_KEY") \
    -H 'Content-Type: application/json' --data-binary "$govde" -w $'\n%{http_code}')"
  curl_kodu=$?
  http="${yanit##*$'\n'}"
  icerik="${yanit%$'\n'*}"
  kod="$(printf '%s' "$icerik" | python3 -I -c '
import json, sys
try: d = json.load(sys.stdin)
except Exception: d = None
print(d.get("code", "") if isinstance(d, dict) else "json-degil")')"
  gecici=0
  [ "$curl_kodu" -ne 0 ] && gecici=1
  [ "$kod" = "8" ] && gecici=1
  case "$icerik" in 'upstream request failed'*) gecici=1 ;; esac
  if [ "$gecici" = 0 ]; then
    if [ "$kod" = "7" ] || [ "$http" = "401" ] || [ "$http" = "403" ]; then
      printf '%s\n' "$icerik" >&2
      hata 5 "Ozon anahtarı kabul etmedi (HTTP $http). Ozon Seller'da yeni anahtar oluşturulmalı."
    fi
    if [ "$http" != "200" ] || [ "$kod" = "json-degil" ]; then
      printf '%s\n' "$icerik" >&2
      hata 6 "Ozon beklenmeyen yanıt verdi (HTTP $http)."
    fi
    printf '%s\n' "$icerik"
    exit 0
  fi
  [ "$deneme" -lt 7 ] && sleep "${OZON_BEKLEME_SN:-5}"
done
hata 7 "Ozon'dan 7 denemede yanıt alınamadı (son HTTP: ${http:-yok})."
