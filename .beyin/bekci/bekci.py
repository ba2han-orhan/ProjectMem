#!/usr/bin/env python3
"""Atlas bekçisi: root'a kurulan PreToolUse/PostToolUse güvenlik kancası.

`/usr/bin/python3 -I /usr/local/lib/atlas-bekci/bekci.py` ile koşar; tek dosya,
yalnız standart kütüphane, vault'tan hiçbir şey içe aktarmaz. Kanca oturum kullanıcısı olarak çalışır.
Girdi stdin'de JSON, çıktı karar varsa hookSpecificOutput.

Tasarım ilkesi: kabuk kara listesi sızdırmaz olamaz; bu kanca bir emniyet kemeri.
Gerçek push hedefi ayrı bir katmanda (git pre-push kancası) denetlenir. Bu yüzden
push hedefi tam çözülmeye çalışılmaz; belirsiz her durumda ask verilir ve pre-push
katmanını devre dışı bırakan hamleler (config, hook dizini, --no-verify, GIT_*)
yakalanır.

Kurallar (deny ask'i yener):
- yikici:<alt>: geri alınamaz komutlar (deny).
- sorulan:gmail: e-posta gönderme/silme araçları (ask).
- sorulan:git-uzak: uzak/config/hook değişikliği, gh repo yazma, korunan dosyaya yazma (ask).
- sorulan:git-push: hedefi izinli olmayan ya da belirsiz git push (ask).
- sorulan:tarayici-gizli: tarayıcı girdisinde gizli alan kalıbı (ask).
- sorulan:tarayici-eylem: tarayıcıda geri alınamaz eylem (ask); yerel sunucudaki sayfada sorulmaz.
- sorulan:tarayici-yukleme: tarayıcıya yerel dosya yükleme (ask).
- sorulan:belirsiz: ayrıştırıcının çözemediği ve hassas sözcük taşıyan yapı (ask).

Kanca kendi hatasında fail-closed davranır: bozuk JSON dahil her istisna deny döner.

Ayrıştırma: kabuk metni tırnak, ikame (`$( )`, ters tırnak, `<( )`), heredoc, yorum ve
operatör farkındalığıyla komutlara bölünür; ikame içleri aynı denetimden geçer.

PostToolUse modu: `mcp__playwright__browser_*` araçlarının yanıtındaki `### Snapshot`
bloğunu `page-bekci-<time_ns>.yml` dosyasına 0600 izniyle yazar; PreToolUse kararı
bu modda çağrılmaz, hata yutulur ve çıktı basılmaz.

Bilinen sınırlar: komut adının başka bir yorumlayıcıyla gizlenmesi
(`python3 -c "os.system(...)"`) yakalanamaz; ref çözümü ajan tarafından yazılabilir
dosyaya dayanır; kasıtlı gizleme, `browser_navigate` ile URL'ye veri koyma,
`type submit:true`, `handle_dialog` ve claude-in-chrome tıklamaları kapsam dışıdır;
klavye kısayolları (tek harf) yakalanmaz.
"""
from __future__ import annotations

import fcntl
import json
import os
import pwd
import re
import shlex
import stat
import subprocess
import sys
import unicodedata
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.dont_write_bytecode = True

HOME = Path.home()
BEKCI_DIZINI = Path(__file__).resolve().parent
# Kurulu kanca depo dışında durur. Farklı bir kurulum yolu için ATLAS_VAULT_ROOT kullanılabilir.
VAULT = Path(os.environ.get("ATLAS_VAULT_ROOT") or (
    BEKCI_DIZINI.parents[1] if BEKCI_DIZINI.parent.name == ".beyin" else HOME / "Documents/demo-defter"
)).expanduser().resolve()
KAYIT_YOLU = VAULT / ".beyin" / "scripts" / ".state" / "hata-olaylari.jsonl"

VERI_HAVUZU = HOME / ".local/share/atlas/veri-havuzu"
PROJECTS = HOME / "Projects"
SERBEST = (Path("/tmp"),)

# Kendisi ya da atası silinirse geri dönüşü olmayan kökler.
KOKLER = {Path(p) for p in ("/", "/home", "/root", "/etc", "/usr", "/bin", "/sbin", "/lib",
                            "/lib64", "/boot", "/var", "/opt", "/srv", "/mnt", "/media")}
KOKLER |= {HOME, HOME / "Documents", HOME / "Desktop", HOME / "Downloads", PROJECTS, VAULT,
           HOME / ".local", HOME / ".local/share", HOME / ".local/share/atlas", VERI_HAVUZU,
           HOME / ".local/state", HOME / ".config", HOME / ".claude", HOME / ".codex",
           HOME / ".ssh", HOME / ".gnupg"}
# İçinde toplu silme yapılmayan ağaçlar.
AGACLAR = (VAULT, VERI_HAVUZU)
ONBELLEK = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules",
            ".cache", "dist", "build", ".venv", "venv"}

# Önek komutları ve değer alan bayrakları.
ONEKLER = {"sudo", "doas", "command", "builtin", "exec", "nohup", "setsid", "time", "nice",
           "ionice", "stdbuf", "env", "timeout", "xargs"}
