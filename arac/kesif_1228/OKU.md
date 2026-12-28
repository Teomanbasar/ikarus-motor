2021-26 kesfi (28 Ara 2026). Yalniz arastirma, canliya bagli degil. Sonuc: proje notu yeni_puan_kesfi_1228.
1. `temel kesif_panel` (backtest/istek.txt) paneli 'gecici-panel' dalina yazar; dali /home/claude/kesif/panel altina klonla.
2. Bu klasoru /home/claude/kesif'e kopyala; gcc -O3 -march=native -shared -fPIC -o sim.so sim.c -lm
3. python3 ozel.py (olculer) ; t1/t1b stop, t2 kar al, t3/t3b kacan kazananlar, t4/t5 olculer, t6 portfoy, t7/t8 saglamlik, t9 resmi kodla dogrulama.
Dogrulama: bugunku kural 2021-26 x9,021; 2015-2026 x41,584 (temel/t1_sonuc.txt ile ayni).
Ek: a1-a9 hata denetimleri ve kotu sans; b1-b4 tek liste kontrolleri (borc, kalite, kanit, spekulasyon, banka). Sonuc: proje notu tek_liste_arastirma_1228.
