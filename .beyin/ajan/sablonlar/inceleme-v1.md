Şablon: inceleme-v1
Amaç: {{DOLDUR: neyi, hangi açıdan inceliyorsun (doğruluk, güvenlik, regresyon…)}}
Çalışma dizini: {{DOLDUR: mutlak yol}}   Mod: oku
Bağlam: {{DOLDUR: incelenecek dosyalar ya da diff komutu (örnek `git -C /yol diff abc123..dal`), mutlak yol; tasarım kısıtları}}
Kabul ölçütü: {{DOLDUR: örnek "her bulgu dosya:satır, somut hata senaryosu ve önem derecesiyle verildi"}}
Sınırlar: Hiçbir dosyayı değiştirme. {{DOLDUR: ek sınır ya da "ek sınır yok"}}

{{ORTAK}}

İncelemeye özel:
- Her bulgu: önem (kritik/yüksek/orta/düşük), `/mutlak/yol:satır`, kusurun tek cümlelik tanımı, somut hata senaryosu (hangi girdi ya da durum yanlış sonuca götürür).
- Senaryosunu kuramadığın şüpheyi bulgu olarak yazma; "Doğrulanamayanlar" altına koy.
- Kod örneği verirken uydurma satır numarası kullanma; örnek koddaki yollar gerçek değilse `ornek.py` gibi açıkça uydurma ad seç ve satır ekleme.
- Bulgu yoksa "bulgu yok" yaz; doldurmak için zayıf bulgu üretme.

Dönüş: {{DOLDUR: örnek "önem sırasına göre bulgu listesi, ardından Doğrulanamayanlar"}}
