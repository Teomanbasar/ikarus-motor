#!/usr/bin/env bash
# Yalniz DENEME kopyasinda calisir: canli otomasyonlari ve kisisel dosyalari siler. Ana depoda calismayi reddeder.
set -euo pipefail
cd "$(dirname "$0")/../.."
U="$(git remote get-url origin 2>/dev/null || echo yok)"; A="$(basename "${U%/}" .git)"
if [ "$A" = "ikarus-motor" ] || [ "$A" = "ikarus-app" ] || [ "$A" = "yok" ]; then echo "DUR: depo adi '$A'. Bu ana depo olabilir, hicbir sey silinmedi."; exit 1; fi
rm -rf .github/workflows
rm -f data/elde.json data/telegram_chat.txt data/telegram_offset.txt data/son_bildirim.log data/son_bildirilen.txt data/takip.json tetik.txt
cp arac/dis_kit/AGENTS.md AGENTS.md
echo "TEMIZ: $A"; git status --short | head -30
