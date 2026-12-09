#!/usr/bin/env python3
"""atlas-ajan: Claude Code başkanının dış abonelik CLI'larını işçi olarak çalıştırdığı tek kapı.

Motorlar: gemini (Antigravity `agy`), opencode (`opencode run`), commandcode (`commandcode -p`), codex (`codex exec`).
Her koşu ayrı süreç grubunda, BEYIN_INVOKED_BY bayrağıyla (vault kancaları sessiz kalır)
ve kendi kayıt dizininde çalışır. `oku` modu motorun kendi salt-okur kilidini kullanır;
`yaz` modu işçiyi `atlas-ajan/<id>` dalındaki ayrı bir git worktree'sine koyar, ana ağaca
hiç dokunmaz. Birleştirme kararı başkanındır.

Motor ve süreç davranışları:
- agy hata olsa da 0 ile çıkabilir; JSON `status` ve hata desenleri ayrıca okunur.
- OpenCode 2.x `OPENCODE_PERMISSION` env'ini yok sayar ve izin verilmeyen her şeye izin verir;
  izin yalnız `OPENCODE_CONFIG_CONTENT` içindeki `permission` ile ve `--standalone` ile tutar.
  Kabuk aracının adı `shell`.
- Linux her argv dizesini 128 KiB ile sınırlar; uzun görev stdin'den ya da ek dosyadan gider.

Alt komutlar: calistir, bekle, sonuc, ozet, iptal, liste, izle, puanla, kanit, icerik-olc, puansiz, muaf, taslak, temizle,
limitler, sablon, motorlar ve `hakem` (bitti kapısı: ucuz modele eşzamanlı tek soru; karneye girmez).
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

# Symlink CLI ve runpy çağrılarında da kardeş modülü gerçek konumdan yükle.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kimlik_maske import ETIKET, _anahtar, maskele, geri_cevir, haiku_bul, TURLER

HOME = Path.home()
VAULT = Path(__file__).resolve().parents[2]
STATE = Path(os.environ.get("ATLAS_AJAN_STATE", HOME / ".local/state/atlas/ajan"))
CONFIG = Path(os.environ.get("ATLAS_AJAN_CONFIG", Path(__file__).resolve().with_name("motorlar.toml")))
KOSULAR = STATE / "kosular"
SABLONLAR = Path(os.environ.get("ATLAS_AJAN_SABLONLAR", Path(__file__).resolve().with_name("sablonlar")))
AGACLAR = STATE / "agaclar"
KARNE = STATE / "karne.jsonl"
HAKEM_DIZIN = STATE / "hakem"  # KOSULAR altında değil: liste, izle, puansiz ve karne görmez
HAKEM_KAYIT = STATE / "hakem.jsonl"
BAYRAK = "atlas-ajan"
ARGV_SINIRI = 96 * 1024
OZET_SINIRI = 24_000  # stdout'a gömülen son mesajın en fazla karakteri
OZET_DONUS_BRIFI = '''

Yanıtını aşağıdaki alanları içeren tek satırlık bir OZET: {json} satırıyla bitir.
Örnek biçim: OZET: {"hedef": "…", "bitenler": ["…"], "acik_sorular": [], "dogrulanamayanlar": []}
Kabul komutlarını betik çalıştırır. Özete test sonucu alanı ekleme.
'''
OZET_DONUS_GUVENLIK_DESENI = re.compile(
    r"(?:^|/)(?:[^/]*\.env|\.env(?:rc|[._][^/]*)|\.claude|\.ssh|hooks|\.github/workflows"
    r"|(?:[^/]*[._-])?settings[^/]*\.json"
    r"|(?:[^/]*[._-])?(?:bekci(?:si)?|kafes|sandbox|yol_bekcisi|auth|token|credentials"
    r"|id_rsa|id_ed25519)(?:[._-][^/]*)?)(?=/|\Z)", re.I)
KABUL_ZAMAN_ASIMI = 300
KABUL_VENV = HOME / ".local/share/atlas/venv-test"
VARSAYILAN_ZAMAN_ASIMI = 3600
BEKLE_EN_FAZLA = 540  # Claude Code Bash aracının 10 dakikalık sınırının altında kalır
BEKLE_ARALIK = 2.0
CC_KREDI_ESIK = 0.5

MOTORLAR = ("gemini", "opencode", "commandcode", "codex")
SINIFLAR = ("tamam", "kota", "giris", "motor_hatasi", "zaman_asimi", "guvenlik", "iptal", "plan_dondu",
            "hiz_siniri_429", "kimlik_on_asama", "yonlendirme_kesfi", "yonlendirme_zaman_asimi")

SEMA_SURUM = 2
HAM_KAYIT_GUN = 90
KALITE_ARALIGI = range(1, 11)
SUCLULAR = ("model", "brif", "arac", "ortam", "baskan", "yok")
GOREV_TIPLERI = ("tarama", "yama", "refactor", "test", "arastirma", "cikarma", "inceleme", "taslak", "diger")
SIR_DESENLERI = {
    "anahtar-atamasi": re.compile(r"(?i)(?<![A-Za-z0-9_])[A-Za-z0-9_]*(?:api[_-]?key|secret|passw(?:or)?d|token)[A-Za-z0-9_]*"
                                  r"[ \t]*[:=][ \t]*['\"]?(?=[A-Za-z0-9_\-/+=]*\d)[A-Za-z0-9_\-/+=]{12,}"),
    "bilinen-onek": re.compile(r"\b(?:AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9_\-]{20,}|ghp_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_\-]{30,})"),
    "ozel-anahtar": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "env-dosyasi": re.compile(r"(?<![\w.-])\.env(?!\.(?:example|sample|template)\b)(?:\.\w+)?(?!\w)"),
}

ATIF_ZORUNLU = ("tarama", "arastirma", "inceleme")  # bu görev tiplerinde atıfsız cevap "yok" sayılır
ATIF_UZANTILARI = frozenset(
    "py js mjs cjs ts tsx jsx md sh bash zsh json jsonl toml yaml yml html css c cc cpp h hpp rs go java cs kt rb php "
    "sql ini cfg conf txt lock xml csv ipynb service timer".split())
ATIF_SONEK = re.compile(r"(?::|#L)(\d+)(?:[-–:]L?(\d+))?")  # yol bu sonekten GERİYE doğru elle taranır (ReDoS yok)
YOL_KARAKTER = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_@+~./-")
YOL_EN_UZUN = 300
MUTLAK_YOL = re.compile(r"(?<![\w:/.])/(?:home|etc|usr|tmp|var|opt|srv|mnt)/[\w./+@~-]+")
PUANSIZ_GUN = 14

KOTA_KODU = re.compile(r"\b(?:insufficient_quota|quota_exceeded|usage_limit_reached|usage_limit_exceeded)\b", re.I)
KOTA_PENCERESI = r"(?:hourly|daily|weekly|monthly|yearly|annual|\d+[- ](?:hour|day|week|month|year)s?)"
KOTA_PLANI = r"(?:free|go|plus|pro|team|business|enterprise)(?: plan)?"
KOTA = re.compile(rf"\b(?:(?:hit|reached|exceeded|exhausted) (?:your|the) "
                  r"(?:current )?"
                  rf"(?:(?:{KOTA_PLANI}|{KOTA_PENCERESI}) )*(?:usage limit|quota)"
                  r"|(?:quota(?: limit| for this model)?|usage limit) (?:has been |is )?"
                  r"(?:reached|exceeded|exhausted|used up)"
                  r"|(?:usage|credits) (?:is |are )(?:exhausted|used up)"
                  r"|insufficient credits|buy extra usage)\b", re.I)
KOTA_KAPASITE = re.compile(r"\bexhausted your capacity\b.*\bquota will reset\b", re.I)
CC_EK_KULLANIM = re.compile(r"^\s*Keep going with /extra\b", re.I)
HIZ_SINIRI = re.compile(r"\brate[-_ ]?limit(?:s|ed|ing|_exceeded)?\b", re.I)
HIZ_PENCERESI = re.compile(r"\bper[- ](?:second|minute)\b", re.I)
KOTA_CUMLE_SINIRI = re.compile(r"(?<=[.!?])\s+|[;|]")
HTTP_429 = re.compile(r"\btoo many requests\b|^\s*(?:agy durumu \w+:\s*)?429\b"
                       r"|\b(?:status(?:[ _]code)?|http(?:/\d(?:\.\d)?)?|code|error)[\"']?\s*[:=(]?\s*429\b",
                       re.I | re.M)
KIMLIK_ON_ASAMA = re.compile(r"\bauthentication failed or timed out\b", re.I)
YONLENDIRME = re.compile(r"\bworkspace routing discovery (failed|timed out)\b", re.I)
CODEX_GECIS_UYARISI = "Falling back from WebSockets to HTTPS transport."
GIRIS = re.compile(r"(?:status|http|code|error)\D{0,15}\b401\b|\b401 unauthori|invalid credential|token_expired|token has expired|not logged in"
                   r"|unauthori[sz]ed|please (log|sign) ?in|api key has expired|authentication failed|not supported when using codex", re.I)
AGY_HATA = re.compile(r"SendUserMessage failed|Eligibility check failed"
                      r"|UNAVAILABLE \(code 5\d\d\)|high traffic right now"
                      r"|blocked by Gemini's filters")  # içerik filtresi SUCCESS döndürüyor

OPENCODE_OKU = {"*": "deny", "read": "allow", "glob": "allow", "grep": "allow",
                "list": "allow", "lsp": "allow"}
OPENCODE_YAZ = {"*": "allow", "external_directory": "deny", "question": "deny", "task": "deny"}

# bwrap ile işletim sistemi düzeyinde kafes:
# kök salt-okunur; ev dizini İZİN LİSTESİ: boş başlar, yalnız motorun kendi dizinleri geçici
# katmanla girer (yazılan koşu bitince yok olur; ~/.gemini ayarı ya da npx önbelleği zehirlenip
# kafes dışına taşınamaz), işin deposu salt-okunur, worktree yazılabilir. D-Bus/oturum soketleri
# yok (systemd-run --user ile kaçış olmasın). Ağ açık kalır (agy Google'a bağlanmalı); izin listesi
# bu yüzden: yasak listesiyle tarayıcı çerezi ya da başka motorun girişi okunup dışarı gidebilirdi.
# Deponun kendisi okunur: kişisel veri içeren depo (vault) işi nöbette dış motora verilmez.
KAFESLI_MOTORLAR = {"gemini", "commandcode"}
# Gözetimsiz nöbette yalnız işletim sistemi düzeyinde sınırlı motor: kafesli agy ya da Codex sandbox'ı.
# Command Code (--yolo) ve OpenCode (kabuk açık) yalnız gözetimli.
NOBET_SANDBOXLI = {"codex"}
KOTA_DEVIR_EN_FAZLA = 3  # koşu içi kota devri zinciri bu kadar halkadan uzamaz
# Yedek sırasında "motor:takma" adayı. agy'deki Sonnet ayrı ve küçük `3p` kovasından düşer: yalnız Gemini
# modelleri kullanılamazken aday olur ve her zaman sıranın sonunda kalır.
SON_CARE = {"gemini:claude"}


def aday_anahtari(motor: str, model: str | None) -> str:
    """Koşunun yedek sırasındaki adı: agy'de Claude modeli ayrı aday sayılır."""
    return f"{motor}:claude" if motor == "gemini" and (model or "").startswith("claude") else motor


def nobete_uygun(motor: str) -> bool:
    if motor in NOBET_SANDBOXLI:
        return True
    return motor in KAFESLI_MOTORLAR and os.environ.get("ATLAS_AJAN_KAFES", "1") != "0"
# Motor başına ev dizini izin listesi. katman: geçici katmanla girer (yazılan koşu bitince yok olur).
# salt_okunur: tek tek bağlanır. Command Code'un yazılabilir katmanı aşağıda yalnız config.json ile
# hazırlanır. projects ve history.jsonl başka projelerin konuşma geçmişini tutar.
KAFES_EV = {
    "gemini": {"katman": (".gemini", ".npm", ".cache/antigravity", ".cache/ms-playwright"), "salt_okunur": ()},
    "commandcode": {"katman": (), "salt_okunur": (".commandcode/auth.json", ".local/lib/node_modules")},
}
KAFES_ORTAM_SIL = re.compile(r"TOKEN|SECRET|PASSWORD|API_KEY|CREDENTIAL|^DBUS_|^SSH_AUTH_SOCK$|^GPG_AGENT", re.I)


# ---------------------------------------------------------------- yardımcılar

def simdi() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def yaz_json(yol: Path, veri: dict) -> None:
    gecici = yol.with_name(f".{yol.name}.{os.getpid()}.{secrets.token_hex(3)}.tmp")  # eşzamanlı yazarlar çakışmasın
    gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(gecici, yol)


