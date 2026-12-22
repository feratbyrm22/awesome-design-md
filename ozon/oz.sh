#!/bin/bash
# usage: oz.sh METHOD path json
curl -sS -X "${1}" "https://api-seller.ozon.ru$2" -H "Client-Id: ${OZON_CLIENT_ID:?OZON_CLIENT_ID tanimli degil}" -H "Api-Key: proxy-injected" -H "Content-Type: application/json" ${3:+-d "$3"}
