# Hafızalı Sistem: Claude Code için kalıcı hafıza ve güvenlik katmanı

Bu depo, bir AI kodlama asistanına (Claude Code, Codex, Antigravity CLI) **oturumlar
arasında süreklilik** kazandıran bir Obsidian vault'unun temizlenmiş demosudur.
Gerçek sistem Eylül 2026'dan beri her gün kullanılıyor; buradaki kişi, proje ve notlar
hayalidir (asistan **Atlas**, kullanıcı **Deniz**, vault **Demo Defter**). Kod ve
klasör yapısı gerçek sistemle aynıdır.

## Problem

AI asistanları her oturuma boş başlar: dün verilen kararı, yarım kalan işi, kullanıcının
"bunu böyle yapma" düzeltmesini hatırlamaz. Bağlam penceresi dolunca da sohbetin başı
kaybolur. Ayrıca izinsiz modda (`bypassPermissions`) çalışan bir ajan geri alınamaz bir
komutu kimseye sormadan çalıştırabilir.

Bu sistemin üç hedefi:

1. **Hafıza:** her oturumun sonunda ne olduğunu kaydet, bir sonraki oturumun başında
   ilgili kısmı otomatik olarak geri ver.
2. **Güvenlik:** yıkıcı komutları ve sır sızıntısını ajan çalıştırmadan önce durdur.
3. **Orkestrasyon:** işi farklı AI motorlarına (Codex, Gemini, açık modeller) dağıtırken
   kaydı, kilidi ve kalite puanını tek kapıdan tut.

## Mimari

```mermaid
flowchart TB
    subgraph Oturum["Claude Code oturumu"]
        SS[SessionStart] --> P[Kullanıcı istemi]
        P --> T[Araç çağrısı]
        T --> SE[SessionEnd / PreCompact]
    end

    M[(850-hafiza/<br/>kurallar, aktif konular,<br/>son oturumlar)] -->|session-start.sh<br/>enjekte eder| SS
    P -->|prompt-counter,<br/>bağlam bekçisi,<br/>hata yakalayıcı| P
    T -->|PreToolUse:<br/>yıkıcı komut bekçisi,<br/>bekci.py| G{İzin?}
    G -- hayır --> X([Durdur])
    G -- evet --> T
    SE -->|flush.py:<br/>transcript özeti| L[800-gunluk-oturum-kayitlari/<br/>GG.AA.YYYY.md]
    L -->|compile.py<br/>akşam derlemesi| K[(550-derlenmis-bilgi-tabani)]
    K --> M
    L --> M
```

### Hafıza katmanları

| Katman | Klasör | Kim yazar | Ne tutar |
|---|---|---|---|
| Günlük oturum kaydı | `800-gunluk-oturum-kayitlari/` | `flush.py` (oturum sonunda, otomatik) | Bağlam, kararlar, öğrenilenler, yapılacaklar |
| İlişkisel hafıza | `850-hafiza/` | Asistan, oturum içinde | Son oturum köprüsü, açık konular, davranış kuralları, gözlemler, hata defteri |
| Derlenmiş bilgi tabanı | `550-derlenmis-bilgi-tabani/` | `compile.py` (akşam, otomatik) | Günlüklerden çıkarılmış kavram makaleleri ve indeks; elle düzenlenmez |
| İnsan notları | `100-`…`600-`, `900-` | Kullanıcı | Hedefler, projeler, kalıcı bilgi, arşiv |

Oturum başında `session-start.sh` bu katmanlardan bir **bütçe içinde** seçim yapar:
geçerliliği dolmamış kurallar, en son oturum özeti, en ilgili açık konular ve günün
kaydına işaret. Böylece asistan her şeyi okumadan, kaldığı yerden devam eder.

### Kancalar (`.claude/settings.json`)

| Olay | Kanca | Görevi |
|---|---|---|
| SessionStart | `session-start.sh` | Hafızayı ve kuralları bağlama enjekte eder |
| UserPromptSubmit | `prompt-counter.sh` | Her 15 istemde hafıza güncellemesini hatırlatır |
| UserPromptSubmit, PostToolUse | `baglam-bekcisi.py` | Bağlam 200k'yı geçince uyarır, 250k'da devir notu ister |
| UserPromptSubmit, PostToolUseFailure | `hata-yakalayici.py` | Başarısız araç çağrılarını ve kullanıcı düzeltmelerini hata defterine yazar |
| PreToolUse (Bash) | `yikici-komut-bekcisi.py` | Geri alınamaz komutları (`git reset --hard`, `git clean -f`, korunan ağaçta toplu silme vb.) çalışmadan durdurur |
| PreCompact, SessionEnd | `pre-compact.sh`, `session-end.sh` | Transcript'i arka planda `flush.py` ile özetletir |

Kancalar asistanın kendi çağırdığı alt süreçlerde (`BEYIN_INVOKED_BY` ortam değişkeni)
sessiz kalır; özetleyicinin kendisi yeniden özetlenmez.

### Güvenlik bekçisi (`.beyin/bekci/`)