def oku_json(yol: Path) -> dict:
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def karneye_ekle(kayit: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    # Tek O_APPEND write: eşzamanlı yazarların satırları birbirine karışmaz.
    fd = os.open(KARNE, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (json.dumps(kayit, ensure_ascii=False) + "\n").encode())
    finally:
        os.close(fd)


IKILI = {"gemini": "agy", "opencode": "opencode", "commandcode": "commandcode", "codex": "codex"}
HATA_ALANLARI = ("belirti", "kok", "suclu", "cozum", "ders")
BRIF_KABUL = re.compile(r"(?im)^[ \t*_>-]*Kabul ölçütü[ \t*_]*:[ \t]*(\S[^\n]*)$")
BRIF_SINIR = re.compile(r"(?im)^[ \t*_>-]*Sınırlar[ \t*_]*:[ \t]*(\S[^\n]*)$")
BRIF_SABLON = re.compile(r"(?m)^[ \t*_>-]*Şablon[ \t*_]*:[ \t]*([a-z]+)-v(\d+)(?:\+ortak-v(\d+))?\b")
BOS_ALAN = "{{DOLDUR"


def sablon_surumleri(tip: str) -> list[int]:
    return sorted(int(m[1]) for y in SABLONLAR.glob(f"{tip}-v*.md")
                  if (m := re.fullmatch(rf"{re.escape(tip)}-v(\d+)\.md", y.name)))


def sablon_metni(tip: str, surum: int | None = None) -> str:
    """Görev tipi şablonu; {{ORTAK}} yerine en yeni ortak doğruluk bloğu girer, ilk satır sürümü kaydeder."""
    surumler = sablon_surumleri(tip)
    if not surumler or (surum is not None and surum not in surumler):
        raise SystemExit(f"şablon yok: {tip}-v{surum or '?'} ({SABLONLAR})")
    surum = surum or surumler[-1]
    ortak = sablon_surumleri("ortak")
    if not ortak:
        raise SystemExit(f"ortak doğruluk bloğu yok: {SABLONLAR}/ortak-v1.md")
    metin = (SABLONLAR / f"{tip}-v{surum}.md").read_text(encoding="utf-8")
    blok = (SABLONLAR / f"ortak-v{ortak[-1]}.md").read_text(encoding="utf-8").strip()
    metin, n = re.subn(rf"\AŞablon:[ \t]*{re.escape(tip)}-v{surum}[ \t]*$",
                       f"Şablon: {tip}-v{surum}+ortak-v{ortak[-1]}", metin, count=1, flags=re.M)
    if not n:
        raise SystemExit(f"{tip}-v{surum}.md ilk satırı 'Şablon: {tip}-v{surum}' olmalı")
    if metin.count("{{ORTAK}}") != 1:
        raise SystemExit(f"{tip}-v{surum}.md tam bir kez {{{{ORTAK}}}} içermeli (doğruluk bloğu)")
    return metin.replace("{{ORTAK}}", blok)


def sir_tara(metin: str) -> list[str]:
    """Brifte bulunan sır türleri (değerler değil)."""
    return [ad for ad, desen in SIR_DESENLERI.items() if desen.search(metin)]


def sir_maskele(metin: str) -> str:
    for desen in SIR_DESENLERI.values():
        metin = desen.sub("[maskelendi]", metin)
    return metin


def yerel_brif_yolu(kosu: Path) -> Path:
    ham = kosu / "gorev-ham.md"
    return ham if ham.exists() else kosu / "gorev.md"


def ozel_yaz(yol: Path, metin: str) -> None:
    """İlk bayttan itibaren yalnız sahibinin okuyabildiği yeni yerel dosya."""
    fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(metin)


def kimlik_brif_yaz(kosu: Path, gorev: str, kapali: bool = False, *,
                    girdi: dict | None = None, alanlar: dict | None = None, son_ek: str = "") -> dict:
    ayar = ayarlar().get("maske", {})
    acik = ayar.get("acik", True) and not kapali
    bulunan, bulucu_bilgi = None, {'sure_sn': 0.0, 'hata': None}
    bulucu = 'kural'
    def dizgeler(veri):
        if isinstance(veri, str):
            yield veri
        elif isinstance(veri, dict):
            for deger in veri.values():
                yield from dizgeler(deger)
        elif isinstance(veri, list):
            for deger in veri:
                yield from dizgeler(deger)
    arama = '\n'.join([gorev, *dizgeler(girdi), *dizgeler(alanlar)])
    if acik and ayar.get('bulucu', 'haiku') != 'kural':
        bulunan, bulucu_bilgi = haiku_bul(arama, ayar)
        if bulunan is not None:
            bulucu = 'haiku'
        else:
            print(f"Kimlik bulucu başarısız; kural yedeği: {bulucu_bilgi['hata']}", file=sys.stderr)
    maske_bilgi = {}
    harita = {}
    def maske(metin):
        nonlocal harita
        if not acik:
            return metin
        sonuc, harita = maskele(metin, ayar, harita, bulunan=bulunan, bilgi=maske_bilgi)
        # Kural kipinde bağlamı yalnız brifte bulunan adlar alanlarda da korunur.
        if bulunan is None:
            bilinen = [{'tur': tur, 'deger': deger} for etiket, deger in harita.items()
                       for tur, kod in TURLER.items() if etiket.startswith(f'[{kod}-') and etiket != deger]
            sonuc, harita = maskele(sonuc, ayar, harita, bulunan=bilinen)
        return sonuc
    def gez(veri):
        if isinstance(veri, str):
            return maske(veri)
        if isinstance(veri, dict):
            return {anahtar: gez(deger) for anahtar, deger in veri.items()}
        if isinstance(veri, list):
            return [gez(deger) for deger in veri]
        return veri
    maskeli = maske(gorev)
    if girdi is not None:
        ham_gorev = gorev + sir_maskele(json.dumps(girdi, ensure_ascii=False)) + "\n\n" + HAKEM_KURAL + "\n"
        maskeli += sir_maskele(json.dumps(gez(girdi), ensure_ascii=False)) + "\n\n" + HAKEM_KURAL + "\n"
        gorev = ham_gorev
    if alanlar is not None:
        alanlar.update(gez(alanlar))
    sayim = {tur: sum(e.startswith(f"[{kod}-") and e != v for e, v in harita.items())
             for tur, kod in TURLER.items()}
    if acik:
        ozel_yaz(kosu / "gorev-ham.md", gorev)
        ozel_yaz(kosu / "maske.json", json.dumps(harita, ensure_ascii=False, indent=2) + "\n")
    if any(sayim.values()):
        maskeli += "\nKöşeli etiketler gerçek kimliklerin yer tutucusudur; aynen koru, çözmeye ya da uydurmaya çalışma.\n"
    (kosu / "gorev.md").write_text(maskeli + son_ek, encoding="utf-8")
    kayit = {"acik": bool(acik), "sayim": sayim, "bulucu": bulucu,
             "bulucu_sure_sn": bulucu_bilgi['sure_sn'], **maske_bilgi}
    if bulucu_bilgi['hata']:
        kayit['bulucu_hata'] = bulucu_bilgi['hata'][:200]
    return kayit


def kimlik_cevap_yaz(kosu: Path, son: str, k: dict) -> str:
    (kosu / "son-mesaj-maskeli.md").write_text(son, encoding="utf-8")
    if k.get("maske", {}).get("acik"):
        son, bilinmeyen = geri_cevir(son, oku_json(kosu / "maske.json"))
        k["maske"]["bilinmeyen"] = bilinmeyen
    yol = kosu / "son-mesaj.md"
    if k.get("maske", {}).get("acik"):
        fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(son)
    else:
        yol.write_text(son, encoding="utf-8")
    return son


def bos_olmayan(deger: str) -> str:
    deger = deger.strip()
    if not deger:
        raise argparse.ArgumentTypeError("boş olamaz")
    return deger


def negatif_degil(deger: str) -> int:
    sayi = int(deger)
    if sayi < 0:
        raise argparse.ArgumentTypeError("negatif olamaz")
    return sayi


def brif_alanlari(gorev: str) -> dict:
    kabul = BRIF_KABUL.search(gorev)
    sinir = BRIF_SINIR.search(gorev)
    sab = BRIF_SABLON.search(gorev)
    if sab:
        sablon = f"{sab[1]}-v{sab[2]}" + (f"+ortak-v{sab[3]}" if sab[3] else "")
    else:
        sablon = "atlas-brif-v1" if re.search(r"(?m)^[ \t*_>-]*Amaç[ \t*_]*:", gorev) and kabul else "serbest"
    baglam = []
    for yol in re.findall(r"(?<![\w.])/(?:home|tmp|opt|etc|usr|var|mnt|srv)[\w./+@~-]*", gorev):
        yol = yol.rstrip(".,;:)")
        if yol not in baglam and Path(yol).is_file():
            baglam.append(yol)
    return {
        "brifhash": hashlib.sha256(gorev.encode()).hexdigest()[:16], "brif_uzunluk": len(gorev),
        "sablon": sablon, "sablon_tip": sab[1] if sab else None, "sablon_bos": gorev.count(BOS_ALAN),
        "kabul": sir_maskele(kabul.group(1).strip())[:500] if kabul else "belirtilmedi",
        "sinir": sir_maskele(sinir.group(1).strip())[:500] if sinir else "belirtilmedi",
        "baglam": baglam[:50], "gizli": sir_tara(gorev),
    }


def proje_adi(cwd: Path) -> str:
    try:
        return Path(git(cwd, "rev-parse", "--show-toplevel")).name
    except (RuntimeError, OSError):
        return cwd.name


def token_ozeti(u: dict) -> dict:
    """Dört motorun farklı kullanım şemalarını tek biçime indirger; bilinmeyen alan None."""
    def al(*adlar):
        for ad in adlar:
            if isinstance(u.get(ad), (int, float)) and not isinstance(u.get(ad), bool):
                return int(u[ad])
        return None
    o = {"giris": al("input_tokens", "input", "inputTokens", "prompt_tokens"),
         "cikis": al("output_tokens", "output", "outputTokens", "completion_tokens"),
         "onbellek_okuma": al("cache_read_tokens", "cache_read", "cacheReadTokens", "cached_input_tokens"),
         "onbellek_yazma": al("cache_write_tokens", "cache_write", "cacheWriteTokens"),
         "dusunme": al("thinking_tokens", "reasoning", "reasoning_tokens", "reasoningTokens", "reasoning_output_tokens")}
    o["toplam"] = al("total_tokens", "total") or (sum(v for v in (o["giris"], o["cikis"], o["dusunme"]) if v) or None)
    return o


def cli_surumu(motor: str) -> str:
    if os.environ.get("ATLAS_AJAN_SURUM_SORGU", "1") == "0":
        return "sorgulanmadi"
    yol = shutil.which(IKILI[motor])
    if not yol:
        return "yok"
    anahtar = f"{motor}:{yol}:{int(Path(yol).stat().st_mtime)}"
    onbellek = oku_json(STATE / "surumler.json")
    if anahtar not in onbellek:
        try:
            cikti = subprocess.run([yol, "--version"], capture_output=True, text=True, timeout=8, stdin=subprocess.DEVNULL,
                                   env={**os.environ, "BEYIN_INVOKED_BY": BAYRAK}).stdout.strip().splitlines()
            onbellek[anahtar] = (cikti[0] if cikti else "bilinmiyor")[:80]
        except (OSError, subprocess.SubprocessError):
            return "bilinmiyor"
        STATE.mkdir(parents=True, exist_ok=True)
        yaz_json(STATE / "surumler.json", onbellek)
    return onbellek[anahtar]


def imza_sayaci(imza: str) -> int:
    """Karnede bu imzayla kayıtlı koşu (puan satırları sayılmaz) sayısı."""
    n = 0
    try:
        for satir in KARNE.read_text(encoding="utf-8").splitlines():
            if '"tur": "kosu"' in satir and f'"imza": "{imza}"' in satir:
                n += 1
    except OSError:
        pass
    return n


def hata_imzasi(k: dict) -> tuple[str, int]:
    if k.get("sinif") in (None, "tamam"):
        return "yok", 0
    ham = re.sub(r"0x[0-9a-f]+|[0-9a-f]{8,}|\d+", "N", f"{k.get('hata') or ''}")[:200]
    imza = hashlib.sha1(f"{k.get('motor')}|{k.get('sinif')}|{ham}".encode()).hexdigest()[:10]
    return imza, imza_sayaci(imza) + 1


def kosu_kaydi(k: dict) -> dict:
    imza, tekrar = hata_imzasi(k)
    sonuc = {"tur": "kosu", "sema": SEMA_SURUM}
    sonuc.update({a: k.get(a) for a in (
        "id", "motor", "model", "effort", "mod", "etiket", "sinif", "sure_sn", "kullanim", "kaynak_dizin",
        "dal", "diff_stat", "baslangic", "calisma_baslangic", "bitis", "proje", "oturum", "gorevtipi", "ust",
        "sablon", "brifhash", "brif_uzunluk", "kabul", "sinir", "baglam", "takma", "surum", "neden", "zincir",
        "deneme", "taban", "commit", "degisen_dosyalar", "gizli", "sablon_bos", "efor_secimi", "model_gercek",
        "icerik_uyarisi")})
    if "maske" in k:
        sonuc["maske"] = k["maske"]
    for a in ("effort_istenen", "efor_tavani", "efor_tavan_asildi", "model_emekli"):
        if a in k:
            sonuc[a] = k[a]
    for a in ("dal", "diff_stat", "commit"):  # boş alan yok: bu koşuda üretilmediğini açıkça yaz
        if not sonuc.get(a):
            sonuc[a] = "yok"
    sonuc["degisen_dosyalar"] = sonuc.get("degisen_dosyalar") or []
    sonuc["icerik_uyarisi"] = list(k.get("icerik_uyarisi") or [])
    if k.get("sinif") not in (None, "tamam"):
        hata = sir_maskele(str(k.get("hata") or "")).replace(str(HOME), "~")
        sonuc["hata_ozet"] = " ".join(hata.split())[:160]
    mg = k.get("model_gercek")
    if isinstance(mg, list) and mg:
        istenen = k.get("model")
        sonuc["model_sapti"] = any(m != istenen for m in mg)
    else:
        sonuc["model_sapti"] = None
    tok = token_ozeti(k.get("kullanim") or {})
    sonuc.update(
        token=tok, gen_ai_request_model=k.get("model"), gen_ai_usage_input_tokens=tok["giris"],
        gen_ai_usage_output_tokens=tok["cikis"], gen_ai_usage_cache_read_tokens=tok["onbellek_okuma"],
        gen_ai_usage_reasoning_tokens=tok["dusunme"],
        error_type=None if k.get("sinif") in (None, "tamam") else k.get("sinif"),
        imza=imza, imza_tekrar=tekrar,
        kota={"durum": "kota" if k.get("sinif") == "kota" else "bilgi-yok",
              "not": "motor CLI'ları kalan kotayı vermiyor; yalnız kota hatası kaydedilir"},
        atif=k.get("atif") or {"oran": None, "durum": "denetleyici-yok"},
        saklama={"ham_gun": HAM_KAYIT_GUN, "ozet": "suresiz"})
    return sonuc


def duzeltme_satiri(k: dict) -> int | str:
    """Dal ana ağaca alındıysa, alınan commit'ten bu yana aynı dosyalarda değişen satır sayısı."""
    if not (k.get("commit") and k.get("depo") and k.get("degisen_dosyalar")):
        return "uygulanamaz"
    depo = Path(k["depo"])
    try:
        if subprocess.run(["git", "-C", str(depo), "merge-base", "--is-ancestor", k["commit"], "HEAD"],
                          capture_output=True).returncode != 0:
            return "birlestirilmedi"
        toplam = 0
        # İlk birleştirme commit'inden sonrası = başkanın düzeltmesi; paralel işçilerin işi sayılmaz.
        birlesme = git(depo, "rev-list", "--merges", "--ancestry-path", "--reverse", f"{k['commit']}..HEAD").splitlines()
        baslangic = birlesme[0] if birlesme else k["commit"]
        for satir in git(depo, "diff", "--numstat", baslangic, "HEAD", "--", *k["degisen_dosyalar"]).splitlines():
            ekle, sil, *_ = satir.split("\t")
            toplam += int(ekle) + int(sil) if ekle.isdigit() and sil.isdigit() else 0
        return toplam
    except (RuntimeError, OSError):
        return "uygulanamaz"


def atif_coz(yol: str, k: dict) -> Path | None:
    yol = yol.removeprefix("file://")
    if yol.startswith("~"):
        yol = os.path.expanduser(yol)
    adaylar = [Path(yol)] if yol.startswith("/") else [
        Path(d) / yol for d in (k.get("calisma_dizini"), k.get("kaynak_dizin"), k.get("agac")) if d]
    return next((a for a in adaylar if a.is_file()), None)


def atif_bul(metin: str):
    """(yol, bas, son) üçlüleri. Soneki regex bulur, yolu geriye doğru en çok YOL_EN_UZUN karakter taranır: doğrusal süre."""
    for m in ATIF_SONEK.finditer(metin):
        i = m.start()
        j = i
        while j > 0 and i - j < YOL_EN_UZUN and (metin[j - 1] in YOL_KARAKTER or metin[j - 1].isalnum()):
            j -= 1
        yol = metin[j:i]
        if i - j >= YOL_EN_UZUN or "." not in yol or yol.rsplit(".", 1)[1] not in ATIF_UZANTILARI:
            continue
        if yol.startswith("//"):
            if re.search(r"(?:https?|ftp|ssh|git):$", metin[max(0, j - 8):j]):
                continue  # dış bağlantı (https://github.com/.../a.py#L10) disk atfı değil
            yol = yol[2:]  # file:///yol -> /yol
        yield yol, int(m[1]), int(m[2] or m[1])


def satir_sayisi(yol: Path) -> int:
    n, son = 0, b"\n"
    with yol.open("rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            n += blok.count(b"\n")
            son = blok[-1:]
    return n + (0 if son == b"\n" else 1)


def kanit_denetle(k: dict, son: str) -> dict:
    """Son mesajdaki `dosya:satır` atıflarını diskte doğrular; atıf beklenmeyen görev tiplerinde atıfsızlık hata sayılmaz."""
    mod = "zorunlu" if k.get("gorevtipi") in ATIF_ZORUNLU else "beklenmiyor"
    if k.get("sinif") != "tamam" or not son.strip():
        return {"mod": mod, "toplam": 0, "gecerli": 0, "gecersiz": [], "yol_uyarilari": [], "oran": None,
                "kanit": "beklenmiyor", "durum": "atlandi: koşu tamam değil ya da cevap boş"}
    gorulen: set = set()
    gecersiz: list[str] = []
    gecerli = 0
    for yol, bas, bit in atif_bul(son):
        hedef = atif_coz(yol, k)
        anahtar = (str(hedef or yol), bas, bit)
        if anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        ok = False
        if hedef is not None and 1 <= bas <= bit:
            try:
                ok = bit <= satir_sayisi(hedef)
            except OSError:
                ok = False
        if ok:
            gecerli += 1
        else:
            gecersiz.append(f"{yol}:{bas}" + (f"-{bit}" if bit != bas else "")
                            + ("" if hedef else " (dosya yok)"))
    brif = ""
    try:
        brif = yerel_brif_yolu(KOSULAR / k["id"]).read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    yollar = {y.rstrip(".") for y in MUTLAK_YOL.findall(son)}
    uyari = sorted(y for y in yollar if y not in brif and not Path(y).exists())[:10]
    toplam = len(gorulen)
    if toplam == 0:
        kanit = "yok" if mod == "zorunlu" else "beklenmiyor"
        durum = "atıf zorunlu ama cevapta atıf yok" if mod == "zorunlu" else "atıf beklenmiyor"
    else:
        kanit = "ok" if gecerli == toplam else ("yok" if gecerli == 0 else "kismi")
        durum = f"{gecerli}/{toplam} atıf doğrulandı"
    return {"mod": mod, "toplam": toplam, "gecerli": gecerli, "gecersiz": gecersiz[:10], "yol_uyarilari": uyari,
            "oran": round(gecerli / toplam, 3) if toplam else None, "kanit": kanit, "durum": durum}


ICERIK_UYARI_KODLARI = ("degisiklik_yok", "atifsiz", "atif_gecersiz", "dogrulanamayanlar_yok")


def icerik_uyarisi(k: dict, son: str, brif: str) -> list[str]:
    """Koşunun sınıfını değiştirmeyen içerik uyarıları (boş/yarım içerikli tamam koşuları için)."""
    if k.get("sinif") != "tamam":
        return []
    uyarilar: list[str] = []
    if k.get("mod") == "yaz" and not (k.get("diff_stat") or "").strip():
        uyarilar.append("degisiklik_yok")
    atif = k.get("atif") or {}
    if k.get("gorevtipi") in ATIF_ZORUNLU and atif.get("toplam", 0) == 0 and not re.search(r"https?://", son):
        uyarilar.append("atifsiz")
    oran = atif.get("oran")
    if oran is not None and oran < 0.9:
        uyarilar.append("atif_gecersiz")
    if BRIF_SABLON.search(brif) and "doğrulanamayan" not in son.lower():
        uyarilar.append("dogrulanamayanlar_yok")
    return uyarilar


# Puan kapısı, koşuyu açan istemcinin oturum kimliğini kullanır.
OTURUM_DEGISKENLERI = ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID", "CODEX_THREAD_ID", "CODEX_SESSION_ID")


def oturum_kimligi() -> str:
    for ad in OTURUM_DEGISKENLERI:
        deger = os.environ.get(ad, "").strip()
        if deger:
            return deger
    return "yok"


def puanlilar() -> set[str]:
    """Karnede puanı ya da muafiyeti olan koşu kimlikleri."""
    ids: set[str] = set()
    try:
        for satir in KARNE.read_text(encoding="utf-8").splitlines():
            if '"tur": "puan"' in satir or '"tur": "muaf"' in satir:
                try:
                    ids.add(json.loads(satir)["id"])
                except (json.JSONDecodeError, KeyError):
                    pass
    except OSError:
        pass
    return ids


def ciktisiz_hata(kosu_dizini: Path, k: dict) -> bool:
    """Tamamlanmayan ve son mesajı boş koşu: okunacak çıktı yok, puan kuyruğuna girmez (karnede hata olarak kalır)."""
    if k.get("sinif") == "tamam":
        return False
    try:
        return not (kosu_dizini / "son-mesaj.md").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return True


def puansiz_kosular(gun: int = PUANSIZ_GUN, oturum: str | None = None, sayac: dict | None = None) -> list[dict]:
    """Şema 2'den sonra biten, puanlanmamış ve muaf olmayan dış koşular (taslak, iptal ve çıktısız hata hariç).

    `oturum` verilirse yalnız o Claude oturumunun koşuları. `sayac` verilirse listeye girmeyen
    süresi dolmuş (`suresi_dolan`) ve çıktısız hata (`ciktisiz`) sayıları oraya yazılır.
    """
    sinir = datetime.now().astimezone().timestamp() - gun * 86400
    puanli = puanlilar()
    sonuc = []
    if sayac is not None:
        sayac.update(suresi_dolan=0, ciktisiz=0)
    for d in sorted(KOSULAR.glob("*/ozet.json")) if KOSULAR.exists() else []:
        k = oku_json(d)
        if k.get("durum") != "bitti" or k.get("sema", 0) < 2 or k.get("id") in puanli:
            continue
        if k.get("gorevtipi") == "taslak" or k.get("sinif") == "iptal":
            continue
        if (k.get("devir") or {}).get("durum") == "basladi":  # iş yedek koşuda sürdü; puan oraya
            continue
        if oturum is not None and k.get("oturum") != oturum:
            continue
        if ciktisiz_hata(d.parent, k):
            if sayac is not None:
                sayac["ciktisiz"] += 1
            continue
        try:
            if datetime.fromisoformat(k["baslangic"]).timestamp() < sinir:
                if sayac is not None:
                    sayac["suresi_dolan"] += 1
                continue
        except (KeyError, ValueError):
            continue
        sonuc.append({a: k.get(a) for a in ("id", "motor", "model", "gorevtipi", "sinif", "etiket", "baslangic")})
    return sonuc


def ayarlar() -> dict:
    try:
        return tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


# ---------------------------------------------------------------- limitler ve efor seçimi

LIMIT_DIZIN = Path(os.environ.get("ATLAS_LIMIT_DIZIN", STATE.parent))  # ~/.local/state/atlas
CODEX_OTURUMLAR = Path(os.environ.get("ATLAS_CODEX_OTURUMLAR", HOME / ".codex/sessions"))
EFOR_MODEL_ILE = {"gemini"}  # agy'de efor model adının içinde: seviye takma ada çözülür
EFOR_EKI = re.compile(r"-(low|medium|high|xhigh|max)$")  # agy model adının sonundaki efor
GEMINI_KOVALARI = {  # agy durum satırının kova adları (statusline-command.py ile aynı)
    "argon": (("gemini-argon-5h", "gemini-argon-wtu-5h"), ("gemini-argon-wtu-weekly", "gemini-argon-weekly")),
    "gemini": (("gemini-5h",), ("gemini-weekly",)),
    "diger": (("3p-5h",), ("3p-weekly",)),
}


def kalan_yuzde(dugum) -> float | None:
    if not isinstance(dugum, dict) or dugum.get("disabled"):
        return None
    if dugum.get("remaining_fraction") is not None:
        return float(dugum["remaining_fraction"]) * 100
    if dugum.get("remaining_percentage") is not None:
        return float(dugum["remaining_percentage"])
    if dugum.get("used_percentage") is not None:
        return 100 - float(dugum["used_percentage"])
    return None


def limit_dosyasi(ad: str) -> tuple[dict, float | None]:
    """(içerik, yaş saat). Dosya yoksa ({}, None). agy dosyasında yaş, kovaların alındığı andan ölçülür."""
    yol = LIMIT_DIZIN / ad
    try:
        veri = json.loads(yol.read_text(encoding="utf-8"))
        zaman = yol.stat().st_mtime
    except (OSError, json.JSONDecodeError):
        return {}, None
    if ad == "limitler-agy.json":
        z = agy_kota_zamani(veri)
        if z is None:
            return {}, None
        zaman = z
    return veri, (time.time() - zaman) / 3600


CANLI = os.environ.get("ATLAS_LIMIT_CANLI", "1") != "0"  # testler ağ ve agy açmasın diye 0
CC_API = os.environ.get("ATLAS_CC_API", "https://api.commandcode.ai")
CC_AUTH = Path(os.environ.get("ATLAS_CC_AUTH", HOME / ".commandcode/auth.json"))


def limit_yaz(ad: str, veri: dict) -> None:
    LIMIT_DIZIN.mkdir(parents=True, exist_ok=True)
    gecici = LIMIT_DIZIN / f".{ad}.tmp"
    gecici.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    os.replace(gecici, LIMIT_DIZIN / ad)


def commandcode_tazele(zaman_asimi: float = 10) -> str | None:
    """Command Code'un kendi /usage komutunun kullandığı uç noktalar (salt-okur). Hata metni ya da None.
    Anahtar yalnız başlıkta kullanılır, dosyaya yazılmaz."""
    try:
        anahtar = json.loads(CC_AUTH.read_text(encoding="utf-8"))["apiKey"]
    except (OSError, KeyError, json.JSONDecodeError):
        return "Command Code girişi yok (commandcode login)"

    def al(yol: str) -> dict:
        istek = urllib.request.Request(CC_API + yol, headers={
            "Authorization": f"Bearer {anahtar}", "Content-Type": "application/json", "User-Agent": "atlas-ajan-limitler"})
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
            return json.load(yanit)
    try:
        org = (al("/alpha/whoami?limits=1").get("org") or {}).get("id")
        q = f"?orgId={urllib.parse.quote(org)}" if org else ""
        kredi = al("/alpha/billing/credits" + q)
        abone = (al("/alpha/billing/subscriptions" + q).get("data") or {})
    except Exception as hata:  # ağ, 401, JSON: rapor bozulmasın
        return f"Command Code API: {type(hata).__name__}: {str(hata)[:120]}"
    limit_yaz("limitler-commandcode.json", {
        "zaman": simdi(), "kredi": kredi.get("credits") or {}, "pencereler": kredi.get("windowLimits") or {},
        "plan": abone.get("planId"), "donem_baslangic": abone.get("currentPeriodStart"),
        "donem_bitis": abone.get("currentPeriodEnd"), "durum": abone.get("status")})
    return None


def agy_tazele(en_fazla: float = 40) -> str | None:
    """agy'yi prompt vermeden sahte terminalde açar; durum satırı kovaları limitler-agy.json'a yazar, kota harcanmaz."""
    if not shutil.which("agy") or not shutil.which("script"):
        return "agy ya da script (util-linux) yok"
    yol = LIMIT_DIZIN / "limitler-agy.json"
    once = time.time()
    with tempfile.TemporaryDirectory(prefix="atlas-agy-limit-") as dizin:
        surec = subprocess.Popen(["script", "-qfc", "agy", "/dev/null"], cwd=dizin,
                                 env={**os.environ, "BEYIN_INVOKED_BY": "atlas-ajan"}, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        bitis = time.monotonic() + en_fazla
        try:
            while time.monotonic() < bitis and surec.poll() is None:
                if agy_taze(yol, once):  # ilk çizim kovasız gelir; kota sorgusu bitene kadar bekle
                    break
                time.sleep(0.5)
        finally:
            for sinyal in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(surec.pid, sinyal)
                    surec.wait(timeout=3)
                    break
                except ProcessLookupError:
                    break
                except subprocess.TimeoutExpired:
                    continue
    if not agy_taze(yol, once):
        return f"agy {en_fazla:.0f} sn içinde kota yazmadı (giriş gerekebilir)"
    return None


def agy_kota_zamani(veri: dict) -> float | None:
    """Kovaların agy'den gerçekten alındığı an (durum satırı kotasız çizimde eski kovaları korur)."""
    try:
        return datetime.fromisoformat(veri["kota_zamani"]).timestamp() if veri.get("rate_limits") else None
    except (KeyError, TypeError, ValueError):
        return None


def agy_taze(yol: Path, once: float) -> bool:
    try:
        z = agy_kota_zamani(json.loads(yol.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        return False
    return z is not None and z > once


def commandcode_kalan(en_eski_dk: float = 15) -> tuple[float, str] | None:
    """5 saatlik ve haftalık penceredeki en düşük kalan yüzde; önbellek eskiyse canlı tazeler (sessiz)."""
    veri, yas = limit_dosyasi("limitler-commandcode.json")
    if CANLI and (yas is None or yas * 60 > en_eski_dk):
        if commandcode_tazele(zaman_asimi=5) is None:
            veri, yas = limit_dosyasi("limitler-commandcode.json")
    if yas is None or yas * 60 > max(en_eski_dk, 60):
        return None
    sonuc = []
    for ad, dugum in (veri.get("pencereler") or {}).items():
        if isinstance(dugum, dict) and dugum.get("cap"):
            if dugum.get("resetAt") and sifirlanmis(float(dugum["resetAt"]) / 1000):
                continue  # pencere önbellek alındıktan sonra yenilendi: eski doluluk geçersiz
            sonuc.append((100 * (1 - float(dugum.get("used") or 0) / float(dugum["cap"])), ad))
    kredi = veri.get("kredi") or {}
    toplam = sum(float(kredi.get(a) or 0) for a in ("monthlyCredits", "purchasedCredits", "freeCredits"))
    if kredi and toplam < CC_KREDI_ESIK and not sifirlanmis(iso_zaman(veri.get("donem_bitis"))):
        return 0.0, "aylık kredi"
    return min(sonuc) if sonuc else None


def iso_zaman(deger) -> float | None:
    try:
        return datetime.fromisoformat(str(deger).replace("Z", "+00:00")).timestamp() if deger else None
    except ValueError:
        return None


def sifirlanmis(zaman: float | None) -> bool:
    """Kovanın bilinen sıfırlanma anı geçtiyse True; bilinmiyorsa False (veri olduğu gibi kullanılır)."""
    return zaman is not None and zaman <= time.time()


def gemini_kovalari(model: str) -> tuple[tuple, tuple]:
    m = model.lower()
    return GEMINI_KOVALARI["argon" if "argon" in m else "gemini" if "gemini" in m else "diger"]


def gemini_kalan(model: str, en_eski_saat: float = 6) -> tuple[float, str] | None:
    """Modelin kovalarında en düşük kalan yüzde; agy durum satırı verisi taze değilse None."""
    veri, yas = limit_dosyasi("limitler-agy.json")
    if CANLI and (yas is None or yas > 1):
        if agy_tazele() is None:
            veri, yas = limit_dosyasi("limitler-agy.json")
    if yas is None or yas > en_eski_saat:
        return None
    rl = veri.get("rate_limits") or {}
    sonuc = []
    kota_zamani = agy_kota_zamani(veri) or time.time()
    for adaylar in gemini_kovalari(model):
        for ad in adaylar:
            if (y := kalan_yuzde(rl.get(ad))) is not None:
                d = rl[ad]
                sifir = iso_zaman(d.get("reset_time")) or (
                    kota_zamani + float(d["reset_in_seconds"]) if d.get("reset_in_seconds") else None)
                if not sifirlanmis(sifir):  # yenilenmiş kovanın eski doluluğu sayılmaz
                    sonuc.append((y, ad))
                break
    return min(sonuc) if sonuc else None


def codex_oturum_bilgisi(olay_metni: str) -> tuple[str | None, dict | None]:
    """Koşu çıktısındaki thread_id ile Codex rollout dosyasından son model ve rate_limits'i bulur."""
    try:
        thread_id = next((olay.get("thread_id") for olay in satirlar(olay_metni) if isinstance(olay, dict)
                          and olay.get("type") == "thread.started" and isinstance(olay.get("thread_id"), str)
                          and olay["thread_id"].strip()), None)
        if not thread_id:
            return None, None
        dosya = next(CODEX_OTURUMLAR.rglob(f"rollout-*{thread_id}.jsonl"), None)
        if dosya is None:
            return None, None
        model = rate_limits = None
        with dosya.open(encoding="utf-8") as f:
            for satir in f:
                try:
                    olay = json.loads(satir)
                except (json.JSONDecodeError, TypeError):
                    continue
                if not isinstance(olay, dict):
                    continue
                payload = olay.get("payload")
                if not isinstance(payload, dict):
                    continue
                if olay.get("type") == "turn_context" and isinstance(payload.get("model"), str):
                    model = payload["model"]
                elif (olay.get("type") == "event_msg" and payload.get("type") == "token_count"
                      and isinstance(payload.get("rate_limits"), dict)):
                    rate_limits = payload["rate_limits"]
        return model, rate_limits
    except Exception:  # Codex logu opsiyonel metadatasıdır; log okuma koşuyu bozmamalı
        return None, None


def codex_kalan(en_eski_saat: float = 6) -> tuple[float, str] | None:
    """Taze Codex rate_limits içinden geçmiş resetleri atlayıp en düşük kalan kovayı döndürür."""
    veri, yas = limit_dosyasi("limitler-codex.json")
    if yas is None or yas > en_eski_saat:
        return None
    sonuc = []
    rate_limits = veri.get("rate_limits") or {}
    for ad in ("primary", "secondary"):
        dugum = rate_limits.get(ad) if isinstance(rate_limits, dict) else None
        if not isinstance(dugum, dict):
            continue
        try:
            dakika = int(dugum["window_minutes"])
            kalan = 100 - float(dugum["used_percent"])
            sifirlanma = dugum.get("resets_at")
            if sifirlanma is not None and float(sifirlanma) <= time.time():
                continue
        except (KeyError, TypeError, ValueError):
            continue
        ad = {300: "5 saatlik", 10080: "haftalık", 43200: "aylık"}.get(dakika, f"{dakika} dk")
        sonuc.append((kalan, ad))
    return min(sonuc) if sonuc else None


def motor_kalan(motor: str, model: str | None = None) -> tuple[float, str] | None:
    """Kota verisi opsiyoneldir; okuyucu hatası koşuyu engellemez."""
    try:
        if motor == "gemini":
            return gemini_kalan(model or "")
        if motor == "codex":
            return codex_kalan()
        if motor == "commandcode":
            return commandcode_kalan()
    except Exception:
        pass
    return None


def efor_sec(motor: str, gorevtipi: str | None, model: str | None, effort: str | None) -> tuple:
    """(model, effort, kayıt). Bayrak verildiyse dokunmaz; yoksa görev tipine göre seviye, kota azsa bir kademe aşağı."""
    if model or effort:
        return model, effort, {"seviye": "elle", "kaynak": "bayrak", "neden": "yok"}
    a = ayarlar()
    politika = a.get("efor", {})
    harita = a.get(motor, {}).get("efor", {})
    seviye = politika.get(gorevtipi or "")
    if not seviye or not harita.get(seviye):
        return None, None, {"seviye": "varsayilan", "kaynak": "motorlar.toml", "neden": "yok"}
    neden = "yok"
    esik = float(politika.get("kota_esik", 25))
    if seviye == "yuksek" and harita.get("orta") and motor in ("gemini", "commandcode", "codex"):
        kalan = motor_kalan(motor, model_coz(motor, harita["yuksek"]) if motor == "gemini" else None)
        if kalan and kalan[0] < esik:
            seviye, neden = "orta", f"{motor} {kalan[1]} kovasında %{kalan[0]:.0f} kaldı (eşik %{esik:.0f})"
    deger = harita[seviye]
    kayit = {"seviye": seviye, "kaynak": f"gorevtipi:{gorevtipi}", "neden": neden}
    return (deger, None, kayit) if motor in EFOR_MODEL_ILE else (None, deger, kayit)


def model_coz(motor: str, istenen: str | None) -> str:
    """`ucuz`/`guclu` takma adlarını ve boş değeri motorlar.toml'dan çözer.
    Sonra `[<motor>.zorunlu_model]` uygulanır: bayrakla açıkça istense de model oraya yazılana çevrilir."""
    bolum = ayarlar().get(motor, {})
    model = bolum.get("model", "") if not istenen else bolum.get("takma_adlar", {}).get(istenen, istenen)
    return bolum.get("zorunlu_model", {}).get(model, model)


def efor_coz(motor: str, effort: str | None) -> str:
    """Son efor değerine motorun zorunlu eşlemesini uygular; boş değer boş kalır."""
    if not effort:
        return ""
    return ayarlar().get(motor, {}).get("zorunlu_efor", {}).get(effort, effort)


EFOR_SIRASI = ("low", "medium", "high", "xhigh", "max")


def model_efor_politikasi(motor: str, model: str, istenen: str | None, izin: bool = False) -> dict:
    """Zorunlu eforu, model tavanını ve emeklilik işaretini iki koşu yoluna ortak uygular."""
    bolum = ayarlar().get(motor, {})
    effort = efor_coz(motor, istenen)
    sonuc = {"effort": effort}
    if effort != (istenen or ""):
        sonuc["effort_istenen"] = istenen
    tavanlar = bolum.get("efor_tavani", {})
    tavan = tavanlar.get(model, tavanlar.get("*"))
    if effort and tavan and motor not in EFOR_MODEL_ILE:
        if effort not in EFOR_SIRASI or tavan not in EFOR_SIRASI:
            sonuc["efor_tavani"] = "bilinmiyor"
        elif EFOR_SIRASI.index(effort) > EFOR_SIRASI.index(tavan):
            sonuc.update(effort_istenen=istenen, efor_tavani=tavan)
            if izin:
                sonuc["efor_tavan_asildi"] = True
            else:
                sonuc["effort"] = tavan
    if model in bolum.get("emekli", []):
        print(f"uyarı: {model} emekli (yalnız kıyas için)", file=sys.stderr)
        sonuc["model_emekli"] = True
    return sonuc


def git(cwd: Path, *argumanlar: str, kontrol: bool = True, ham: bool = False) -> str:
    """ham=True: çıktı olduğu gibi döner (-z çıktısında baştaki boşluk durum kodunun parçasıdır)."""
    sonuc = subprocess.run(["git", "-C", str(cwd), *argumanlar], capture_output=True, text=True)
    if kontrol and sonuc.returncode != 0:
        raise RuntimeError(f"git {' '.join(argumanlar)}: {sonuc.stderr.strip()}")
    return sonuc.stdout if ham else sonuc.stdout.strip()


def guvensiz_linkler(kok: Path, yollar: list[str]) -> list[str]:
    """İşçinin eklediği/değiştirdiği symlink'lerden mutlak olan, kökten kaçan ya da çözülemeyenler (CWE-59)."""
    kok_cozulmus = kok.resolve()
    kotu = []
    for goreli in yollar:
        yol = kok / goreli
        if not yol.is_symlink():
            continue
        try:
            kacak = Path(os.readlink(yol)).is_absolute() or not yol.resolve().is_relative_to(kok_cozulmus)
        except (OSError, RuntimeError):  # döngüsel bağlantı
            kacak = True
        if kacak:
            kotu.append(goreli)
    return sorted(kotu)


def degisen_yollar(agac: Path, taban: str) -> list[str]:
    """Tabandan bu yana işçinin dokunduğu her yol: kendi commit'leri, indeks, çalışma ağacı, takipsizler."""
    yollar = set(p for p in git(agac, "diff", "--name-only", "-z", taban, ham=True).split("\0") if p)
    yollar |= set(p for p in git(agac, "ls-files", "--others", "--exclude-standard", "-z", ham=True).split("\0") if p)
    return sorted(yollar)


# ---------------------------------------------------------------- adaptörler

def komut_gemini(k: dict, gorev: str, kosu: Path) -> tuple[list[str], str | None, dict]:
    # Kafes açıkken agy'nin --sandbox'ı düşer: dışarıyı engellemiyor, worktree'yi kabuğa salt-okunur
    # yapabilir. Sınırı bwrap koyar. ATLAS_AJAN_KAFES=0 eski düzene döner.
    kafesli = "gemini" in KAFESLI_MOTORLAR and os.environ.get("ATLAS_AJAN_KAFES", "1") != "0"
    komut = [shutil.which("agy") or "agy", *([] if kafesli else ["--sandbox"]),
             "--dangerously-skip-permissions",
             "--mode", "plan" if k["mod"] == "oku" else "accept-edits",
             "--print-timeout", f"{k['zaman_asimi']}s"]
    # Oku kipinde de slash komutları kapalı tutulur; plan dosyası yanıta dönüşmemeli.
    komut.append("--disable-slash-commands")
    if k["model"]:
        komut += ["--model", k["model"]]
    if k["effort"] and EFOR_EKI.search(k["model"] or ""):
        # Model eforu adında taşıyorsa agy ayrıca verilen --effort bayrağını reddeder.
        print(f"uyarı: {k['model']} eforu adında taşıyor; --effort {k['effort']} agy'ye geçirilmedi", file=sys.stderr)
        k["effort_yok_sayildi"] = k["effort"]
    elif k["effort"]:
        komut += ["--effort", k["effort"]]
    if len(gorev.encode()) > ARGV_SINIRI:
        mesaj ={"event": "user", "message": {"role": "user", "content": [{"type": "text", "text": gorev}]}}
        k["cikti_bicimi"] = "stream-json"
        return komut + ["--input-format", "stream-json", "--output-format", "stream-json", "-p", ""], \
            json.dumps(mesaj, ensure_ascii=False) + "\n", {}
    return komut + ["--output-format", "json", "-p", gorev], None, {}


def komut_opencode(k: dict, gorev: str, kosu: Path) -> tuple[list[str], str | None, dict]:
    izin = OPENCODE_OKU if k["mod"] == "oku" else OPENCODE_YAZ
    ortam = {"OPENCODE_CONFIG_CONTENT": json.dumps(
        {"share": "disabled", "autoupdate": False, "permission": izin})}
    model = k["model"] + (f"#{k['effort']}" if k["effort"] and "#" not in k["model"] else "")
    komut = [shutil.which("opencode") or "opencode", "run", "--standalone", "--format", "json"]
    if model:
        komut += ["--model", model]
    if len(gorev.encode()) > ARGV_SINIRI:
        return komut + ["--file", str(kosu / "gorev.md"), "--",
                        "Ekteki gorev.md dosyasındaki görevi eksiksiz uygula."], None, ortam
    return komut + ["--", gorev], None, ortam  # "--": "-" ile başlayan brif bayrak sanılmasın


def komut_commandcode(k: dict, gorev: str, kosu: Path) -> tuple[list[str], str | None, dict]:
    komut = [shutil.which("commandcode") or "commandcode", "--output-format", "json", "--trust",
             "--skip-onboarding", "--no-session", "--no-auto-update",
             *(["--permission-mode", "standard"] if k["mod"] == "oku" else ["--yolo"])]
    # 1.66.0 -p kipinde `--permission-mode yolo` yok sayılıyor, yazma araçları reddediliyor.
    if k["model"]:
        komut += ["--model", k["model"]]
    if k["effort"]:
        komut += ["--effort", k["effort"]]
    if len(gorev.encode()) > ARGV_SINIRI:
        return komut + ["-p", "Çalışma dizinindeki görevi şu dosyadan oku ve eksiksiz uygula: "
                        + str(kosu / "gorev.md")], None, {}
    return komut + ["-p", gorev], None, {}


def vault_kimlik_belgesi(dizin: str) -> bool:
    """Çalışma dizininin AGENTS.md'si Demo Defter yönlendiricisi mi (vault ya da vault worktree'si)."""
    try:
        with (Path(dizin) / "AGENTS.md").open(encoding="utf-8") as f:
            return f.readline().strip() == "# Demo Defter"
    except (OSError, UnicodeError):
        return False


def komut_codex(k: dict, gorev: str, kosu: Path) -> tuple[list[str], str | None, dict]:
    komut = [shutil.which("codex") or "codex", "exec", "--json", "--skip-git-repo-check",
             "-s", "read-only" if k["mod"] == "oku" else "workspace-write",
             "-C", k["calisma_dizini"], "-o", str(kosu / "codex-son.md")]
    ortam = {}
    if k["mod"] != "oku":
        # workspace-write /tmp'yi açık bırakıyor.
        # /tmp kapatılır; geçici dosyalar koşuya özel tmp/'ye gider (TMPDIR yazılabilir kök sayılır).
        gecici = kosu / "tmp"
        gecici.mkdir(exist_ok=True)
        komut += ["-c", "sandbox_workspace_write.exclude_slash_tmp=true",
                  "-c", "sandbox_workspace_write.exclude_tmpdir_env_var=false",
                  "-c", "sandbox_workspace_write.network_access=false"]
        ortam["TMPDIR"] = str(gecici)
    if vault_kimlik_belgesi(k["calisma_dizini"]):
        # Demo Defter yönergesindeki kimlik ve hafıza protokolünü işçiye aktarma.
        komut += ["-c", "project_doc_max_bytes=0"]
    if k["model"]:
        komut += ["-m", k["model"]]
    if k["effort"]:
        komut += ["-c", f"model_reasoning_effort={k['effort']}"]
    if len(gorev.encode()) > ARGV_SINIRI:
        return komut + ["-"], gorev, ortam
    return komut + ["--", gorev], None, ortam


def satirlar(metin: str):
    for satir in metin.splitlines():
        satir = satir.strip()
        if not satir:
            continue
        try:
            yield json.loads(satir)
        except json.JSONDecodeError:
            continue


def coz_gemini(cikti: str, k: dict, kosu: Path) -> tuple[str, dict, str]:
    """(son mesaj, token kullanımı, hata metni ya da '')"""
    olaylar = list(satirlar(cikti))
    if not olaylar:
        return "", {}, "agy çıktısı JSON değil"
    son = olaylar[-1]
    if k.get("cikti_bicimi") == "stream-json":
        son = next((o for o in reversed(olaylar)
                    if "response" in o or o.get("type") == "result" or o.get("event") == "result"), son)
    # agy stream-json son olayında yanıt, status ve usage alanları result içindedir.
    if isinstance(son.get("result"), dict):
        son = son["result"]
    yanit = son.get("response") or son.get("result") or ""
    if not isinstance(yanit, str):
        yanit = json.dumps(yanit, ensure_ascii=False)
    hata = ""
    if son.get("status") not in (None, "SUCCESS"):
        hata = f"agy durumu {son.get('status')}: {(son.get('error') or yanit)[:500]}"
    elif len(yanit) < 600 and AGY_HATA.search(yanit):  # kısa yanıt = hata iletisi; uzun cevap konuyu anlatıyor olabilir
        hata = yanit[:500]
    return yanit, son.get("usage") or {}, hata


def coz_opencode(cikti: str, k: dict, kosu: Path) -> tuple[str, dict, str]:
    adimlar: list[list[str]] = []
    kullanim = {"input": 0, "output": 0, "reasoning": 0, "cache_read": 0}
    hata = ""
    for olay in satirlar(cikti):
        tur = olay.get("type")
        parca = olay.get("part") or {}
        if tur == "step_start":
            adimlar.append([])
        elif tur == "text" and parca.get("text"):
            if not adimlar:
                adimlar.append([])
            adimlar[-1].append(parca["text"])
            hata = ""  # hatadan sonra gelen metin: motor toparlandı
        elif tur == "step_finish":
            tok = parca.get("tokens") or {}
            for anahtar in ("input", "output", "reasoning"):
                kullanim[anahtar] += tok.get(anahtar) or 0
            kullanim["cache_read"] += (tok.get("cache") or {}).get("read") or 0
        elif tur == "error":
            bilgi = olay.get("error") or {}
            hata = f"{bilgi.get('type', 'hata')}: {bilgi.get('message', '')}".strip()
    son = next(("\n".join(a) for a in reversed(adimlar) if a), "")
    return son, kullanim, hata


def commandcode_gercek_modeller(metin: str) -> list[str]:
    modeller: list[str] = []
    gorulen: set[str] = set()
    for olay in satirlar(metin):
        if olay.get("type") == "event":
            ic = olay.get("event")
            if isinstance(ic, dict) and ic.get("type") in ("model_request_start", "model_request_end"):
                model = ic.get("model")
                if isinstance(model, str) and model.strip() and model not in gorulen:
                    gorulen.add(model)
                    modeller.append(model)
    return modeller


def coz_commandcode(cikti: str, k: dict, kosu: Path) -> tuple[str, dict, str]:
    son, kullanim, hata = "", {}, ""
    for olay in satirlar(cikti):
        if olay.get("type") == "result":
            son = olay.get("finalText") or son
            kullanim = olay.get("usage") or kullanim
            if olay.get("subtype") == "error":
                hata = str(olay.get("error") or "commandcode hatası")
            elif olay.get("stopReason") == "permission_denied":  # subtype success olsa da işlem reddedildi
                hata = ("commandcode izin reddetti (stopReason permission_denied; çalışma dizini dışındaki dosya "
                        "ya da izinsiz araç): işi cwd içindeki dosyalarla yeniden ver")
        elif olay.get("type") == "event":
            ic = olay.get("event") or {}
            if ic.get("type") == "run_error":
                hata = hata or (ic.get("error") or {}).get("message", "commandcode hatası")
    return son, kullanim, hata


def coz_codex(cikti: str, k: dict, kosu: Path) -> tuple[str, dict, str]:
    kullanim, hata, gecici, son = {}, "", "", ""
    for olay in satirlar(cikti):
        tur = olay.get("type")
        if tur == "turn.completed":
            kullanim = olay.get("usage") or kullanim
            gecici = ""  # yeniden bağlanma gibi ara hatalar tamamlanan turda geçersiz
        elif tur == "turn.failed":
            bilgi = olay.get("error") or {}
            kod = str(bilgi.get("code") or "")
            mesaj = bilgi.get("message") or ""
            if KOTA_KODU.fullmatch(kod):
                hata = f"{kod}\n{mesaj}".rstrip()
            else:
                hata = mesaj or gecici or "codex turu başarısız"
        elif tur == "error":
            mesaj = olay.get("message") or ""
            if (mesaj.strip() and not mesaj.lstrip().startswith("Reconnecting...")
                    and CODEX_GECIS_UYARISI not in mesaj):
                gecici = mesaj
        elif tur == "item.completed":
            oge = olay.get("item") or {}
            if oge.get("type") == "agent_message":
                son = oge.get("text", son)
    dosya = kosu / "codex-son.md"
    if dosya.exists() and dosya.read_text(encoding="utf-8").strip():
        son = dosya.read_text(encoding="utf-8")
    return son, kullanim, hata or gecici


def kafesle(komut: list[str], k: dict, ortam: dict, *, kabul: bool = False) -> tuple[list[str], dict]:
    """Motoru veya kabul komutunu bwrap ile sarar. bwrap yoksa SystemExit."""
    bwrap = shutil.which("bwrap")
    if not bwrap:
        raise SystemExit("kafes: bwrap bulunamadı; kafesli motor kafessiz çalıştırılmaz")
    ev = Path.home()
    cwd = k["calisma_dizini"]
    calisma = Path(cwd)
    gecici_kokler = (Path("/tmp"), Path("/run" if kabul else f"/run/user/{os.getuid()}"), ev)
    arg = [bwrap, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for kok in gecici_kokler:
        arg += ["--tmpfs", str(kok)]
    if kabul:
        # Göreli PATH girdisi, çalışma dizini değişince başka bir çalıştırılabilir dosyaya dönüşmesin.
        arg[0] = os.path.abspath(bwrap)
        if k.get("agac"):
            arg += ["--bind", k["agac"], k["agac"]]
        elif any(calisma != kok and calisma.is_relative_to(kok) for kok in gecici_kokler):
            arg += ["--ro-bind", cwd, cwd]
        # Worktree'deki .git dosyası ortak dizine işaret eder. Kaynak ağacın tamamını açma.
        ortak = git(Path(k.get("depo") or cwd), "rev-parse", "--path-format=absolute", "--git-common-dir",
                    kontrol=False)
        if ortak and Path(ortak).is_dir() and any(
                Path(ortak) != kok and Path(ortak).is_relative_to(kok) for kok in gecici_kokler):
            arg += ["--ro-bind", ortak, ortak]
        yol = ortam.get("PATH", os.defpath)
        if KABUL_VENV.is_dir():
            arg += ["--ro-bind", str(KABUL_VENV), str(KABUL_VENV)]
            yol = f"{KABUL_VENV / 'bin'}{os.pathsep}{yol}"
        arg += ["--remount-ro", "/run", "--remount-ro", str(ev), "--chdir", cwd, "--unshare-all", "--unshare-net",
                "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session", "--"]
        temiz = {"PATH": yol, "LANG": ortam.get("LANG", "C.UTF-8"),
                 "HOME": str(ev), "TMPDIR": "/tmp", "BEYIN_INVOKED_BY": BAYRAK}
        return arg + komut, temiz
    motor = k.get("motor", "gemini")
    duzen = KAFES_EV[motor]
    kosu = KOSULAR / k.get("id", "-")
    if motor == "commandcode":
        ayar = ev / ".commandcode/config.json"
        asama = Path(tempfile.mkdtemp(prefix="commandcode-kafes-", dir=kosu))
        if ayar.is_file():
            shutil.copyfile(ayar, asama / ayar.name)
        # Command Code ayarı rename ile günceller; dizin katmanı dosyanın yerini alabilmesini sağlar.
        arg += ["--overlay-src", str(asama), "--tmp-overlay", str(ayar.parent)]
    for ad in duzen["katman"]:
        if (ev / ad).is_dir():
            arg += ["--overlay-src", str(ev / ad), "--tmp-overlay", str(ev / ad)]
    for ad in duzen["salt_okunur"]:
        if (ev / ad).exists():
            arg += ["--ro-bind", str(ev / ad), str(ev / ad)]
    if komut and Path(komut[0]).is_relative_to(ev):  # ~/.local/bin bağlantısı kafeste yok: gerçek dosyayı çağır
        komut = [str(Path(komut[0]).resolve()), *komut[1:]]
    if k.get("id") and (kosu / "gorev.md").exists():  # uzun brifte işçi görevi bu dosyadan okur
        arg += ["--ro-bind", str(kosu / "gorev.md"), str(kosu / "gorev.md")]
    # Depo salt-okunur (worktree'nin .git'i depo/.git/worktrees/<id>'yi gösterir); oku kipinde
    # çalışma dizininin deposu. Sonra worktree yazılabilir olarak üstüne oturur.
    depo = k.get("depo")
    if not depo:
        r = subprocess.run(["git", "-C", k["calisma_dizini"], "rev-parse", "--show-toplevel"],
                           capture_output=True, text=True)
        depo = r.stdout.strip() if r.returncode == 0 else k["calisma_dizini"]
    arg += ["--ro-bind", depo, depo]
    # Depo kendisi bir worktree ise (nöbet işçisi nöbet worktree'sinden açılır) git'in ortak dizini
    # deponun dışında, çoğu zaman gizli ev dizinindedir; o da salt-okunur bağlanmazsa işçi git'i
    # hiç göremez.
    r = subprocess.run(["git", "-C", depo, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True)
    ortak = r.stdout.strip() if r.returncode == 0 else ""
    if ortak and Path(ortak).is_dir() and not Path(ortak).resolve().is_relative_to(Path(depo).resolve()):
        arg += ["--ro-bind", ortak, ortak]
    if k.get("agac"):
        arg += ["--bind", k["agac"], k["agac"]]
    if motor == "gemini":
        kancalar = [Path(kok) / ".agents/hooks.json" for kok in dict.fromkeys((depo, k.get("agac"))) if kok]
        kancalar = [yol for yol in kancalar if yol.is_file()]
        if kancalar:
            bos_kanca = kosu / "gemini-kafes-hooks.json"
            # BEYIN_INVOKED_BY ile zaten atlanan proje kancalarını worktree bağının üstünde gölgele.
            yaz_json(bos_kanca, {})
            for yol in kancalar:
                arg += ["--ro-bind", str(bos_kanca), str(yol)]
    arg += ["--chdir", k["calisma_dizini"], "--unshare-all", "--share-net", "--die-with-parent",
            "--new-session", "--setenv", "TMPDIR", "/tmp", "--"]
    temiz = {a: d for a, d in ortam.items() if not KAFES_ORTAM_SIL.search(a)}
    temiz["TMPDIR"] = "/tmp"
    return arg + komut, temiz


ADAPTORLER = {
    "gemini": (komut_gemini, coz_gemini),
    "opencode": (komut_opencode, coz_opencode),
    "commandcode": (komut_commandcode, coz_commandcode),
    "codex": (komut_codex, coz_codex),
}


def siniflandir(donus: int | None, hata: str, stderr: str, son: str, *, motor: str = "") -> str:
    if not hata and donus in (0, None) and son.strip():
        return "tamam"

    iletiler = hata.splitlines() + stderr.splitlines()
    for ileti in iletiler:
        if KOTA_KODU.search(ileti) or KOTA_KAPASITE.search(ileti):
            return "kota"
        if motor == "commandcode" and CC_EK_KULLANIM.search(ileti):
            return "kota"
        if any(KOTA.search(cumle) and not HIZ_PENCERESI.search(cumle)
               for cumle in KOTA_CUMLE_SINIRI.split(ileti)):
            return "kota"

    if motor == "codex" and not hata.startswith("Reconnecting...") and CODEX_GECIS_UYARISI not in hata:
        if kesif := YONLENDIRME.search(hata):
            return "yonlendirme_zaman_asimi" if kesif[1].lower() == "timed out" else "yonlendirme_kesfi"

    iletiler = [ileti for ileti in iletiler if CODEX_GECIS_UYARISI not in ileti]
    if motor == "gemini" and any(KIMLIK_ON_ASAMA.search(ileti) for ileti in iletiler):
        return "kimlik_on_asama"
    if any(GIRIS.search(ileti) for ileti in iletiler):
        return "giris"
    if any(HTTP_429.search(ileti) or HIZ_SINIRI.search(ileti) or KOTA.search(ileti) for ileti in iletiler):
        return "hiz_siniri_429"
    return "motor_hatasi"


# ---------------------------------------------------------------- koşu yaşam döngüsü

def yeni_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)


BRIF_CWD = re.compile(r"(?m)^[ \t*_>-]*Çalışma dizini[ \t*_]*:[ \t]*(/\S+)")
BRIF_MOD = re.compile(r"(?m)^[ \t*_>-]*(?:Çalışma dizini[ \t*_]*:[^\n]*?)?\bMod[ \t*_]*:[ \t]*(oku|yaz)\b")


def brif_kapilari(args: argparse.Namespace, gorev: str, cwd: Path, alanlar: dict) -> None:
    """Brifte yazan ile bayrakların çelişmesi ve geçersiz şablon başlığı koşuyu başlatmadan durdurur."""
    sab = BRIF_SABLON.search(gorev)
    if sab:
        tip, surum = sab[1], int(sab[2])
        if tip not in GOREV_TIPLERI or surum not in sablon_surumleri(tip):
            raise SystemExit(f"brifteki şablon başlığı geçersiz: {alanlar['sablon']} (mevcut: atlas-ajan sablon)")
        if sab[3] and int(sab[3]) not in sablon_surumleri("ortak"):
            raise SystemExit(f"brifteki şablon başlığında ortak blok sürümü yok: ortak-v{sab[3]}")
    m = BRIF_CWD.search(gorev)
    if m and Path(m[1].rstrip(".,;:)")).expanduser().resolve() != cwd:
        raise SystemExit(f"brifte 'Çalışma dizini: {m[1]}' yazıyor ama --cwd {cwd}; işçi brife bakar, ikisini eşitle")
    m = BRIF_MOD.search(gorev)
    if m and m[1] != args.mod:
        raise SystemExit(f"brifte 'Mod: {m[1]}' yazıyor ama --mod {args.mod}; ikisini eşitle")


def korunan_temas(motor: str, cwd: Path, gorev: str, baglam: list[str]) -> list[str]:
    """motorlar.toml `[<motor>] korunan_kokler`: çalışma dizini, bağlam dosyası ya da brif metni bu köklere değiyorsa onları döndürür."""
    kokler = [VAULT if k == "%VAULT%" else Path(k).expanduser()
              for k in ayarlar().get(motor, {}).get("korunan_kokler", [])]
    temas = []
    for kok in kokler:
        cozulmus = kok.resolve()
        icinde = any(Path(y).resolve().is_relative_to(cozulmus) for y in [cwd, *baglam])
        kapsiyor = cozulmus.is_relative_to(cwd)  # cwd kökün üstündeyse işçi kökü de okuyabilir
        if icinde or kapsiyor or str(kok) in gorev or str(cozulmus) in gorev:
            temas.append(str(kok))
    return temas


def kosu_kota_sec(args: argparse.Namespace, cwd: Path, gorev: str, alanlar: dict) -> tuple:
    """Son motoru/modeli kapılardan önce belirler; henüz koşu dizini açılmaz."""
    politika = ayarlar().get("kota", {})
    dolu = float(politika.get("dolu", 1))
    uyari = float(politika.get("uyari", 15))
    min_kosu = int(politika.get("karne_min_kosu", 3))
    min_puan = float(politika.get("karne_min_puan", 0.5))
    tip = getattr(args, "gorevtipi", None) or "belirtilmedi"
    nobet = getattr(args, "nobet", False)
    if nobet and not nobete_uygun(args.motor):
        raise SystemExit(f"nöbet kipinde {args.motor} çalışmaz: işlem öncesi sınırı yok ya da kafes kapalı "
                         f"(nöbete uygun: {', '.join(sorted(m for m in MOTORLAR if nobete_uygun(m))) or 'yok'})")
    devir = getattr(args, "kota_devri", None)  # koşu içinde kota hatası: istenen motor dolu sayılır

    def sec(motor, model, effort):
        model, effort, efor = efor_sec(motor, tip, model, effort)
        kalan = motor_kalan(motor, model_coz(motor, model))
        kontrol = {"durum": "bilinmiyor"} if kalan is None else {
            "durum": "dolu" if kalan[0] < dolu else "uyari" if kalan[0] < uyari else "tamam",
            "kalan": kalan[0], "kova": kalan[1]}
        return model, effort, efor, kontrol

    model, effort, efor, kontrol = sec(args.motor, args.model, args.effort)
    if kontrol["durum"] != "dolu" and not devir:
        if kontrol["durum"] == "uyari":
            print(f"uyarı: {args.motor} {kontrol['kova']} kovasında %{kontrol['kalan']:g} kaldı", file=sys.stderr)
        return model, effort, efor, {"kota_kontrol": kontrol}

    istenen = aday_anahtari(args.motor, model_coz(args.motor, model))
    neden = devir["neden"] if devir else f"{istenen} {kontrol['kova']} %{kontrol['kalan']:g}"
    haric = {istenen, *(devir or {}).get("haric", [])}
    puanlar = {motor: [] for motor in MOTORLAR}
    son_puan: dict = {}
    try:
        with KARNE.open(encoding="utf-8") as f:
            for satir in f:
                try:
                    k = json.loads(satir)
                except json.JSONDecodeError:
                    continue
                if (isinstance(k, dict) and k.get("tur") == "puan" and k.get("motor") in puanlar
                        and k.get("puanlayan", "baskan") == "baskan"  # denetçi puanı yönlendirme oranına girmez
                        and k.get("gorevtipi", "belirtilmedi") == tip
                        and k.get("karar") in ("kabul", "kismi", "red")):
                    son_puan[k.get("id") or f"_{len(son_puan)}"] = k  # yeniden puanlamada son karar geçerli
    except OSError:
        pass
    for k in son_puan.values():
        puanlar[k["motor"]].append({"kabul": 1, "kismi": 0.5, "red": 0}[k["karar"]])
    karne = {m: [sum(p) / len(p) if len(p) >= min_kosu and p else 0.5, len(p)]
             for m, p in puanlar.items()}
    adaylar, elemeler, kotasi_olan = [], [], []
    sira = politika.get("yedek_sira", ["codex", "gemini", "commandcode", "opencode", "gemini:claude"])
    for anahtar in dict.fromkeys(sira):
        motor, _, takma = anahtar.partition(":")
        if anahtar in haric or motor not in MOTORLAR:
            continue
        sonuc = sec(motor, takma or None, None)
        kota = sonuc[3]
        gerekceler = [] if not nobet or nobete_uygun(motor) else ["nöbete uygun değil"]
        if kota["durum"] == "dolu":
            gerekceler.append(f"{kota['kova']} %{kota['kalan']:g}")
        elif kota["durum"] != "bilinmiyor":
            kotasi_olan.append(motor)
        ortalama, sayi = karne[motor]
        if sayi >= min_kosu and ortalama < min_puan:
            gerekceler.append(f"karne {ortalama:g} ({sayi} koşu)")
        if motor == "opencode" and korunan_temas(motor, cwd, gorev, alanlar["baglam"]):
            gerekceler.append("korunan yola temas")
        if gerekceler:
            elemeler.append(f"{anahtar}: {', '.join(gerekceler)}")
        else:
            adaylar.append((anahtar, motor, sonuc))
    if any(a[0] == "gemini" for a in adaylar):  # Gemini modelleri duruyorken agy Sonnet'i harcanmaz
        elemeler += [f"{a[0]}: Gemini kotası var" for a in adaylar if a[0] in SON_CARE]
        adaylar = [a for a in adaylar if a[0] not in SON_CARE]
    if getattr(args, "motor_sabit", False):
        print(f"{istenen} {kontrol['kova']} kovasında %{kontrol['kalan']:g} kaldı; koşu başlatılmadı; "
              f"kotası olan motorlar: {', '.join(kotasi_olan) or 'bilinen yok'}", file=sys.stderr)
        raise SystemExit(3)
    if not adaylar:
        print(f"{neden}; uygun yedek yok: {'; '.join(elemeler) or 'yedek sırası boş'}", file=sys.stderr)
        raise SystemExit(3)
    adaylar.sort(key=lambda aday: (aday[0] in SON_CARE, -karne[aday[1]][0]))  # kararlı: eşitlikte sıra korunur
    secilen, args.motor, (model, effort, efor, kontrol) = adaylar[0]
    print(f"uyarı: {neden}; koşu {secilen} adayına devredildi", file=sys.stderr)
    return model, effort, efor, {"kota_kontrol": kontrol, "motor_degisimi": {
        "istenen": istenen, "secilen": secilen, "neden": neden, "karne": karne,
        "an": "kosu_ici" if devir else "kosu_oncesi"}}


def hazirla(args: argparse.Namespace) -> dict:
    cwd = Path(args.cwd).expanduser().resolve()
    if not cwd.is_dir():
        raise SystemExit(f"çalışma dizini yok: {cwd}")
    gorev = Path(args.gorev).read_text(encoding="utf-8") if args.gorev != "-" else sys.stdin.read()
    ozet_donus = getattr(args, "ozet_donus", False)
    if ozet_donus:
        gorev = gorev.removesuffix(OZET_DONUS_BRIFI)
    if not gorev.strip():
        raise SystemExit("görev boş")
    alanlar = brif_alanlari(gorev)
    bayrak_metni = "\n".join(getattr(args, a, None) or "" for a in ("kabul", "sinir", "neden"))
    alanlar["gizli"] = sorted(set(alanlar["gizli"]) | set(sir_tara(bayrak_metni)))
    if alanlar["gizli"] and not getattr(args, "gizli_izin", False):
        raise SystemExit(f"brifte olası sır var ({', '.join(alanlar['gizli'])}); dış motora gitmedi. "
                         "Sırrı çıkar; gerçekten gerekiyorsa --gizli-izin ver")
    ic = getattr(args, "ic_kosu", False)  # taslak: brif, başka koşunun gorev.md'sini alıntılar
    if ic:
        alanlar["sablon"], alanlar["sablon_tip"] = "ic-kosu", None
    else:
        brif_kapilari(args, gorev, cwd, alanlar)
    if alanlar["sablon_bos"] and not ic and not getattr(args, "sablon_bos_izin", False):
        raise SystemExit(f"brifte {alanlar['sablon_bos']} doldurulmamış şablon alanı var ({BOS_ALAN}…}}}}); "
                         "dış motora gitmedi. Doldur; bilerek gönderiyorsan --sablon-bos-izin ver")
    sablon_tip = alanlar.pop("sablon_tip")
    if not getattr(args, "gorevtipi", None) and sablon_tip in GOREV_TIPLERI:
        args.gorevtipi = sablon_tip
    args.model, args.effort, efor_secimi, kota_kaydi = kosu_kota_sec(args, cwd, gorev, alanlar)
    if args.motor == "commandcode" and args.mod == "oku" and not ic:
        disari = [y for y in alanlar["baglam"] if not Path(y).resolve().is_relative_to(cwd)]
        if disari:
            raise SystemExit("Command Code oku modu yalnız çalışma dizininin içini okur; brifteki şu dosyalar "
                             f"{cwd} dışında: {', '.join(disari[:5])}. Kopyala ya da --cwd'yi ortak üst dizin yap")
    if not ic and not getattr(args, "veri_izin", False):
        korunan = korunan_temas(args.motor, cwd, gorev, alanlar["baglam"])
        if korunan:
            raise SystemExit(f"{args.motor} ücretsiz katmanı içeriği hizmet geliştirmede kullanabilir; brif korunan "
                             f"yola dokunuyor: {', '.join(korunan[:5])}. Başka motora ver ya da bilerek "
                             "gönderiyorsan --veri-izin ver")
    onceki = getattr(args, "onceki", None)
    zincir = []
    if onceki:
        on = oku_json(KOSULAR / onceki / "ozet.json")
        if not on:
            raise SystemExit(f"önceki koşu yok: {onceki}")
        zincir = [*on.get("zincir", []), onceki]
    bolum = ayarlar().get(args.motor, {})
    effort_istenen = args.effort or bolum.get("effort", "")
    kimlik = yeni_id()
    kosu = KOSULAR / kimlik
    kosu.mkdir(parents=True)
    # Koşu içi kota devri aynı çağrıyı yedek motorla yeniden kurar; ham bayraklar yalnız yerelde, 0600.
    cagri = {a: v for a, v in vars(args).items()
             if a not in ("f", "komut", "gorev", "arka", "bekle", "kota_devri") and isinstance(v, (str, int, float, bool, type(None)))}
    kabul_komut = getattr(args, "kabul_komut", None) or []
    cagri["kabul_komut"] = kabul_komut
    ozel_yaz(kosu / "cagri.json", json.dumps({**cagri, "cwd": str(cwd)}, ensure_ascii=False))
    kabul_satiri, sinir_satiri = BRIF_KABUL.search(gorev), BRIF_SINIR.search(gorev)
    kayit_alanlari = {"kabul": getattr(args, "kabul", None) or (kabul_satiri[1].strip() if kabul_satiri else "belirtilmedi"),
                      "sinir": getattr(args, "sinir", None) or (sinir_satiri[1].strip() if sinir_satiri else "belirtilmedi"),
                      "neden": getattr(args, "neden", None) or "belirtilmedi",
                      "etiket": args.etiket or ""}
    maske_kaydi = kimlik_brif_yaz(kosu, gorev, getattr(args, "maske_kapali", False), alanlar=kayit_alanlari,
                                  son_ek=OZET_DONUS_BRIFI if ozet_donus else "")
    alanlar.update({a: sir_maskele(kayit_alanlari[a])[:500] for a in ("kabul", "sinir")})
    k = {
        "id": kimlik, "motor": args.motor, "model": model_coz(args.motor, args.model),
        "mod": args.mod, "maske": maske_kaydi,
        "etiket": sir_maskele(kayit_alanlari["etiket"]), "kaynak_dizin": str(cwd), "calisma_dizini": str(cwd),
        "zaman_asimi": args.zaman_asimi, "durum": "hazirlaniyor", "baslangic": simdi(),
        "sema": SEMA_SURUM, "proje": proje_adi(cwd), "oturum": oturum_kimligi(),
        "takma": args.model or "", "zincir": zincir, "deneme": len(zincir) + 1,
        "gorevtipi": getattr(args, "gorevtipi", None) or "belirtilmedi", "ust": getattr(args, "ust", None) or "yok",
        "neden": sir_maskele(kayit_alanlari["neden"]), "efor_secimi": efor_secimi, **alanlar, **kota_kaydi,
        "ozet_donus": ozet_donus, "kabul_komut": kabul_komut,
        "risk": getattr(args, "risk", "O"),
    }
    k.update(model_efor_politikasi(args.motor, k["model"], effort_istenen,
                                  getattr(args, "efor_izin", False)))
    if args.mod == "yaz":
        try:
            ust = Path(git(cwd, "rev-parse", "--show-toplevel"))
            taban = git(ust, "rev-parse", "--verify", "HEAD")
        except RuntimeError:
            shutil.rmtree(kosu)
            raise SystemExit(f"yaz modu en az bir commit'i olan git deposu ister: {cwd}")
        agac = AGACLAR / kimlik
        AGACLAR.mkdir(parents=True, exist_ok=True)
        git(ust, "worktree", "add", "-q", "-b", f"atlas-ajan/{kimlik}", str(agac), taban)
        k.update(depo=str(ust), taban=taban, dal=f"atlas-ajan/{kimlik}", agac=str(agac),
                 calisma_dizini=str(agac / cwd.relative_to(ust)),
                 ana_agac_kirli=bool(git(ust, "status", "--porcelain")))
    else:
        try:
            k["taban"] = git(cwd, "rev-parse", "--verify", "HEAD")
        except (RuntimeError, OSError):
            k["taban"] = "git-yok"
    yaz_json(kosu / "ozet.json", k)
    return k


def iptal_istendi(kosu: Path) -> bool:
    return (kosu / "iptal").exists()


def yurut(kimlik: str) -> None:
    """Ayrık süreçte çalışır; ne olursa olsun ozet.json'u `bitti` bırakır. ozet.json'a yalnız bu süreç yazar."""
    kosu = KOSULAR / kimlik
    k = oku_json(kosu / "ozet.json")
    k["yurutucu_pid"] = os.getpid()
    yaz_json(kosu / "ozet.json", k)
    try:
        _yurut(kosu, k)
    except BaseException as hata:  # kayıt bırakmadan ölme: bekle() sonsuza kadar beklemesin
        k.update(durum="bitti", sinif="iptal" if iptal_istendi(kosu) else "motor_hatasi",
                 hata=f"yürütücü hatası: {type(hata).__name__}: {hata}"[:1500], bitis=simdi())
        if k.get("ozet_donus"):
            with contextlib.suppress(OSError, RuntimeError):
                ozet_donus_yaz(kosu, k)
        yaz_json(kosu / "ozet.json", k)
        karneye_ekle(kosu_kaydi(k))
        raise


def _yurut(kosu: Path, k: dict) -> None:
    if iptal_istendi(kosu):
        raise KeyboardInterrupt("başlamadan iptal")
    gorev = (kosu / "gorev.md").read_text(encoding="utf-8")
    komut_kur, coz = ADAPTORLER[k["motor"]]
    komut, girdi, ek_ortam = komut_kur(k, gorev, kosu)
    # PWD de taşınır: OpenCode proje kökünü süreç cwd'sinden değil PWD'den okuyor.
    ortam = {**os.environ, **ek_ortam, "BEYIN_INVOKED_BY": BAYRAK, "DISABLE_AUTOUPDATER": "1",
             "PWD": k["calisma_dizini"]}
    if k["motor"] in KAFESLI_MOTORLAR and os.environ.get("ATLAS_AJAN_KAFES", "1") != "0":
        komut, ortam = kafesle(komut, k, ortam)
        k["kafes"] = "bwrap"
    (kosu / "komut.json").write_text(json.dumps(
        [p if len(p) < 300 else p[:300] + "…" for p in komut], ensure_ascii=False), encoding="utf-8")
    baslangic = time.monotonic()
    k["calisma_baslangic"] = simdi()
    with open(kosu / "olaylar.jsonl", "wb") as cikti, open(kosu / "stderr.log", "wb") as hata_dosyasi:
        surec = subprocess.Popen(komut, cwd=k["calisma_dizini"], env=ortam, start_new_session=True,
                                 stdin=subprocess.PIPE if girdi else subprocess.DEVNULL,
                                 stdout=cikti, stderr=hata_dosyasi)
        k.update(durum="calisiyor", pid=surec.pid)
        yaz_json(kosu / "ozet.json", k)
        if girdi:
            try:
                surec.stdin.write(girdi.encode())
                surec.stdin.close()
            except BrokenPipeError:  # motor girdiyi okumadan çıktı; sınıfı çıktısı belirler
                pass
        zaman_asti = False
        try:
            donus = surec.wait(timeout=k["zaman_asimi"])
        except subprocess.TimeoutExpired:
            zaman_asti = True
            os.killpg(surec.pid, signal.SIGTERM)
            try:
                surec.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(surec.pid, signal.SIGKILL)
            donus = surec.wait()
        try:  # motorun bıraktığı arka plan çocukları teslimden önce gitsin (add -A sonrası sızıntı olmasın)
            os.killpg(surec.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    sure = round(time.monotonic() - baslangic, 1)
    metin = (kosu / "olaylar.jsonl").read_text(encoding="utf-8", errors="replace")
    stderr = (kosu / "stderr.log").read_text(encoding="utf-8", errors="replace")
    son, kullanim, hata = coz(metin, k, kosu)
    son = kimlik_cevap_yaz(kosu, son, k)
    if iptal_istendi(kosu):
        sinif = "iptal"
    elif zaman_asti:
        sinif = "zaman_asimi"
    elif k["motor"] == "gemini" and re.search(r"antigravity-cli/brain/[^/\s)]+/implementation_plan\.md", son):
        sinif = "plan_dondu"
        hata = "agy cevap yerine plan dosyası döndürdü"
    else:
        sinif = siniflandir(donus, hata, stderr, son, motor=k["motor"])
    k.update(durum="bitti", sinif=sinif, cikis_kodu=donus, sure_sn=sure, kullanim=kullanim,
             hata=(hata or (stderr.strip()[-1500:] if sinif != "tamam" else ""))[:1500],
             bitis=simdi(),
             model_gercek=commandcode_gercek_modeller(metin) if k.get("motor") == "commandcode" else None)
    if k.get("motor") == "codex":
        model, rate_limits = codex_oturum_bilgisi(metin)
        k["model_gercek"] = [model] if model else None
        if rate_limits is not None:
            limit_yaz("limitler-codex.json", {
                "rate_limits": rate_limits, "plan": rate_limits.get("plan_type"), "zaman": time.time()})
    if k["mod"] == "yaz":
        teslim_et(k)
    k["surum"] = cli_surumu(k["motor"])
    try:
        k["atif"] = kanit_denetle(k, son)
    except Exception as hata:  # denetleyici koşuyu asla bozmasın
        k["atif"] = {"oran": None, "kanit": "beklenmiyor", "durum": f"denetleyici hatası: {type(hata).__name__}: {hata}"[:300]}
    try:
        brif = yerel_brif_yolu(kosu).read_text(encoding="utf-8", errors="replace")
    except OSError:
        brif = ""
    try:
        k["icerik_uyarisi"] = icerik_uyarisi(k, son, brif)
    except Exception:
        k["icerik_uyarisi"] = []
    if k["sinif"] == "kota":  # `bitti` yazılmadan önce: bekle() devri görmeden dönmesin
        try:
            devir = kota_devri(kosu, k)
        except Exception as hata:
            devir = {"durum": "yok", "neden": f"devir hatası: {type(hata).__name__}: {hata}"[:300]}
        if devir:
            k["devir"] = devir
    # Güvensiz worktree teslim denetiminden geçmedi; kabul komutları burada çalışmaz.
    if k.get("kabul_komut") and k["sinif"] != "guvenlik":
        devredildi = (k.get("devir") or {}).get("durum") == "basladi"
        k["kabul_sonuclari"] = []
        try:
            if not devredildi:
                for sira, komut in enumerate(k["kabul_komut"], 1):
                    if iptal_istendi(kosu):
                        break
                    k["kabul_sonuclari"].append(kabul_calistir(kosu, k, sira, komut))
        finally:
            if k["mod"] == "yaz" and k.get("degisen_dosyalar") == []:
                bos_agaci_kaldir(k)
        if iptal_istendi(kosu):
            k["sinif"] = "iptal"
        k["bitis"] = simdi()
    if k.get("ozet_donus"):
        ozet_donus_yaz(kosu, k, son)
    yaz_json(kosu / "ozet.json", k)
    karneye_ekle(kosu_kaydi(k))


def kota_devri(kosu: Path, k: dict) -> dict | None:
    """Koşu içinde kota hatası: aynı brif, kotası olan yedek motorla yeni koşu olarak başlar."""
    try:
        cagri = json.loads((kosu / "cagri.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if cagri.get("motor_sabit") or cagri.get("ic_kosu") or os.environ.get("ATLAS_AJAN_KOTA_DEVRI", "1") == "0":
        return None
    zincir = [*k.get("zincir", []), k["id"]]
    if len(zincir) > KOTA_DEVIR_EN_FAZLA:
        return {"durum": "yok", "neden": f"devir zinciri {len(zincir)} halka, sınır {KOTA_DEVIR_EN_FAZLA}"}
    denenen = [aday_anahtari(o.get("motor") or "", o.get("model"))
               for o in (oku_json(KOSULAR / z / "ozet.json") for z in zincir[:-1])]
    denenen.append(aday_anahtari(k["motor"], k.get("model")))  # devirde model seçimi sıfırlanır
    args = argparse.Namespace(**{**cagri, "motor": k["motor"], "model": None, "effort": None,
                                 "gorev": str(yerel_brif_yolu(kosu)), "onceki": k["id"],
                                 "kota_devri": {"neden": f"{k['motor']} koşu içinde kota hatası",
                                                "haric": denenen}})
    hata_akisi = io.StringIO()
    try:
        with contextlib.redirect_stderr(hata_akisi):
            yeni = hazirla(args)
    except SystemExit as hata:
        neden = hata.code if isinstance(hata.code, str) else hata_akisi.getvalue().strip()
        return {"durum": "yok", "neden": (neden or "yedek seçilemedi")[:500]}
    baslat(yeni["id"])
    return {"durum": "basladi", "id": yeni["id"], "motor": yeni["motor"], "model": yeni["model"]}


def teslim_et(k: dict) -> None:
    """İşçinin worktree'deki değişikliklerini denetleyip kendi dalına commit eder."""
    agac = Path(k["agac"])
    yollar = degisen_yollar(agac, k["taban"])
    k["degisen_dosyalar"] = yollar[:200]
    if not yollar:  # boş worktree ve dal bırakma
        if not k.get("kabul_komut"):
            bos_agaci_kaldir(k)
        return
    kotu = guvensiz_linkler(agac, yollar)
    if kotu:
        k.update(sinif="guvenlik", hata=f"güvensiz symlink: {', '.join(kotu)}; commit edilmedi, worktree incelemeye açık")
        return
    if k.get("maske", {}).get("acik"):
        harita = oku_json(KOSULAR / k["id"] / "maske.json")
        geri_dosya = 0
        for goreli in yollar:
            yol = agac / goreli
            # Son bileşen yanında ara dizin bağlantılarına da dokunma.
            if any(p.is_symlink() for p in (yol, *yol.parents)) or not yol.is_file():
                continue
            ham = yol.read_bytes()
            if any(b < 32 and b not in (9, 10, 13) for b in ham):
                continue
            try:
                metin = ham.decode("utf-8")
            except UnicodeDecodeError:
                continue
            # Taban dosyadaki etiketler kaynak kodu/örnek veri olabilir.
            taban_metin = git(agac, "show", f"{k['taban']}:{goreli}", kontrol=False)
            taban_etiketleri = {_anahtar(m) for m in ETIKET.finditer(taban_metin)}
            atlanan = {m[0] for m in ETIKET.finditer(metin) if _anahtar(m) in taban_etiketleri}
            dosya_haritasi = {e: v for e, v in harita.items()
                              if not (ETIKET.fullmatch(e) and _anahtar(ETIKET.fullmatch(e)) in taban_etiketleri)}
            dosya_haritasi.update({e: e for e in atlanan})
            for etiket in sorted(atlanan):
                k["maske"].setdefault("atlanan_etiket", []).append({"dosya": goreli, "etiket": etiket})
            acilmis, bilinmeyen = geri_cevir(metin, dosya_haritasi)
            k["maske"]["bilinmeyen"] = sorted(set(k["maske"].get("bilinmeyen", [])) | set(bilinmeyen))
            if acilmis != metin:
                yol.write_bytes(acilmis.encode("utf-8"))
                geri_dosya += 1
        k["maske"]["geri_cevrilen_dosya"] = geri_dosya
    git(agac, "add", "-A")
    kotu = guvensiz_linkler(agac, degisen_yollar(agac, k["taban"]))  # denetimle add arasında değişen olduysa
    if kotu:
        git(agac, "reset", "-q")
        k.update(sinif="guvenlik", hata=f"güvensiz symlink: {', '.join(kotu)}; commit edilmedi, worktree incelemeye açık")
        return
    if git(agac, "status", "--porcelain"):  # işçi her şeyi kendisi commit etmiş olabilir
        git(agac, "-c", "user.name=atlas-ajan", "-c", "user.email=atlas-ajan@localhost", "commit", "-q",
            "--no-verify", "-m", f"atlas-ajan {k['id']}: {k['motor']} {k['model'] or 'varsayilan'}\n\n{k['etiket']}".strip())
    k["commit"] = git(agac, "rev-parse", "HEAD")
    k["diff_stat"] = git(agac, "diff", "--stat", k["taban"], "HEAD")


def bos_agaci_kaldir(k: dict) -> None:
    depo = Path(k["depo"])
    git(depo, "worktree", "remove", "--force", k["agac"], kontrol=False)
    git(depo, "branch", "-D", k["dal"], kontrol=False)
    k.update(diff_stat="", dal="", agac="")


def kabul_calistir(kosu: Path, k: dict, sira: int, komut: str) -> dict:
    baslangic = time.monotonic()
    ek = {}
    try:
        kafesli_komut, ortam = kafesle(["/bin/bash", "-c", komut], k, os.environ, kabul=True)
        with tempfile.TemporaryFile() as cikti:
            with subprocess.Popen(kafesli_komut, cwd=k["calisma_dizini"], env=ortam,
                                  stdin=subprocess.DEVNULL, stdout=cikti, stderr=subprocess.STDOUT,
                                  start_new_session=True) as surec:
                try:
                    yaz_json(kosu / "ozet.json", {**k, "durum": "calisiyor", "bitis": None, "pid": surec.pid})
                    if iptal_istendi(kosu):
                        surec.terminate()
                    cikis = surec.wait(timeout=KABUL_ZAMAN_ASIMI)
                except subprocess.TimeoutExpired:
                    cikis = 124
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(surec.pid, signal.SIGKILL)
            cikti.seek(max(0, cikti.seek(0, os.SEEK_END) - 8000))
            son = cikti.read().decode("utf-8", errors="replace")[-2000:]
    except SystemExit as hata:
        cikis, son = 126, str(hata)
        ek["tetik"] = "kabul_kafessiz"
    except (OSError, ValueError) as hata:
        cikis, son = 125, str(hata)[-2000:]
    return {"madde": sira, "komut": komut, "cikis": cikis, "sure_sn": round(time.monotonic() - baslangic, 1),
            "commit": k.get("commit"), "cikti_sonu": son, **ek}


def is_turu_yeni(k: dict) -> bool:
    son_puanlar = {}
    try:
        with KARNE.open(encoding="utf-8") as f:
            for sira, satir in enumerate(f):
                try:
                    puan = json.loads(satir)
                except json.JSONDecodeError:
                    continue
                if (isinstance(puan, dict) and puan.get("tur") == "puan"
                        and puan.get("puanlayan", "baskan") == "baskan"):
                    son_puanlar[puan.get("id") or sira] = puan
    except FileNotFoundError:
        pass
    return not any(puan.get("karar") == "kabul" and puan.get("motor") == k["motor"]
                   and puan.get("gorevtipi", "belirtilmedi") == k["gorevtipi"]
                   for puan in son_puanlar.values())


def ozet_donus_yaz(kosu: Path, k: dict, son: str = "") -> None:
    tam_metin = kosu / "son-mesaj.md"
    if not son and tam_metin.exists():
        son = tam_metin.read_text(encoding="utf-8", errors="replace")
    son_satir = son.rstrip().rsplit("\n", 1)[-1]
    listeler = ("bitenler", "acik_sorular", "dogrulanamayanlar")
    isci = {}
    if son_satir.startswith("OZET: "):
        try:
            isci = json.loads(son_satir.removeprefix("OZET: "))
        except (json.JSONDecodeError, RecursionError):
            pass
    ozet_yok = not (isinstance(isci, dict) and isinstance(isci.get("hedef"), str)
                    and all(isinstance(isci.get(a), list) and all(isinstance(v, str) for v in isci[a])
                            for a in listeler))
    if ozet_yok:
        isci = {"hedef": "", **{a: [] for a in listeler}}
    silinenler, guvenlik_dosyalari = [], []
    if k.get("commit"):
        fark = git(Path(k["depo"]), "diff", "--name-status", "--no-renames", "-z", k["taban"], k["commit"], ham=True)
        alanlar = iter(fark.rstrip("\0").split("\0"))
        for durum, yol in zip(alanlar, alanlar):
            if durum == "D":
                silinenler.append(yol)
            if OZET_DONUS_GUVENLIK_DESENI.search(yol):
                guvenlik_dosyalari.append(yol)
    kabul = k.get("kabul_sonuclari", [])
    kosullar = (
        (any(m["cikis"] != 0 for m in kabul), "kabul_kaldi", "En az bir kabul komutu başarısız oldu."),
        (any(m.get("tetik") == "kabul_kafessiz" for m in kabul), "kabul_kafessiz",
         "bwrap bulunamadığı için kabul komutu çalıştırılmadı."),
        ((k.get("devir") or {}).get("durum") == "basladi", "devredildi", "Kabul komutları yedek koşuya bırakıldı."),
        (ozet_yok, "ozet_yok", "Son satırda geçerli bir işçi özeti bulunamadı."),
        ((k.get("atif") or {}).get("gecersiz"), "kanit_celiski", "Kanıt denetimi geçersiz atıf buldu."),
        (guvenlik_dosyalari, "guvenlik_dosyasi", "Güvenlik sınırındaki dosyalar değişti."),
        (silinenler, "silme", "Teslim edilen diff dosya siliyor."),
        (is_turu_yeni(k), "yeni_is_turu", "Bu motor ve görev türü için önceki kabul kaydı bulunamadı."),
        (k.get("risk") == "Y", "risk_y", "Koşu yüksek riskli olarak işaretlendi."),
        (hashlib.sha256(k["id"].encode()).digest()[0] % 5 == 0, "orneklem", "Koşu beşte bir denetim örneklemine girdi."),
        (not k.get("kabul_komut"), "kabul_yok", "Kabul komutu verilmedi."),
        (k["sinif"] != "tamam", "koşu_basarisiz", f"Koşu sınıfı: {k['sinif']}."),
    )
    yaz_json(kosu / "ozet-donus.json", {
        **{a: isci[a] for a in ("hedef", *listeler)}, "ozet_yok": ozet_yok, "kabul": kabul,
        "riskli_dosyalar": sorted(set(silinenler + guvenlik_dosyalari)),
        "tetikler": [{"kod": kod, "aciklama": aciklama} for kosul, kod, aciklama in kosullar if kosul],
        "tam_metin": str(tam_metin),
    })


def rapor(k: dict) -> dict:
    """Röle ajanına dönen kısa yanıt."""
    kosu = KOSULAR / k["id"]
    cevap = {a: k[a] for a in ("id", "motor", "model", "mod", "durum", "sinif", "sure_sn", "hata",
                               "dal", "commit", "diff_stat", "ana_agac_kirli") if k.get(a) not in (None, "")}
    cevap["kosu_dizini"] = str(kosu)
    if k.get("zincir"):
        cevap["onceki_kosular"] = k["zincir"]
    if k.get("motor_degisimi"):
        md = k["motor_degisimi"]
        cevap["motor_degisimi"] = f"{md['istenen']} → {md['secilen']}: {md['neden']}"
    if k.get("devir"):
        cevap["devir"] = k["devir"]
    if k.get("icerik_uyarisi"):
        cevap["icerik_uyarisi"] = k["icerik_uyarisi"]
    tam_metin = kosu / "son-mesaj.md"
    if k.get("ozet_donus"):
        ozet = oku_json(kosu / "ozet-donus.json")
        for madde in ozet.get("kabul", []):
            son = madde.pop("cikti_sonu", "")
            if madde["cikis"] != 0:
                madde["cikti_sonu"] = son[-500:]
        cevap.update(ozet_donus=ozet or None, tam_metin=str(tam_metin))
        return cevap
    son = tam_metin.read_text(encoding="utf-8") if tam_metin.exists() else ""
    if son:
        cevap["son_mesaj"] = son if len(son) <= OZET_SINIRI else son[:OZET_SINIRI] + \
            f"\n…[kesildi; tamamı {kosu / 'son-mesaj.md'}]"
    return cevap


def bekle(kimlik: str, en_fazla: float) -> dict:
    """Koşu bitince döner; koşu içi kota devri başladıysa yedek koşuyu bekler (aynı süre sınırıyla)."""
    sinir = time.monotonic() + en_fazla
    while True:
        k = oku_json(KOSULAR / kimlik / "ozet.json")
        if not k:
            raise SystemExit(f"koşu yok: {kimlik}")
        if k.get("durum") != "bitti" and time.monotonic() < sinir:
            k = yetim_kapat(kimlik)
        if k.get("durum") == "bitti":
            devir = k.get("devir") or {}
            if devir.get("durum") == "basladi" and devir.get("id"):
                kimlik = devir["id"]
                continue
            return k
        kalan = sinir - time.monotonic()
        if not (kalan > 0):
            return k
        time.sleep(min(BEKLE_ARALIK, kalan))


def yetim_kapat(kimlik: str) -> dict:
    """Yürütücü SIGKILL yediyse (TaskStop süreç ağacını öldürür) kayıt `calisiyor` kalmasın; koşunun son hâlini döndürür."""
    yol = KOSULAR / kimlik / "ozet.json"
    k = oku_json(yol)
    if k.get("durum") == "bitti" or not k.get("yurutucu_pid") or yurutucu_yasiyor(k["yurutucu_pid"], kimlik):
        return k
    k = oku_json(yol)  # son yazımla yarışmamak için yeniden oku
    if k.get("durum") == "bitti":
        return k
    if k.get("pid"):  # yetim motoru bırakma
        try:
            os.killpg(k["pid"], signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    iptal = iptal_istendi(KOSULAR / kimlik)
    k.update(durum="bitti", sinif="iptal" if iptal else "motor_hatasi",
             hata="yürütücü süreç kayıt bırakmadan öldü", bitis=simdi())
    if k.get("ozet_donus"):
        with contextlib.suppress(OSError, RuntimeError):
            ozet_donus_yaz(yol.parent, k)
    yaz_json(yol, k)
    karneye_ekle(kosu_kaydi(k))
    return k


def surec_yasiyor(pid: int) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # zombi (beklenmemiş çocuk) yaşıyor sayılmaz
        if Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z":
            return False
    except (OSError, IndexError):
        return True
    return True


def yurutucu_yasiyor(pid: int, kimlik: str) -> bool:
    """PID yeniden kullanılmış olabilir: süreç gerçekten bu koşunun yürütücüsü mü?"""
    if not surec_yasiyor(pid):
        return False
    try:
        return kimlik.encode() in Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return True


# ---------------------------------------------------------------- komutlar

def baslat(kimlik: str) -> None:
    """Ayrık yürütücü süreci: komut satırında koşu kimliği durur (bekle() canlılığı buradan anlar)."""
    with open(KOSULAR / kimlik / "yurutucu.log", "wb") as gunluk:
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "_yurut", kimlik],
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=gunluk, stderr=gunluk)


def rapor_oku(k: dict) -> dict:
    return oku_json(KOSULAR / k["id"] / "ozet.json") or k


def cmd_calistir(args: argparse.Namespace) -> int:
    k = hazirla(args)
    kosu = KOSULAR / k["id"]
    baslat(k["id"])
    if args.arka:
        print(json.dumps({"id": k["id"], "durum": "calisiyor", "kosu_dizini": str(kosu)}, ensure_ascii=False))
        return 0
    print(json.dumps(rapor(bekle(k["id"], args.bekle)), ensure_ascii=False, indent=1))
    return 0


def cmd_bekle(args: argparse.Namespace) -> int:
    print(json.dumps(rapor(bekle(args.id, args.en_fazla)), ensure_ascii=False, indent=1))
    return 0


def cmd_sonuc(args: argparse.Namespace) -> int:
    k = yetim_kapat(args.id)
    if not k:
        raise SystemExit(f"koşu yok: {args.id}")
    print(json.dumps(rapor(k), ensure_ascii=False, indent=1))
    return 0


def cmd_ozet(args: argparse.Namespace) -> int:
    yol = KOSULAR / args.id / "ozet-donus.json"
    try:
        ham = yol.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SystemExit(f"özet dönüş yok: {args.id}") from None
    if args.json:
        print(ham, end="")
        return 0
    ozet = json.loads(ham)

    def tek_satir(metin: str) -> str:
        metin = " ".join(metin.splitlines()).strip()
        return metin if len(metin) <= 200 else metin[:199] + "…"

    def liste(baslik: str, maddeler: list[str]) -> None:
        print(f"{baslik}:")
        for madde in maddeler[:2] if len(maddeler) > 3 else maddeler:
            print(f"- {tek_satir(madde)}")
        if len(maddeler) > 3:
            print(f"- … {len(maddeler) - 2} madde daha")
        elif not maddeler:
            print("- —")

    print(f"Hedef: {tek_satir(ozet['hedef']) or '—'}")
    liste("Bitenler", ozet["bitenler"])
    print("| # | komut | çıkış | commit |\n| --- | --- | --- | --- |")
    kabul = ozet["kabul"]
    for madde in kabul[:7] if len(kabul) > 8 else kabul:
        komut = tek_satir(madde["komut"]).replace("|", r"\|")
        print(f"| {madde['madde']} | {komut} | {madde['cikis']} | {madde['commit'] or '—'} |")
    if len(kabul) > 8:
        print(f"| … | {len(kabul) - 7} madde daha | — | — |")
    liste("Riskli dosyalar", ozet["riskli_dosyalar"])
    liste("Açık sorular", ozet["acik_sorular"])
    liste("Doğrulanamayanlar", ozet["dogrulanamayanlar"])
    print("Tetikler:")
    for tetik in ozet["tetikler"]:
        print(f"- {tetik['kod']}: {tetik['aciklama']}")
    return 0


def cmd_iptal(args: argparse.Namespace) -> int:
    kosu = KOSULAR / args.id
    k = oku_json(kosu / "ozet.json")
    if k.get("durum") in (None, "bitti"):
        print(json.dumps({"id": args.id, "durum": k.get("durum", "yok")}, ensure_ascii=False))
        return 1
    (kosu / "iptal").write_text(simdi())  # ozet.json'a dokunmaz; yürütücü bu bayrağı okur
    sinir = time.monotonic() + 15
    while time.monotonic() < sinir:
        k = yetim_kapat(args.id)
        if k.get("durum") == "bitti":
            break
        if k.get("pid"):
            try:
                os.killpg(k["pid"], signal.SIGTERM if time.monotonic() < sinir - 5 else signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        time.sleep(1)
    print(json.dumps({"id": args.id, "durum": "iptal_istendi"}, ensure_ascii=False))
    return 0


def cmd_liste(args: argparse.Namespace) -> int:
    kosular = sorted(KOSULAR.glob("*/ozet.json"), reverse=True)[: args.sayi] if KOSULAR.exists() else []
    for yol in kosular:
        k = yetim_kapat(yol.parent.name)
        print(f"{k.get('id')}  {k.get('motor'):8} {k.get('mod'):3} {k.get('durum'):10} "
              f"{k.get('sinif', '-'):12} {k.get('sure_sn', '-')!s:>7}s  {k.get('model') or 'varsayılan'}  {k.get('etiket', '')}")
    return 0


ABONELIKLER = {"gemini": "Gemini", "commandcode": "Command Code",
               "opencode": "OpenCode ücretsiz", "codex": "Codex"}


def token_metni(n: int | None) -> str:
    if n is None:
        return "—"
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n / 1000:.1f}".replace(".", ",") + "k"
    return f"{n / 1_000_000:.1f}".replace(".", ",") + "M"


def sure_metni(sn: float) -> str:
    return f"{sn:.0f} sn" if sn < 60 else f"{sn / 60:.0f} dk"


def izle_kayitlari(sayi: int, etiket: str | None = None) -> list[dict]:
    yollar = sorted(KOSULAR.glob("*/ozet.json"), reverse=True) if KOSULAR.exists() else []
    aranan = (etiket or "").casefold()
    sonuc = []
    for yol in yollar:
        k = yetim_kapat(yol.parent.name)
        if not k or (aranan and aranan not in str(k.get("etiket") or "").casefold()):
            continue
        bitti = k.get("durum") == "bitti"
        u = k.get("kullanim")
        toplam = None
        if bitti and isinstance(u, dict) and u:
            t = token_ozeti(u)
            if t["giris"] is not None or t["cikis"] is not None:
                toplam = (t["giris"] or 0) + (t["cikis"] or 0)  # önbellek okuması hariç
        sonuc.append({
            "id": k.get("id") or yol.parent.name,
            "abonelik": ABONELIKLER.get(k.get("motor"), k.get("motor") or "—"),
            "motor": k.get("motor"), "model": k.get("model") or "varsayılan",
            "etiket": k.get("etiket") or "", "token": toplam,
            "sure_sn": k.get("sure_sn") if bitti and u else None,
            "durum": k.get("durum"), "sinif": k.get("sinif"),
        })
        if len(sonuc) >= sayi:
            break
    return sonuc


def cmd_izle(args: argparse.Namespace) -> int:
    kayitlar = izle_kayitlari(args.sayi, args.etiket)
    if args.json:
        print(json.dumps(kayitlar, ensure_ascii=False, indent=1))
        return 0
    for k in kayitlar:
        sure = sure_metni(k["sure_sn"]) if k["sure_sn"] is not None else "—"
        print(f"{k['abonelik']} · {k['model']} · {k['etiket'] or '—'} · "
              f"{token_metni(k['token'])} token · {sure} · {k['durum']}")
    return 0


def hata_alanlari(k: dict, args: argparse.Namespace) -> tuple[dict, str]:
    """Hata kaydı alanları her puanda dolu olur: kabulde 'yok', kısmi/red'de başkan ya da onaylı taslak."""
    verilen = {a: getattr(args, a) for a in HATA_ALANLARI if getattr(args, a, None)}
    if args.karar == "kabul":
        return {a: verilen.get(a, "yok") for a in HATA_ALANLARI}, "baskan"
    eksik = [a for a in HATA_ALANLARI if a not in verilen]
    kaynak = "baskan"
    if eksik:
        taslak = k.get("hata_taslagi") or {}
        if not all(taslak.get(a) for a in eksik):
            raise SystemExit(f"{args.karar} için hata alanları eksik: {', '.join(eksik)}. "
                             f"`atlas-ajan taslak {args.id}` ile ucuz model taslağı al ya da bayrakla ver")
        if not args.taslagi_onayla:
            raise SystemExit("taslak var ama onaylanmadı; oku (`atlas-ajan sonuc` değil, ozet.json hata_taslagi) "
                             "ve --taslagi-onayla ile kabul et ya da bayrakla düzelt:\n"
                             + json.dumps({a: taslak[a] for a in eksik}, ensure_ascii=False, indent=1))
        verilen.update({a: taslak[a] for a in eksik})
        kaynak = "taslak-onayli"
    if verilen["suclu"] == "yok":
        raise SystemExit(f"{args.karar} kararında suclu 'yok' olamaz (model, brif, arac, ortam, baskan ya da belirsiz)")
    return {a: verilen[a] for a in HATA_ALANLARI}, kaynak


def cmd_puanla(args: argparse.Namespace) -> int:
    yol = KOSULAR / args.id / "ozet.json"
    k = oku_json(yol)
    if not k:
        raise SystemExit(f"koşu yok: {args.id}")
    if k.get("durum") != "bitti":  # yürütücünün son yazımı kararı ezmesin
        raise SystemExit("koşu bitmeden puanlanmaz")
    if args.halu > 0 and not args.halu_tur:
        raise SystemExit("halüsinasyon > 0 ise --halu-tur gerekir (uydurma-dosya, uydurma-api, yanlis-sayi, yanlis-atif, diger…)")
    hata, hata_kaynak = hata_alanlari(k, args)
    atif = k.get("atif") or {}
    if atif.get("gecersiz") and args.halu < len(atif["gecersiz"]):
        print(f"not: kanıt denetleyici {len(atif['gecersiz'])} geçersiz atıf buldu ({'; '.join(atif['gecersiz'][:3])}); "
              f"--halu {args.halu} bunu hesaba kattı mı?", file=sys.stderr)
    uyarilar = k.get("icerik_uyarisi") or []
    if uyarilar and args.karar == "kabul":
        print(f"not: içerik uyarısı: {', '.join(uyarilar)}; kabul kararı bunu hesaba kattı mı?", file=sys.stderr)
    zaman = simdi()
    puanlayan = getattr(args, "puanlayan", "baskan")
    puan = {
        "karar": args.karar, "not": args.not_, "kalite": args.kalite, "halu": args.halu,
        "halu_tur": args.halu_tur or "yok", "kanit_denetimi": args.kanit or (k.get("atif") or {}).get("kanit") or "denetleyici-yok",
        "test": args.test or "kosulmadi", "baskan_tokeni": args.baskantok if args.baskantok is not None else "olculmedi",
        "duzeltme_satir": duzeltme_satiri(k), "hata": hata, "hata_kaynak": hata_kaynak, "zaman": zaman,
        "puanlayan": puanlayan,
    }
    k["baskan_karari"] = puan
    if hata_kaynak == "taslak-onayli" and isinstance(k.get("hata_taslagi"), dict):
        k["hata_taslagi"]["onay"] = True
    yaz_json(yol, k)
    imza = hata_imzasi(k)[0]
    tekrar = imza_sayaci(imza) if imza != "yok" else 0
    ozet_karari = getattr(args, "ozet_karari", None)
    ozet_olcumu = {"ozet_karari": ozet_karari, "ozet_karari_degisti": ozet_karari != args.karar} if ozet_karari else {}
    karne_hata = {alan: sir_maskele(deger) for alan, deger in hata.items()}
    suclu = karne_hata.get("suclu", "").strip()
    etiket = f"{args.karar}-{k.get('sinif') or 'bilinmiyor'}"
    if args.karar in ("kismi", "red") and suclu not in ("", "yok"):
        etiket = f"suclu-{suclu}"
    orkestra_imza = f"orkestra:{k.get('motor') or 'bilinmiyor'}:{etiket}"
    karneye_ekle({"tur": "puan", "sema": SEMA_SURUM, "id": args.id, "motor": k.get("motor"), "model": k.get("model"),
                  "gorevtipi": k.get("gorevtipi") or "belirtilmedi", "proje": k.get("proje") or "bilinmiyor", "karar": args.karar,
                  "not": sir_maskele(args.not_), "orkestra_imza": orkestra_imza,
                  "kalite": args.kalite, "halu": args.halu, "halu_tur": puan["halu_tur"],
                  "kanit_denetimi": puan["kanit_denetimi"], "test": puan["test"],
                  "baskan_tokeni": puan["baskan_tokeni"], "duzeltme_satir": puan["duzeltme_satir"],
                  **karne_hata, "hata_kaynak": hata_kaynak, "imza": imza, "imza_tekrar": tekrar,
                  "defter": "bagli", "puanlayan": puanlayan, "zaman": zaman, **ozet_olcumu})
    print(json.dumps({"id": args.id, "karar": args.karar, "kalite": args.kalite}, ensure_ascii=False))
    return 0


TASLAK_BRIF = """Amaç: Aşağıdaki başarısız ya da kısmi koşunun hata kaydı taslağını yaz.
Kurallar: Yalnız bu dizindeki kayıtlardan çıkar (gorev.md, son-mesaj.md, stderr.log, ozet.json). Uydurma.
Bir alanı kayıttan çıkaramıyorsan değeri "belirsiz" yaz. Önce kayıttan kısa bir alıntı düşün, sonra yaz.
Alanlar: belirti (ne gözlendi), kok (neden oldu), suclu ({suclular}; yalnız bunlardan biri),
cozum (ne yapılırsa düzelir, kim uygular), ders (kalıcı olarak nereye işlenmeli: kural, brif şablonu, motorlar.toml).
Dönüş: yalnız tek bir JSON nesnesi, başka metin yok. Beş anahtarın HEPSİ zorunlu; "suclu" anahtarını atlama,
değeri tek kelime olmalı ({suclular} dışında değer yazma):
{{"belirti": "...", "kok": "...", "suclu": "ortam", "cozum": "...", "ders": "..."}}
Kabul ölçütü: JSON geçerli ve beş alan dolu; suclu listedeki değerlerden biri.
Sınırlar: dosya değiştirme; yalnız oku.
"""


def taslak_ayikla(metin: str) -> dict:
    """Cevaptaki SON geçerli hata taslağı JSON'unu çıkarır (şablon tekrarı ve yer tutucular elenir); yoksa ValueError."""
    kod = json.JSONDecoder()
    adaylar, hata = [], "cevapta beş alanlı JSON yok"
    for m in re.finditer(r"\{", metin):
        try:
            nesne, _ = kod.raw_decode(metin[m.start():])
        except json.JSONDecodeError:
            continue
        if not (isinstance(nesne, dict) and all(isinstance(nesne.get(a), str) and nesne[a].strip() for a in HATA_ALANLARI)):
            continue
        temiz = {a: nesne[a].strip()[:600] for a in HATA_ALANLARI}
        if any(v in ("...", "…") for v in temiz.values()):
            continue  # brifteki şablonun tekrarı
        if temiz["suclu"] not in tuple(x for x in SUCLULAR if x != "yok") + ("belirsiz",):
            hata = f"suclu geçersiz: {temiz['suclu']}"
            continue
        adaylar.append(temiz)
    if not adaylar:
        raise ValueError(hata)
    return adaylar[-1]


def cmd_taslak(args: argparse.Namespace) -> int:
    """Ucuz modelle (varsayılan Command Code flash) hata kaydı taslağı yazar; son söz başkanda (puanla --taslagi-onayla)."""
    yol = KOSULAR / args.id / "ozet.json"
    k = oku_json(yol)
    if k.get("durum") != "bitti":
        raise SystemExit("koşu bitmeden taslak yazılmaz")
    if k.get("gizli"):
        raise SystemExit("bu koşunun brifinde sır taraması tetiklenmişti; dış modele taslak verilmez, alanları bayrakla yaz")
    kosu = KOSULAR / args.id
    calisma = kosu / "taslak-calisma"  # model yalnız maskelenmiş brifi görür; gorev.md/stderr.log görünmez
    calisma.mkdir(exist_ok=True)
    harita = oku_json(kosu / "maske.json") if k.get("maske", {}).get("acik") else {}
    bilinen = [{'tur': tur, 'deger': deger} for etiket, deger in harita.items()
               for tur, kod in TURLER.items() if etiket.startswith(f'[{kod}-') and etiket != deger]
    def yerel_maske(metin):
        nonlocal harita
        metin, harita = maskele(metin, harita=harita)
        metin, harita = maskele(metin, harita=harita, bulunan=bilinen)
        return sir_maskele(metin)
    def son_parca(dosya: str, sinir: int) -> str:
        yol_ = kosu / dosya
        return yerel_maske(yol_.read_text(encoding="utf-8", errors="replace"))[-sinir:] if yol_.exists() else ""
    ek = {a: yerel_maske(str(k.get(a) or "")) for a in ("sinif", "hata", "diff_stat", "kabul", "etiket", "motor", "model")}
    taslak_yolu = kosu / "taslak-brif.md"
    taslak_metni = (
        TASLAK_BRIF.format(suclular=", ".join(SUCLULAR[:-1] + ("belirsiz",))) + "\nKoşu özeti:\n"
        + json.dumps(ek, ensure_ascii=False, indent=1)
        + "\n\nGörevin başı:\n" + yerel_maske(((kosu / "gorev.md") if (kosu / "gorev.md").exists() else yerel_brif_yolu(kosu)).read_text(encoding="utf-8", errors="replace"))[:2000]
        + "\n\nStderr sonu:\n" + son_parca("stderr.log", 1500)
        + "\n\nSon mesajın sonu:\n" + son_parca("son-mesaj-maskeli.md" if (kosu / "son-mesaj-maskeli.md").exists() else "son-mesaj.md", 3000))
    # Yeniden taslak çağrısında mevcut dosyanın izinlerini de daralt.
    fd = os.open(taslak_yolu, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(taslak_metni)
    ns = argparse.Namespace(motor="commandcode", mod="oku", gorev=str(kosu / "taslak-brif.md"), cwd=str(calisma),
                            model=args.model, effort=None, etiket=f"taslak:{args.id}", zaman_asimi=600,
                            gorevtipi="taslak", ust=args.id, neden="hata taslağı: ucuz model", kabul=None,
                            sinir=None, onceki=None, gizli_izin=True,  # içerik yukarıda maskelendi
                            ic_kosu=True)
    try:
        k2 = hazirla(ns)
        shutil.copyfile(KOSULAR / k2["id"] / "gorev.md", calisma / "gorev.md")
        shutil.copyfile(KOSULAR / k2["id"] / "gorev.md", calisma / "taslak-brif.md")
        baslat(k2["id"])
        k2 = rapor_oku(bekle(k2["id"], 620))
    except (SystemExit, OSError, RuntimeError) as hata:
        print(json.dumps({"id": args.id, "taslak": None, "hata": f"taslak koşusu başlamadı: {hata}"}, ensure_ascii=False))
        return 1
    if k2.get("sinif") != "tamam":
        print(json.dumps({"id": args.id, "taslak": None, "sinif": k2.get("sinif"), "hata": k2.get("hata"),
                          "taslak_kosusu": k2.get("id")}, ensure_ascii=False))
        return 1
    try:
        taslak = taslak_ayikla((KOSULAR / k2["id"] / "son-mesaj.md").read_text(encoding="utf-8"))
    except ValueError as hata:
        print(json.dumps({"id": args.id, "taslak": None, "hata": str(hata), "taslak_kosusu": k2["id"]}, ensure_ascii=False))
        return 1
    k = oku_json(yol)  # alt koşu sürerken ana kayıt değişmiş olabilir: taze oku
    if not k:
        raise SystemExit(f"koşu kaydı kayboldu: {args.id}")
    k["hata_taslagi"] = {**taslak, "kaynak_kosu": k2["id"], "model": k2.get("model"), "onay": False, "zaman": simdi()}
    yaz_json(yol, k)
    print(json.dumps({"id": args.id, "taslak": {a: geri_cevir(v, harita)[0] for a, v in taslak.items()}, "taslak_kosusu": k2["id"],
                      "sonraki": f"atlas-ajan puanla {args.id} <karar> ... --taslagi-onayla (ya da alanları bayrakla düzelt)"},
                     ensure_ascii=False, indent=1))
    return 0


def cmd_kanit(args: argparse.Namespace) -> int:
    yol = KOSULAR / args.id / "ozet.json"
    k = oku_json(yol)
    if k.get("durum") != "bitti":
        raise SystemExit("koşu bitmeden kanıt denetlenmez")
    try:
        son = (KOSULAR / args.id / "son-mesaj.md").read_text(encoding="utf-8")
    except OSError:
        son = ""
    k["atif"] = kanit_denetle(k, son)
    yaz_json(yol, k)
    print(json.dumps({"id": args.id, **k["atif"]}, ensure_ascii=False, indent=1))
    return 0


def icerik_olc_raporu() -> dict:
    puan_kararlari: dict[str, str] = {}
    if KARNE.exists():
        try:
            for satir in KARNE.read_text(encoding="utf-8").splitlines():
                if '"tur": "puan"' in satir:
                    try:
                        kayit = json.loads(satir)
                        if kayit.get("id") and kayit.get("karar"):
                            puan_kararlari[kayit["id"]] = kayit["karar"]
                    except json.JSONDecodeError:
                        pass
        except OSError:
            pass

    kararlar = {
        k: {
            "toplam": 0,
            "uyarili": 0,
            "kodlar": {kod: 0 for kod in ICERIK_UYARI_KODLARI},
        }
        for k in ("kabul", "kismi", "red")
    }
    red_uyarili_idleri: list[str] = []

    for d in sorted(KOSULAR.glob("*/ozet.json")) if KOSULAR.exists() else []:
        k = oku_json(d)
        kid = k.get("id") or d.parent.name
        if k.get("sinif") != "tamam" or kid not in puan_kararlari:
            continue
        karar = puan_kararlari[kid]
        if karar not in kararlar:
            continue
        dizin = d.parent
        try:
            son_metin = (dizin / "son-mesaj.md").read_text(encoding="utf-8")
        except OSError:
            son_metin = ""
        try:
            brif_metin = yerel_brif_yolu(dizin).read_text(encoding="utf-8")
        except OSError:
            brif_metin = ""
        uyarilar = icerik_uyarisi(k, son_metin, brif_metin)
        kararlar[karar]["toplam"] += 1
        if uyarilar:
            kararlar[karar]["uyarili"] += 1
            if karar == "red":
                red_uyarili_idleri.append(kid)
            for kod in uyarilar:
                if kod in kararlar[karar]["kodlar"]:
                    kararlar[karar]["kodlar"][kod] += 1

    return {
        **kararlar,
        "red_uyarili_idleri": red_uyarili_idleri,
    }


def cmd_icerik_olc(args: argparse.Namespace) -> int:
    r = icerik_olc_raporu()
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0
    for karar in ("kabul", "kismi", "red"):
        d = r[karar]
        print(f"{karar}: {d['toplam']} koşu, {d['uyarili']} uyarı alan")
        for kod in ICERIK_UYARI_KODLARI:
            print(f"  {kod}: {d['kodlar'].get(kod, 0)}")
        print()
    red_idler = r["red_uyarili_idleri"]
    if red_idler:
        print(f"Uyarı alan red koşuları ({len(red_idler)}):")
        for kid in red_idler:
            print(f"  - {kid}")
    else:
        print("Uyarı alan red koşuları: yok")
    return 0


def cmd_puansiz(args: argparse.Namespace) -> int:
    sayac: dict = {}
    liste = puansiz_kosular(args.gun, args.oturum, sayac)
    if args.kisa:  # hook çıktısı: boşsa hiçbir şey yazma
        satirlar = []
        if liste:
            satirlar.append(f"{len(liste)} dış koşu puansız:")
            satirlar += [f"- {x['id']} {x['motor']} {x['gorevtipi']} {x['sinif']} {x['etiket'] or ''}".rstrip()
                         for x in liste[-8:]]
        if sayac["suresi_dolan"]:  # 14 günü geçen sessizce kaybolmasın
            satirlar.append(f"+{sayac['suresi_dolan']} puansız koşunun {args.gun} günlük süresi doldu "
                            f"(liste: atlas-ajan puansiz --gun 365).")
        if satirlar:
            print("\n".join(satirlar))
        return 0
    if args.sayac:
        print(json.dumps({"puansiz": len(liste), **sayac}, ensure_ascii=False))
        return 0
    print(json.dumps(liste, ensure_ascii=False, indent=1))
    return 0


def cmd_muaf(args: argparse.Namespace) -> int:
    kosular = []
    for kimlik in dict.fromkeys(args.id):  # önce hepsini doğrula: yarım toplu muafiyet olmasın
        k = oku_json(KOSULAR / kimlik / "ozet.json")
        if k.get("durum") != "bitti":
            raise SystemExit(f"yalnız biten koşu muaf tutulur: {kimlik}")
        kosular.append((kimlik, k))
    for kimlik, k in kosular:
        karneye_ekle({"tur": "muaf", "sema": SEMA_SURUM, "id": kimlik, "motor": k.get("motor"), "neden": args.neden,
                      "zaman": simdi()})
        print(json.dumps({"id": kimlik, "muaf": args.neden}, ensure_ascii=False))
    return 0


def cmd_temizle(args: argparse.Namespace) -> int:
    """Bitmiş bir yaz koşusunun worktree'sini kaldırır; dal (ve commit) kalır."""
    yol = KOSULAR / args.id / "ozet.json"
    k = oku_json(yol)
    if k.get("durum") != "bitti":
        raise SystemExit("koşu bitmeden temizlenmez; önce `atlas-ajan iptal`")
    if not k.get("agac"):
        raise SystemExit("bu koşunun worktree'si yok")
    git(Path(k["depo"]), "worktree", "remove", "--force", k["agac"])
    k["agac"] = ""
    if args.dal and k.get("dal"):
        git(Path(k["depo"]), "branch", "-D", k["dal"])
        k["dal"] = ""
    yaz_json(yol, k)
    print(json.dumps({"id": args.id, "agac": "kaldirildi", "dal": k["dal"] or "silindi"}, ensure_ascii=False))
    return 0


SIFIRLANMA = re.compile(r"[Rr]esets? in ((?:\d+[dhms])+)")


def sure_sn(metin: str) -> int:
    return sum(int(n) * {"d": 86400, "h": 3600, "m": 60, "s": 1}[b] for n, b in re.findall(r"(\d+)([dhms])", metin))


def saat_bicim(ts: float) -> str:
    z = datetime.fromtimestamp(ts)
    return z.strftime("%H:%M") if z.date() == datetime.now().date() else z.strftime("%d.%m %H:%M")


def kota_hata_metni(k: dict) -> str:
    """Karne satırı tam hatayı taşımaz (hata_ozet 160 karakter, eski satırlarda hiç yok); açılma süresi
    bulunamazsa koşunun kendi ozet.json'una bakılır."""
    metin = str(k.get("hata") or k.get("hata_ozet") or "")
    if SIFIRLANMA.search(metin) or not k.get("id"):
        return metin
    try:
        ozet = json.loads((KOSULAR / str(k["id"]) / "ozet.json").read_text(encoding="utf-8"))
        return str(ozet.get("hata") or "") or metin
    except (OSError, ValueError, AttributeError):
        return metin


def limit_raporu() -> dict:
    simdi_ts = time.time()
    rapor_: dict = {}
    c, yas = limit_dosyasi("limitler.json")
    rapor_["claude"] = {"yas_saat": yas, "kovalar": {
        ad: {"kalan": kalan_yuzde(c.get(ad)), "sifirlanma": (c.get(ad) or {}).get("resets_at")}
        for ad in ("five_hour", "seven_day") if c.get(ad)}}
    g, yas = limit_dosyasi("limitler-agy.json")
    rapor_["gemini"] = {"yas_saat": yas, "kovalar": {}}
    for ad, d in (g.get("rate_limits") or {}).items():
        if (y := kalan_yuzde(d)) is not None:
            sif = None
            if d.get("reset_time"):
                try:
                    sif = datetime.fromisoformat(d["reset_time"].replace("Z", "+00:00")).timestamp()
                except ValueError:
                    sif = None
            elif d.get("reset_in_seconds"):
                sif = (agy_kota_zamani(g) or time.time()) + d["reset_in_seconds"]
            rapor_["gemini"]["kovalar"][ad] = {"kalan": y, "sifirlanma": sif}
    cc, yas = limit_dosyasi("limitler-commandcode.json")
    rapor_["commandcode"] = {"yas_saat": yas, "kovalar": {}, "kredi": cc.get("kredi") or {},
                             "plan": cc.get("plan"), "donem_bitis": cc.get("donem_bitis")}
    for ad, d in (cc.get("pencereler") or {}).items():
        if isinstance(d, dict) and d.get("cap"):
            rapor_["commandcode"]["kovalar"][ad] = {
                "kalan": 100 * (1 - float(d.get("used") or 0) / float(d["cap"])),
                "kullanilan": float(d.get("used") or 0), "tavan": float(d["cap"]),
                "sifirlanma": d["resetAt"] / 1000 if d.get("resetAt") else None, "asildi": bool(d.get("exceeded"))}
    codex, yas = limit_dosyasi("limitler-codex.json")
    rapor_["codex"] = {"yas_saat": yas, "plan": codex.get("plan"), "kovalar": {}}
    rate_limits = codex.get("rate_limits") or {}
    for kova in ("primary", "secondary"):
        d = rate_limits.get(kova) if isinstance(rate_limits, dict) else None
        if not isinstance(d, dict):
            continue
        try:
            kalan = 100 - float(d["used_percent"])
            dakika = int(d["window_minutes"])
        except (KeyError, TypeError, ValueError):
            continue
        ad = {300: "5 saatlik", 10080: "haftalık", 43200: "aylık"}.get(dakika, f"{dakika} dk")
        sif = d.get("resets_at")
        try:
            gecti = sif is not None and float(sif) <= simdi_ts
        except (TypeError, ValueError):
            gecti = False
        # codex_kalan ile aynı kural: sıfırlanmış kovanın eski doluluğu artık geçerli değil
        rapor_["codex"]["kovalar"][ad] = ({"kalan": None, "sifirlanma": sif, "sifirlandi": True} if gecti
                                          else {"kalan": kalan, "sifirlanma": sif})
    kullanim = {m: {"kosu": 0, "token": 0, "modeller": {}, "son_kota": None} for m in MOTORLAR}
    ay_basi = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()
    if KARNE.exists():
        for k in satirlar(KARNE.read_text(encoding="utf-8")):
            # arge_kosu: Ar-Ge koşucusunun motor çağrıları; kotayı harcar, puanlanmaz
            if k.get("tur") not in ("kosu", "arge_kosu") or k.get("motor") not in kullanim:
                continue
            try:
                bitis = datetime.fromisoformat(k.get("bitis") or k.get("baslangic")).timestamp()
            except (TypeError, ValueError):
                continue
            u = kullanim[k["motor"]]
            pencere = ay_basi if k["motor"] == "commandcode" else simdi_ts - 7 * 86400
            if bitis >= pencere:
                tok = k.get("token") if isinstance(k.get("token"), dict) else (
                    token_ozeti(k["kullanim"]) if isinstance(k.get("kullanim"), dict) else {})
                n = int(tok.get("giris") or 0) + int(tok.get("cikis") or 0)  # önbellek okuması hariç
                u["kosu"] += 1
                u["token"] += n
                u["modeller"][k.get("model") or "-"] = u["modeller"].get(k.get("model") or "-", 0) + 1
            if k.get("sinif") == "kota":
                m = SIFIRLANMA.search(kota_hata_metni(k))
                u["son_kota"] = {"zaman": bitis, "sifirlanma": bitis + sure_sn(m[1]) if m else None}
    rapor_["kullanim"] = kullanim
    return rapor_


def cmd_limitler(args: argparse.Namespace) -> int:
    hatalar = {}
    if CANLI:
        hatalar["commandcode"] = commandcode_tazele()
        _, yas = limit_dosyasi("limitler-agy.json")
        if args.tazele or yas is None or yas > 0.5:
            hatalar["gemini"] = agy_tazele()
    r = limit_raporu()
    r["tazeleme_hatalari"] = {m: h for m, h in hatalar.items() if h}
    if args.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    simdi_ts = time.time()

    def yas_metni(yas):
        return "veri yok" if yas is None else f"{yas * 60:.0f} dk önce" if yas < 1 else f"{yas:.0f} sa önce"

    def kova_satiri(ad, d):
        if d.get("sifirlandi"):
            return f"    {ad:24} sıfırlandı ({saat_bicim(d['sifirlanma'])}), yeni veri yok"
        sif = f", sıfırlanma {saat_bicim(d['sifirlanma'])}" if d.get("sifirlanma") else ""
        return f"    {ad:24} %{d['kalan']:.0f} kaldı{sif}"

    def kullanim_satiri(motor, pencere):
        u = r["kullanim"][motor]
        mod = ", ".join(f"{m.split('/')[-1]} {n}" for m, n in sorted(u["modeller"].items(), key=lambda x: -x[1])[:4])
        satir = f"    {pencere}: {u['kosu']} koşu, {u['token'] / 1e6:.1f} M token" + (f" ({mod})" if mod else "")
        sk = u["son_kota"]
        if sk:
            ne_zaman = saat_bicim(sk["zaman"])
            if sk["sifirlanma"] and sk["sifirlanma"] > simdi_ts:
                satir += f"\n    ⚠ kota doldu ({ne_zaman}), açılma {saat_bicim(sk['sifirlanma'])}"
            else:
                satir += f"\n    son kota hatası {ne_zaman} (şimdi açık olmalı)"
        return satir

    c = r["claude"]
    print(f"Claude Pro  (Claude Code durum satırı, {yas_metni(c['yas_saat'])})")
    adlar = {"five_hour": "5 saatlik", "seven_day": "haftalık"}
    for ad, d in c["kovalar"].items():
        if d["kalan"] is not None:
            print(kova_satiri(adlar.get(ad, ad), {**d}))
    g = r["gemini"]
    print(f"\nGemini  (agy durum satırı, {yas_metni(g['yas_saat'])})")
    if g["kovalar"]:
        if g["yas_saat"] and g["yas_saat"] > 6:
            print("    (eski veri: agy'yi etkileşimli açınca tazelenir)")
        for ad, d in sorted(g["kovalar"].items()):
            print(kova_satiri(ad, d))
    else:
        print("    kalan kota bilinmiyor" + (f": {r['tazeleme_hatalari']['gemini']}" if r["tazeleme_hatalari"].get("gemini") else ""))
    print(kullanim_satiri("gemini", "son 7 gün (karne)"))
    cc = r["commandcode"]
    print(f"\nCommand Code  ({cc.get('plan') or 'plan ?'}, API, {yas_metni(cc['yas_saat'])})")
    if r["tazeleme_hatalari"].get("commandcode"):
        print(f"    ⚠ tazelenemedi: {r['tazeleme_hatalari']['commandcode']}")
    if cc["kredi"]:
        donem = f", dönem sonu {saat_bicim(datetime.fromisoformat(cc['donem_bitis'].replace('Z', '+00:00')).timestamp())}" \
            if cc.get("donem_bitis") else ""
        print(f"    {'aylık kredi':24} ${float(cc['kredi'].get('monthlyCredits') or 0):.2f} kaldı"
              + (f" (+${float(cc['kredi'].get('purchasedCredits') or 0):.2f} satın alınmış)" if cc['kredi'].get('purchasedCredits') else "")
              + donem)
    adlar_cc = {"fiveHour": "5 saatlik pencere", "weekly": "haftalık pencere"}
    for ad, d in cc["kovalar"].items():
        print(kova_satiri(adlar_cc.get(ad, ad), d) + f"  (${d['kullanilan']:.2f}/${d['tavan']:.0f})"
              + ("  ⚠ AŞILDI" if d["asildi"] else ""))
    print(kullanim_satiri("commandcode", "bu takvim ayı (karne)"))
    cx = r["codex"]
    print(f"\nCodex  ({cx.get('plan') or 'plan ?'}, codex oturumu, {yas_metni(cx['yas_saat'])})")
    for ad, d in cx["kovalar"].items():
        print(kova_satiri(ad, d))
    if not cx["kovalar"]:
        print("    kalan kota bilinmiyor")
    print("\nOpenCode  (ücretsiz modeller, limit takibi yok)")
    print(kullanim_satiri("opencode", "son 7 gün"))
    return 0


def cmd_sablon(args: argparse.Namespace) -> int:
    if not args.tip:
        for tip in GOREV_TIPLERI:
            surumler = sablon_surumleri(tip)
            if surumler:
                print(f"{tip:10} v{surumler[-1]}" + (f"  (eski: {', '.join(f'v{s}' for s in surumler[:-1])})"
                                                     if len(surumler) > 1 else ""))
        ortak = sablon_surumleri("ortak")
        print(f"{'ortak':10} v{ortak[-1] if ortak else '-'}  (doğruluk bloğu, her şablona girer)")
        return 0
    if args.tip not in GOREV_TIPLERI:
        raise SystemExit(f"bilinmeyen görev tipi: {args.tip} ({', '.join(GOREV_TIPLERI)})")
    print(sablon_metni(args.tip, args.surum), end="")
    return 0


def cmd_motorlar(args: argparse.Namespace) -> int:
    son: dict[str, dict] = {}
    if KARNE.exists():
        for kayit in satirlar(KARNE.read_text(encoding="utf-8")):
            if kayit.get("tur") == "kosu":
                son[kayit["motor"]] = kayit
    ikili = {"gemini": "agy", "opencode": "opencode", "commandcode": "commandcode", "codex": "codex"}
    for motor in MOTORLAR:
        yol = shutil.which(ikili[motor])
        bolum = ayarlar().get(motor, {})
        sonk = son.get(motor)
        durum = "kurulu değil" if not yol else (
            "hazır" if sonk and sonk.get("sinif") == "tamam" else
            f"dikkat: son koşu {sonk.get('sinif')}" if sonk else "kurulu, henüz koşu yok")
        print(f"{motor:9} {durum:28} varsayılan={bolum.get('model') or '(CLI varsayılanı)'}"
              f"  takma={','.join(bolum.get('takma_adlar', {})) or '-'}"
              + (f"  son={sonk.get('bitis')}" if sonk else ""))
    return 0


# ---------------------------------------------------------------- hakem (bitti kapısı)

HAKEM_VARSAYILAN_MODEL = {"commandcode": "flash41", "gemini": "ucuz", "codex": "ucuz"}  # takma ad; motorlar.toml'dan çözülür
HAKEM_RED = {"opencode": "opencode ücretsiz katmanı içeriği hizmet geliştirmede kullanabilir (veri koruması yok)"}
HAKEM_KURAL = ("Kural: dosya okuma, araç çağırma, hiçbir dosyayı değiştirme. "
               "Yalnız yukarıdaki talimattaki JSON'u tek satır olarak yaz; başka metin yazma.")
HAKEM_SURUM = re.compile(r"(?m)^[ \t*_>-]*Sürüm[ \t*_]*:[ \t]*(\S+)")
HAKEM_KAPSAM = ("is", "sohbet")
HAKEM_KARAR = ("gecti", "geri")
HAKEM_EKSIK_KANIT = ("yok", "yetersiz")


class HakemHatasi(Exception):
    """Kullanıcıya olduğu gibi gösterilen hakem hatası (istisna türü eklenmez)."""


def _sablon_tekrari(deger) -> bool:
    """Değeri `...` olan bir alan taşıyorsa brifteki şablonun tekrarıdır."""
    if isinstance(deger, str):
        return deger.strip() in ("...", "…")
    if isinstance(deger, dict):
        return any(_sablon_tekrari(v) for v in deger.values())
    if isinstance(deger, list):
        return any(_sablon_tekrari(v) for v in deger)
    return False


def hakem_ayikla(metin: str) -> dict:
    """Cevaptaki SON geçerli hakem kararı nesnesi; şablon tekrarı ve eksik alanlı nesneler elenir, yoksa ValueError."""
    kod = json.JSONDecoder()
    adaylar, hata = [], "cevapta hakem kararı JSON'u yok"
    for m in re.finditer(r"\{", metin):
        try:
            nesne, _ = kod.raw_decode(metin, m.start())
        except json.JSONDecodeError:
            continue
        if not isinstance(nesne, dict) or "karar" not in nesne or _sablon_tekrari(nesne):
            continue
        geri = nesne.get("geri_mesaji")
        if nesne["karar"] not in HAKEM_KARAR:
            hata = f"karar geçersiz: {str(nesne['karar'])[:40]}"
        elif nesne.get("kapsam") not in HAKEM_KAPSAM:
            hata = f"kapsam geçersiz: {str(nesne.get('kapsam'))[:40]}"
        elif not all(isinstance(nesne.get(a), list) for a in ("iddialar", "istek_maddeleri", "dogrulanmadi")):
            hata = "iddialar, istek_maddeleri ve dogrulanmadi liste olmalı"
        elif not (geri is None or isinstance(geri, str)):
            hata = "geri_mesaji metin ya da null olmalı"
        elif nesne["karar"] == "geri" and not (geri or "").strip():
            hata = "karar geri ama geri_mesaji boş"
        else:
            adaylar.append({"karar": nesne["karar"], "kapsam": nesne["kapsam"], "iddialar": nesne["iddialar"],
                            "istek_maddeleri": nesne["istek_maddeleri"], "dogrulanmadi": nesne["dogrulanmadi"],
                            "geri_mesaji": (geri or "").strip() or None})
    if not adaylar:
        raise ValueError(hata)
    return adaylar[-1]


def surec_calistir(komut: list[str], girdi: str | None, ortam: dict, cwd: Path, zaman_asimi: float,
                   olaylar: Path, stderr: Path) -> tuple[int | None, bool]:
    """Motoru ayrı süreç grubunda çalıştırır; (çıkış kodu, zaman aşımı mı). Zaman aşımında grup SIGTERM, sonra SIGKILL."""
    def sinyal(surec, numara):
        try:
            os.killpg(surec.pid, numara)
        except (ProcessLookupError, PermissionError):
            pass
    with open(olaylar, "wb") as cikti, open(stderr, "wb") as hata_dosyasi:
        surec = subprocess.Popen(komut, cwd=cwd, env=ortam, start_new_session=True,
                                 stdin=subprocess.PIPE if girdi else subprocess.DEVNULL,
                                 stdout=cikti, stderr=hata_dosyasi)
        zaman_asti = False
        try:
            surec.communicate(input=girdi.encode() if girdi else None, timeout=zaman_asimi)
        except subprocess.TimeoutExpired:
            zaman_asti = True
            sinyal(surec, signal.SIGTERM)
            try:
                surec.wait(timeout=15)
            except subprocess.TimeoutExpired:
                sinyal(surec, signal.SIGKILL)
            surec.wait()
        except BaseException:  # atlas-ajan'ın kendisi öldürülürse motor sahipsiz kalmasın
            sinyal(surec, signal.SIGKILL)
            surec.wait()
            raise
        sinyal(surec, signal.SIGKILL)  # motorun bıraktığı arka plan çocukları da gitsin
        return surec.returncode, zaman_asti


def _hakem_isle(args: argparse.Namespace, k: dict, meta: dict, dizin: Path) -> None:
    """Hakem çağrısının gövdesi; k sonuç sözlüğünü yerinde doldurur. Kullanıcı hataları HakemHatasi ile çıkar."""
    if args.motor in HAKEM_RED:
        raise HakemHatasi(f"hakem için {args.motor} kullanılamaz: {HAKEM_RED[args.motor]}. commandcode ya da gemini seç")
    try:
        istem = Path(args.istem).expanduser().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as hata:
        raise HakemHatasi(f"istem okunamadı: {hata}") from None
    surum = HAKEM_SURUM.search(istem)
    k["istem_surumu"] = surum[1] if surum else "bilinmiyor"
    meta["istem_sha"] = hashlib.sha256(istem.encode()).hexdigest()[:12]
    if not istem.strip():
        raise HakemHatasi("istem boş")
    try:
        ham = sys.stdin.read() if args.girdi == "-" else Path(args.girdi).expanduser().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as hata:
        raise HakemHatasi(f"girdi okunamadı: {hata}") from None
    try:
        girdi = json.loads(ham)
    except json.JSONDecodeError as hata:
        raise HakemHatasi(f"girdi geçerli JSON değil: {hata}") from None
    if not isinstance(girdi, dict):
        raise HakemHatasi("girdi bir JSON nesnesi olmalı")

    k["model"] = model = model_coz(args.motor, args.model or HAKEM_VARSAYILAN_MODEL[args.motor])
    effort_istenen = args.effort or ayarlar().get(args.motor, {}).get("effort", "")
    politika = model_efor_politikasi(args.motor, model, effort_istenen, getattr(args, "efor_izin", False))
    effort = politika.pop("effort")
    k.update(politika)

    try:  # kota ölçümü hakemi düşürmesin: veri yoksa ya da ölçüm patlarsa devam
        kalan = (commandcode_kalan() if args.motor == "commandcode" else
                 codex_kalan() if args.motor == "codex" else gemini_kalan(model))
    except Exception:
        kalan = None
    if kalan is not None and kalan[0] < args.kota_esik:
        k.update(durum="kota", hata=f"{args.motor} {kalan[1]} kovasında %{kalan[0]:.0f} kaldı (eşik %{args.kota_esik:g}); motor çağrılmadı")
        return

    brif = istem.rstrip() + "\n\n---\n" + HAKEM_KURAL + "\n\nGirdi (JSON):\n"
    calisma = dizin / "calisma"
    calisma.mkdir()
    k["maske"] = kimlik_brif_yaz(dizin, brif, girdi=girdi)
    brif = (dizin / "gorev.md").read_text(encoding="utf-8")
    if len(brif.encode()) > ARGV_SINIRI:  # adaptörün dosya yolu dalı: brif motorun çalışma dizininde olmalı
        (calisma / "gorev.md").write_text(brif, encoding="utf-8")
    ayar = {"mod": "oku", "model": model, "effort": effort, "zaman_asimi": args.zaman_asimi,
            "calisma_dizini": str(calisma)}
    komut_kur, coz = ADAPTORLER[args.motor]
    komut, stdin_girdisi, ek_ortam = komut_kur(ayar, brif, calisma)
    ortam = {**os.environ, **ek_ortam, "BEYIN_INVOKED_BY": BAYRAK, "DISABLE_AUTOUPDATER": "1", "PWD": str(calisma)}
    donus, zaman_asti = surec_calistir(komut, stdin_girdisi, ortam, calisma, args.zaman_asimi,
                                       dizin / "olaylar.jsonl", dizin / "stderr.log")
    metin = (dizin / "olaylar.jsonl").read_text(encoding="utf-8", errors="replace")
    stderr = (dizin / "stderr.log").read_text(encoding="utf-8", errors="replace")
    son, kullanim, hata = coz(metin, ayar, calisma)
    son = kimlik_cevap_yaz(dizin, son, k)
    k["kullanim"] = kullanim
    if zaman_asti:
        k.update(durum="zaman_asimi", hata=f"motor {args.zaman_asimi} sn içinde bitmedi; süreç grubu öldürüldü")
        return
    not_ = "; ".join(x for x in (hata, f"motor çıkış kodu {donus}" if donus not in (0, None) else "") if x)
    try:
        k.update(hakem_ayikla(son), durum="tamam")
    except ValueError as yok:
        sinif = siniflandir(donus, hata, stderr, son, motor=args.motor)
        ayrinti = not_ or stderr.strip()[-300:]
        k.update(durum="kota" if sinif == "kota" else "hata",
                 hata=f"{yok}" + (f" ({sinif}: {ayrinti})" if ayrinti else ""))
        return
    if not_:
        k["hata"] = f"JSON alındı, motor notu: {not_}"


def cmd_hakem(args: argparse.Namespace) -> int:
    """Bitti kapısı hakemi: talimat + girdiyi ucuz modele eşzamanlı sorar, kararı doğrular; karneye girmez."""
    baslangic = time.monotonic()
    kimlik = yeni_id()
    k = {"id": kimlik, "durum": "hata", "karar": None, "kapsam": None, "iddialar": [], "istek_maddeleri": [],
         "dogrulanmadi": [], "geri_mesaji": None, "motor": args.motor, "model": None, "sure_sn": 0.0,
         "kullanim": None, "istem_surumu": "bilinmiyor", "hata": ""}
    meta = {"istem_sha": None}
    dizin = HAKEM_DIZIN / kimlik
    onceki = None
    if threading.current_thread() is threading.main_thread():  # kanca bizi SIGTERM'lerse motor grubu da gitsin
        def sonlan(_numara, _kare):
            raise SystemExit(143)
        onceki = signal.signal(signal.SIGTERM, sonlan)
    try:
        dizin.mkdir(parents=True, mode=0o700)
        _hakem_isle(args, k, meta, dizin)
    except HakemHatasi as hata:
        k.update(durum="hata", hata=str(hata))
    except BaseException as hata:  # kanca tek satır JSON bekler: hiçbir şey traceback olarak sızmaz
        k.update(durum="hata", hata=f"{type(hata).__name__}: {hata}")
    finally:
        if onceki is not None:
            signal.signal(signal.SIGTERM, onceki)
    k["sure_sn"] = round(time.monotonic() - baslangic, 1)
    k["hata"] = sir_maskele(str(k["hata"] or ""))[:500]
    etiket = sir_maskele(args.etiket or "")[:200]
    iddialar = k["iddialar"]
    kayit = {"zaman": simdi(), "id": kimlik, "etiket": etiket, "motor": k["motor"], "model": k["model"],
             "istem_surumu": k["istem_surumu"], "istem_sha": meta["istem_sha"], "durum": k["durum"],
             "karar": k["karar"], "kapsam": k["kapsam"], "iddia_sayisi": len(iddialar),
             "eksik_iddia": sum(1 for i in iddialar if isinstance(i, dict) and i.get("kanit") in HAKEM_EKSIK_KANIT),
             "sure_sn": k["sure_sn"], "kullanim": k["kullanim"], "hata": k["hata"]}
    for a in ("effort_istenen", "efor_tavani", "efor_tavan_asildi", "model_emekli"):
        if a in k:
            kayit[a] = k[a]
    try:  # kayıt yazılamazsa da stdout'taki karar kaybolmasın
        if dizin.is_dir():
            yaz_json(dizin / "sonuc.json", {**k, "etiket": etiket, "istem_sha": meta["istem_sha"]})
        STATE.mkdir(parents=True, exist_ok=True)
        fd = os.open(HAKEM_KAYIT, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, (json.dumps(kayit, ensure_ascii=False) + "\n").encode())
        finally:
            os.close(fd)
    except OSError:
        pass
    print(json.dumps({a: v for a, v in k.items() if a != "maske"}, ensure_ascii=False), flush=True)
    return {"tamam": 1 if k["karar"] == "geri" else 0, "kota": 3}.get(k["durum"], 2)


def pozitif(deger: str) -> int:
    sayi = int(deger)
    if sayi <= 0:
        raise argparse.ArgumentTypeError("pozitif olmalı")
    return sayi


def ana(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="atlas-ajan", description=__doc__.splitlines()[0])
    alt = p.add_subparsers(dest="komut", required=True)

    c = alt.add_parser("calistir", help="dış motora görev ver")
    c.add_argument("--motor", required=True, choices=MOTORLAR)
    c.add_argument("--motor-sabit", action="store_true", help="kota bitince başka motora devretme")
    c.add_argument("--nobet", action="store_true",
                   help="gözetimsiz nöbet: motor ve kota yedeği yalnız kafesli/sandbox'lı olabilir")
    c.add_argument("--mod", required=True, choices=("oku", "yaz"))
    c.add_argument("--gorev", required=True, help="görev dosyası ya da '-' (stdin)")
    c.add_argument("--cwd", default=".")
    c.add_argument("--model", help="model adı ya da motorlar.toml takma adı (ucuz, guclu…)")
    c.add_argument("--effort")
    c.add_argument("--efor-izin", action="store_true", help="modelin günlük efor tavanını aşmaya izin ver")
    c.add_argument("--etiket", help="karne için kısa görev etiketi")
    c.add_argument("--zaman-asimi", type=pozitif, default=VARSAYILAN_ZAMAN_ASIMI)
    c.add_argument("--gorevtipi", choices=GOREV_TIPLERI, help="model × iş matrisi için görev tipi")
    c.add_argument("--ust", help="aynı planın üst iş kimliği / adı")
    c.add_argument("--kabul", help="kabul ölçütü (verilmezse brifteki 'Kabul ölçütü:' satırı okunur)")
    c.add_argument("--ozet-donus", action="store_true", help="tam mesaj yerine kısa koşu özeti döndür")
    c.add_argument("--kabul-komut", action="append", metavar="KOMUT", help="betiğin koşacağı kabul komutu (tekrarlanabilir)")
    c.add_argument("--risk", choices=("K", "O", "Y"), default="O")
    c.add_argument("--sinir", help="sınırlar (verilmezse brifteki 'Sınırlar:' satırı okunur)")
    c.add_argument("--neden", help="bu motorun seçilme gerekçesi")
    c.add_argument("--onceki", help="yeniden denenen / kota sonrası devredilen önceki koşu kimliği")
    c.add_argument("--maske-kapali", action="store_true", help="kimlik gerçekten gerekiyorsa kimlik maskesini kapat")
    c.add_argument("--gizli-izin", action="store_true", help="sır taraması bulsa da gönder")
    c.add_argument("--sablon-bos-izin", action="store_true", help="doldurulmamış {{DOLDUR…}} alanı olsa da gönder")
    c.add_argument("--veri-izin", action="store_true",
                   help="korunan köke (motorlar.toml korunan_kokler, ör. vault) değse de gönder")
    c.add_argument("--arka", action="store_true", help="beklemeden id döndür")
    c.add_argument("--bekle", type=float, default=BEKLE_EN_FAZLA, help="en fazla bu kadar saniye bekle")
    c.set_defaults(f=cmd_calistir)

    b = alt.add_parser("bekle", help="koşu bitene kadar (en fazla N sn) bekle")
    b.add_argument("id")
    b.add_argument("--en-fazla", type=float, default=BEKLE_EN_FAZLA)
    b.set_defaults(f=cmd_bekle)

    for ad, fonk, yardim in (("sonuc", cmd_sonuc, "koşu sonucunu göster"),
                             ("iptal", cmd_iptal, "çalışan koşuyu durdur")):
        x = alt.add_parser(ad, help=yardim)
        x.add_argument("id")
        x.set_defaults(f=fonk)

    o = alt.add_parser("ozet", help="koşunun kısa özetini göster")
    o.add_argument("id")
    o.add_argument("--json", action="store_true")
    o.set_defaults(f=cmd_ozet)

    l = alt.add_parser("liste", help="son koşular")
    l.add_argument("--sayi", type=int, default=15)
    l.set_defaults(f=cmd_liste)

    iz = alt.add_parser("izle", help="son koşuları okunabilir tablo olarak göster")
    iz.add_argument("--sayi", type=int, default=15)
    iz.add_argument("--etiket", help="etiketinde bu metin geçen koşular (büyük/küçük duyarsız)")
    iz.add_argument("--json", action="store_true", help="aynı alanları JSON listesi olarak bas")
    iz.set_defaults(f=cmd_izle)

    r = alt.add_parser("puanla", help="başkan kararını karneye işle")
    r.add_argument("id")
    r.add_argument("karar", choices=("kabul", "kismi", "red"))
    r.add_argument("--ozet-karari", choices=("kabul", "kismi", "red"), help="yalnız özete bakarak verilen ilk karar")
    r.add_argument("not_", nargs="?", default="", metavar="not")
    r.add_argument("--kalite", type=int, required=True, choices=KALITE_ARALIGI, metavar="1-10")
    r.add_argument("--halu", type=negatif_degil, required=True, help="doğrulanan halüsinasyon sayısı (yoksa 0)")
    r.add_argument("--halu-tur", type=bos_olmayan, help="halu > 0 ise türü")
    r.add_argument("--kanit", choices=("ok", "kismi", "yok", "beklenmiyor"), help="kanıt/atıf denetimi sonucu")
    r.add_argument("--test", type=bos_olmayan, help="başkanın koştuğu test ve sonucu")
    r.add_argument("--baskantok", type=negatif_degil, help="başkanın brif+doğrulama maliyeti (tahmini token)")
    r.add_argument("--belirti", type=bos_olmayan)
    r.add_argument("--kok", type=bos_olmayan)
    r.add_argument("--suclu", choices=SUCLULAR + ("belirsiz",))
    r.add_argument("--cozum", type=bos_olmayan)
    r.add_argument("--ders", type=bos_olmayan)
    r.add_argument("--taslagi-onayla", action="store_true", help="atlas-ajan taslak çıktısını olduğu gibi kabul et")
    r.add_argument("--puanlayan", choices=("baskan", "denetci"), default="baskan",
                   help="denetci: betik hattında denetçi modelin puanı; kuyruğu kapatır, yönlendirme oranına girmez")
    r.set_defaults(f=cmd_puanla)

    kn = alt.add_parser("kanit", help="koşunun atıflarını diskte yeniden doğrula")
    kn.add_argument("id")
    kn.set_defaults(f=cmd_kanit)

    io = alt.add_parser("icerik-olc", help="geçmiş koşularda içerik uyarılarının isabetini ölç")
    io.add_argument("--json", action="store_true", help="çıktıyı JSON olarak bas")
    io.set_defaults(f=cmd_icerik_olc)

    pz = alt.add_parser("puansiz", help="puanlanmamış biten koşular")
    pz.add_argument("--gun", type=pozitif, default=PUANSIZ_GUN)
    pz.add_argument("--kisa", action="store_true", help="hook çıktısı (boşsa sessiz)")
    pz.add_argument("--oturum", help="yalnız bu istemci oturumunun (Claude/agy/Codex kimliği) koşuları")
    pz.add_argument("--sayac", action="store_true", help="liste yerine sayılar: puansız, süresi dolan, çıktısız")
    pz.set_defaults(f=cmd_puansiz)

    mu = alt.add_parser("muaf", help="koşuyu puan kapısından muaf tut (yapay görev, duman testi…)")
    mu.add_argument("id", nargs="+", help="bir ya da daha çok koşu kimliği; neden en sonda")
    mu.add_argument("neden", type=bos_olmayan)
    mu.set_defaults(f=cmd_muaf)

    ts = alt.add_parser("taslak", help="kısmi/red/hata koşusu için ucuz modelle hata kaydı taslağı yaz")
    ts.add_argument("id")
    ts.add_argument("--model", default="flash")
    ts.set_defaults(f=cmd_taslak)

    t = alt.add_parser("temizle", help="yaz koşusunun worktree'sini kaldır")
    t.add_argument("id")
    t.add_argument("--dal", action="store_true", help="dalı da sil")
    t.set_defaults(f=cmd_temizle)

    lm = alt.add_parser("limitler", help="aboneliklerde kalan limit ve kullanım")
    lm.add_argument("--json", action="store_true")
    lm.add_argument("--tazele", action="store_true", help="agy verisi taze olsa da yeniden oku (agy'yi ~7 sn açar)")
    lm.set_defaults(f=cmd_limitler)

    sb = alt.add_parser("sablon", help="görev tipi brif şablonu (argümansız: liste)")
    sb.add_argument("tip", nargs="?")
    sb.add_argument("--surum", type=pozitif, help="eski sürümü bas (varsayılan en yeni)")
    sb.set_defaults(f=cmd_sablon)

    m = alt.add_parser("motorlar", help="motor durumu")
    m.set_defaults(f=cmd_motorlar)

    hk = alt.add_parser("hakem", help="bitti kapısı: hakem talimatını ve JSON girdiyi ucuz modele eşzamanlı sor",
                        description="Bitti kapısı hakemi. Hakem talimatını ve JSON girdiyi ucuz bir dış modele eşzamanlı sorar, modelin JSON "
                                    "kararını doğrular, hakem.jsonl'a yazar ve tek satır JSON basar. Karneye, puan "
                                    "kapısına ve koşu listesine girmez. Çıkış: 0 gecti, 1 geri, 2 hata/zaman aşımı, 3 kota.")
    hk.add_argument("--istem", required=True, help="hakem talimatı (md dosyası)")
    hk.add_argument("--girdi", required=True, help="JSON nesnesi dosyası ya da '-' (stdin)")
    hk.add_argument("--motor", default="commandcode", choices=MOTORLAR,
                    help="commandcode (varsayılan), gemini ya da codex; opencode reddedilir")
    hk.add_argument("--model", help="model adı ya da takma ad (varsayılan: commandcode flash41, gemini ucuz)")
    hk.add_argument("--effort")
    hk.add_argument("--efor-izin", action="store_true", help="modelin günlük efor tavanını aşmaya izin ver")
    hk.add_argument("--zaman-asimi", type=pozitif, default=420, help="motor için en fazla saniye (varsayılan 420)")
    hk.add_argument("--etiket", help="kayıt için kısa etiket")
    hk.add_argument("--kota-esik", type=float, default=10,
                    help="kalan kota yüzdesi bunun altındaysa motor çağrılmaz, çıkış 3 (varsayılan 10)")
    hk.set_defaults(f=cmd_hakem)

    y = alt.add_parser("_yurut", help=argparse.SUPPRESS)
    y.add_argument("id")
    y.set_defaults(f=lambda a: yurut(a.id) or 0)

    args = p.parse_args(argv)
    return args.f(args)


if __name__ == "__main__":
    sys.exit(ana())
