#!/bin/zsh
set -eu
cd "${0:A:h}"
base=https://download.geofabrik.de/russia/russia-latest.osm.pbf
curl -fL --retry 3 "$base" -o Russia.pbf.tmp
sum=$(curl -fsSL "$base.md5" | awk '{print $1}')
[[ $(md5 -q Russia.pbf.tmp) == "$sum" ]] || { echo 'Контрольная сумма не совпала'; exit 1; }
mv Russia.pbf.tmp Russia.pbf
.venv/bin/python places.py
.venv/bin/python catalog.py Russia.pbf
.venv/bin/python enrich.py
rm Russia.pbf
