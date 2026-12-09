Şablon: yama-v1
Amaç: {{DOLDUR: düzeltilecek hata ya da eklenecek davranış, tek cümle}}
Çalışma dizini: {{DOLDUR: mutlak yol, git deposu}}   Mod: yaz
Bağlam: {{DOLDUR: ilgili dosyalar (mutlak yol), hatanın belirtisi, varsa hata çıktısı ve yeniden üretme adımı}}
Kabul ölçütü: {{DOLDUR: çalıştırılacak komut ve beklenen sonuç, örnek "uvx pytest /yol/tests -q → hepsi geçer, yeni regresyon testi dahil"}}
Sınırlar: {{DOLDUR: dokunulmayacak dosyalar; örnek "yalnız src/x.py ve tests/test_x.py değişir"}}

{{ORTAK}}

Yamaya özel:
- Değiştirmeden önce dosyanın güncel hâlini oku; hafızandaki ya da brifteki eski içeriğe göre düzenleme yapma.
- Var olduğunu doğrulamadığın fonksiyonu, modülü ya da paketi çağırma; yeni bağımlılık ekleme ({{DOLDUR: izin verilen bağımlılık ya da "yeni bağımlılık yok"}}).
- Değişikliği en küçük tut; ilgisiz biçim düzeltmesi ya da yeniden adlandırma yapma.
- Kabul ölçütündeki komutu çalıştır ve çıktısını ver. Çalıştıramadıysan nedenini yaz; "geçmesi gerekir" deme.
- Hatayı yeniden üreten bir test ekle; test önce başarısız, yamadan sonra başarılı olmalı.

Dönüş: değişen dosyalar ve her birinde ne değiştiği, kabul komutunun çıktısı, Doğrulanamayanlar.
