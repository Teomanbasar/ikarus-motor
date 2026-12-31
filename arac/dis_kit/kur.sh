#!/usr/bin/env bash
# Cevrimdisi test kitini kurar. Canli sisteme baglanmaz, gizli anahtar istemez, sonunda referansi dogrular.
# Kullanim (depo kokunden): bash arac/dis_kit/kur.sh [hedef klasor]
set -euo pipefail; export GIT_TERMINAL_PROMPT=0
KOK="$(cd "$(dirname "$0")/../.." && pwd)"; HEDEF="${1:-$HOME/ikarus-kit}"
mkdir -p "$HEDEF"; HEDEF="$(cd "$HEDEF" && pwd)"; mkdir -p "$HEDEF/kesif"
python3 -m pip install -q "pandas>=2.2" "numpy>=1.26" "scipy" "yfinance>=0.2.50" "requests" 2>/dev/null || python3 -m pip install -q --break-system-packages pandas numpy scipy yfinance requests
if [ ! -f "$HEDEF/panel/p1.npz" ]; then
  U="$(git -C "$KOK" remote get-url origin)"
  git clone -q --depth 1 -b gecici-panel "$U" "$HEDEF/panel" || git clone -q --depth 1 -b gecici-panel https://github.com/Teomanbasar/ikarus-motor.git "$HEDEF/panel"
fi
ln -sfn "$KOK" "$HEDEF/ikarus-motor"; ln -sfn "$HEDEF/panel" "$HEDEF/kesif/panel"
for k in kesif_1228 temel_oneri_1229 uc_is_1229; do for f in "$KOK/arac/$k"/*.py "$KOK/arac/$k"/*.c; do [ -e "$f" ] && cp "$f" "$HEDEF/kesif/"; done; done
cp "$KOK/arac/dis_kit/dogrula.py" "$HEDEF/kesif/"
grep -rl "/home/claude" "$HEDEF/kesif" --include=*.py | while read -r f; do sed -i "s#/home/claude#$HEDEF#g" "$f"; done
cd "$HEDEF/kesif"
gcc -O3 -march=native -shared -fPIC -o sim.so sim.c -lm; gcc -O3 -march=native -shared -fPIC -o sim2.so sim2.c -lm
[ -f A2.pkl ] || python3 ozel.py > ozel.log 2>&1
[ -f oneri_olcu.pkl ] || python3 d1.py olcu > olcu.log 2>&1
python3 dogrula.py
