Şablon: refactor-v1
Amaç: {{DOLDUR: hangi yapısal iyileştirme, tek cümle}}
Çalışma dizini: {{DOLDUR: mutlak yol, git deposu}}   Mod: yaz
Bağlam: {{DOLDUR: dosyalar (mutlak yol), korunması gereken dış davranış, mevcut testler}}
Kabul ölçütü: {{DOLDUR: örnek "uvx pytest /yol/tests -q önce ve sonra aynı sonucu verir; genel API imzaları değişmez"}}
Sınırlar: Dışarıdan gözlenen davranış değişmez. {{DOLDUR: dokunulmayacak dosyalar}}

{{ORTAK}}

Refactor'a özel:
- Başlamadan önce testleri çalıştır ve çıktıyı kaydet; bitince yeniden çalıştır, iki çıktıyı da ver.
- Davranış değiştirmesi gerektiğini düşündüğün yeri değiştirme; "Kapsam dışı gözlemler"e yaz.
- Taşıdığın ya da yeniden adlandırdığın her sembolün bütün kullanımlarını ara ve güncelle; aramanın komutunu ve sonucunu ver.
- Testi değiştirmen gerekirse nedenini tek tek yaz; testi geçirmek için zayıflatma.

Dönüş: yapılan dönüşümlerin listesi, önce/sonra test çıktıları, Doğrulanamayanlar.
