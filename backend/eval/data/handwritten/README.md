# El yazısı örnekleri (check-my-work eval)

Her kişi ~7 örnek yazar (SCOPE-v2.md 9): kağıda ya da Metis tuvaline bir çözüm yaz, PNG olarak kaydet.

1. Görseli bu klasöre koy, örn. `hw-duygu-01.png` (bir satır = bir adım, satırlar alt alta).
2. `../check_my_work.json` içine bir kayıt ekle:
   ```json
   {"id": "hw-duygu-01", "kind": "equation", "image": "hw-duygu-01.png",
    "lines": ["2x + 3 = 11", "2x = 14", "x = 7"], "first_error": 2}
   ```
   - `lines`: görseldeki satırların **yazılı hali** (ground truth), görselde ne yazıyorsa o; hatayı düzeltme.
   - `first_error`: ilk yanlış satırın 1'den başlayan numarası; çözüm doğruysa `null`.
   - `kind`: her satır `... = ...` ise `equation`, sadece ifade dönüşümü ise `expr`.
3. Hedef dağılım: toplamda 15 hatalı + 5 doğru çözüm.

## Sentetik örnekler (`syn-*.png`)
`check_my_work.json`'daki 27 yazılı çözümün el yazısı fontlarıyla (Caveat, Kalam, Patrick Hand, Indie Flower; OFL) çizilmiş halleri.
Gerçek örnekler gelmeden uçtan uca suite'in çalışabilmesi için var; eval tablosunda **ayrı satırda** ("synthetic") raporlanır.
Gerçek el yazısından daha düzgün oldukları için slayttaki asıl sayı gerçek örneklerden gelmeli.
Yeniden üretmek için: `uv run --with pillow python -m eval.tools.make_synthetic <font klasörü>`.
Gerçek örnek eklerken `syn-` önekini kullanmayın, `"synthetic"` alanını koymayın.
