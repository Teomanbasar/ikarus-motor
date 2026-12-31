# IKARUS deneme deposu: kurallar

Bu depo bir KOPYADIR. Ana sistem `Teomanbasar/ikarus-motor` ve `Teomanbasar/ikarus-app` depolarındadır.

## Asla
- Ana depolara push, PR, issue ya da yorum gönderme. Yalnız bu depoda, kendi dalında çalış ve PR aç; birleştirmeyi Teoman yapar.
- GitHub Actions iş akışı ekleme ya da açma. Telegram, TradingView, e-posta ya da aracı kuruma bağlanma.
- Şifre, anahtar, token isteme ya da dosyaya yazma. Teoman'ın elindeki hisseleri arama ya da kullanma.

## Kurulum
`bash arac/dis_kit/kur.sh` (Linux, python3, gcc, git; yaklaşık 2 dakika). Son satır `KIT DOGRU` olmalı: 2021-26 x9,70; 2015-20 x4,67. Olmazsa teste başlama, hatayı yaz.
Test dosyaları `~/ikarus-kit/kesif` altına kurulur. Yeni kodunu depoda `deneme/` klasöründe tut, oradan çalıştır.
- `ort.py`: `kos(kural, dönemler, n=200, al=, vr=)` 5 hisselik portföyü 200 kurada koşar. Dönemler: 0=2015-17, 1=2018-20, 2=2021-24, 3=2025-26, 5=2021-26, 6=2015-20.
- `c1.py`: `RL` bugünkü kural, `AL` alış, `VR` puan sırası, `LK` likidite, `SK['v3']` temel puan.
- `g1.py`: şart kontrolü ve sahte kural örneği. `n1.py`, `n2.py`: aylık sepet, tavan/taban kilidi, farklı günler.

## Her test
1. Önce `arac/` ve `temel/*_sonuc.txt` içinde ara: denenmiş mi?
2. `deneme/<ad>_sartlar.md`: kural, veri ve geçme şartları. Sonuçtan ÖNCE ayrı commit.
3. `T` günü kapanışıyla karar, `T+1` kapanışıyla işlem. Bilanço ancak KAP'ta yayımlandıktan sonra bilinir.
4. Maliyet: her yönde %0,2 + makasın yarısı. Tavanda alınmaz, tabanda satılmaz. Nakit faizsiz. Yalnız likit hisse. Bitiş 30 Ekim 2026.
5. BIST100 ve bütün likit hisseler ile kıyasla. Dört dönemi, 200 kuradan kaçında önde olduğunu, en iyi 5 şirket ve en iyi yıl çıkınca kalanı, en büyük düşüşü yaz.
6. Aynı işi yapan 40 rastgele (sahte) kuralla kıyasla.
7. Kaç ayar denediğini yaz. Başarısız sonucu da yaz.
8. `deneme/<ad>_sonuc.md`: sonuç, en güçlü karşı kanıt, sınırlar. Ölçülen ile tahmini ayır.

Sade Türkçe yaz. Teoman yazılımcı değil.
