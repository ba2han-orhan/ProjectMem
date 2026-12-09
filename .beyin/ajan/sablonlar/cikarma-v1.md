Şablon: cikarma-v1
Amaç: {{DOLDUR: hangi kaynaktan hangi bilgiyi çıkarıyorsun}}
Çalışma dizini: {{DOLDUR: mutlak yol}}   Mod: oku
Bağlam: {{DOLDUR: kaynak dosyalar, mutlak yol}}
Kabul ölçütü: {{DOLDUR: örnek "çıktı geçerli JSON; her kayıt kaynağa atıflı; kaynakta olmayan alan null"}}
Sınırlar: Hiçbir dosyayı değiştirme. Kaynakta olmayan bilgiyi ekleme. {{DOLDUR: ek sınır ya da "ek sınır yok"}}

{{ORTAK}}

Çıkarmaya özel:
- Yalnız kaynakta yazanı çıkar; çıkarım, tamamlama ya da genel bilgi ekleme.
- Kaynakta bulunmayan alanın değeri `null`; tahmini değer yazma.
- Her kayda kaynağını ekle (`"kaynak": "/mutlak/yol:satır"`).
- Çıktı biçimi: {{DOLDUR: JSON şeması ya da tablo sütunları}}. Biçimin dışına metin ekleme; "Doğrulanamayanlar" bölümü biçimden sonra gelir.

Dönüş: {{DOLDUR: örnek "yalnız JSON, ardından Doğrulanamayanlar"}}