DEGERLI_BAYRAK = {
    "sudo": {"-u", "-g", "-U", "-C", "-p", "-h", "-r", "-t", "-T", "-D", "-R",
             "--user", "--group", "--prompt", "--chdir", "--host", "--role", "--type"},
    "doas": {"-u", "-C"},
    "env": {"-u", "-C", "-a", "--unset", "--chdir", "--argv0"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "nice": {"-n", "--adjustment"},
    "ionice": {"-c", "-n", "-p", "-P", "-u", "--class", "--classdata"},
    "stdbuf": {"-i", "-o", "-e"},
    "xargs": {"-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s", "--arg-file", "--delimiter",
              "--max-args", "--max-procs", "--max-lines", "--max-chars", "--eof"},
    "exec": {"-a"},
    "time": {"-f", "-o", "--format", "--output"},
}
CWD_BAYRAK = {"env": ("-C", "--chdir"), "sudo": ("-D", "--chdir")}
SURE = re.compile(r"[\d.]+[smhd]?")
EXPORTLAR = {"export", "declare", "typeset", "local", "readonly"}
KABUKLAR = {"sh", "bash", "zsh", "dash", "ksh"}
YORUMLAYICILAR = {"python", "python3", "perl", "ruby", "node"}
BORU_METIN = {"echo", "printf"}
# Komut başında önek gibi soyulan ve ayırıcı gibi soyulan kabuk anahtar sözcükleri.
ANAHTAR_ONEK = {"{", "if", "then", "elif", "else", "while", "until", "do", "!"}
ANAHTAR_SON = {"}", "fi", "done", "esac"}
ATAMA = re.compile(r"[A-Za-z_]\w*\+?=.*", re.S)

DEGISKEN = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
JOKER = re.compile(r"[*?\[]")
TILDE_KULLANICI = re.compile(r"~([A-Za-z_][\w.-]*)")

IKAME_AD = "ATLAS_IKAME"
IKAME = "$" + IKAME_AD
MAX_IKAME = 6        # $( ) / ters tırnak iç içelik sınırı
MAX_ALT = 40         # ( ) alt kabuk iç içelik sınırı
MAX_EVAL = 4         # eval / bash -c iç içelik sınırı
SUSLU_SINIR = 64
HASSAS_SOZCUK = re.compile(r"\b(?:rm|shred|mkfs|wipefs|dd|find|git|gh|curl|wget)\b")

GMAIL_SORULAN = {
    "mcp__claude_ai_Gmail__send_message",
    "mcp__claude_ai_Gmail__reply",
    "mcp__claude_ai_Gmail__forward",
    "mcp__claude_ai_Gmail__trash_message",
    "mcp__claude_ai_Gmail__trash_thread",
    "mcp__claude_ai_Gmail__delete_label",
}
TARAYICI_TIP = {"mcp__playwright__browser_type", "mcp__playwright__browser_fill_form"}
TARAYICI_KOD = {"mcp__playwright__browser_run_code_unsafe", "mcp__playwright__browser_evaluate"}
TARAYICI_EYLEM = {
    "mcp__playwright__browser_click",
    "mcp__playwright__browser_drag",
    "mcp__playwright__browser_select_option",
    "mcp__playwright__browser_drop",
}
SNAPSHOT_DIZINI = str(HOME / ".local/share/atlas/ajan-tarayici/cikti")
# Güvenilir sitelerde yalnız dosya yükleme onayı atlanır.
# Ek liste, etkileşimli kullanıcı mesajıyla güncellenir ve araç yazımına kapalıdır.
GUVENILIR_SITELER = frozenset({"app.netlify.com", "colab.research.google.com"})
GUVENILIR_LISTE = str(HOME / ".config/atlas/bekci-guvenilir-siteler.txt")
# Mesajda adı geçen bilinen siteler (alan adı yazılmasa da tanınır).
GUVENILIR_TAKMA = {
    "colab": "colab.research.google.com",
    "netlify": "app.netlify.com",
    "drive": "drive.google.com",
    "github": "github.com",
    "huggingface": "huggingface.co",
    "kaggle": "www.kaggle.com",
}
GUVENILIR_SAYFA_OMRU = 600.0  # saniye; son sayfa kaydı bundan eskiyse güvenilmez
SON_URL_DOSYASI = "bekci-son-url.json"
# Yerel sayfalarda tıklama, tuş ve evaluate için onay istenmez.
# "file": diskteki HTML (file:// adresi; ana makinesi yok, kayıtta bu adla tutulur).
YEREL_HOSTLAR = frozenset({"127.0.0.1", "localhost", "::1", "0.0.0.0", "file"})
# Yerel sayfa kaydı 30 dakika geçerlidir.
YEREL_SAYFA_OMRU = 1800.0
MAX_SNAPSHOT_BOYUT = 8 * 1024 * 1024  # 8 MB
REF_KALIBI = re.compile(r"^(f\d+)?e\d+$")
ETKILESIMLI_ROLLER = {
    "button", "menuitem", "menuitemcheckbox", "menuitemradio", "option", "link"
}
TAM_ROLLER = {
    "button", "menuitem", "menuitemcheckbox", "menuitemradio", "option"
}
GUCLU_SECICI_SOZCIKLER = (
    "send", "delete", "trash", "forward", "checkout",
    "paynow", "purchase", "submit", "gonder"
)
EVALUATE_EYLEM_KALIPLARI = (
    ".click(",
    "dispatchEvent(",
    ".submit(",
    "requestSubmit(",
    "fetch(",
    "XMLHttpRequest",
    "sendBeacon(",
    "new WebSocket(",
    "window.open(",
    "location.href =",
    "location =",
    "location.assign(",
    ".press(",
    "keyboard.",
)
# Ajan tarayıcısında mekanik sayılıp sorulmayanlar.
AJAN_SERBEST_KALIPLAR = {".click(", "dispatchEvent(", ".press(", "keyboard."}
TEHLIKELI_TUSLAR = {
    "control+enter",
    "meta+enter",
    "controlormeta+enter",
    "delete",
    "shift+delete",
}

_TR_MAP = str.maketrans({
    "İ": "i", "I": "i", "ı": "i",
    "ç": "c", "Ç": "c",
    "ğ": "g", "Ğ": "g",
    "ö": "o", "Ö": "o",
    "ş": "s", "Ş": "s",
    "ü": "u", "Ü": "u",
})

RISKLI_TANIMLAR = [
    # E-posta
    ("delete permanently", "delete permanently"),
    ("permanently delete", "permanently delete"),
    ("kalici olarak silinsin", "kalıcı olarak silinsin"),
    ("kalici olarak sil", "kalıcı olarak sil"),
    ("cop kutusunu bosalt", "çöp kutusunu boşalt"),
    ("cop kutusuna tasi", "çöp kutusuna taşı"),
    ("empty folder", "empty folder"),
    ("klasoru bosalt", "klasörü boşalt"),
    ("cope tasi", "çöpe taşı"),
    ("copu bosalt", "çöpü boşalt"),
    ("cope at", "çöpe at"),
    ("move to trash", "move to trash"),
    ("empty trash", "empty trash"),
    ("send now", "send now"),
    ("gonderiniz", "gönderiniz"),
    ("gonderin", "gönderin"),
    ("gonder", "gönder"),
    ("iletin", "iletin"),
    ("ilet", "ilet"),
    ("yonlendirin", "yönlendirin"),
    ("yonlendir", "yönlendir"),
    ("silinsin", "silinsin"),
    ("siliniz", "siliniz"),
    ("silin", "silin"),
    ("sil", "sil"),
    ("send", "send"),
    ("forward", "forward"),
    ("delete", "delete"),
    ("trash", "trash"),
    # Ödeme
    ("odemeyi tamamla", "ödemeyi tamamla"),
    ("odeme yap", "ödeme yap"),
    ("odemeye gec", "ödemeye geç"),
    ("siparisi tamamla", "siparişi tamamla"),
    ("siparisi onayla", "siparişi onayla"),
    ("siparis ver", "sipariş ver"),
    ("satin al", "satın al"),
    ("hemen al", "hemen al"),
    ("confirm order", "confirm order"),
    ("complete order", "complete order"),
    ("place order", "place order"),
    ("pay now", "pay now"),
    ("check out", "check out"),
    ("buy now", "buy now"),
    ("abone ol", "abone ol"),
    ("odeyin", "ödeyin"),
    ("ode", "öde"),
    ("checkout", "checkout"),
    ("purchase", "purchase"),
    ("subscribe", "subscribe"),
    ("pay", "pay"),
    # Hesap/Form
    ("create account", "create account"),
    ("hesap olustur", "hesap oluştur"),
    ("kayit ol", "kayıt ol"),
    ("sign up", "sign up"),
    ("register", "register"),
    ("submit", "submit"),
]
RISKLI_TANIMLAR.sort(key=lambda x: len(x[0]), reverse=True)
RISKLI_KALIPLAR = [
    (re.compile(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])"), gorunum)
    for k, gorunum in RISKLI_TANIMLAR
]
DOSYA_ARACLARI = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
# Alt çizgi ve tire yazımları normalize edilip boşluklu kalıplarla karşılaştırılır.
TARAYICI_GIZLI_KALIPLAR = (
    "password", "passwd", "şifre", "sifre", "parola",
    "card number", "cardnumber", "kart numarası", "kart numarasi", "kart no",
    "cc number", "ccnumber", "cc csc", "cc exp",
    "cvv", "cvc", "security code", "securitycode", "güvenlik kodu",
    "expiry", "son kullanma", "iban",
)
GIZLI_KISA = re.compile(r"(?<![a-z0-9])(?:pin|otp|2fa)(?![a-z0-9])")

GH_REPO_YAZMA = {"create", "fork", "delete", "rename", "edit", "archive", "unarchive", "transfer"}
GH_DEGERLI = {"-R", "--repo", "--hostname"}
GIT_DEGERLI = {"--namespace", "--super-prefix", "--attr-source"}
GIT_KISA_ALT = {"push", "reset", "clean", "checkout", "restore", "stash", "switch", "reflog",
                "gc", "prune", "worktree", "config", "remote", "send-pack", "http-push"}
YAZMA_YON = {">", ">>", ">|", "&>", "&>>", "<>", ">&"}
# Argümanlarından herhangi biri korunan dosyaysa soran komutlar / yalnız hedef argümanı.
KORUNAN_HEPSI = {"tee", "mv", "rm", "chmod", "truncate", "unlink", "chattr", "chown"}
KORUNAN_HEDEF = {"cp", "install", "rsync", "ln"}

IC_HATA_MESAJ = (
    "Atlas bekçisi hata verdi; Deniz `!` ile komutu kendisi çalıştırabilir ya da "
    "`sudo /usr/local/lib/atlas-bekci/kaldir.sh --kaldir` ile bekçiyi kaldırabilir"
)

_BASLANGIC = [0.0]
ALT_SURE = 3.0       # git alt süreçleri için toplam bütçe (kanca zaman aşımı 5 sn)


class Red(Exception):
    def __init__(self, kural: str, mesaj: str):
        super().__init__(mesaj)
        self.kural = kural


# --- ayrıştırıcı ------------------------------------------------------------------------

DUZ = re.compile(r"[^\s;&|()<>\\'\"$`]+")
DUZ_ARIT = re.compile(r"[^\s;&|()\\'\"$`]+")
CIFT_DUZ = re.compile(r'[^"\\$`]+')
GOVDE_DUZ = re.compile(r"[^\\$`]+")
AD_RE = re.compile(r"\w+")
GERI_KACIS = re.compile(r"\\([`\\$])")


class Komut:
    __slots__ = ("sozcukler", "yonl", "ham", "onceki", "sonraki")

    def __init__(self, sozcukler, yonl, ham, onceki, sonraki):
        self.sozcukler = sozcukler
        self.yonl = yonl
        self.ham = ham
        self.onceki = onceki
        self.sonraki = sonraki


class Ayristirici:
    """Kabuk metnini olay listesine çevirir: ("k", Komut) | ("<",) alt kapsam aç | (">",) kapat."""

    def __init__(self, metin: str, ikame: int = 0, arit: int = 0):
        self.m = metin
        self.n = len(metin)
        self.i = 0
        self.olaylar: list[tuple] = []
        self.belirsiz: list[str] = []
        self.ikame = ikame
        self.alt = 0
        self.arit = arit
        self.bekleyen: list[tuple] = []
        self.kmd_bas = 0

    def coz(self) -> "Ayristirici":
        self._blok(False)
        return self

    # -- yardımcılar --
    def _yan_ayristir(self, metin: str) -> None:
        alt = Ayristirici(metin, self.ikame + 1, self.arit).coz()
        self.olaylar.append(("<",))
        self.olaylar.extend(alt.olaylar)
        self.olaylar.append((">",))
        self.belirsiz.extend(alt.belirsiz)

    def _dengesiz(self, konum: int) -> None:
        """Kapanmayan tırnak/ikame: ham metni belirsiz say, kalanı düz kod olarak da denetle."""
        self.belirsiz.append(self.m[self.kmd_bas:][:4000])
        self._yan_ayristir(self.m[konum + 1:])

    def _atla_paranteze(self) -> None:
        derin = 1
        while self.i < self.n and derin:
            c = self.m[self.i]
            derin += (c == "(") - (c == ")")
            self.i += 1

    def _alt_blok(self, bas: int, arit: bool = False, ikame: bool = True) -> None:
        """self.i, açılış parantezinden hemen sonrasında. Eşleşen `)` ile biter."""
        sayac = self.ikame if ikame else self.alt
        sinir = MAX_IKAME if ikame else MAX_ALT
        if sayac >= sinir:
            self._atla_paranteze()
            self.belirsiz.append(self.m[bas:self.i])
            return
        if ikame:
            self.ikame += 1
        else:
            self.alt += 1
        if arit:
            self.arit += 1
        self.olaylar.append(("<",))
        tamam = self._blok(True)
        self.olaylar.append((">",))
        if arit:
            self.arit -= 1
            if self.m[self.i:self.i + 1] == ")":
                self.i += 1
        if ikame:
            self.ikame -= 1
        else:
            self.alt -= 1
        if not tamam:
            self.belirsiz.append(self.m[bas:][:4000])

    # -- komut düzeyi --
    def _blok(self, ic: bool) -> bool:
        m, n = self.m, self.n
        soz: list[str] = []
        yonl: list[list] = []
        durum = {"bas": None, "onceki": "", "yon": None}
        eski_bas = self.kmd_bas

        def bitir(sonraki: str, son: int) -> None:
            nonlocal soz, yonl
            if soz or yonl:
                ham = m[durum["bas"]:son] if durum["bas"] is not None else ""
                self.olaylar.append(("k", Komut(soz, yonl, ham, durum["onceki"], sonraki)))
            soz, yonl = [], []
            durum["bas"] = None
            durum["onceki"] = sonraki
            durum["yon"] = None

        def basla(i: int) -> None:
            if durum["bas"] is None:
                durum["bas"] = i
                self.kmd_bas = i

        tamam = False
        while True:
            while self.i < n and m[self.i] in " \t":
                self.i += 1
            if self.i >= n:
                break
            i = self.i
            c = m[i]
            sonraki = m[i + 1:i + 2]
            if c == "\n":
                bitir("\n", i)
                self.i = i + 1
                self._heredoc_oku()
                continue
            if c == "#":
                j = m.find("\n", i)
                self.i = n if j == -1 else j
                continue
            if c == "\\" and sonraki == "\n":
                self.i = i + 2
                continue
            if c == ")":
                bitir(")", i)
                self.i = i + 1
                if ic:
                    tamam = True
                    break
                continue
            if c == "(":
                bitir("(", i)
                if sonraki == "(":
                    self.i = i + 2
                    self._alt_blok(i, arit=True, ikame=False)
                else:
                    self.i = i + 1
                    self._alt_blok(i, ikame=False)
                durum["onceki"] = ")"
                continue
            if c == "&" and sonraki == ">" and not self.arit:
                basla(i)
                self.i = i + (3 if m[i + 2:i + 3] == ">" else 2)
                durum["yon"] = m[i:self.i]
                continue
            if c in ";&|":
                uc, iki = m[i:i + 3], m[i:i + 2]
                if uc == ";;&":
                    op = uc
                elif iki in ("&&", "||", "|&", ";;", ";&"):
                    op = iki
                else:
                    op = c
                bitir(op, i)
                self.i = i + len(op)
                continue
            if c in "<>" and not self.arit and sonraki != "(":
                basla(i)
                op = self._yon_op()
                if op in ("<<", "<<-"):
                    self._bosluk()
                    delim, duz = self._kelime()
                    girdi = ["<<", ""]
                    yonl.append(girdi)
                    self.bekleyen.append((delim, duz, girdi))
                    durum["yon"] = None
                else:
                    durum["yon"] = op
                continue
            # kelime
            basla(i)
            kelime, duz = self._kelime()
            if (duz and kelime.isdigit() and self.i < n and m[self.i] in "<>"
                    and not self.arit and m[self.i + 1:self.i + 2] != "("):
                continue  # fd öneki: 2>&1
            if durum["yon"] is not None:
                yonl.append([durum["yon"], kelime])
                durum["yon"] = None
            else:
                soz.append(kelime)
        bitir("", n)
        self.kmd_bas = eski_bas
        return tamam if ic else True

    def _bosluk(self) -> None:
        while self.i < self.n and self.m[self.i] in " \t":
            self.i += 1

    def _yon_op(self) -> str:
        m, i = self.m, self.i
        for op in ("<<<", "<<-", "<<", "<>", "<&", ">>", ">|", ">&", ">", "<"):
            if m.startswith(op, i):
                self.i = i + len(op)
                return op
        self.i = i + 1
        return m[i]

    def _heredoc_oku(self) -> None:
        m, n = self.m, self.n
        for delim, duz, girdi in self.bekleyen:
            bas = son = self.i
            while self.i < n:
                e = m.find("\n", self.i)
                e = n if e == -1 else e
                satir = m[self.i:e]
                self.i = min(e + 1, n)
                if satir.strip() == delim:
                    break
                son = self.i
            govde = m[bas:son]
            girdi[1] = govde
            if duz and ("$" in govde or "`" in govde):
                alt = Ayristirici(govde, self.ikame + 1, self.arit)
                alt._cift([], None)
                self.olaylar.append(("<",))
                self.olaylar.extend(alt.olaylar)
                self.olaylar.append((">",))
                self.belirsiz.extend(alt.belirsiz)
        self.bekleyen = []

    # -- kelime düzeyi --
    def _kelime(self) -> tuple[str, bool]:
        m, n = self.m, self.n
        t: list[str] = []
        duz = True
        bas = self.i
        while self.i < n:
            i = self.i
            mt = (DUZ_ARIT if self.arit else DUZ).match(m, i)
            if mt:
                t.append(mt.group())
                self.i = mt.end()
                continue
            c = m[i]
            if c in " \t\n;&|)":
                break
            if c == "(":
                if t and t[-1].endswith("="):
                    duz = False
                    self.i = i + 1
                    self._alt_blok(i, ikame=False)
                    t.append(IKAME)
                    continue
                break
            if c in "<>":
                if m[i + 1:i + 2] == "(":
                    duz = False
                    self.i = i + 2
                    self._alt_blok(i)
                    self.belirsiz.append(m[i:self.i][:4000])
                    t.append(IKAME)
                    continue
                break
            duz = False
            if c == "\\":
                if i + 1 < n:
                    if m[i + 1] != "\n":
                        t.append(m[i + 1])
                    self.i = i + 2
                else:
                    self.i = n
            elif c == "'":
                j = m.find("'", i + 1)
                if j == -1:
                    self._dengesiz(i)
                    t.append(m[i + 1:])
                    self.i = n
                else:
                    t.append(m[i + 1:j])
                    self.i = j + 1
            elif c == '"':
                self.i = i + 1
                self._cift(t, '"')
            elif c == "$":
                if m[i + 1:i + 2] in ("'", '"'):
                    self.i = i + 1
                else:
                    self._dolar(t)
            elif c == "`":
                self._geri(t)
            else:
                self.i = i + 1
        if self.i == bas:
            self.i += 1
        return "".join(t), duz

    def _cift(self, t: list[str], kapat: str | None) -> None:
        m, n = self.m, self.n
        bas = self.i
        duz_re = CIFT_DUZ if kapat else GOVDE_DUZ
        while self.i < n:
            i = self.i
            c = m[i]
            if c == kapat:
                self.i = i + 1
                return
            if c == "\\":
                nx = m[i + 1:i + 2]
                if nx == "\n":
                    self.i = i + 2
                elif nx and nx in '$`"\\':
                    t.append(nx)
                    self.i = i + 2
                else:
                    t.append("\\")
                    self.i = i + 1
            elif c == "$":
                self._dolar(t)
            elif c == "`":
                self._geri(t)
            else:
                mt = duz_re.match(m, i)
                t.append(mt.group())
                self.i = mt.end()
        if kapat:
            self._dengesiz(bas - 1)

    def _dolar(self, t: list[str]) -> None:
        m, n, i = self.m, self.n, self.i
        nx = m[i + 1:i + 2]
        if nx == "(":
            if m[i + 2:i + 3] == "(":
                self.i = i + 3
                self._alt_blok(i, arit=True)
            else:
                self.i = i + 2
                self._alt_blok(i)
            t.append(IKAME)
        elif nx == "{":
            self.i = i + 2
            derin = 1
            kapandi = False
            while self.i < n:
                c = m[self.i]
                if c == "\\":
                    self.i += 2
                elif c == "'":
                    j = m.find("'", self.i + 1)
                    self.i = n if j == -1 else j + 1
                elif c == '"':
                    self.i += 1
                    self._cift([], '"')
                elif c == "$" and m[self.i + 1:self.i + 2] in ("(", "{"):
                    self._dolar([])
                elif c == "`":
                    self._geri([])
                else:
                    self.i += 1
                    if c == "{":
                        derin += 1
                    elif c == "}":
                        derin -= 1
                        if derin == 0:
                            kapandi = True
                            break
            if not kapandi:
                self.belirsiz.append(m[self.kmd_bas:][:4000])
                t.append(IKAME)
                return
            icerik = m[i + 2:self.i - 1]
            t.append("${" + icerik + "}" if AD_RE.fullmatch(icerik) else IKAME)
        elif nx and (nx.isalpha() or nx == "_"):
            mt = AD_RE.match(m, i + 1)
            t.append("$" + mt.group())
            self.i = mt.end()
        elif nx and nx in "#?$!@*-0123456789":
            t.append(IKAME)
            self.i = i + 2
        else:
            t.append("$")
            self.i = i + 1

    def _geri(self, t: list[str]) -> None:
        m, n, i = self.m, self.n, self.i
        j = i + 1
        while j < n and m[j] != "`":
            j += 2 if m[j] == "\\" else 1
        if j >= n:
            self.i = n
            self.belirsiz.append(m[self.kmd_bas:][:4000])
            self._yan_ayristir(m[i + 1:])
        else:
            self.i = j + 1
            if self.ikame >= MAX_IKAME:
                self.belirsiz.append(m[i:j + 1][:4000])
            else:
                self._yan_ayristir(GERI_KACIS.sub(r"\1", m[i + 1:j]))
        t.append(IKAME)


def _uz(ad: str, tam: str, en_az: int) -> bool:
    """Uzun seçenek adı `tam`'ın (kısaltılabilir) yazımı mı."""
    return len(ad) >= en_az and tam.startswith(ad)


def _suslu(w: str, sinir: int = SUSLU_SINIR) -> list[str]:
    """Basit virgüllü süslü parantez genişletmesi (iç içe dahil, en çok `sinir` sonuç)."""
    if "{" not in w or "," not in w or any(c.isspace() for c in w):
        return [w]
    i = w.find("{")
    while i != -1:
        derin, virgul, j, kapandi = 0, [], i, False
        for j in range(i, len(w)):
            c = w[j]
            if c == "{":
                derin += 1
            elif c == "}":
                derin -= 1
                if derin == 0:
                    kapandi = True
                    break
            elif c == "," and derin == 1:
                virgul.append(j)
        if kapandi and virgul:
            onek, son = w[:i], w[j + 1:]
            sonuc: list[str] = []
            onceki = i + 1
            for v in virgul + [j]:
                for s in _suslu(onek + w[onceki:v] + son, sinir):
                    sonuc.append(s)
                    if len(sonuc) >= sinir:
                        return sonuc
                onceki = v + 1
            return sonuc
        i = w.find("{", i + 1)
    return [w]


# --- yardımcı kurallar -------------------------------------------------------------------

def _riskli_ad(ad: str) -> bool:
    return ad.startswith("GIT_") or ad in ("HOME", "XDG_CONFIG_HOME")


def _riskli_config(k: str) -> bool:
    """`anahtar` ya da `anahtar=değer`: uzak/url/hook/alias/include anahtarı mı (büyük/küçük harfe duyarsız)."""
    a = k.partition("=")[0].strip().lower()
    return (a.startswith(("remote.", "url.", "hook.", "include.", "includeif.", "alias."))
            or "insteadof" in a or a == "core.hookspath"
            or (a.startswith("branch.") and a.endswith(".pushremote")))


def _git_config_yazma(geri: list[str]) -> str | None:
    """`git config` yazma çağrısında hassas anahtar yazılıyorsa mesaj, değilse None."""
    okuma = False
    yazma_bayragi = False
    konumsal: list[str] = []
    i = 0
    while i < len(geri):
        a = geri[i]
        i += 1
        if a == "--":
            continue
        if a.startswith("--"):
            ad = a[2:].partition("=")[0]
            if ad == "list" or ad.startswith("get"):
                okuma = True
            elif ad in ("unset", "unset-all", "add", "replace-all", "rename-section",
                        "remove-section", "edit"):
                yazma_bayragi = True
            elif ad in ("file", "blob", "default", "type", "comment") and "=" not in a:
                i += 1  # değer alan seçenek
            continue
        if a.startswith("-") and len(a) > 1:
            if a in ("-f", "-t"):
                i += 1
            elif a == "-l":
                okuma = True
            elif a == "-e":
                yazma_bayragi = True
            continue
        konumsal.append(a)
    if okuma or not konumsal:
        return None
    if konumsal[0] in ("get", "list"):
        return None
    if konumsal[0] in ("set", "unset", "rename-section", "remove-section"):
        if len(konumsal) < 2:
            return None
        anahtar = konumsal[1]
    else:
        if len(konumsal) < 2 and not yazma_bayragi:
            return None
        anahtar = konumsal[0]
    if _riskli_config(anahtar):
        return f"git config uzak/hook/url anahtarı yazıyor: {anahtar}"
    return None


def _gh_ayir(argv: list[str]) -> list[str]:
    """gh genel seçeneklerini (-R/--repo/--hostname ve değerleri) soyar."""
    sonuc, i = [], 0
    while i < len(argv):
        a = argv[i]
        if a in GH_DEGERLI:
            i += 2
            continue
        if a.startswith(("--repo=", "--hostname=")) or (a.startswith("-R") and len(a) > 2 and a[2] != "-"):
            i += 1
            continue
        sonuc.append(a)
        i += 1
    return sonuc


def _gh_api_yazma(geri: list[str]) -> bool:
    """`gh api` çağrısı GET dışı yöntem ya da gövde alanı taşıyorsa True."""
    method = None
    alanli = False
    i = 0
    while i < len(geri):
        a = geri[i]
        if a in ("-X", "--method") and i + 1 < len(geri):
            method = geri[i + 1]
            i += 2
            continue
        if a.startswith("--method="):
            method = a[len("--method="):]
        elif a.startswith("-X") and len(a) > 2:
            method = a[2:]
        elif a in ("-f", "-F", "--field", "--raw-field", "--input"):
            alanli = True
        elif a.startswith(("-f", "-F")) and len(a) > 2 and not a.startswith("--"):
            alanli = True
        i += 1
    return alanli or (method is not None and method.upper() != "GET")


def _url_normalize(url: str) -> str:
    u = url.strip().lower()
    while u.endswith("/"):
        u = u[:-1]
    if u.endswith(".git"):
        u = u[:-4]
    return u


def _izinli_uzaklar() -> set[str]:
    yol = Path(__file__).resolve().parent / "izinli-uzaklar.txt"
    sonuc: set[str] = set()
    try:
        for satir in yol.read_text(encoding="utf-8").splitlines():
            satir = satir.strip()
            if not satir or satir.startswith("#"):
                continue
            sonuc.add(_url_normalize(satir))
    except OSError:
        pass
    return sonuc


def _push_ayir(geri: list[str]) -> tuple[list[str], str | None, bool]:
    """`git push` argümanları: (konumsal, --repo değeri, --no-verify var mı)."""
    poz: list[str] = []
    repo = None
    no_verify = False
    bitti = False
    i = 0
    while i < len(geri):
        a = geri[i]
        i += 1
        if bitti or not a.startswith("-") or a == "-":
            poz.append(a)
        elif a == "--":
            bitti = True
        elif a.startswith("--"):
            ad, esit, deger = a[2:].partition("=")
            if _uz(ad, "no-verify", 4):
                no_verify = True
            elif _uz(ad, "repo", 3):
                if esit:
                    repo = deger or repo
                elif i < len(geri):
                    repo = geri[i]
                    i += 1
            elif any(_uz(ad, t, 3) for t in ("push-option", "receive-pack", "exec")):
                if not esit:
                    i += 1
        elif a == "-o":
            i += 1
    return poz, repo, no_verify


class Git:
    __slots__ = ("cwd", "belirli", "c", "gitdir", "worktree", "exec_path", "alt", "geri")


class Yurutme:
    """Önek/ortam soyulmuş basit komut ve çalıştığı dizin."""
    __slots__ = ("env", "argv", "cwd", "yonl", "ham", "riskli_once")

    def __init__(self, env, argv, cwd, yonl, ham, riskli_once):
        self.env = env
        self.argv = argv
        self.cwd = cwd
        self.yonl = yonl
        self.ham = ham
        self.riskli_once = riskli_once


class Bekci:
    def __init__(self, cwd: str | None):
        self.cwd = Path(os.path.abspath(cwd)) if cwd else Path.cwd()
        self.degiskenler = {"HOME": str(HOME), "CLAUDE_PROJECT_DIR": str(VAULT)}
        self.yigin: list[tuple] = []
        self.yurutmeler: list[Yurutme] = []
        self.belirsiz: list[str] = []
        self.riskli = False
        self._ek_env: list[str] = []
        self._onbellek: dict = {}
        self._boru: tuple[str, list[str]] | None = None
        self._boru_sor: list[str] = []

    # --- yol --------------------------------------------------------------
    def _cozumle(self, ham: str) -> tuple[str, bool]:
        if ham == "~" or ham.startswith("~/"):
            ham = str(HOME) + ham[1:]
        elif ham.startswith("~"):
            mt = TILDE_KULLANICI.match(ham)
            if mt:
                try:
                    ham = pwd.getpwnam(mt.group(1)).pw_dir + ham[mt.end():]
                except KeyError:
                    pass
        bilinmeyen = False

        def degis(m):
            nonlocal bilinmeyen
            ad = m.group(1) or m.group(2)
            if ad == "PWD":
                return str(self.cwd)
            if ad in self.degiskenler:
                return self.degiskenler[ad]
            if ad in os.environ:
                return os.environ[ad]
            bilinmeyen = True
            return ""

        return DEGISKEN.sub(degis, ham), bilinmeyen

    def _genislet(self, ham: str) -> str | None:
        sonuc, bilinmeyen = self._cozumle(ham)
        return None if bilinmeyen and not sonuc.startswith("/") else sonuc

    def _yol(self, ham: str, cwd: Path | None = None) -> Path | None:
        genis = self._genislet(ham)
        if genis is None or not genis:
            return None
        return Path(os.path.normpath((cwd or self.cwd) / genis))

    @staticmethod
    def _icinde(yol: Path, kok: Path) -> bool:
        return yol == kok or kok in yol.parents

    def _serbest(self, yol: Path) -> bool:
        return any(self._icinde(yol, s) for s in SERBEST)

    def _tmp_icinde(self, yol: Path) -> bool:
        """Hem yazılı yol hem sembolik bağlar çözülmüş hali serbest ağaçta mı."""
        try:
            gercek = Path(os.path.realpath(yol))
        except OSError:
            return False
        return self._serbest(yol) and self._serbest(gercek)

    def _hedef_denetle(self, ham: str, ozyinelemeli: bool, arac: str, cwd: Path) -> None:
        genis = self._genislet(ham)
        if not genis:
            return
        joker = bool(JOKER.search(genis))
        taban = genis
        if joker:
            taban = (genis[: JOKER.search(genis).start()].rpartition("/")[0]
                     or ("/" if genis.startswith("/") else "."))
        yol = Path(os.path.normpath(cwd / taban))
        adaylar = {yol}
        try:
            adaylar.add(Path(os.path.realpath(yol)))
        except OSError:
            pass
        for aday in adaylar:
            if self._serbest(aday):
                continue
            if ONBELLEK & set(aday.parts):
                continue
            if ozyinelemeli or joker:
                for kok in KOKLER:
                    if aday == kok or self._icinde(kok, aday):
                        raise Red(arac, f"{arac} korunan kökü siliyor: {kok}")
                if aday.name == ".git":
                    raise Red(arac, f"{arac} bir git geçmişini siliyor: {aday}")
                if aday.parent == PROJECTS:
                    raise Red(arac, f"{arac} bir projenin tamamını siliyor: {aday}")
                for agac in AGACLAR:
                    if self._icinde(aday, agac):
                        raise Red(arac, f"{arac} korunan ağaçta toplu silme yapıyor: {aday}")

    # --- yürütme ----------------------------------------------------------
    def calistir(self, metin: str, derinlik: int = 0) -> None:
        self._icerde(metin, derinlik, False)

    def _icerde(self, metin: str, derinlik: int, kapsam: bool) -> None:
        if derinlik > MAX_EVAL:
            raise Red("derinlik", "eval/bash -c iç içelik sınırı aşıldı, içerik denetlenemiyor")
        if kapsam:
            self.yigin.append((self.cwd, dict(self.degiskenler)))
        p = Ayristirici(metin).coz()
        self.belirsiz.extend(p.belirsiz)
        self._yuru(p.olaylar, derinlik)
        if kapsam and self.yigin:
            self.cwd, self.degiskenler = self.yigin.pop()

    def _yuru(self, olaylar: list[tuple], derinlik: int) -> None:
        for ev in olaylar:
            if ev[0] == "<":
                self.yigin.append((self.cwd, dict(self.degiskenler)))
            elif ev[0] == ">":
                if self.yigin:
                    self.cwd, self.degiskenler = self.yigin.pop()
            else:
                self._komut(ev[1], derinlik)

    def _ata(self, atama: str) -> None:
        ad, _, deger = atama.partition("=")
        ad = ad.rstrip("+")
        if _riskli_ad(ad):
            self.riskli = True
        genis = self._genislet(deger)
        if genis is not None:
            self.degiskenler[ad] = genis

    def _onek(self, ad: str, rest: list[str], cwd: Path):
        """Önek komutunun seçeneklerini soyar. (kalan, cwd, env -S metni | None) döner."""
        degerli = DEGERLI_BAYRAK.get(ad, ())
        cwd_bayrak = CWD_BAYRAK.get(ad, ())
        sure_goruldu = False
        while rest:
            w = rest[0]
            if w == "--":
                rest = rest[1:]
                break
            if w == "{}":
                rest = rest[1:]
                continue
            if w.startswith("-") and len(w) > 1:
                if ad == "env":
                    if w in ("-S", "--split-string") and len(rest) > 1:
                        return rest[2:], cwd, rest[1]
                    if w.startswith("--split-string="):
                        return rest[1:], cwd, w.partition("=")[2]
                    if w.startswith("-S") and not w.startswith("--"):
                        return rest[1:], cwd, w[2:]
                if ad == "env":
                    # ortamı temizlemek HOME/GIT_* atamasıyla aynı etkiyi yapar (global config okunmaz)
                    if w in ("-i", "--ignore-environment"):
                        self._ek_env.append("GIT_ORTAM_TEMIZLENDI=1")
                    elif w in ("-u", "--unset") and len(rest) > 1 and _riskli_ad(rest[1]):
                        self._ek_env.append(f"GIT_ORTAM_TEMIZLENDI={rest[1]}")
                if w in cwd_bayrak and len(rest) > 1:
                    cwd = self._yol(rest[1], cwd) or cwd
                    rest = rest[2:]
                elif w.partition("=")[0] in cwd_bayrak and "=" in w:
                    cwd = self._yol(w.partition("=")[2], cwd) or cwd
                    rest = rest[1:]
                elif w in degerli and len(rest) > 1:
                    rest = rest[2:]
                else:
                    rest = rest[1:]
                continue
            if ad == "timeout" and not sure_goruldu and SURE.fullmatch(w):
                sure_goruldu = True
                rest = rest[1:]
                continue
            break
        return rest, cwd, None

    def _komut(self, k: Komut, derinlik: int) -> None:
        soz: list[str] = []
        kesildi = False
        for w in k.sozcukler:
            parca = _suslu(w)
            kesildi |= len(parca) >= SUSLU_SINIR
            soz.extend(parca)
        if kesildi:
            self.belirsiz.append(k.ham[:4000])
        cwd = self.cwd
        env: list[str] = []
        self._ek_env = []
        while soz:
            w = soz[0]
            ad = os.path.basename(w)
            if w in ANAHTAR_ONEK or w in ANAHTAR_SON:
                soz = soz[1:]
            elif w == "function":
                soz = soz[2:]
            elif ATAMA.fullmatch(w):
                env.append(w)
                soz = soz[1:]
            elif ad in EXPORTLAR:
                for a in soz[1:]:
                    if ATAMA.fullmatch(a):
                        self._ata(a)
                soz = []
            elif ad in ONEKLER:
                soz, cwd, metin = self._onek(ad, soz[1:], cwd)
                if metin is not None:
                    self._icerde(metin + " " + " ".join(shlex.quote(x) for x in soz),
                                 derinlik + 1, False)
                    return
            else:
                break
        env.extend(self._ek_env)
        if not soz:
            for a in env:
                self._ata(a)
            if k.yonl:
                self.yurutmeler.append(Yurutme(env, [], cwd, k.yonl, k.ham, self.riskli))
            return
        if "$" in soz[0]:
            ad_, bil = self._cozumle(soz[0])
            if bil:
                self.belirsiz.append(k.ham[:4000])
            else:
                soz[0] = ad_
        ad = os.path.basename(soz[0])
        if ad.startswith("git-") and ad[4:] in GIT_KISA_ALT:
            soz = ["git", ad[4:]] + soz[1:]
            ad = "git"
        argumanlar = soz[1:]
        onceki_boru = self._boru if k.onceki in ("|", "|&") else None
        if onceki_boru is not None and (ad in KABUKLAR or ad in YORUMLAYICILAR):
            self._boru_alici(ad, argumanlar, onceki_boru, derinlik)
        y = Yurutme(env, soz, cwd, k.yonl, k.ham, self.riskli)
        self.yurutmeler.append(y)
        if ad == "cd":
            kapsamli = k.sonraki in ("|", "|&", "&") or k.onceki in ("|", "|&")
            argumanlar = [a for a in argumanlar if a not in ("-L", "-P", "--")]
            hedef = self._yol(argumanlar[0] if argumanlar else "~", cwd)
            if hedef is not None and not kapsamli:
                self.cwd = hedef
        elif ad == "eval":
            if any(IKAME in a or "$" in a and self._cozumle(a)[1] for a in argumanlar):
                self.belirsiz.append(k.ham[:4000])
            self._icerde(" ".join(argumanlar), derinlik + 1, False)
        elif ad in KABUKLAR:
            kod = self._kabuk_kodu(argumanlar)
            if kod is not None:
                if "$" in kod and self._cozumle(kod)[1]:
                    self.belirsiz.append(k.ham[:4000])
                self._icerde(kod, derinlik + 1, True)
            for op, hedef in k.yonl:
                if op in ("<<", "<<<") and hedef:
                    self._icerde(hedef, derinlik + 1, True)
        elif ad == "rm":
            self._rm(ad, argumanlar, cwd)
        elif ad == "find":
            self._find(argumanlar, cwd)
        elif ad == "git":
            self._git_yikici(y, derinlik)
        elif ad.startswith("mkfs") or ad in ("wipefs", "shred"):
            raise Red("mkfs", f"{ad} veriyi kalıcı olarak yok ediyor")
        elif ad == "dd" and any(a.startswith("of=/dev/") and a != "of=/dev/null" for a in argumanlar):
            raise Red("dd", "dd bir aygıtın üzerine yazıyor")
        self._boru = (ad, argumanlar) if k.sonraki in ("|", "|&") else None

    def _boru_metni(self, ad: str, argumanlar: list[str]) -> str:
        if not argumanlar:
            return ""
        if ad == "echo":
            j = 0
            while j < len(argumanlar) and re.fullmatch(r"-[neE]+", argumanlar[j]):
                j += 1
            return " ".join(argumanlar[j:])
        if "%" in argumanlar[0]:
            return " ".join(argumanlar[1:])
        return " ".join(argumanlar)

    def _boru_alici(self, ad: str, argumanlar: list[str],
                    onceki: tuple[str, list[str]], derinlik: int) -> None:
        if ad in KABUKLAR:
            if self._kabuk_kodu(argumanlar) is not None:
                return
            if any(not a.startswith(("-", "+")) for a in argumanlar):
                return
        else:
            nonopt = [a for a in argumanlar if not a.startswith("-")]
            if argumanlar and nonopt != ["-"]:
                return
        p_ad, p_arg = onceki
        if p_ad not in BORU_METIN:
            self._boru_sor.append(f"{ad} borudan kod alıyor (önceki aşama: {p_ad})")
            return
        metin = self._boru_metni(p_ad, p_arg)
        if ad in KABUKLAR:
            if "$" in metin or IKAME in metin:
                self._boru_sor.append(f"{p_ad} çıktısı borudan {ad}'a gidiyor, içerik sabit değil")
                return
            self._icerde(metin, derinlik + 1, False)
        elif HASSAS_SOZCUK.search(metin):
            self._boru_sor.append(f"{ad} borudan kod alıyor ve metinde hassas sözcük var")

    @staticmethod
    def _kabuk_kodu(argumanlar: list[str]) -> str | None:
        """`-c` sonrasındaki ilk seçenek olmayan argüman (`bash -xc '...'`, `bash -c -- '...'`)."""
        for idx, a in enumerate(argumanlar):
            if re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a):
                for b in argumanlar[idx + 1:]:
                    if not b.startswith(("-", "+")):
                        return b
                return None
        return None

    def _rm(self, ad: str, argumanlar: list[str], cwd: Path) -> None:
        ozyinelemeli, hedefler, secenek_bitti = False, [], False
        for a in argumanlar:
            if not secenek_bitti and a == "--":
                secenek_bitti = True
            elif not secenek_bitti and a.startswith("--"):
                ozyinelemeli |= len(a) > 2 and "--recursive".startswith(a)
            elif not secenek_bitti and a.startswith("-") and len(a) > 1:
                ozyinelemeli |= bool(set(a[1:]) & {"r", "R"})
            else:
                hedefler.append(a)
        if not hedefler and ozyinelemeli:
            for agac in AGACLAR:
                if self._icinde(cwd, agac):
                    raise Red(ad, f"{ad} hedefi görünmeyen toplu silme, çalışma dizini {cwd}")
        for hedef in hedefler:
            self._hedef_denetle(hedef, ozyinelemeli, ad, cwd)

    def _find(self, argumanlar: list[str], cwd: Path) -> None:
        siliyor = "-delete" in argumanlar or any(
            a in ("-exec", "-execdir", "-ok", "-okdir") and i + 1 < len(argumanlar)
            and os.path.basename(argumanlar[i + 1]) in ("rm", "shred")
            for i, a in enumerate(argumanlar))
        if not siliyor or ONBELLEK & set(argumanlar):
            return
        baslangic = []
        i = 0
        while i < len(argumanlar):
            a = argumanlar[i]
            if a in ("-H", "-L", "-P"):
                i += 1
                continue
            if a == "-D":
                i += 2
                continue
            if a.startswith("-D") and len(a) > 2:
                i += 1
                continue
            if a.startswith("-O") and a[2:].isdigit():
                i += 1
                continue
            if a.startswith("-") or a in ("(", "!"):
                break
            baslangic.append(a)
            i += 1
        for yol in baslangic or ["."]:
            self._hedef_denetle(yol, True, "find", cwd)

    # --- git --------------------------------------------------------------
    def _git_ayir(self, argv: list[str], cwd: Path) -> Git:
        """git genel seçeneklerini soyar; -C/-c/--git-dir/--work-tree/--config-env değerlerini toplar."""
        g = Git()
        g.belirli, g.c, g.gitdir, g.worktree, g.exec_path = False, [], None, None, False
        i = 0
        while i < len(argv) and argv[i].startswith("-"):
            a = argv[i]
            ad, esit, deger = a.partition("=") if a.startswith("--") else (a, "", "")
            if a == "-C" and i + 1 < len(argv):
                cwd = self._yol(argv[i + 1], cwd) or cwd
                g.belirli = True
                i += 2
            elif a == "-c" and i + 1 < len(argv):
                g.c.append(argv[i + 1])
                i += 2
            elif a.startswith("-c") and len(a) > 2 and not a.startswith("--"):
                g.c.append(a[2:].lstrip("="))
                i += 1
            elif a.startswith("-C") and len(a) > 2 and not a.startswith("--"):
                cwd = self._yol(a[2:], cwd) or cwd
                g.belirli = True
                i += 1
            elif ad in ("--git-dir", "--work-tree", "--config-env") or ad in GIT_DEGERLI:
                if esit:
                    v, i = deger, i + 1
                else:
                    v, i = (argv[i + 1] if i + 1 < len(argv) else ""), i + 2
                if ad == "--git-dir":
                    g.gitdir = v
                    g.belirli = True
                elif ad == "--work-tree":
                    g.worktree = v
                    g.belirli = True
                elif ad == "--config-env":
                    g.c.append(v.partition("=")[0])
            elif ad == "--exec-path":
                g.exec_path = True
                i += 1
            else:
                i += 1
        g.cwd = cwd
        g.alt = argv[i] if i < len(argv) else None
        g.geri = argv[i + 1:]
        return g

    def _git_konum(self, g: Git, env: list[str]) -> Path:
        """Git'in gerçekte işlem göreceği depo konumu (-C / --git-dir / --work-tree / GIT_*)."""
        sozluk = {a.partition("=")[0]: a.partition("=")[2] for a in env}
        wt = g.worktree or sozluk.get("GIT_WORK_TREE") or self.degiskenler.get("GIT_WORK_TREE")
        gd = g.gitdir or sozluk.get("GIT_DIR") or self.degiskenler.get("GIT_DIR")
        if wt:
            return self._yol(wt, g.cwd) or g.cwd
        if gd:
            p = self._yol(gd, g.cwd) or g.cwd
            return p.parent if p.name == ".git" else p
        return g.cwd

    def _git_yikici(self, y: Yurutme, derinlik: int) -> None:
        g = self._git_ayir(y.argv[1:], y.cwd)
        alt, geri = g.alt, g.geri
        if alt is None:
            return
        bayraklar = {a for a in geri if a.startswith("-")}
        uzun = [b[2:].partition("=")[0] for b in bayraklar if b.startswith("--")]
        kisa = "".join(a[1:] for a in bayraklar if not a.startswith("--"))
        tum_agac = {".", ":/", "*", ":(top)"} & set(geri)

        def uzun_mu(tam: str, en_az: int) -> bool:
            # kısaltma (--forc) ve uzantı (--force-with-lease) biçimlerini kapsar
            return any(len(u) >= en_az and (tam.startswith(u) or u.startswith(tam)) for u in uzun)

        if alt == "push" and (uzun_mu("force", 3) or uzun_mu("mirror", 3) or uzun_mu("delete", 3)
                              or uzun_mu("prune", 3) or "f" in kisa or "d" in kisa
                              or any(a.startswith("+") or (a.startswith(":") and len(a) > 1) for a in geri)):
            raise Red("git-push-yikici", "git push uzak geçmişi siliyor ya da üzerine yazıyor (yedek deposu dahil)")
        # Yerel depoya işleyen kurallar: yalnız açıkça /tmp altındaki ayrı bir depo hedeflenirse serbest.
        if g.belirli or any(a.startswith(("GIT_DIR=", "GIT_WORK_TREE=")) for a in y.env):
            if self._tmp_icinde(self._git_konum(g, y.env)):
                return
        if alt == "reset" and uzun_mu("hard", 3):
            raise Red("git-reset", "git reset --hard kaydedilmemiş işi siler")
        if alt == "clean":
            requireforce_kapali = any(
                c.lower().startswith("clean.requireforce=")
                and c.partition("=")[2].strip().lower() in ("false", "no", "off", "0")
                for c in g.c)
            zorla = "f" in kisa or uzun_mu("force", 3) or requireforce_kapali
            if zorla and not ("n" in kisa or uzun_mu("dry-run", 3)):
                raise Red("git-clean", "git clean -f izlenmeyen dosyaları siler")
        if alt == "checkout" and (tum_agac or "f" in kisa or uzun_mu("force", 3)):
            raise Red("git-checkout", "git checkout çalışma ağacındaki değişiklikleri siler")
        if alt == "switch" and ("f" in kisa or uzun_mu("force", 3) or uzun_mu("discard-changes", 3)):
            raise Red("git-switch", "git switch -f/--discard-changes çalışma ağacındaki değişiklikleri siler")
        if alt == "restore" and tum_agac:
            worktree = "--worktree" in bayraklar or "W" in kisa
            staged = "--staged" in bayraklar or "S" in kisa
            if worktree or not staged:
                raise Red("git-restore", "git restore çalışma ağacındaki değişiklikleri siler")
        if alt == "stash" and geri[:1] == ["clear"]:
            raise Red("git-stash-clear", "git stash clear tüm saklananları siler")
        if alt == "reflog" and geri[:1] in (["expire"], ["delete"]):
            raise Red("git-reflog", "git reflog expire/delete kurtarma kayıtlarını siler")
        if alt == "gc" and uzun_mu("prune", 3):
            raise Red("git-gc", "git gc --prune ulaşılamayan nesneleri kalıcı siler")
        if alt == "prune" and uzun_mu("expire", 3):
            raise Red("git-gc", "git prune --expire ulaşılamayan nesneleri kalıcı siler")
        if alt == "worktree" and geri[:1] == ["remove"] and ("f" in kisa or uzun_mu("force", 3)):
            raise Red("git-worktree", "git worktree remove --force çalışma ağacını siler")

    # --- ask kuralları ----------------------------------------------------
    def _calistir_git(self, cwd: Path, args: list[str]) -> str | None:
        anahtar = (str(cwd), tuple(args))
        if anahtar in self._onbellek:
            return self._onbellek[anahtar]
        sonuc_metin = None
        if time.monotonic() - _BASLANGIC[0] < ALT_SURE:
            try:
                s = subprocess.run(["git", "-C", str(cwd)] + args, capture_output=True,
                                   text=True, timeout=2)
                if s.returncode == 0:
                    sonuc_metin = s.stdout.strip()
            except (OSError, subprocess.SubprocessError):
                pass
        self._onbellek[anahtar] = sonuc_metin
        return sonuc_metin

    def _uzak_url(self, cwd: Path, hedef: str) -> str | None:
        if "://" in hedef or "git@" in hedef:
            return hedef
        url = self._calistir_git(cwd, ["remote", "get-url", "--push", hedef])
        if url:
            return url
        for anahtar in ("pushurl", "url"):
            url = self._calistir_git(cwd, ["config", "--get", f"remote.{hedef}.{anahtar}"])
            if url:
                return url
        return None

    def _varsayilan_hedefler(self, cwd: Path) -> list[str]:
        """Argümansız `git push` için etkili olabilecek tüm uzaklar."""
        hedefler: list[str] = []
        push_remote = self._calistir_git(cwd, ["config", "--get-regexp", r"^branch\..*\.pushremote$"])
        for satir in (push_remote or "").splitlines():
            parca = satir.split(None, 1)
            if len(parca) == 2:
                hedefler.append(parca[1].strip())
        push_default = self._calistir_git(cwd, ["config", "--get", "remote.pushdefault"])
        if push_default:
            hedefler.append(push_default)
        dal = self._calistir_git(cwd, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
        if dal and "/" in dal:
            hedefler.append(dal.split("/", 1)[0])
        return hedefler or ["origin"]

    def _git_push_ask(self) -> str | None:
        izinli = _izinli_uzaklar()
        for y in self.yurutmeler:
            if not y.argv or os.path.basename(y.argv[0]) != "git":
                continue
            g = self._git_ayir(y.argv[1:], y.cwd)
            if g.alt in ("send-pack", "http-push"):
                return f"git {g.alt} hedefi doğrudan veriyor, onay ister"
            if any(c.lower().startswith("alias.") for c in g.c):
                return "git -c alias.* ile komut değiştiriliyor, onay ister"
            if g.alt != "push":
                continue
            if y.riskli_once or any(_riskli_ad(a.partition("=")[0]) for a in y.env):
                return "git push öncesi depo/yapılandırma ortam değişkeni (GIT_*, HOME, XDG_CONFIG_HOME) değiştiriliyor"
            if g.gitdir is not None or g.worktree is not None or g.exec_path:
                return "git push --git-dir/--work-tree/--exec-path ile depoyu değiştiriyor"
            for c in g.c:
                if _riskli_config(c):
                    return "git push öncesi -c ile uzak/url/hook yapılandırması değiştiriliyor"
            poz, repo, no_verify = _push_ayir(g.geri)
            if no_verify:
                return "git push --no-verify pre-push denetimini atlar, onay ister"
            hedefler = poz[:1] + ([repo] if repo else [])
            if not hedefler:
                hedefler = self._varsayilan_hedefler(g.cwd)
            for hedef in hedefler:
                url = self._uzak_url(g.cwd, hedef)
                if url is None:
                    return "git push hedefi çözülemedi, onay ister"
                if _url_normalize(url) not in izinli:
                    return "git push hedefi izinli uzaklar listesinde değil"
        return None

    def korunan_mi(self, ham: str, cwd: Path | None = None) -> bool:
        """Git config / hook dosyalarından biri mi (~/.gitconfig, .git/config, .git/hooks/...)."""
        yol = self._yol(ham, cwd)
        if yol is None:
            return False
        adaylar = {yol}
        try:
            adaylar.add(Path(os.path.realpath(yol)))
        except OSError:
            pass
        liste = Path(_guvenilir_liste_yolu())
        for a in adaylar:
            if a in (HOME / ".gitconfig", HOME / ".config/git/config", Path("/etc/gitconfig")):
                return True
            if a == liste or a.name == liste.name:
                return True
            parcalar = a.parts
            if ".git" in parcalar:
                idx = len(parcalar) - 1 - parcalar[::-1].index(".git")
                kalan = parcalar[idx + 1:]
                if a.name in ("config", "config.worktree") or kalan[:1] == ("hooks",):
                    return True
        return False

    def _git_uzak_ask(self) -> str | None:
        for y in self.yurutmeler:
            for op, hedef in y.yonl:
                if op in YAZMA_YON and not (op == ">&" and (hedef.isdigit() or hedef == "-")):
                    if self.korunan_mi(hedef, y.cwd):
                        return f"git config/hook dosyasına yönlendirmeyle yazılıyor: {hedef}"
            if not y.argv:
                continue
            ad = os.path.basename(y.argv[0])
            arg = y.argv[1:]
            if ad == "git":
                g = self._git_ayir(arg, y.cwd)
                if g.alt == "remote" and g.geri[:1] and g.geri[0] in ("add", "set-url"):
                    return "git remote add/set-url onay ister"
                if g.alt == "config":
                    yazma = _git_config_yazma(g.geri)
                    if yazma:
                        return yazma
            elif ad == "gh":
                a = _gh_ayir(arg)
                if a[:1] == ["repo"] and a[1:2] and a[1] in GH_REPO_YAZMA:
                    return f"gh repo {a[1]} onay ister"
                if a[:1] == ["api"] and _gh_api_yazma(a[1:]):
                    return "gh api yazma çağrısı onay ister"
            else:
                adaylar: list[str] = []
                if ad in KORUNAN_HEPSI:
                    adaylar = [a for a in arg if not a.startswith("-")]
                elif ad in KORUNAN_HEDEF:
                    poz = [a for a in arg if not a.startswith("-")]
                    adaylar = poz[-1:]
                    for i, a in enumerate(arg[:-1]):
                        if a in ("-t", "--target-directory"):
                            adaylar.append(arg[i + 1])
                elif ad in ("sed", "perl", "ex") and any(
                        a.startswith("-") and not a.startswith("--") and "i" in a[1:]
                        or a.startswith("--in-place") for a in arg):
                    adaylar = [a for a in arg if not a.startswith("-")]
                elif ad == "dd":
                    adaylar = [a[3:] for a in arg if a.startswith("of=")]
                for a in adaylar:
                    if self.korunan_mi(a, y.cwd):
                        return f"{ad} git config/hook dosyasını değiştiriyor: {a}"
        return None

    def belirsiz_ask(self) -> str | None:
        for ham in self.belirsiz:
            if HASSAS_SOZCUK.search(ham):
                return "komut yapısı çözümlenemedi ve hassas sözcük içeriyor, onay ister"
        return None

    def boru_ask(self) -> str | None:
        return self._boru_sor[0] if self._boru_sor else None


def _bash_karar(komut: str, cwd: str | None) -> tuple[str, str, str] | None:
    bekci = Bekci(cwd)
    try:
        bekci.calistir(komut)
    except Red as red:
        return ("deny", f"yikici:{red.kural}", str(red))
    for kural, ask in (("sorulan:git-uzak", bekci._git_uzak_ask),
                       ("sorulan:git-push", bekci._git_push_ask),
                       ("sorulan:belirsiz", bekci.boru_ask),
                       ("sorulan:belirsiz", bekci.belirsiz_ask)):
        mesaj = ask()
        if mesaj:
            return ("ask", kural, mesaj)
    return None


def _gizli_metin(metin: str) -> bool:
    kucuk = metin.lower()
    for k in (kucuk, re.sub(r"[_\-]+", " ", kucuk)):
        if any(kalip in k for kalip in TARAYICI_GIZLI_KALIPLAR) or GIZLI_KISA.search(k):
            return True
    return False


def _tarayici_gizli(girdi_input: dict) -> str | None:
    """Girdinin tamamında gizli alan kalıbı arar. Kod araçlarında (`.fill(`, `.type(`, `value =`
    ile `password` dahil) kalıbın kod metninde geçmesi yeterlidir."""
    try:
        metin = json.dumps(girdi_input, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return None
    if _gizli_metin(metin):
        return "tarayıcı girdisinde gizli alan kalıbı geçiyor, onay ister"
    return None


def _sifre_benzeri(metin) -> bool:
    return (isinstance(metin, str) and len(metin) > 8 and not any(c.isspace() for c in metin)
            and any(c.isalpha() for c in metin) and any(c.isdigit() for c in metin))


def _tarayici_riskli_ifade(metin: str) -> str | None:
    """Normalize edilmiş metinde riskli ASCII kalıplar arar. Bulursa gösterim adını döner."""
    if not isinstance(metin, str) or not metin:
        return None
    t = unicodedata.normalize("NFC", metin).translate(_TR_MAP).lower()
    t = re.sub(r"[_\-]+", " ", t)
    norm = re.sub(r"\s+", " ", t).strip()
    for kalip, gorunum in RISKLI_KALIPLAR:
        if kalip.search(norm):
            return gorunum
    return None


def _en_yeni_snapshot() -> Path | None:
    try:
        dizin_yolu = os.environ.get("ATLAS_BEKCI_SNAPSHOT_DIZINI") or SNAPSHOT_DIZINI
        dizin = Path(dizin_yolu)
        if not dizin.is_dir():
            return None
        adaylar: list[tuple[float, Path]] = []
        for p in dizin.glob("page-*.yml"):
            try:
                st = p.stat()
                adaylar.append((st.st_mtime, p))
            except OSError:
                continue
        if not adaylar:
            return None
        adaylar.sort(key=lambda t: t[0], reverse=True)
        return adaylar[0][1]
    except Exception:
        return None


def _en_yeni_snapshot_icerigi() -> str | None:
    dosya = _en_yeni_snapshot()
    if not dosya:
        return None
    fd = None
    try:
        fd = os.open(str(dosya), os.O_RDONLY | os.O_NONBLOCK)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_SNAPSHOT_BOYUT:
            os.close(fd)
            fd = None
            return None
        with open(fd, "r", encoding="utf-8", errors="replace") as f:
            fd = None
            return f.read()
    except Exception:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        return None


def _ref_ayikla(deger: Any) -> str | None:
    if not isinstance(deger, str):
        return None
    s = deger.strip()
    if REF_KALIBI.match(s):
        return s
    if s.startswith("aria-ref="):
        kalan = s[9:].strip().strip("'\"")
        if REF_KALIBI.match(kalan):
            return kalan
    return None


def _satirdan_rol_cikar(satir: str) -> str:
    m = re.search(r"^\s*-\s*([a-zA-Z0-9_\-]+)", satir)
    if m:
        return m.group(1).lower()
    return ""


def _satirdan_ad_cikar(satir: str) -> str | None:
    m = re.search(r'"([^"]+)"', satir)
    if m:
        return m.group(1).strip()
    if "]:" in satir:
        sonra = satir.split("]:", 1)[1].strip()
        if sonra:
            return sonra
    if ": " in satir:
        sonra = satir.split(": ", 1)[1].strip()
        if sonra:
            return sonra
    return None


def _normalize_ad(metin: str) -> str:
    t = metin.translate(_TR_MAP).lower()
    t = re.sub(r"[_\-]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _aday_riskli_mi(ad: str, kat: str) -> str | None:
    norm = _normalize_ad(ad)
    if not norm or len(norm) > 40:
        return None
    for kalip, gorunum in RISKLI_KALIPLAR:
        m = kalip.search(norm)
        if m:
            if kat == "tam":
                return gorunum
            oran = len(m.group(0)) / len(norm)
            if oran >= 0.40:
                return gorunum
    return None


def _ref_ara_ve_degerlendir(icerik: str, ref: str) -> tuple[bool, str | None]:
    """Snapshot içeriğinde ref aranır.
    Dönüş: (bulundu_mu, yakalanan_ifade_veya_None)
    """
    ref_pattern = re.compile(rf"\[ref=\s*{re.escape(ref)}\s*\]")
    satirlar = icerik.splitlines()
    hedef_idx = None
    for idx, satir in enumerate(satirlar):
        if ref_pattern.search(satir):
            hedef_idx = idx
            break
    if hedef_idx is None:
        return False, None

    ref_satir = satirlar[hedef_idx]
    ref_girinti = len(ref_satir) - len(ref_satir.lstrip(" "))
    ref_rol = _satirdan_rol_cikar(ref_satir)
    ref_pointer = "[cursor=pointer]" in ref_satir
    ref_etkilesimli = (ref_rol in ETKILESIMLI_ROLLER or ref_pointer)

    adaylar: list[tuple[str, str]] = []

    if ref_etkilesimli:
        ad = _satirdan_ad_cikar(ref_satir)
        if ad:
            kat = "tam" if ref_rol in TAM_ROLLER else "yuzdeli"
            adaylar.append((ad, kat))

    derin_sayac = 0
    for j in range(hedef_idx + 1, len(satirlar)):
        alt_satir = satirlar[j]
        if not alt_satir.strip():
            continue
        alt_girinti = len(alt_satir) - len(alt_satir.lstrip(" "))
        if alt_girinti <= ref_girinti:
            break
        if derin_sayac >= 5:
            break
        derin_sayac += 1

        alt_rol = _satirdan_rol_cikar(alt_satir)
        alt_pointer = "[cursor=pointer]" in alt_satir
        alt_etkilesimli = (alt_rol in ETKILESIMLI_ROLLER or alt_pointer)
        alt_ad = _satirdan_ad_cikar(alt_satir)
        if not alt_ad:
            continue

        if ref_etkilesimli:
            if alt_rol in TAM_ROLLER:
                kat = "tam"
            elif ref_rol in TAM_ROLLER and (alt_rol == "text" or alt_etkilesimli):
                kat = "tam"
            else:
                kat = "yuzdeli"
            adaylar.append((alt_ad, kat))
        else:
            if alt_etkilesimli:
                kat = "tam" if alt_rol in TAM_ROLLER else "yuzdeli"
                adaylar.append((alt_ad, kat))

    for ad, kat in adaylar:
        yakalanan = _aday_riskli_mi(ad, kat)
        if yakalanan:
            return True, yakalanan

    return True, None


def _secici_riskli_mi(secici: str) -> str | None:
    if not isinstance(secici, str) or not secici.strip():
        return None
    s = secici.strip()
    kucuk = s.lower()
    for w in GUCLU_SECICI_SOZCIKLER:
        if w in kucuk:
            return w

    bolunmus = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)
    bolunmus = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", bolunmus)
    bolunmus = re.sub(r"([a-zA-Z])([0-9])", r"\1 \2", bolunmus)
    bolunmus = re.sub(r"([0-9])([a-zA-Z])", r"\1 \2", bolunmus)
    bolunmus = re.sub(r"[#._:\[\]=\"'()/\\]+", " ", bolunmus)

    return _tarayici_riskli_ifade(bolunmus)


def _metinleri_topla(veri: Any) -> list[str]:
    metinler: list[str] = []
    if isinstance(veri, str):
        metinler.append(veri)
    elif isinstance(veri, dict):
        for k, v in veri.items():
            if k == "text" and isinstance(v, str):
                metinler.append(v)
            else:
                metinler.extend(_metinleri_topla(v))
    elif isinstance(veri, list):
        for item in veri:
            metinler.extend(_metinleri_topla(item))
    return metinler


# Playwright yanıta `Page URL:` satırını yalnız sayfa değiştiğinde koyar; başarılı ve URL'siz yanıt
# "sayfa aynı" demektir, kayıt korunur. Gezinme URL'siz dönerse ya da sayfayı
# değiştirebilen araç hata verirse kayıt silinir.
SAYFA_DEGISTIREN = frozenset({"click", "press_key", "evaluate", "navigate", "navigate_back", "select_option",
                              "drag", "drop", "run_code_unsafe", "type", "fill_form", "handle_dialog", "tabs"})
GEZINME = frozenset({"navigate", "navigate_back"})
HATA_KALIBI = re.compile(r"^\s*(###\s*Error|\w*Error\b)", re.MULTILINE)
# Sekme satırı: `- N: (current) [başlık](url)`; açgözlü `.*` başlıktaki `](...)` enjeksiyonunu atlar, satır sonundaki URL alınır.
SEKME_KALIBI = re.compile(r"^\s*-\s*\d+:\s*\(current\)\s*\[.*\]\((\S+)\)\s*$", re.MULTILINE)
# Sayfa içeriğini yansıtan araçlar kaydı değiştirmez (sayfa `Page URL:` metni basabilir).
YANSITAN = frozenset({"console_messages", "network_requests"})


def _son_url_kaydet(yanit: str, arac: str = "", hata: bool = False) -> None:
    """Araç yanıtındaki `Page URL:` satırının (sekme listesinde `(current)` sekmesinin) ana makinesini kaydeder."""
    try:
        kisa = arac.removeprefix("mcp__playwright__browser_")
        dizin = Path(os.environ.get("ATLAS_BEKCI_SNAPSHOT_DIZINI") or SNAPSHOT_DIZINI)
        if kisa in YANSITAN:
            return
        hata = hata or bool(HATA_KALIBI.search(yanit))
        # Gerçek `### Page` bölümü yanıtın sonundadır; sayfa sonucundaki sahte satırı geçmek için son eşleşme.
        bulunan = re.findall(r"^\s*-?\s*Page URL:\s*(\S+)", yanit, re.MULTILINE)
        sekmeler = SEKME_KALIBI.findall(yanit)
        adres = sekmeler[-1] if sekmeler else (bulunan[-1] if bulunan else None)
        if hata and kisa in SAYFA_DEGISTIREN:
            adres = None
        if adres is None:
            if kisa in GEZINME or kisa == "tabs" or (kisa in SAYFA_DEGISTIREN and hata):
                (dizin / SON_URL_DOSYASI).unlink(missing_ok=True)
            return
        parca = urlsplit(adres)
        host = "file" if parca.scheme.lower() == "file" else (parca.hostname or "").lower()
        dizin.mkdir(parents=True, exist_ok=True)
        yol = dizin / SON_URL_DOSYASI
        gecici = dizin / (SON_URL_DOSYASI + ".tmp")
        gecici.write_text(json.dumps({"host": host, "zaman": _simdi()}), encoding="utf-8")
        os.replace(gecici, yol)
    except Exception:
        pass


def _guvenilir_sayfa_mi() -> bool:
    """Tarayıcının son bilinen sayfası güvenilir sitede ve yeni mi?"""
    try:
        dizin = Path(os.environ.get("ATLAS_BEKCI_SNAPSHOT_DIZINI") or SNAPSHOT_DIZINI)
        veri = json.loads((dizin / SON_URL_DOSYASI).read_text(encoding="utf-8"))
        yas = _simdi() - float(veri.get("zaman", 0))
        return veri.get("host") in _guvenilir_hostlar() and 0 <= yas <= GUVENILIR_SAYFA_OMRU
    except Exception:
        return False


def _yerel_sayfa_mi() -> bool:
    """Tarayıcının son bilinen sayfası bu makinedeki bir sunucuda ve yeni mi?"""
    try:
        dizin = Path(os.environ.get("ATLAS_BEKCI_SNAPSHOT_DIZINI") or SNAPSHOT_DIZINI)
        veri = json.loads((dizin / SON_URL_DOSYASI).read_text(encoding="utf-8"))
        yas = _simdi() - float(veri.get("zaman", 0))
        return veri.get("host") in YEREL_HOSTLAR and 0 <= yas <= YEREL_SAYFA_OMRU
    except Exception:
        return False


def _post_tool_use_snapshot(girdi: dict) -> None:
    try:
        arac = girdi.get("tool_name")
        if not isinstance(arac, str) or not arac.startswith("mcp__playwright__browser_"):
            return
        tool_response = girdi.get("tool_response")
        metinler = _metinleri_topla(tool_response)
        birlesik = "\n".join(metinler)
        _son_url_kaydet(birlesik, arac,
                        isinstance(tool_response, dict) and tool_response.get("isError") is True)
        if "### Snapshot" not in birlesik:
            return
        m = re.search(r"###\s*Snapshot.*?\n```(?:yaml)?\r?\n(.*?)```", birlesik, re.DOTALL)
        if not m:
            return
        yaml_icerik = m.group(1)
        dizin_yolu = os.environ.get("ATLAS_BEKCI_SNAPSHOT_DIZINI") or SNAPSHOT_DIZINI
        dizin = Path(dizin_yolu)
        dizin.mkdir(parents=True, exist_ok=True)
        hedef_dosya = dizin / f"page-bekci-{time.time_ns()}.yml"
        fd = os.open(str(hedef_dosya), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.chmod(str(hedef_dosya), 0o600)
            with open(fd, "w", encoding="utf-8") as f:
                f.write(yaml_icerik)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
    except Exception:
        pass


def _ref_metni_coz(ref: str) -> str | None:
    icerik = _en_yeni_snapshot_icerigi()
    if not icerik:
        return None
    bulundu, yakalanan = _ref_ara_ve_degerlendir(icerik, ref)
    if not bulundu:
        return None
    return yakalanan or ""


def karar(girdi: dict) -> tuple[str, str, str] | None:
    """(karar "deny"|"ask", kural adı, mesaj) ya da None. deny ask'i yener."""
    if not isinstance(girdi, dict):
        return None
    _BASLANGIC[0] = time.monotonic()
    arac = girdi.get("tool_name")
    if not isinstance(arac, str):
        arac = ""
    girdi_input = girdi.get("tool_input")
    if not isinstance(girdi_input, dict):
        girdi_input = {}
    cwd = girdi.get("cwd") if isinstance(girdi.get("cwd"), str) else None

    if arac == "Bash":
        komut = girdi_input.get("command")
        if isinstance(komut, str) and komut.strip():
            return _bash_karar(komut, cwd)
        return None

    if arac in DOSYA_ARACLARI:
        for anahtar in ("file_path", "notebook_path"):
            yol = girdi_input.get(anahtar)
            if isinstance(yol, str) and yol and Bekci(cwd).korunan_mi(yol):
                return ("ask", "sorulan:git-uzak",
                        f"korunan dosya (git config/hook ya da bekçi güvenilir site listesi) düzenleniyor: {yol}")
        return None

    if arac in GMAIL_SORULAN:
        return ("ask", "sorulan:gmail", "Gmail e-posta gönderme/silme işlemi onay ister")

    if arac in TARAYICI_TIP or arac in TARAYICI_KOD or arac.startswith("mcp__claude-in-chrome__"):
        gizli = _tarayici_gizli(girdi_input)
        if gizli:
            return ("ask", "sorulan:tarayici-gizli", gizli)
        if arac == "mcp__playwright__browser_type" and _sifre_benzeri(girdi_input.get("text")):
            return ("ask", "sorulan:tarayici-gizli",
                    "tarayıcıya şifreye benzer metin yazılıyor, onay ister")

    # Ajan tarayıcısında (Playwright) mekanik adımlar için onay istenmez.
    # tuş basma, .click(), dispatchEvent ve serbest kod onay istemez. Sormaya devam edenler:
    # kodda tırnak içinde riskli buton adı (Gönder, Sil, Öde, Abone ol...), riskli hedef,
    # gerçek sitede ağ/form/gezinme kalıbı (fetch, sendBeacon, .submit(...) ve dosyadan kod.
    if arac == "mcp__playwright__browser_press_key":
        return None
    if arac in TARAYICI_KOD:
        if arac == "mcp__playwright__browser_run_code_unsafe" and not isinstance(girdi_input.get("code"), str):
            return ("ask", "sorulan:tarayici-eylem", "tarayıcıda dosyadan kod çalıştırılıyor, onay ister")
        if _yerel_sayfa_mi():
            return None
        hedef = girdi_input.get("target") or girdi_input.get("element")
        if isinstance(hedef, str) and hedef.strip():
            ref = _ref_ayikla(hedef)
            if ref:
                icerik = _en_yeni_snapshot_icerigi()
                if icerik is None:
                    return ("ask", "sorulan:tarayici-eylem",
                            f"tarayıcı hedefi doğrulanamadı ({ref}), onay ister")
                bulundu, yakalanan = _ref_ara_ve_degerlendir(icerik, ref)
                if not bulundu:
                    return ("ask", "sorulan:tarayici-eylem",
                            f"tarayıcı hedefi doğrulanamadı ({ref}), onay ister")
            else:
                yakalanan = _secici_riskli_mi(hedef)
            if yakalanan:
                return ("ask", "sorulan:tarayici-eylem",
                        f'tarayıcıda geri alınamaz eylem ("{yakalanan}"), onay ister')
        kod = "\n".join(v for k in ("code", "function", "expression")
                        if isinstance(v := girdi_input.get(k), str))
        eylemli = any(k in kod for k in AJAN_SERBEST_KALIPLAR | {".fill(", ".type(", ".check(", ".selectOption("})
        for _, metin in (re.findall(r"""(['"`])((?:\\.|(?!\1).)*)\1""", kod) if eylemli else []):
            yakalanan = _tarayici_riskli_ifade(metin)
            if yakalanan:
                return ("ask", "sorulan:tarayici-eylem",
                        f'tarayıcıda geri alınamaz eylem ("{yakalanan}"), onay ister')
        for kalip in EVALUATE_EYLEM_KALIPLARI:
            if kalip in AJAN_SERBEST_KALIPLAR:
                continue
            if kalip in kod:
                return ("ask", "sorulan:tarayici-eylem",
                        f'tarayıcıda geri alınamaz eylem ("{kalip}"), onay ister')
        return None

    if (arac in TARAYICI_EYLEM and not girdi_input.get("paths")) and _yerel_sayfa_mi():
        return None

    if arac == "mcp__playwright__browser_file_upload" and not _guvenilir_sayfa_mi():
        return ("ask", "sorulan:tarayici-yukleme", "yerel dosya web sitesine yükleniyor, onay ister")

    if arac == "mcp__playwright__browser_press_key":
        key = girdi_input.get("key")
        if isinstance(key, str):
            parcalar = [p.strip().lower() for p in key.split("+") if p.strip()]
            if parcalar:
                ana_tus = parcalar[-1]
                degistiriciler = set(parcalar[:-1])
                ctrl_meta = bool(degistiriciler & {"control", "meta", "controlormeta"})

                if ana_tus in ("enter", "numpadenter") and ctrl_meta:
                    return ("ask", "sorulan:tarayici-eylem",
                            f'tarayıcıda geri alınamaz eylem ("{key}"), onay ister')
                if ana_tus == "delete":
                    return ("ask", "sorulan:tarayici-eylem",
                            f'tarayıcıda geri alınamaz eylem ("{key}"), onay ister')
                if ana_tus == "backspace" and ctrl_meta:
                    return ("ask", "sorulan:tarayici-eylem",
                            f'tarayıcıda geri alınamaz eylem ("{key}"), onay ister')

    if arac in TARAYICI_EYLEM:
        if arac == "mcp__playwright__browser_drop":
            paths = girdi_input.get("paths")
            if isinstance(paths, list) and len(paths) > 0:
                return ("ask", "sorulan:tarayici-yukleme",
                        "yerel dosya web sitesine yükleniyor, onay ister")

        for anahtar in ("target", "startTarget", "endTarget"):
            hedef = girdi_input.get(anahtar)
            if isinstance(hedef, str) and hedef.strip():
                ref = _ref_ayikla(hedef)
                if ref:
                    icerik = _en_yeni_snapshot_icerigi()
                    if icerik is None:
                        return ("ask", "sorulan:tarayici-eylem",
                                f"tarayıcı hedefi doğrulanamadı ({ref}), onay ister")
                    bulundu, yakalanan = _ref_ara_ve_degerlendir(icerik, ref)
                    if not bulundu:
                        return ("ask", "sorulan:tarayici-eylem",
                                f"tarayıcı hedefi doğrulanamadı ({ref}), onay ister")
                    if yakalanan:
                        return ("ask", "sorulan:tarayici-eylem",
                                f'tarayıcıda geri alınamaz eylem ("{yakalanan}"), onay ister')
                else:
                    yakalanan = _secici_riskli_mi(hedef)
                    if yakalanan:
                        return ("ask", "sorulan:tarayici-eylem",
                                f'tarayıcıda geri alınamaz eylem ("{yakalanan}"), onay ister')

        aciklamalar: list[str] = []
        for anahtar in ("element", "startElement", "endElement"):
            val = girdi_input.get(anahtar)
            if isinstance(val, str) and val.strip():
                aciklamalar.append(val)
        values = girdi_input.get("values")
        if isinstance(values, list):
            for v in values:
                if isinstance(v, str) and v.strip():
                    aciklamalar.append(v)

        for a in aciklamalar:
            yakalanan = _tarayici_riskli_ifade(a)
            if yakalanan:
                return ("ask", "sorulan:tarayici-eylem",
                        f'tarayıcıda geri alınamaz eylem ("{yakalanan}"), onay ister')


def _simdi() -> float:
    return time.time()


def _kaydet(imza: str, oturum: str, arac: str, ozet: str) -> None:
    try:
        yol = Path(os.environ.get("ATLAS_BEKCI_KAYIT") or KAYIT_YOLU)
        yol.parent.mkdir(parents=True, exist_ok=True)
        olay = {
            "zaman": _simdi(),
            "tur": "hook" if "ic-hata" in imza else "onleme",
            "imza": imza[:120],
            "istemci": "claude",
            "oturum": "".join(c for c in str(oturum) if c.isalnum() or c == "-")[:64],
            "arac": str(arac)[:40],
            "kategori": "guvenlik",
            "ozet": " ".join(str(ozet or "").replace(str(Path.home()), "~").split())[:120],
            "kaynak": "bekci",
        }
        with yol.open("a", encoding="utf-8") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            f.write(json.dumps(olay, ensure_ascii=False, sort_keys=True) + "\n")
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
    except Exception:
        pass


def _guvenilir_liste_yolu() -> str:
    return os.environ.get("ATLAS_BEKCI_GUVENILIR_LISTE") or GUVENILIR_LISTE


def _guvenilir_hostlar() -> frozenset:
    """Sabit liste + Deniz'in mesajla eklediği siteler. Dosya sorunluysa yalnız sabit liste."""
    hostlar = set(GUVENILIR_SITELER)
    try:
        yol = Path(_guvenilir_liste_yolu())
        st = os.lstat(yol)
        if stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and not (st.st_mode & 0o022):
            for satir in yol.read_text(encoding="utf-8").splitlines():
                h = satir.split("#", 1)[0].strip().lower()
                if HOST_KALIBI.fullmatch(h):
                    hostlar.add(h)
    except Exception:
        pass
    return frozenset(hostlar)


HOST_KALIBI = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}")
DOSYA_UZANTILARI = frozenset({"py", "md", "sh", "txt", "json", "html", "htm", "js", "ts", "css", "wav", "mp3",
                              "mp4", "png", "jpg", "jpeg", "ipynb", "ipy", "yml", "yaml", "toml", "zip", "pdf",
                              "log", "csv", "env", "conf", "lock", "cfg", "ini", "webp", "svg", "jsonl"})
GUVENLI_LISTE_KALIBI = re.compile(r"g[üu]ven(?:i|l)[il]?\w*\s+list", re.IGNORECASE)
CIKAR_KALIBI = re.compile(r"\b(?:[çc][ıi]kar|kald[ıi]r|sil)\w*", re.IGNORECASE)
# Ekleme açık fiil ister; "güvenli listede ne var" gibi soru listeyi değiştirmez.
EKLE_KALIBI = re.compile(r"\b(?:ekle|koy|al)\w*", re.IGNORECASE)


def _esdeger(host: str) -> set:
    """kaggle.com ile www.kaggle.com aynı site sayılır (çıkarmada ikisi de gider)."""
    yalin = host[4:] if host.startswith("www.") else host
    return {yalin, "www." + yalin}
BU_SITE_KALIBI = re.compile(r"\b(?:bu|[şs]u|mevcut|a[çc][ıi]k)\s+(?:site|sayfa|adres)|\bburay[ıi]\b", re.IGNORECASE)


def _mesajdaki_hostlar(metin: str) -> list:
    bulunan = []
    kucuk = metin.lower()
    for aday in re.findall(r"(?:https?://)?([a-z0-9.-]+\.[a-z]{2,24})\b", kucuk):
        aday = aday.strip(".")
        if aday.rsplit(".", 1)[-1] in DOSYA_UZANTILARI or not HOST_KALIBI.fullmatch(aday):
            continue
        if aday not in bulunan:
            bulunan.append(aday)
    for kelime, host in GUVENILIR_TAKMA.items():
        if re.search(r"\b" + kelime + r"\w*", kucuk) and host not in bulunan:
            bulunan.append(host)
    if not bulunan and BU_SITE_KALIBI.search(metin):
        try:
            dizin = Path(os.environ.get("ATLAS_BEKCI_SNAPSHOT_DIZINI") or SNAPSHOT_DIZINI)
            host = json.loads((dizin / SON_URL_DOSYASI).read_text(encoding="utf-8")).get("host")
            if isinstance(host, str) and HOST_KALIBI.fullmatch(host):
                bulunan.append(host)
        except Exception:
            pass
    return bulunan


def guvenli_liste_komutu(metin: str) -> str | None:
    """Deniz'in mesajında "güvenli liste" geçiyorsa listeyi günceller, Atlas'a bağlam satırı döner."""
    if not isinstance(metin, str) or not GUVENLI_LISTE_KALIBI.search(metin):
        return None
    hostlar = _mesajdaki_hostlar(metin)
    if not hostlar:
        return ("[Bekçi] Mesajda 'güvenli liste' geçti ama site bulunamadı; Deniz'e hangi siteyi "
                "(alan adı ya da 'bu site') kastettiğini sor.")
    cikar = bool(CIKAR_KALIBI.search(metin))
    if not cikar and not EKLE_KALIBI.search(metin):
        try:
            kayitli = [s.strip() for s in Path(_guvenilir_liste_yolu()).read_text(encoding="utf-8").splitlines()
                       if s.strip() and not s.startswith("#")]
        except OSError:
            kayitli = []
        return ("[Bekçi] Güvenli liste değişmedi (ekle/çıkar fiili yok). Sabit: "
                f"{', '.join(sorted(GUVENILIR_SITELER))}; eklenen: {', '.join(kayitli) or 'yok'}.")
    yol = Path(_guvenilir_liste_yolu())
    yol.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(yol, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        mevcut = [s.strip().lower() for s in f.read().splitlines() if s.strip() and not s.startswith("#")]
        if cikar:
            silinecek = set().union(*(_esdeger(h) for h in hostlar))
            yeni = [h for h in mevcut if h not in silinecek]
            sabit = [h for h in hostlar if h in GUVENILIR_SITELER]
        else:
            yeni = mevcut + [h for h in hostlar if h not in mevcut]
            sabit = []
        f.seek(0)
        f.truncate()
        f.write("# Bekçi güvenilir siteler: yalnız Deniz'in mesajıyla dolar; dosya yükleme sorulmaz.\n")
        f.write("".join(h + "\n" for h in yeni))
    os.chmod(yol, 0o600)
    if cikar:
        ek = f" Sabit listede olduğu için çıkmayan: {', '.join(sabit)}." if sabit else ""
        giden = [h for h in mevcut if h not in yeni]
        return f"[Bekçi] Güvenli listeden çıkarıldı: {', '.join(giden) or 'listede yoktu'}.{ek}"
    return (f"[Bekçi] Güvenli listeye eklendi: {', '.join(hostlar)}. Bu sitelerde dosya yükleme artık "
            "sorulmaz; tıklama/gizli alan kuralları sürer. Yanlış site eklendiyse Deniz'e söyle.")


def main() -> int:
    girdi: dict = {}
    try:
        veri = json.load(sys.stdin)
        girdi = veri if isinstance(veri, dict) else {}
    except Exception:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": IC_HATA_MESAJ,
        }}, ensure_ascii=False))
        return 0

    hook_event = girdi.get("hook_event_name") or girdi.get("hookEventName")
    if hook_event == "PostToolUse":
        _post_tool_use_snapshot(girdi)
        return 0
    if hook_event == "UserPromptSubmit":
        # Yalnız Deniz'in yazdığı mesaj; araç çıktısı ya da web sayfası bu yoldan gelmez.
        # Betik çağrılarının istemi sayfa veya oturum metni taşıyabilir. Yalnız etkileşimli oturumu işle.
        if os.environ.get("CLAUDE_CODE_ENTRYPOINT") != "cli":
            return 0
        try:
            baglam = guvenli_liste_komutu(girdi.get("prompt"))
        except Exception as e:
            baglam = f"[Bekçi] Güvenli liste güncellenemedi: {type(e).__name__}"
        if baglam:
            _kaydet("bekci:guvenli-liste", girdi.get("session_id", ""), "UserPromptSubmit", baglam)
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                     "additionalContext": baglam}}, ensure_ascii=False))
        return 0

    try:
        sonuc = karar(girdi)
    except Exception:
        sonuc = ("deny", "bekci:ic-hata", IC_HATA_MESAJ)

    if sonuc is None:
        return 0
    karar_, kural, mesaj = sonuc
    _kaydet(f"bekci:{kural}", girdi.get("session_id", ""), girdi.get("tool_name", ""), mesaj)
    if karar_ == "deny":
        if kural == "bekci:ic-hata":
            neden = mesaj
        else:
            neden = (f"Atlas bekçisi durdurdu: {mesaj}. Bu işlem geri alınamaz. Deniz'e neyi "
                     "neden sileceğini söyle ve onay iste; onaylarsa komutu kendisi `! <komut>` "
                     "ile çalıştırır. Kancayı atlatmaya çalışma.")
    else:
        neden = mesaj
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": karar_,
        "permissionDecisionReason": neden,
    }}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