`bekci.py` root'a kurulan, yalnız standart kütüphane kullanan tek dosyalık bir
PreToolUse/PostToolUse kancasıdır. Ajanın kendisi değiştiremesin diye vault'tan hiçbir
şey içe aktarmaz; `kur.sh` onu `/usr/local/lib/atlas-bekci/` altına kopyalar ve yönetilen
ayarlara (`managed-settings.json`) bağlar. `denetle.py` kurulu kopyanın bütünlüğünü
denetler, `pre-push` kancası yalnız `izinli-uzaklar.txt` listesindeki uzak depolara
gönderime izin verir.

### Orkestrasyon rölesi (`.beyin/ajan/`)

`atlas_ajan.py`, ana asistanın ("başkan") işi dış CLI'lara (Codex, Gemini/Antigravity,
Command Code, OpenCode) devrettiği tek kapıdır:

* **Şablonlu brif** (`sablonlar/`): görev tipine göre (tarama, yama, inceleme,
  araştırma…) doldurulması zorunlu alanlar ve uydurmayı önleyen ortak doğruluk kuralları.
* **Yazan işler ayrı git worktree'sinde** koşar; ana ağaç bozulmaz, sonuç dal olarak gelir.
* **Kapılar:** brifte sır taraması, korunan dizinlere (vault) ücretsiz motorların
  erişimini engelleyen veri kapısı, kişi adlarını maskeleyen `kimlik_maske.py`.
* **Karne:** her koşu kabul/kısmi/red, kalite (1–10) ve uydurma sayısıyla puanlanır;
  hangi motorun hangi işte iyi olduğu bu kayıttan öğrenilir.
* Motor, model ve efor ayarları `motorlar.toml` içindedir.

### Yardımcı betikler (`.beyin/scripts/`)

| Betik | Görevi |
|---|---|
| `flush.py` | Claude Code, Codex veya Antigravity transcript'ini kilitli ve doğrulanmış biçimde günlüğe özetler |
| `compile.py` | Değişen günlükleri izole bir hazırlık ağacında bilgi tabanı makalelerine derler |
| `vault_write.py` | Hafıza dosyalarına ortak kilit ve beklenen SHA-256 ile yazar; iki ajan aynı dosyayı aynı anda ezemez |
| `memory_search.py`, `memory_lookup.py` | Vault içinde sözcük ve başlık eşleşmesiyle arama |
| `select_threads.py` | Oturum başında hangi açık konuların enjekte edileceğini seçer |
| `hata_defteri.py`, `hata_sayaci.py` | Tekrarlayan hataları imzalarına göre gruplar |
| `hafiza_arsivle.py`, `hafiza_lint.py` | Hafıza dosyalarını boyut sınırında tutar ve biçimini denetler |
| `haftalik_ozet.py` | Kayıtlardan deterministik haftalık özet üretir |

## Örnek akış

`800-gunluk-oturum-kayitlari/28.11.2026.md` ve `850-hafiza/` altındaki
"Ödeme servisi — iade kuyruğu" kayıtları bu demoda gerçekten koşmuş bir oturumun
çıktısıdır: kullanıcı bir karar verdi, oturum kapanınca `flush.py` günlüğü yazdı,
asistan son oturum özetini ve açık konuyu güncelledi. Bir sonraki oturumda `session-start.sh`
bu açık konuyu bağlama enjekte eder.

## Kurulum

Gereksinimler: Linux veya macOS, Python 3.11+, Claude Code. Obsidian isteğe bağlıdır
(notlar düz Markdown'dır).

    git clone <bu depo> demo-defter && cd demo-defter
    claude            # kancalar .claude/settings.json üzerinden otomatik çalışır

Güvenlik bekçisi isteğe bağlıdır ve root ister:

    sudo .beyin/bekci/kur.sh

## Testler

    python3 -m pytest .beyin/ajan/tests -q

Röle, maskeleme ve kimlik derlemi testleri burada; ağ ve sandbox (`bwrap`) gerektiren
birkaç test kısıtlı ortamlarda atlanır ya da başarısız olur.

## Sınırlamalar

* Sistem tek kullanıcı ve tek makine için tasarlandı; eşzamanlı yazımı yalnız kilit
  dosyasıyla çözer.
* Özetleme ve derleme bir LLM çağrısıdır; özetin doğruluğu modele bağlıdır ve
  kaynak (günlük) her zaman ayrı tutulur.
* Dış motor adları ve ayarları (`motorlar.toml`) sağlayıcılar değiştikçe güncellenmelidir.
* Metinler ve kod yorumları Türkçedir.

## Geliştirme geçmişi

Gerçek sistem Eylül 2026'da kuruldu ve günlük kullanımda büyüdü: oturum özetleri,
akşam derlemesi, hata defteri, bağlam bekçisi, root güvenlik bekçisi ve çok motorlu
orkestrasyon sırayla eklendi. Bu demo, gerçek vault'tan kişisel not, isim ve proje adları
çıkarılarak ve hayali örnek verilerle değiştirilerek hazırlandı.
