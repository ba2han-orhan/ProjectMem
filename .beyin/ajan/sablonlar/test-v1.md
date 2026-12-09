Şablon: test-v1
Amaç: {{DOLDUR: hangi davranış için test yazılacak}}
Çalışma dizini: {{DOLDUR: mutlak yol, git deposu}}   Mod: yaz
Bağlam: {{DOLDUR: test edilecek kod (mutlak yol), mevcut test dosyaları ve fixture'lar, test komutu}}
Kabul ölçütü: {{DOLDUR: örnek "yeni testler geçer; X satırı bozulunca en az biri başarısız olur"}}
Sınırlar: Üretim kodunu değiştirme. {{DOLDUR: ek sınır ya da "ek sınır yok"}}

{{ORTAK}}

Teste özel:
- Test ettiğin fonksiyonun imzasını ve davranışını koddan oku; beklenen değeri koddan değil şartnameden ya da brifinden türet, kodun yaptığını kopyalayan test yazma.
- Var olduğunu doğrulamadığın fixture, yardımcı ya da eklenti kullanma.
- Testleri çalıştır ve çıktıyı ver. En az bir testin, ilgili kod kasıtlı bozulduğunda başarısız olduğunu göster (bozmayı geri al) ya da göstermediysen bunu yaz.
- Üretim kodunda hata bulursan düzeltme; testi `xfail`/atla olarak işaretle ve raporla.

Dönüş: eklenen testler ve neyi doğruladıkları, test çıktısı, Doğrulanamayanlar.
