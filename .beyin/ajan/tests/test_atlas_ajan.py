"""atlas-ajan testleri: PATH'e konan sahte agy/opencode/codex ile gerçek süreç yolu."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime
from pathlib import Path

try:
    import pytest
except ImportError:  # pytest kurulu değilken IzleTests `python3 -m unittest` ile de yüklensin
    class _PytestYok:
        @staticmethod
        def fixture(*_a, **_k):
            return lambda f: f

        class mark:
            @staticmethod
            def parametrize(*_a, **_k):
                return lambda f: f

        @staticmethod
        def raises(*_a, **_k):
            raise RuntimeError("pytest kurulu değil")

        @staticmethod
        def skip(*_a, **_k):
            raise RuntimeError("pytest kurulu değil")
    pytest = _PytestYok

BETIK = Path(__file__).resolve().parents[1] / "atlas_ajan.py"
PUANSIZ_KANCA = Path(__file__).with_name("veri") / "puansiz-kosu.py"

SAHTE = r'''#!{python}
import json, os, sys, time
from pathlib import Path
ad = Path(sys.argv[0]).name
argv = sys.argv[1:]
kip = os.environ.get("SAHTE_KIP", "tamam")
Path(os.environ["SAHTE_IZ"]).write_text(json.dumps({{
    "ad": ad, "argv": argv, "cwd": os.getcwd(), "pid": os.getpid(),
    "bayrak": os.environ.get("BEYIN_INVOKED_BY"), "pwd": os.environ.get("PWD"),
    "opencode_ayar": os.environ.get("OPENCODE_CONFIG_CONTENT"),
    "stdin": sys.stdin.read() if not sys.stdin.isatty() else "",
}}))
if kip == "yavas":
    time.sleep(30)
if kip == "duzenle":
    Path("yeni.txt").write_text("işçi yazdı\n")
if kip == "riskli_dosyalar":
    Path("a.py").unlink()
    Path(".claude").mkdir()
    Path(".claude/ayar.json").write_text("{{}}")
if kip == "symlink":
    os.symlink("/etc/passwd", "sizinti")
if kip == "takipli_symlink":  # takipli dosyanın yerine symlink: porcelain " T a.py"
    os.remove("a.py"); os.symlink("/etc/passwd", "a.py")
if kip in ("kendi_commit", "kendi_commit_symlink"):
    import subprocess as sp
    if kip == "kendi_commit_symlink":
        os.symlink("/etc/passwd", "gizli")
    else:
        Path("b.py").write_text("y = 2\n")
    sp.run(["git", "add", "-A"], check=True)
    sp.run(["git", "-c", "user.name=i", "-c", "user.email=i@i", "commit", "-qm", "isci"], check=True)
    if kip == "kendi_commit_symlink":
        Path("a.py").write_text("x = 3\n")
if kip == "tek_harf":
    Path("a.py").write_text("x = 9\n")
yanit = "işçi cevabı"
yanit = os.environ.get("SAHTE_YANIT", yanit)
if ad == "agy":
    if kip == "agy_uzun_bahis":
        print(json.dumps({{"status": "SUCCESS", "response": "Kod 'SendUserMessage failed' desenini arıyor. " + "a" * 800}}))
    elif kip == "agy_sessiz_hata":
        print(json.dumps({{"status": "SUCCESS", "response": "SendUserMessage failed: 503"}}))
    elif kip == "kota":
        print(json.dumps({{"status": "ERROR", "response": "", "error": "You have exhausted your quota"}}))
    else:
        print(json.dumps({{"status": "SUCCESS", "response": yanit, "usage": {{"input_tokens": 10}}}}))
elif ad == "opencode":
    if kip == "giris":
        print(json.dumps({{"type": "error", "error": {{"type": "provider.auth", "message": "Invalid credential", "status": 401}}}}))
        sys.exit(1)
    print(json.dumps({{"type": "step_start", "part": {{}}}}))
    print(json.dumps({{"type": "text", "part": {{"text": "ara adım"}}}}))
    print(json.dumps({{"type": "step_finish", "part": {{"tokens": {{"input": 5, "output": 2, "cache": {{"read": 3}}}}}}}}))
    print(json.dumps({{"type": "step_start", "part": {{}}}}))
    print("bozuk satır {{")
    print(json.dumps({{"type": "text", "part": {{"text": yanit}}}}))
    print(json.dumps({{"type": "step_finish", "part": {{"tokens": {{"input": 7, "output": 4}}}}}}))
elif ad == "commandcode":
    if kip == "izin_reddi":
        print(json.dumps({{"type": "result", "subtype": "success", "stopReason": "permission_denied", "finalText": os.environ.get("SAHTE_YANIT", "dosyaları okuyorum"), "usage": {{}}}}))
        sys.exit(0)
    if kip == "taslak_json":
        metin = 'Taslak:\n{{"belirti": "zaman aşımı", "kok": "brif çok geniş", "suclu": "brif", "cozum": "brifi böl", "ders": "şablona kapsam satırı ekle"}}'
    elif kip == "taslak_bozuk":
        metin = "bilmiyorum"
    else:
        metin = yanit
    print(json.dumps({{"type": "result", "finalText": metin, "usage": {{"inputTokens": 11, "outputTokens": 3, "cacheReadTokens": 2, "cacheWriteTokens": 0}}}}))
elif ad == "codex":
    cikti = argv[argv.index("-o") + 1]
    thread_id = "fake-thread-id"
    oturum = Path(os.environ["ATLAS_CODEX_OTURUMLAR"]) / "2026" / "11" / "13"
    oturum.mkdir(parents=True, exist_ok=True)
    (oturum / ("rollout-2026-11-13T00-00-00-" + thread_id + ".jsonl")).write_text("\n".join([
        json.dumps({{"type": "turn_context", "payload": {{"model": "gpt-6.1-sol"}}}}),
        json.dumps({{"type": "event_msg", "payload": {{"type": "token_count", "rate_limits": {{
            "limit_id": "codex", "primary": {{"used_percent": 12.5, "window_minutes": 300,
                "resets_at": 1797160004}}, "secondary": None, "plan_type": "plus"}}}}}})
    ]) + "\n")
    print(json.dumps({{"type": "thread.started", "thread_id": thread_id}}))
    if kip == "codex_gecici":
        print(json.dumps({{"type": "error", "message": "Reconnecting... 1/5 rate limit"}}))
    if kip == "giris":
        print(json.dumps({{"type": "turn.failed", "error": {{"message": "401 token_expired"}}}}))
        sys.exit(1)
    Path(cikti).write_text(yanit)
    print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 9}}}}))
'''


@pytest.fixture
def ortam(tmp_path, monkeypatch):
    return sahte_ortam(tmp_path)


def sahte_ortam(tmp_path):
    bin_dizin = tmp_path / "bin"
    bin_dizin.mkdir()
    for ad in ("agy", "opencode", "codex", "commandcode"):
        yol = bin_dizin / ad
        yol.write_text(SAHTE.format(python=sys.executable))
        yol.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dizin}:{os.environ['PATH']}",
           "ATLAS_AJAN_STATE": str(tmp_path / "durum"), "SAHTE_IZ": str(tmp_path / "iz.json"),
           "ATLAS_AJAN_CONFIG": str(tmp_path / "motorlar.toml"), "ATLAS_AJAN_SURUM_SORGU": "0",
           "ATLAS_LIMIT_CANLI": "0", "ATLAS_LIMIT_DIZIN": str(tmp_path),
           "ATLAS_CODEX_OTURUMLAR": str(tmp_path / "codex-sessions"),
           "ATLAS_CC_AUTH": str(tmp_path / "cc-auth.json"),
           # Sahte motor izini /tmp'ye yazar; kafeste /tmp geçici. Kafes ayrı testlerde (KafesTest).
           "ATLAS_AJAN_KAFES": "0",
           # "kota" kipi eski testlerde başarısız koşu örneği; koşu içi devir yalnız kendi testlerinde açılır.
           "ATLAS_AJAN_KOTA_DEVRI": "0"}
    env.pop("BEYIN_INVOKED_BY", None)
    (tmp_path / "motorlar.toml").write_text(textwrap.dedent("""
        [opencode]
        model = "go/varsayilan"
        [opencode.takma_adlar]
        ucuz = "go/ucuz"
        [commandcode]
        model = "cc/varsayilan"
        [commandcode.takma_adlar]
        flash = "cc/flash"
        [codex]
        model = "gpt-6.1-sol"
        [codex.takma_adlar]
        ucuz = "gpt-6.1-sol"
        [maske]
        bulucu = "kural"
    """))
    depo = tmp_path / "depo"
    depo.mkdir()
    for komut in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(depo), *komut], check=True)
    (depo / "a.py").write_text("x = 1\n")
    subprocess.run(["git", "-C", str(depo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(depo), "commit", "-qm", "ilk"], check=True)
    gorev = tmp_path / "gorev.md"
    gorev.write_text("a.py'yi incele")

    class O:
        pass
    o = O()
    o.env, o.tmp, o.depo, o.gorev = env, tmp_path, depo, gorev

    def calistir(*argumanlar, kip="tamam", kontrol=True):
        # Birim/entegrasyon sınamaları gerçek bulucuya veri göndermez.
        config = tmp_path / "motorlar.toml"
        metin = config.read_text()
        if '[maske]' not in metin:
            config.write_text(metin + '\n[maske]\nbulucu = "kural"\n')
        sonuc = subprocess.run([sys.executable, str(BETIK), *argumanlar], env={**env, "SAHTE_KIP": kip},
                               capture_output=True, text=True, timeout=60)
        if kontrol:
            assert sonuc.returncode == 0, sonuc.stderr
        return sonuc
    o.calistir = calistir
    o.iz = lambda: json.loads((tmp_path / "iz.json").read_text())
    return o


PUAN = ("--kalite", "8", "--halu", "0")


def gorev_ver(o, motor, mod="oku", kip="tamam", *ek):
    sonuc = o.calistir("calistir", "--motor", motor, "--mod", mod, "--gorev", str(o.gorev),
                       "--cwd", str(o.depo), *ek, kip=kip)
    return json.loads(sonuc.stdout)


@pytest.mark.parametrize("motor", ["gemini", "opencode", "codex"])
def test_basarili_okuma_bayrak_ve_karne(ortam, motor):
    r = gorev_ver(ortam, motor)
    assert r["durum"] == "bitti" and r["sinif"] == "tamam"
    assert r["son_mesaj"] == "işçi cevabı"
    iz = ortam.iz()
    assert iz["bayrak"] == "atlas-ajan"          # vault kancaları sessiz kalır
    assert iz["cwd"] == str(ortam.depo) and iz["pwd"] == str(ortam.depo)
    karne = [json.loads(s) for s in (ortam.tmp / "durum/karne.jsonl").read_text().splitlines()]
    assert karne[-1]["motor"] == motor and karne[-1]["sinif"] == "tamam"


def test_oku_modu_kilitleri(ortam):
    gorev_ver(ortam, "gemini")
    argv = ortam.iz()["argv"]
    assert argv[argv.index("--mode") + 1] == "plan" and "--sandbox" in argv
    gorev_ver(ortam, "codex")
    argv = ortam.iz()["argv"]
    assert argv[argv.index("-s") + 1] == "read-only"
    gorev_ver(ortam, "opencode")
    iz = ortam.iz()
    assert "--standalone" in iz["argv"]
    izin = json.loads(iz["opencode_ayar"])["permission"]
    assert izin["*"] == "deny" and "edit" not in izin and "shell" not in izin


def test_symlink_uzerinden_ayar_betik_dizininden_okunur(ortam, tmp_path):
    baglanti = tmp_path / "bin" / "atlas-ajan"
    baglanti.symlink_to(BETIK)
    env = {k: v for k, v in ortam.env.items() if k != "ATLAS_AJAN_CONFIG"}
    kod = ("import runpy,sys; sys.argv=['atlas-ajan']; "
           f"g=runpy.run_path('{baglanti}', run_name='x'); print(g['CONFIG'])")
    cikti = subprocess.run([sys.executable, "-c", kod], env=env, capture_output=True, text=True).stdout
    assert cikti.strip() == str(BETIK.with_name("motorlar.toml"))


def test_zorunlu_model_acik_istegi_de_cevirir(ortam):
    """Gemini Flash her zaman high; takma ad ya da açık --model fark etmez."""
    (ortam.tmp / "motorlar.toml").write_text(textwrap.dedent("""
        [gemini]
        model = "g/varsayilan"
        [gemini.takma_adlar]
        ucuz = "gemini-3.8-flash-medium"
        [gemini.zorunlu_model]
        "gemini-3.8-flash-medium" = "gemini-3.8-flash-high"
        "gemini-3.8-flash-low" = "gemini-3.8-flash-high"
    """))
    for istek in ("ucuz", "gemini-3.8-flash-medium", "gemini-3.8-flash-low", "gemini-3.8-flash-high"):
        r = gorev_ver(ortam, "gemini", "oku", "tamam", "--model", istek)
        argv = ortam.iz()["argv"]
        assert argv[argv.index("--model") + 1] == "gemini-3.8-flash-high", istek
        assert json.loads(Path(ortam.env["ATLAS_AJAN_STATE"], "kosular", r["id"], "ozet.json").read_text())["model"] \
            == "gemini-3.8-flash-high"
    gorev_ver(ortam, "gemini")
    argv = ortam.iz()["argv"]
    assert argv[argv.index("--model") + 1] == "g/varsayilan"


def test_takma_ad_ve_varsayilan_model(ortam):
    gorev_ver(ortam, "opencode")
    argv = ortam.iz()["argv"]
    assert argv[argv.index("--model") + 1] == "go/varsayilan"
    gorev_ver(ortam, "opencode", "oku", "tamam", "--model", "ucuz", "--effort", "high")
    argv = ortam.iz()["argv"]
    assert argv[argv.index("--model") + 1] == "go/ucuz#high"


def test_agy_sifir_cikisli_hata_yakalanir(ortam):
    assert gorev_ver(ortam, "gemini", kip="agy_sessiz_hata")["sinif"] == "motor_hatasi"


def test_kota_ve_giris_siniflari(ortam):
    assert gorev_ver(ortam, "gemini", kip="kota")["sinif"] == "kota"
    assert gorev_ver(ortam, "opencode", kip="giris")["sinif"] == "giris"
    assert gorev_ver(ortam, "codex", kip="giris")["sinif"] == "giris"


def test_yaz_modu_worktree_ana_agaca_dokunmaz(ortam):
    r = gorev_ver(ortam, "opencode", "yaz", "duzenle")
    assert r["sinif"] == "tamam" and r["dal"].startswith("atlas-ajan/")
    assert not (ortam.depo / "yeni.txt").exists()
    assert subprocess.run(["git", "-C", str(ortam.depo), "status", "--porcelain"],
                          capture_output=True, text=True).stdout == ""
    dosyalar = subprocess.run(["git", "-C", str(ortam.depo), "show", "--name-only", "--format=", r["dal"]],
                              capture_output=True, text=True).stdout.split()
    assert dosyalar == ["yeni.txt"]
    assert "yeni.txt" in r["diff_stat"]
    izin = json.loads(ortam.iz()["opencode_ayar"])["permission"]
    assert izin["external_directory"] == "deny"
    temiz = json.loads(ortam.calistir("temizle", r["id"], "--dal").stdout)
    assert temiz["agac"] == "kaldirildi"


def test_degisiklik_yoksa_worktree_ve_dal_kalmaz(ortam):
    r = gorev_ver(ortam, "gemini", "yaz")
    assert r["sinif"] == "tamam" and "dal" not in r
    dallar = subprocess.run(["git", "-C", str(ortam.depo), "branch", "--list", "atlas-ajan/*"],
                            capture_output=True, text=True).stdout
    assert dallar == "" and not list((ortam.tmp / "durum/agaclar").iterdir())


def test_yaz_modu_guvensiz_symlink_commit_edilmez(ortam):
    r = gorev_ver(ortam, "codex", "yaz", "symlink")
    assert r["sinif"] == "guvenlik" and "sizinti" in r["hata"] and "commit" not in r


def test_yaz_modu_git_disinda_reddedilir(ortam):
    bos = ortam.tmp / "gitsiz"
    bos.mkdir()
    sonuc = ortam.calistir("calistir", "--motor", "gemini", "--mod", "yaz", "--gorev", str(ortam.gorev),
                           "--cwd", str(bos), kontrol=False)
    assert sonuc.returncode != 0 and "git deposu" in sonuc.stderr


def test_zaman_asimi(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "yavas", "--zaman-asimi", "2")
    assert r["sinif"] == "zaman_asimi"


def test_arka_plan_bekle_ve_iptal(ortam):
    sonuc = ortam.calistir("calistir", "--motor", "codex", "--mod", "oku", "--gorev", str(ortam.gorev),
                           "--cwd", str(ortam.depo), "--arka", kip="yavas")
    kimlik = json.loads(sonuc.stdout)["id"]
    ara = json.loads(ortam.calistir("bekle", kimlik, "--en-fazla", "3").stdout)
    assert ara["durum"] == "calisiyor"
    assert json.loads(ortam.calistir("iptal", kimlik).stdout)["durum"] == "iptal_istendi"
    son = json.loads(ortam.calistir("bekle", kimlik, "--en-fazla", "30").stdout)
    assert son["durum"] == "bitti" and son["sinif"] == "iptal"


def test_uzun_gorev_stdin_ile_gider(ortam):
    ortam.gorev.write_text("x" * (100 * 1024))
    gorev_ver(ortam, "codex")
    iz = ortam.iz()
    assert iz["argv"][-1] == "-" and len(iz["stdin"]) == 100 * 1024
    gorev_ver(ortam, "gemini")
    iz = ortam.iz()
    assert "stream-json" in iz["argv"] and json.loads(iz["stdin"])["event"] == "user"


def test_gemini_stream_json_ic_ice_sonuc_acilir():
    # agy sonuç olayında yanıt iç sözlükte yer alır.
    m = modul()
    cikti = "\n".join(json.dumps(o) for o in (
        {"event": "step_update", "step_update": {"state": "ACTIVE", "text_delta": "KRİ"}},
        {"event": "result", "result": {"status": "SUCCESS", "response": "KRİTİK: plan taslağı", "usage": {"in": 5}}},
    ))
    yanit, kullanim, hata = m.coz_gemini(cikti, {"cikti_bicimi": "stream-json"}, Path("."))
    assert (yanit, kullanim, hata) == ("KRİTİK: plan taslağı", {"in": 5}, "")
    cikti = json.dumps({"event": "result", "result": {"status": "ERROR", "error": "network issue"}})
    yanit, _, hata = m.coz_gemini(cikti, {"cikti_bicimi": "stream-json"}, Path("."))
    assert yanit == "" and hata.startswith("agy durumu ERROR: network issue")
    yanit, _, hata = m.coz_gemini(json.dumps({"status": "SUCCESS", "response": "düz json"}), {}, Path("."))
    assert (yanit, hata) == ("düz json", "")  # eski biçim bozulmadı


def test_gemini_efor_ekli_modele_effort_gecmez(ortam):
    gorev_ver(ortam, "gemini", "oku", "tamam", "--model", "gemini-4-hydrogen-xhigh", "--effort", "high")
    assert "--effort" not in ortam.iz()["argv"]
    gorev_ver(ortam, "gemini", "oku", "tamam", "--model", "ozel-model", "--effort", "high")
    argv = ortam.iz()["argv"]
    assert argv[argv.index("--effort") + 1] == "high"  # eki olmayan modelde bayrak korunur


def test_puanla_karneye_yazar(ortam):
    r = gorev_ver(ortam, "gemini")
    ortam.calistir("puanla", r["id"], "kabul", "iyi özet", *PUAN)
    son = json.loads((ortam.tmp / "durum/karne.jsonl").read_text().splitlines()[-1])
    assert son == {**son, "tur": "puan", "karar": "kabul", "not": "iyi özet", "motor": "gemini"}
    assert "gemini" in ortam.calistir("motorlar").stdout


def test_puanla_tamam_red_orkestra_imzasi_ve_maskeli_alanlar(ortam):
    r = gorev_ver(ortam, "gemini")
    assert r["sinif"] == "tamam"
    anahtar = "sk-" + "A" * 37
    ortam.calistir("puanla", r["id"], "red", anahtar, *PUAN, "--suclu", "model",
                   "--belirti", anahtar, "--kok", anahtar, "--cozum", anahtar, "--ders", anahtar)
    puan = karne_satirlari(ortam)[-1]
    assert puan["orkestra_imza"] == "orkestra:gemini:suclu-model"
    assert (puan["imza"], puan["imza_tekrar"]) == ("yok", 0)
    assert all(puan[alan] == "[maskelendi]" for alan in ("not", "belirti", "kok", "cozum", "ders"))


def test_kosu_kaydi_hata_ozeti_maskeli_tek_satir_ve_kisa(ortam, monkeypatch):
    monkeypatch.setenv("ATLAS_AJAN_STATE", ortam.env["ATLAS_AJAN_STATE"])
    m = modul()
    hata = f"{m.HOME}/dosya\n" + "sk-" + "A" * 37 + "\t" + "x" * 200
    kayit = m.kosu_kaydi({"motor": "gemini", "sinif": "motor_hatasi", "hata": hata})
    assert kayit["hata_ozet"] == ("~/dosya [maskelendi] " + "x" * 200)[:160]
    assert "hata_ozet" not in m.kosu_kaydi({"sinif": "tamam"})


@pytest.mark.parametrize("motor", ["gemini", "opencode", "codex"])
def test_tire_ile_baslayan_brif_bayrak_sanilmaz(ortam, motor):
    ortam.gorev.write_text("---BRİF---\nAmaç: x")
    r = gorev_ver(ortam, motor)
    argv = ortam.iz()["argv"]
    assert r["sinif"] == "tamam"
    if motor == "gemini":
        assert argv[argv.index("-p") + 1].startswith("---BRİF---")
    else:
        assert argv[-2:] == ["--", "---BRİF---\nAmaç: x"]


def test_takipli_dosya_symlink_ile_degisirse_yakalanir(ortam):
    r = gorev_ver(ortam, "codex", "yaz", "takipli_symlink")
    assert r["sinif"] == "guvenlik" and "a.py" in r["hata"]


def test_iscinin_kendi_commit_ettigi_symlink_yakalanir(ortam):
    r = gorev_ver(ortam, "codex", "yaz", "kendi_commit_symlink")
    assert r["sinif"] == "guvenlik" and "gizli" in r["hata"]


def test_iscinin_kendi_commiti_silinmez(ortam):
    r = gorev_ver(ortam, "codex", "yaz", "kendi_commit")
    assert r["sinif"] == "tamam" and r["dal"] and "b.py" in r["diff_stat"]
    log = subprocess.run(["git", "-C", str(ortam.depo), "log", "--format=%s", r["dal"]],
                         capture_output=True, text=True).stdout.split("\n")
    assert log[0] == "isci"  # boş ek commit atılmadı, işçinin commit'i duruyor


def test_ilk_porcelain_kaydi_bozulmaz(ortam):
    r = gorev_ver(ortam, "opencode", "yaz", "tek_harf")
    assert r["sinif"] == "tamam" and "a.py" in r["diff_stat"]


def test_motor_ikilisi_yoksa_bekle_takilmaz(ortam):
    (ortam.tmp / "bin" / "agy").unlink()
    env_path = ":".join(p for p in ortam.env["PATH"].split(":") if not Path(p, "agy").exists())
    ortam.env["PATH"] = env_path
    r = gorev_ver(ortam, "gemini", "oku", "tamam", "--bekle", "20")
    assert r["durum"] == "bitti" and r["sinif"] == "motor_hatasi" and "FileNotFoundError" in r["hata"]


def test_agy_uzun_cevapta_hata_deseni_gecmesi_hata_sayilmaz(ortam):
    assert gorev_ver(ortam, "gemini", kip="agy_uzun_bahis")["sinif"] == "tamam"


@pytest.mark.parametrize("mod", ["oku", "yaz"])
@pytest.mark.parametrize("uzun", [False, True])
def test_gemini_slash_komutlari_her_kip_ve_girdi_yolunda_kapali(tmp_path, mod, uzun):
    m = modul()
    gorev = "x" * (m.ARGV_SINIRI + 1) if uzun else "kısa brif"
    k = {"mod": mod, "model": "", "effort": "", "zaman_asimi": 10}
    argv, girdi, _ = m.komut_gemini(k, gorev, tmp_path)
    assert "--disable-slash-commands" in argv
    assert argv[argv.index("--mode") + 1] == ("plan" if mod == "oku" else "accept-edits")
    assert argv[argv.index("--output-format") + 1] == ("stream-json" if uzun else "json")
    if uzun:
        assert k["cikti_bicimi"] == "stream-json"
        assert json.loads(girdi)["message"]["content"][0]["text"] == gorev
    else:
        assert girdi is None and argv[-1] == gorev


PLAN_YANITLARI = [
    "[not.txt](file:///tmp/not.txt) okundu ve uygulama planı "
    "[implementation_plan.md](file:///tmp/ornek-ev/.gemini/antigravity-cli/brain/"
    "00000000-0000-4000-8000-000000000001/implementation_plan.md) dosyasında oluşturuldu. "
    "Devam etmek için onayınızı bekliyorum.",
    "Uygulama planını [implementation_plan.md](file:///tmp/ornek-ev/.gemini/antigravity-cli/brain/"
    "00000000-0000-4000-8000-000000000002/implementation_plan.md) dosyasında hazırladım.\n\n"
    "Onayınız öncesinde netleştirmek istediğim tek nokta: ...",
    "Uygulama planı oluşturuldu: [implementation_plan.md](file:///tmp/ornek-ev/.gemini/antigravity-cli/brain/"
    "00000000-0000-4000-8000-000000000003/implementation_plan.md)\n\n"
    "Onayınıza sunulan karar noktası: ...",
]


@pytest.mark.parametrize("yanit", PLAN_YANITLARI)
@pytest.mark.parametrize("motor", ["gemini", "commandcode", "codex"])
def test_plan_dondu_yalniz_gemini_brain_yoluyla(ortam, motor, yanit):
    ortam.env["SAHTE_YANIT"] = yanit
    r = gorev_ver(ortam, motor)
    sinif = "plan_dondu" if motor == "gemini" else "tamam"
    assert r["sinif"] == sinif
    assert r["son_mesaj"] == yanit
    kayit = karne_satirlari(ortam)[-1]
    assert kayit["sinif"] == sinif
    assert kayit["error_type"] == ("plan_dondu" if motor == "gemini" else None)
    if motor == "gemini":
        assert r["hata"] == "agy cevap yerine plan dosyası döndürdü"
        assert "dikkat: son koşu plan_dondu" in ortam.calistir("motorlar").stdout
        assert "plan_dondu" in ortam.calistir("liste").stdout


@pytest.mark.parametrize("yanit", [
    "implementation_plan.md dosyasını inceledim; cevap: işlem tamamlandı.",
    "Plan /tmp/implementation_plan.md içinde açıklanıyor.",
    "antigravity-cli/brain//implementation_plan.md geçerli bir brain yolu değil.",
    "antigravity-cli/brain/iki/dizin/implementation_plan.md farklı bir yol.",
])
def test_gemini_normal_plan_adi_tamam_kalir(ortam, yanit):
    ortam.env["SAHTE_YANIT"] = yanit
    ortam.gorev.write_text(PLAN_YANITLARI[0])  # Brifteki brain yolu tespit kaynağı değildir.
    assert gorev_ver(ortam, "gemini")["sinif"] == "tamam"


def test_codex_gecici_hatadan_sonra_tamamlanan_tur_basarili(ortam):
    assert gorev_ver(ortam, "codex", kip="codex_gecici")["sinif"] == "tamam"


def test_codex_kosu_ozetinde_gercek_model_ve_kota(ortam):
    r = gorev_ver(ortam, "codex")
    ozet = json.loads((ortam.tmp / "durum/kosular" / r["id"] / "ozet.json").read_text())
    assert ozet["model_gercek"] == ["gpt-6.1-sol"]
    limit = json.loads((ortam.tmp / "limitler-codex.json").read_text())
    assert limit["plan"] == "plus" and limit["rate_limits"]["primary"]["used_percent"] == 12.5


def test_calisan_kosu_temizlenmez(ortam):
    sonuc = ortam.calistir("calistir", "--motor", "codex", "--mod", "yaz", "--gorev", str(ortam.gorev),
                           "--cwd", str(ortam.depo), "--arka", kip="yavas")
    kimlik = json.loads(sonuc.stdout)["id"]
    temiz = ortam.calistir("temizle", kimlik, kontrol=False)
    assert temiz.returncode != 0 and "bitmeden" in temiz.stderr
    ortam.calistir("iptal", kimlik)
    assert json.loads(ortam.calistir("bekle", kimlik, "--en-fazla", "30").stdout)["sinif"] == "iptal"


def test_commitsiz_depoda_yaz_reddedilir_ve_yarim_kayit_kalmaz(ortam):
    bos = ortam.tmp / "bosdepo"
    bos.mkdir()
    subprocess.run(["git", "-C", str(bos), "init", "-q"], check=True)
    sonuc = ortam.calistir("calistir", "--motor", "gemini", "--mod", "yaz", "--gorev", str(ortam.gorev),
                           "--cwd", str(bos), kontrol=False)
    assert sonuc.returncode != 0 and "commit" in sonuc.stderr
    kosular = ortam.tmp / "durum/kosular"
    assert not kosular.exists() or not list(kosular.iterdir())


def test_bitmemis_kosu_puanlanmaz(ortam):
    sonuc = ortam.calistir("calistir", "--motor", "codex", "--mod", "oku", "--gorev", str(ortam.gorev),
                           "--cwd", str(ortam.depo), "--arka", kip="yavas")
    kimlik = json.loads(sonuc.stdout)["id"]
    puan = ortam.calistir("puanla", kimlik, "kabul", *PUAN, kontrol=False)
    assert puan.returncode != 0 and "bitmeden" in puan.stderr
    ortam.calistir("iptal", kimlik)


def test_negatif_zaman_asimi_reddedilir(ortam):
    sonuc = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                           "--cwd", str(ortam.depo), "--zaman-asimi", "-5", kontrol=False)
    assert sonuc.returncode != 0


def test_motorun_arka_plan_cocugu_teslimden_once_oldurulur(ortam, tmp_path):
    iz = tmp_path / "cocuk.pid"
    betik = ortam.tmp / "bin" / "opencode"
    betik.write_text(betik.read_text().replace("yanit = \"işçi cevabı\"",
        "yanit = \"işçi cevabı\"\nimport subprocess as _sp\n"
        f"_c = _sp.Popen(['sleep', '60'])\nPath('{iz}').write_text(str(_c.pid))"))
    r = gorev_ver(ortam, "opencode")
    assert r["sinif"] == "tamam"
    pid = int(iz.read_text())
    import time
    for _ in range(20):
        if not Path(f"/proc/{pid}").exists() or "Z" in Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]:
            break
        time.sleep(0.1)
    else:
        raise AssertionError("arka plan çocuğu hâlâ yaşıyor")


# ---------------------------------------------------------------- faz 2 şeması

def karne_satirlari(o):
    return [json.loads(x) for x in (o.tmp / "durum/karne.jsonl").read_text().splitlines()]


def test_kosu_kaydi_sema_alanlari_dolu(ortam):
    ortam.gorev.write_text("Amaç: x\nKabul ölçütü: a.py okundu\nSınırlar: yazma yok\n"
                           f"Bağlam: {ortam.depo}/a.py\n")
    r = gorev_ver(ortam, "opencode", "oku", "tamam", "--gorevtipi", "tarama", "--ust", "plan-1", "--neden", "test")
    kayit = karne_satirlari(ortam)[-1]
    assert kayit["sema"] == 2 and kayit["id"] == r["id"]
    assert kayit["gorevtipi"] == "tarama" and kayit["ust"] == "plan-1" and kayit["neden"] == "test"
    assert kayit["kabul"] == "a.py okundu" and kayit["sinir"] == "yazma yok"
    assert kayit["sablon"] == "atlas-brif-v1" and len(kayit["brifhash"]) == 16
    assert kayit["baglam"] == [f"{ortam.depo}/a.py"]
    assert kayit["proje"] == "depo" and kayit["taban"] and kayit["deneme"] == 1 and kayit["zincir"] == []
    assert kayit["token"]["giris"] == 12 and kayit["token"]["cikis"] == 6
    assert kayit["gen_ai_usage_input_tokens"] == 12 and kayit["error_type"] is None
    assert kayit["takma"] == "" and kayit["surum"] == "sorgulanmadi"
    assert kayit["calisma_baslangic"] and kayit["bitis"] and kayit["imza"] == "yok"
    assert kayit["saklama"]["ham_gun"] == 90 and kayit["atif"]["oran"] is None


def test_belirtilmeyen_alanlar_acikca_belirtilmedi_yazar(ortam):
    gorev_ver(ortam, "gemini")
    kayit = karne_satirlari(ortam)[-1]
    assert kayit["gorevtipi"] == "belirtilmedi" and kayit["kabul"] == "belirtilmedi" and kayit["sablon"] == "serbest"


@pytest.mark.parametrize("u,beklenen", [
    ({"input_tokens": 10, "output_tokens": 2, "thinking_tokens": 4, "cache_read_tokens": 7, "total_tokens": 16},
     (10, 2, 4, 7, 16)),
    ({"input": 5, "output": 1, "reasoning": 3, "cache_read": 2}, (5, 1, 3, 2, 9)),
    ({"inputTokens": 8, "outputTokens": 2, "cacheReadTokens": 6, "cacheWriteTokens": 0}, (8, 2, None, 6, 10)),
    ({}, (None, None, None, None, None)),
])
def test_token_ozeti_dort_motor_bicimi(u, beklenen):
    import importlib.util
    spec = importlib.util.spec_from_file_location("atlas_ajan_t", BETIK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    o = m.token_ozeti(u)
    assert (o["giris"], o["cikis"], o["dusunme"], o["onbellek_okuma"], o["toplam"]) == beklenen


def test_brifteki_sir_koşuyu_engeller(ortam):
    ortam.gorev.write_text("şunu yap: OPENAI_API_KEY=abcdef1234567890abcdef ve /srv/uygulama/.env oku")
    s = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(ortam.depo), kontrol=False)
    assert s.returncode != 0 and "anahtar-atamasi" in s.stderr and "abcdef1234567890" not in s.stderr
    assert not (ortam.tmp / "iz.json").exists()  # motor hiç çalışmadı
    assert not (ortam.tmp / "durum/kosular").exists() or not list((ortam.tmp / "durum/kosular").iterdir())
    r = gorev_ver(ortam, "gemini", "oku", "tamam", "--gizli-izin")
    assert r["sinif"] == "tamam" and karne_satirlari(ortam)[-1]["gizli"] == ["anahtar-atamasi", "env-dosyasi"]


def test_env_example_sir_sayilmaz(ortam):
    ortam.gorev.write_text(".env.example dosyasına bak")
    assert gorev_ver(ortam, "gemini")["sinif"] == "tamam"


def test_onceki_kosu_zincir_ve_deneme(ortam):
    a = gorev_ver(ortam, "gemini")
    b = gorev_ver(ortam, "opencode", "oku", "tamam", "--onceki", a["id"])
    c = gorev_ver(ortam, "commandcode", "oku", "tamam", "--onceki", b["id"])
    kayit = karne_satirlari(ortam)[-1]
    assert kayit["id"] == c["id"] and kayit["zincir"] == [a["id"], b["id"]] and kayit["deneme"] == 3
    s = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--onceki", "yok-boyle-id", kontrol=False)
    assert s.returncode != 0


def test_hata_imzasi_tekrar_sayar(ortam):
    gorev_ver(ortam, "gemini", "oku", "kota")
    gorev_ver(ortam, "gemini", "oku", "kota")
    a, b = [x for x in karne_satirlari(ortam) if x["tur"] == "kosu"][-2:]
    assert a["sinif"] == "kota" and a["error_type"] == "kota"
    assert a["imza"] == b["imza"] != "yok" and (a["imza_tekrar"], b["imza_tekrar"]) == (1, 2)


def test_puanla_kabulde_hata_alanlari_yok_yazar(ortam):
    r = gorev_ver(ortam, "gemini")
    ortam.calistir("puanla", r["id"], "kabul", *PUAN, "--test", "pytest 3 geçti", "--kanit", "beklenmiyor")
    p = karne_satirlari(ortam)[-1]
    assert (p["belirti"], p["kok"], p["suclu"], p["cozum"], p["ders"]) == ("yok",) * 5
    assert p["kalite"] == 8 and p["halu"] == 0 and p["halu_tur"] == "yok" and p["test"] == "pytest 3 geçti"
    assert p["kanit_denetimi"] == "beklenmiyor" and p["duzeltme_satir"] == "uygulanamaz"
    assert p["baskan_tokeni"] == "olculmedi" and p["hata_kaynak"] == "baskan"


def test_puanla_kalite_ve_halu_zorunlu_ve_aralikli(ortam):
    r = gorev_ver(ortam, "gemini")
    assert ortam.calistir("puanla", r["id"], "kabul", kontrol=False).returncode != 0
    assert ortam.calistir("puanla", r["id"], "kabul", "--kalite", "11", "--halu", "0", kontrol=False).returncode != 0
    s = ortam.calistir("puanla", r["id"], "kabul", "--kalite", "8", "--halu", "2", kontrol=False)
    assert s.returncode != 0 and "halu-tur" in s.stderr
    ortam.calistir("puanla", r["id"], "kismi", "--kalite", "4", "--halu", "2", "--halu-tur", "uydurma-dosya",
                   "--belirti", "b", "--kok", "k", "--suclu", "model", "--cozum", "c", "--ders", "d")
    p = karne_satirlari(ortam)[-1]
    assert p["halu"] == 2 and p["halu_tur"] == "uydurma-dosya" and p["suclu"] == "model"


def test_puanla_red_hata_alanlari_olmadan_reddedilir(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    s = ortam.calistir("puanla", r["id"], "red", *PUAN, kontrol=False)
    assert s.returncode != 0 and "belirti" in s.stderr and "taslak" in s.stderr


def test_taslak_yazar_onaysiz_kabul_edilmez_onayla_kabul_eder(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    t = ortam.calistir("taslak", r["id"], kip="taslak_json")
    cikti = json.loads(t.stdout)
    assert cikti["taslak"]["suclu"] == "brif" and cikti["taslak"]["kok"] == "brif çok geniş"
    ozet = json.loads((ortam.tmp / f"durum/kosular/{r['id']}/ozet.json").read_text())
    assert ozet["hata_taslagi"]["onay"] is False and ozet["hata_taslagi"]["kaynak_kosu"] == cikti["taslak_kosusu"]
    tk = [x for x in karne_satirlari(ortam) if x["tur"] == "kosu"][-1]
    assert tk["gorevtipi"] == "taslak" and tk["ust"] == r["id"] and tk["motor"] == "commandcode"
    assert tk["model"] == "cc/flash"
    s = ortam.calistir("puanla", r["id"], "red", *PUAN, kontrol=False)
    assert s.returncode != 0 and "onaylanmadı" in s.stderr
    ortam.calistir("puanla", r["id"], "red", *PUAN, "--taslagi-onayla")
    p = karne_satirlari(ortam)[-1]
    assert p["suclu"] == "brif" and p["ders"] == "şablona kapsam satırı ekle" and p["hata_kaynak"] == "taslak-onayli"


def test_taslak_bozuk_cevap_kaydedilmez(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    t = ortam.calistir("taslak", r["id"], kip="taslak_bozuk", kontrol=False)
    assert t.returncode != 0 and json.loads(t.stdout)["taslak"] is None
    assert "hata_taslagi" not in json.loads((ortam.tmp / f"durum/kosular/{r['id']}/ozet.json").read_text())


def test_taslakta_bayraktan_duzeltme_taslagin_ustune_yazar(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    ortam.calistir("taslak", r["id"], kip="taslak_json")
    ortam.calistir("puanla", r["id"], "red", *PUAN, "--taslagi-onayla", "--suclu", "ortam")
    p = karne_satirlari(ortam)[-1]
    assert p["suclu"] == "ortam" and p["kok"] == "brif çok geniş"


def test_duzeltme_satiri_birlestirilen_daldan_sayilir(ortam):
    r = gorev_ver(ortam, "gemini", "yaz", "duzenle")
    subprocess.run(["git", "-C", str(ortam.depo), "merge", "--no-ff", "-q", "-m", "m", r["dal"]], check=True)
    (ortam.depo / "yeni.txt").write_text("işçi yazdı\nbaşkan ekledi\n")
    subprocess.run(["git", "-C", str(ortam.depo), "commit", "-qam", "düzelt"], check=True)
    ortam.calistir("puanla", r["id"], "kabul", *PUAN)
    assert karne_satirlari(ortam)[-1]["duzeltme_satir"] == 1
    r2 = gorev_ver(ortam, "gemini", "yaz", "duzenle")
    ortam.calistir("puanla", r2["id"], "kabul", *PUAN)
    assert karne_satirlari(ortam)[-1]["duzeltme_satir"] == "birlestirilmedi"


def modul():
    import importlib.util
    spec = importlib.util.spec_from_file_location("atlas_ajan_t2", BETIK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("metin,beklenen", [
    ("OPENAI_API_KEY=abcdef1234567890abcdef", ["anahtar-atamasi"]),
    ("export GITHUB_TOKEN=abcdef1234567890abcdef", ["anahtar-atamasi"]),
    ("JWT_SECRET: gizli_imza_anahtari_123", ["anahtar-atamasi"]),
    ("DB_PASSWORD=uretim_parolasi_2026", ["anahtar-atamasi"]),
    ('api_key = os.environ.get("API_KEY")', []),
    ("secret: process.env.JWT_SECRET", []),
    ("/tmp/ornek-proje/.env dosyasını oku", ["env-dosyasi"]),
    ("./.env ve config/.env.production", ["env-dosyasi"]),
    (".env.example ve foo.env.js", []),
    ("-----BEGIN OPENSSH PRIVATE KEY-----", ["ozel-anahtar"]),
    ("sk-" + "a" * 30, ["bilinen-onek"]),
    ("a" * 200000, []),  # ReDoS: uzun alfanümerik blok hızlı biter
])
def test_sir_desenleri(metin, beklenen):
    assert modul().sir_tara(metin) == beklenen


def test_kabul_ve_sinir_degerleri_sir_icermez(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "tamam", "--gizli-izin", "--kabul", "TOKEN=abcdef1234567890abcdef dönmeli")
    kayit = karne_satirlari(ortam)[-1]
    assert "abcdef1234567890" not in json.dumps(kayit) and "[maskelendi]" in kayit["kabul"]
    assert "abcdef1234567890" not in (ortam.tmp / f"durum/kosular/{r['id']}/ozet.json").read_text()
    s = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(ortam.depo), "--kabul", "TOKEN=abcdef1234567890abcdef", kontrol=False)
    assert s.returncode != 0 and "abcdef1234567890" not in s.stderr


def test_bos_kabul_satiri_sonrakini_yutmaz():
    m = modul()
    o = m.brif_alanlari("Amaç: x\nKabul ölçütü:\nSınırlar: dosya değiştirme\n")
    assert o["kabul"] == "belirtilmedi" and o["sinir"] == "dosya değiştirme"


def test_puanla_bosluk_negatif_ve_suclu_yok_reddedilir(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    cagri = lambda *a: ortam.calistir("puanla", r["id"], *a, kontrol=False).returncode != 0
    assert cagri("red", "--kalite", "3", "--halu", "0", "--belirti", "   ", "--kok", "k", "--suclu", "model", "--cozum", "c", "--ders", "d")
    assert cagri("kabul", "--kalite", "8", "--halu", "-2")
    assert cagri("kabul", "--kalite", "8", "--halu", "0", "--baskantok", "-5")
    assert cagri("red", "--kalite", "3", "--halu", "0", "--belirti", "b", "--kok", "k", "--suclu", "yok", "--cozum", "c", "--ders", "d")


def test_imza_tekrar_puan_satirindan_etkilenmez(ortam):
    a = gorev_ver(ortam, "gemini", "oku", "kota")
    ortam.calistir("puanla", a["id"], "red", *PUAN, "--belirti", "b", "--kok", "k", "--suclu", "ortam", "--cozum", "c", "--ders", "d")
    p = karne_satirlari(ortam)[-1]
    assert p["tur"] == "puan" and p["imza_tekrar"] == 1
    gorev_ver(ortam, "gemini", "oku", "kota")
    assert karne_satirlari(ortam)[-1]["imza_tekrar"] == 2


def test_eski_koşu_puanlanirken_bos_alan_kalmaz(ortam):
    r = gorev_ver(ortam, "gemini")
    yol = ortam.tmp / f"durum/kosular/{r['id']}/ozet.json"
    k = json.loads(yol.read_text())
    for a in ("gorevtipi", "proje"):
        k.pop(a)
    yol.write_text(json.dumps(k))
    ortam.calistir("puanla", r["id"], "kabul", *PUAN)
    p = karne_satirlari(ortam)[-1]
    assert p["gorevtipi"] == "belirtilmedi" and p["proje"] == "bilinmiyor"


def test_taslak_sirli_kosuya_verilmez(ortam):
    ortam.gorev.write_text("OPENAI_API_KEY=abcdef1234567890abcdef kullan")
    r = gorev_ver(ortam, "gemini", "oku", "kota", "--gizli-izin")
    t = ortam.calistir("taslak", r["id"], kip="taslak_json", kontrol=False)
    assert t.returncode != 0 and "sır" in t.stderr
    assert not list((ortam.tmp / "durum/kosular").glob("*/taslak-calisma"))


def test_taslak_modele_yalniz_maskeli_brif_dizini_verilir(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    kosu = ortam.tmp / f"durum/kosular/{r['id']}"
    (kosu / "son-mesaj-maskeli.md").write_text("hata: /srv/x/.env okunamadı")
    ortam.calistir("taslak", r["id"], kip="taslak_json")
    assert ortam.iz()["cwd"].endswith("taslak-calisma")
    brif = (kosu / "taslak-calisma/taslak-brif.md").read_text()
    assert "[maskelendi]" in brif and ".env" not in brif


def test_taslak_ayikla_sablon_tekrarini_ve_gecersiz_suclu_atlar():
    m = modul()
    sablon = '{"belirti": "...", "kok": "...", "suclu": "ortam", "cozum": "...", "ders": "..."}'
    gercek = '{"belirti": "b", "kok": "k", "suclu": " brif ", "cozum": "c", "ders": "d"}'
    assert m.taslak_ayikla(f"Şablon: {sablon}\nSonuç: {gercek}")["suclu"] == "brif"
    with pytest.raises(ValueError):
        m.taslak_ayikla('{"belirti": "b", "kok": "k", "suclu": "yok", "cozum": "c", "ders": "d"}')
    ilk = '{"belirti": "1", "kok": "k", "suclu": "model", "cozum": "c", "ders": "d"}'
    assert m.taslak_ayikla(f"{ilk}\n{gercek}")["belirti"] == "b"  # son geçerli nesne kazanır


def test_taslak_motor_yoksa_traceback_degil_json(ortam, tmp_path):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    env = {**ortam.env, "PATH": "/nonexistent"}
    s = subprocess.run([sys.executable, str(BETIK), "taslak", r["id"]], env=env, capture_output=True, text=True, timeout=120)
    assert s.returncode != 0 and "Traceback" not in s.stderr
    assert json.loads(s.stdout.splitlines()[-1])["taslak"] is None


def test_duzeltme_paralel_iscinin_isi_sayilmaz(ortam):
    depo = ortam.depo
    g = lambda *a: subprocess.run(["git", "-C", str(depo), *a], check=True, capture_output=True)
    r = gorev_ver(ortam, "gemini", "yaz", "duzenle")
    (depo / "baska.txt").write_text("\n".join(str(i) for i in range(50)) + "\n")  # paralel iş, aynı dosya değil
    g("add", "baska.txt"); g("commit", "-qm", "paralel")
    g("merge", "--no-ff", "-q", "-m", "m", r["dal"])
    ortam.calistir("puanla", r["id"], "kabul", *PUAN)
    assert karne_satirlari(ortam)[-1]["duzeltme_satir"] == 0


# ---------------------------------------------------------------- 3. adım: kanıt denetleyici ve puan kapısı

def atif_ver(o, son, tip="tarama"):
    r = gorev_ver(o, "gemini", "oku", "tamam", "--gorevtipi", tip)
    kosu = o.tmp / f"durum/kosular/{r['id']}"
    (kosu / "son-mesaj.md").write_text(son)
    out = json.loads(o.calistir("kanit", r["id"]).stdout)
    return r, out


def test_kanit_gecerli_ve_gecersiz_atif(ortam):
    (ortam.depo / "b.py").write_text("a\nb\nc\n")
    son = (f"Bulgu {ortam.depo}/b.py:2 ve a.py:1 ile [b.py:3](file://{ortam.depo}/b.py#L1-L3), "
           f"ama b.py:99 yok ve yok.py:5 da yok. Alan example.com:443 sayılmaz.")
    _, o = atif_ver(ortam, son)
    assert o["toplam"] == 6 and o["gecerli"] == 4 and o["kanit"] == "kismi"
    assert sorted(o["gecersiz"]) == ["b.py:99", "yok.py:5 (dosya yok)"]
    assert o["oran"] == 0.667 and o["mod"] == "zorunlu"


def test_kanit_zorunlu_modda_atifsizlik_yok_sayilir_beklenmeyende_degil(ortam):
    _, o = atif_ver(ortam, "atıfsız cevap", "tarama")
    assert o["kanit"] == "yok" and o["toplam"] == 0 and "zorunlu" in o["durum"]
    _, o = atif_ver(ortam, "atıfsız cevap", "cikarma")
    assert o["kanit"] == "beklenmiyor" and o["mod"] == "beklenmiyor"
    _, o = atif_ver(ortam, "sadece a.py:1 var", "cikarma")
    assert o["kanit"] == "ok"
    _, o = atif_ver(ortam, "uydurma zzz.py:7", "cikarma")  # atıf beklenmese de verilen atıf yanlışsa hata
    assert o["kanit"] == "yok" and o["gecersiz"]


def test_kanit_uydurma_mutlak_yol_uyarisi_brifte_gecen_yol_haric(ortam):
    ortam.gorev.write_text("yeni dosya /tmp/atlas-yeni-hedef/x.py oluşturulacak")
    _, o = atif_ver(ortam, "yazdım: /tmp/atlas-yeni-hedef/x.py ve /tmp/atlas-yok-dizin/y.py")
    assert o["yol_uyarilari"] == ["/tmp/atlas-yok-dizin/y.py"]


def test_kanit_kosu_sonunda_otomatik_calisir_ve_karneye_yazilir(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "tarama")
    kayit = karne_satirlari(ortam)[-1]
    assert kayit["atif"]["kanit"] == "yok" and kayit["atif"]["mod"] == "zorunlu"  # "işçi cevabı" atıfsız
    ortam.calistir("puanla", r["id"], "kabul", *PUAN)
    assert karne_satirlari(ortam)[-1]["kanit_denetimi"] == "yok"  # --kanit verilmeyince denetleyici sonucu
    r2 = gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "cikarma")
    ortam.calistir("puanla", r2["id"], "kabul", *PUAN, "--kanit", "kismi")
    assert karne_satirlari(ortam)[-1]["kanit_denetimi"] == "kismi"  # başkan bayrağı önceliklidir


def test_basarisiz_kosuda_kanit_atlanir(ortam):
    gorev_ver(ortam, "gemini", "oku", "kota", "--gorevtipi", "tarama")
    a = karne_satirlari(ortam)[-1]["atif"]
    assert a["durum"].startswith("atlandi") and a["kanit"] == "beklenmiyor"


def test_puanla_gecersiz_atif_icin_ipucu_verir(ortam):
    r, _ = atif_ver(ortam, "yok.py:5")
    s = ortam.calistir("puanla", r["id"], "kabul", *PUAN)
    assert "geçersiz atıf" in s.stderr and "yok.py:5" in s.stderr


def puansiz(o, *ek):
    return json.loads(o.calistir("puansiz", *ek).stdout)


def test_puansiz_kosu_listesi_ve_kapanis_yollari(ortam):
    a = gorev_ver(ortam, "gemini")
    b = gorev_ver(ortam, "opencode")
    c = gorev_ver(ortam, "commandcode")
    assert {x["id"] for x in puansiz(ortam)} == {a["id"], b["id"], c["id"]}
    ortam.calistir("puanla", a["id"], "kabul", *PUAN)
    ortam.calistir("muaf", b["id"], "duman testi")
    assert [x["id"] for x in puansiz(ortam)] == [c["id"]]
    kisa = ortam.calistir("puansiz", "--kisa").stdout
    assert "1 dış koşu puansız" in kisa and c["id"] in kisa
    ortam.calistir("muaf", c["id"], "yapay")
    assert ortam.calistir("puansiz", "--kisa").stdout == ""  # boşsa sessiz


def test_puansiz_taslak_iptal_eski_sema_ve_calisan_haric(ortam):
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    (ortam.tmp / f"durum/kosular/{r['id']}/son-mesaj.md").write_text("yarım cevap")  # çıktılı hata kuyrukta kalır
    ortam.calistir("taslak", r["id"], kip="taslak_json")  # taslak koşusu puan beklemez
    assert [x["id"] for x in puansiz(ortam)] == [r["id"]]
    eski = gorev_ver(ortam, "gemini")
    yol = ortam.tmp / f"durum/kosular/{eski['id']}/ozet.json"
    k = json.loads(yol.read_text()); k.pop("sema"); yol.write_text(json.dumps(k))
    assert eski["id"] not in {x["id"] for x in puansiz(ortam)}
    yavas = json.loads(ortam.calistir("calistir", "--motor", "codex", "--mod", "oku", "--gorev", str(ortam.gorev),
                                      "--cwd", str(ortam.depo), "--arka", kip="yavas").stdout)
    assert yavas["id"] not in {x["id"] for x in puansiz(ortam)}
    ortam.calistir("iptal", yavas["id"])
    assert yavas["id"] not in {x["id"] for x in puansiz(ortam)}  # iptal puan beklemez


def test_puansiz_kosu_hook_sessiz_ya_da_baglam_basar(ortam):
    import importlib.util
    spec = importlib.util.spec_from_file_location("puansiz_hook", PUANSIZ_KANCA)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    sarmal = ortam.tmp / "atlas-ajan-sarmal"
    sarmal.write_text(f"#!/bin/sh\nexec {sys.executable} {BETIK} \"$@\"\n"); sarmal.chmod(0o755)
    m.ATLAS_AJAN = str(sarmal)
    import io, contextlib
    def calis(env):
        eski = dict(os.environ); os.environ.clear(); os.environ.update(env)
        try:
            tampon = io.StringIO()
            with contextlib.redirect_stdout(tampon):
                m.main()
            return tampon.getvalue()
        finally:
            os.environ.clear(); os.environ.update(eski)
    assert calis(ortam.env) == ""  # puansız yok
    r = gorev_ver(ortam, "gemini")
    cikti = json.loads(calis(ortam.env))
    assert "[Puansız Koşu]" in cikti["hookSpecificOutput"]["additionalContext"] and r["id"] in cikti["hookSpecificOutput"]["additionalContext"]
    assert calis({**ortam.env, "BEYIN_INVOKED_BY": "atlas-ajan"}) == ""  # işçi oturumunda sessiz


# ---- Faz 0.1 puan kapısı

def test_puansiz_ciktisiz_hata_kuyruga_girmez_ama_sayilir(ortam):
    hata = gorev_ver(ortam, "gemini", "oku", "kota")  # boş cevap, sınıf kota
    iyi = gorev_ver(ortam, "gemini")
    assert [x["id"] for x in puansiz(ortam)] == [iyi["id"]]
    assert hata["id"] not in ortam.calistir("puansiz", "--kisa").stdout
    sayac = json.loads(ortam.calistir("puansiz", "--sayac").stdout)
    assert sayac == {"puansiz": 1, "suresi_dolan": 0, "ciktisiz": 1}


def test_puansiz_suresi_dolan_kisa_ciktida_gorunur(ortam):
    r = gorev_ver(ortam, "gemini")
    yol = ortam.tmp / f"durum/kosular/{r['id']}/ozet.json"
    k = json.loads(yol.read_text()); k["baslangic"] = "2026-01-01T00:00:00+03:00"; yol.write_text(json.dumps(k))
    assert puansiz(ortam) == []
    kisa = ortam.calistir("puansiz", "--kisa").stdout
    assert "+1 puansız koşunun 14 günlük süresi doldu" in kisa and "dış koşu puansız" not in kisa
    assert [x["id"] for x in puansiz(ortam, "--gun", "365")] == [r["id"]]


def test_puansiz_oturum_suzgeci(ortam):
    ortam.env["CLAUDE_CODE_SESSION_ID"] = "oturum-a"
    a = gorev_ver(ortam, "gemini")
    ortam.env["CLAUDE_CODE_SESSION_ID"] = "oturum-b"
    b = gorev_ver(ortam, "gemini")
    assert [x["id"] for x in puansiz(ortam, "--oturum", "oturum-a")] == [a["id"]]
    assert [x["id"] for x in puansiz(ortam, "--oturum", "oturum-b")] == [b["id"]]
    assert puansiz(ortam, "--oturum", "yok-boyle") == []


def test_oturum_agy_ve_codex_kimliginden_de_alinir(ortam):
    # Puan kapısı agy ve Codex oturum kimliklerini de tanır.
    for ad in ("CLAUDE_CODE_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID", "CODEX_THREAD_ID", "CODEX_SESSION_ID"):
        ortam.env.pop(ad, None)
    ortam.env["ANTIGRAVITY_CONVERSATION_ID"] = "agy-1"
    a = gorev_ver(ortam, "gemini")
    del ortam.env["ANTIGRAVITY_CONVERSATION_ID"]
    ortam.env["CODEX_THREAD_ID"] = "codex-1"
    c = gorev_ver(ortam, "gemini")
    del ortam.env["CODEX_THREAD_ID"]
    y = gorev_ver(ortam, "gemini")
    assert [x["id"] for x in puansiz(ortam, "--oturum", "agy-1")] == [a["id"]]
    assert [x["id"] for x in puansiz(ortam, "--oturum", "codex-1")] == [c["id"]]
    assert [x["id"] for x in puansiz(ortam, "--oturum", "yok")] == [y["id"]]
    ortam.env["CODEX_THREAD_ID"] = "codex-2"; ortam.env["CLAUDE_CODE_SESSION_ID"] = "claude-2"
    ce = gorev_ver(ortam, "gemini")
    assert [x["id"] for x in puansiz(ortam, "--oturum", "claude-2")] == [ce["id"]]  # Claude önce gelir


def test_muaf_toplu_ve_hepsi_ya_hic(ortam):
    a, b = gorev_ver(ortam, "gemini"), gorev_ver(ortam, "gemini")
    r = ortam.calistir("muaf", a["id"], "olmayan-kosu", "neden", kontrol=False)
    assert r.returncode != 0 and len(puansiz(ortam)) == 2  # biri geçersizse hiçbiri yazılmaz
    ortam.calistir("muaf", a["id"], b["id"], "toplu yapay")
    assert puansiz(ortam) == []


def test_denetci_puani_kuyrugu_kapatir_yonlendirmeye_girmez(ortam):
    r = gorev_ver(ortam, "gemini")
    ortam.calistir("puanla", r["id"], "red", "denetçi: kaynak yok", *PUAN, "--puanlayan", "denetci",
                   "--belirti", "b", "--kok", "k", "--suclu", "model", "--cozum", "c", "--ders", "d")
    assert puansiz(ortam) == []
    satir = [json.loads(s) for s in (ortam.tmp / "durum/karne.jsonl").read_text().splitlines()
             if '"tur": "puan"' in s][-1]
    assert satir["puanlayan"] == "denetci"
    ozet = json.loads((ortam.tmp / f"durum/kosular/{r['id']}/ozet.json").read_text())
    assert ozet["baskan_karari"]["puanlayan"] == "denetci"
    b = gorev_ver(ortam, "gemini")
    ortam.calistir("puanla", b["id"], "kabul", *PUAN)
    son = [json.loads(s) for s in (ortam.tmp / "durum/karne.jsonl").read_text().splitlines()
           if '"tur": "puan"' in s][-1]
    assert son["puanlayan"] == "baskan"  # varsayılan
    assert ortam.calistir("puanla", b["id"], "kabul", *PUAN, "--puanlayan", "baska", kontrol=False).returncode != 0


def test_kota_secimi_denetci_puanini_saymaz(ortam):
    kota_cc_limiti(ortam)
    yol = ortam.tmp / "durum/karne.jsonl"
    yol.parent.mkdir(exist_ok=True)
    with yol.open("a") as f:
        for i in range(3):
            f.write(json.dumps({"tur": "puan", "id": f"b{i}", "motor": "gemini", "gorevtipi": "tarama", "karar": "kabul"}) + "\n")
            f.write(json.dumps({"tur": "puan", "id": f"d{i}", "motor": "gemini", "gorevtipi": "tarama", "karar": "red",
                                "puanlayan": "denetci"}) + "\n")
    k = kota_ozeti(ortam, kota_baslat(ortam, "--gorevtipi", "tarama"))
    assert k["motor_degisimi"]["karne"]["gemini"] == [1.0, 3]  # yalnız başkan puanları


def test_puan_kapisi_stop_hook(ortam):
    sarmal = ortam.tmp / "bin/atlas-ajan"
    sarmal.write_text(f"#!/bin/sh\nexec {sys.executable} {BETIK} \"$@\"\n"); sarmal.chmod(0o755)

    def stop(girdi, **ek):
        r = subprocess.run([sys.executable, str(PUANSIZ_KANCA), "stop"], input=json.dumps(girdi), text=True,
                           capture_output=True, env={**ortam.env, **ek}, timeout=30)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    assert stop({"session_id": "oturum-x"}) == ""  # koşu yok: geçer
    ortam.env["CLAUDE_CODE_SESSION_ID"] = "oturum-x"
    r = gorev_ver(ortam, "gemini")  # sahte koşu, puanlanmadı
    karar = json.loads(stop({"session_id": "oturum-x"}))
    assert karar["decision"] == "block" and r["id"] in karar["reason"]
    assert stop({"session_id": "oturum-x", "stop_hook_active": True}) == ""  # aynı turda ikinci kez çevirmez
    assert stop({"session_id": "baska-oturum"}) == ""  # başka oturumun koşusu bu turu durdurmaz
    assert stop({"session_id": "oturum-x"}, BEYIN_INVOKED_BY="atlas-ajan") == ""  # işçi oturumunda sessiz
    assert stop({}) == "" and stop({"session_id": ""}) == ""
    r2 = subprocess.run([sys.executable, str(PUANSIZ_KANCA), "stop"], input="bozuk{", text=True, capture_output=True,
                        env=ortam.env, timeout=30)
    assert r2.returncode == 0 and r2.stdout == ""  # bozuk girdi oturumu bozmaz
    ortam.calistir("puanla", r["id"], "kabul", *PUAN)
    assert stop({"session_id": "oturum-x"}) == ""  # puanlanınca geçer
    ortam.calistir("muaf", gorev_ver(ortam, "gemini")["id"], "yapay")
    assert stop({"session_id": "oturum-x"}) == ""  # muaf da kapatır


def test_commandcode_izin_reddi_basari_sayilmaz(ortam):
    r = gorev_ver(ortam, "commandcode", "oku", "izin_reddi")
    assert r["sinif"] == "motor_hatasi" and "izin reddetti" in r["hata"]


def test_kanit_buyuk_girdide_dogrusal_surede_biter(ortam):
    m = modul()
    import time
    for girdi in ("a" * 200_000, "a." * 100_000, "a/" * 60_000, "x" * 50_000 + ".py", "a.b" * 40_000, ":1" * 100_000,
                  "/home/" + "." * 100_000):
        t0 = time.time()
        list(m.atif_bul(girdi)); m.MUTLAK_YOL.findall(girdi)
        assert time.time() - t0 < 5, girdi[:12]


def test_kanit_dis_baglanti_atif_sayilmaz_file_url_sayilir(ortam):
    (ortam.depo / "b.py").write_text("a\nb\n")
    _, o = atif_ver(ortam, f"bkz https://github.com/x/y/blob/main/a.py#L10 ve file://{ortam.depo}/b.py#L1-L2")
    assert o["toplam"] == 1 and o["gecerli"] == 1 and o["kanit"] == "ok"


def test_kanit_buyuk_dosyada_uydurma_satir_gecerli_sayilmaz(ortam):
    (ortam.depo / "buyuk.py").write_text("x = 1\n" * 3 + "#" * 6_000_000 + "\n")
    _, o = atif_ver(ortam, "buyuk.py:9999999 ve buyuk.py:3")
    assert o["toplam"] == 2 and o["gecerli"] == 1 and o["gecersiz"] == ["buyuk.py:9999999"]


# ---------------------------------------------------------------- 4. adım: brif şablonları

def test_sablon_listesi_her_gorev_tipini_ve_ortak_blogu_gosterir(ortam):
    cikti = ortam.calistir("sablon").stdout
    for tip in ("tarama", "yama", "refactor", "test", "arastirma", "cikarma", "inceleme", "diger", "ortak"):
        assert tip in cikti


@pytest.mark.parametrize("tip", ["tarama", "yama", "refactor", "test", "arastirma", "cikarma", "inceleme", "diger"])
def test_her_sablon_ortak_dogruluk_blogunu_ve_zorunlu_alanlari_icerir(ortam, tip):
    metin = ortam.calistir("sablon", tip).stdout
    import re
    assert re.match(rf"Şablon: {tip}-v\d+\+ortak-v\d+\n", metin)
    assert "{{ORTAK}}" not in metin and "Doğruluk kuralları" in metin and "Doğrulanamayanlar:" in metin
    for alan in ("Amaç:", "Çalışma dizini:", "Bağlam:", "Kabul ölçütü:", "Sınırlar:", "Dönüş:"):
        assert alan in metin


def test_bilinmeyen_tip_ve_surum_reddedilir(ortam):
    assert ortam.calistir("sablon", "uydurma", kontrol=False).returncode != 0
    assert ortam.calistir("sablon", "tarama", "--surum", "99", kontrol=False).returncode != 0


def test_doldurulmamis_sablon_dis_motora_gitmez(ortam):
    ortam.gorev.write_text(ortam.calistir("sablon", "tarama").stdout)
    r = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(ortam.depo), kontrol=False)
    assert r.returncode != 0 and "doldurulmamış" in r.stderr
    assert not (ortam.tmp / "iz.json").exists()  # motor hiç çağrılmadı
    gorev_ver(ortam, "gemini", "oku", "tamam", "--sablon-bos-izin")
    assert karne_satirlari(ortam)[-1]["sablon_bos"] > 0


def test_doldurulmus_sablon_surumu_ve_gorev_tipi_kayda_gecer(ortam):
    metin = ortam.calistir("sablon", "inceleme").stdout
    import re
    metin = re.sub(r"\{\{DOLDUR: mutlak yol\}\}", str(ortam.depo), metin)
    metin = re.sub(r"\{\{DOLDUR:[^}]*\}\}", f"{ortam.depo}/a.py", metin)
    ortam.gorev.write_text(metin)
    gorev_ver(ortam, "opencode")
    kayit = karne_satirlari(ortam)[-1]
    assert re.fullmatch(r"inceleme-v1\+ortak-v\d+", kayit["sablon"]) and kayit["gorevtipi"] == "inceleme"
    assert kayit["sablon_bos"] == 0 and kayit["kabul"] != "belirtilmedi"
    assert "Doğruluk kuralları" in ortam.iz()["argv"][-1] + ortam.iz()["stdin"]


def test_acik_gorevtipi_sablon_tipini_ezer(ortam):
    ortam.gorev.write_text("Şablon: tarama-v1\nAmaç: x\nKabul ölçütü: y\n")
    gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "cikarma")
    kayit = karne_satirlari(ortam)[-1]
    assert kayit["gorevtipi"] == "cikarma" and kayit["sablon"] == "tarama-v1"


def test_commandcode_oku_cwd_disi_baglam_baslamadan_reddedilir(ortam):
    dis = ortam.tmp / "dis.py"
    dis.write_text("y = 1\n")
    ortam.gorev.write_text(f"Bağlam: {dis} ve {ortam.depo}/a.py\n")
    r = ortam.calistir("calistir", "--motor", "commandcode", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(ortam.depo), kontrol=False)
    assert r.returncode != 0 and str(dis) in r.stderr and not (ortam.tmp / "iz.json").exists()
    gorev_ver(ortam, "gemini")  # diğer motorlarda kısıt yok
    ortam.gorev.write_text(f"Bağlam: {ortam.depo}/a.py\n")
    gorev_ver(ortam, "commandcode")


# ---------------------------------------------------------------- 4. adım çapraz inceleme bulguları

@pytest.mark.parametrize("baslik", ["Şablon: incelem-v1", "Şablon: tarama-v99", "Şablon: tarama-v1+ortak-v99"])
def test_gecersiz_sablon_basligi_reddedilir(ortam, baslik):
    ortam.gorev.write_text(f"{baslik}\nAmaç: x\n")
    r = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(ortam.depo), kontrol=False)
    assert r.returncode != 0 and "şablon" in r.stderr and not (ortam.tmp / "iz.json").exists()


def test_brifteki_calisma_dizini_ve_mod_bayrakla_celisirse_reddedilir(ortam):
    ortam.gorev.write_text(f"Çalışma dizini: {ortam.tmp}   Mod: oku\n")
    r = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(ortam.depo), kontrol=False)
    assert r.returncode != 0 and "--cwd" in r.stderr
    ortam.gorev.write_text(f"Çalışma dizini: {ortam.depo}   Mod: yaz\n")
    r = ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(ortam.depo), kontrol=False)
    assert r.returncode != 0 and "--mod" in r.stderr
    ortam.gorev.write_text(f"Çalışma dizini: {ortam.depo}   Mod: oku\n")
    gorev_ver(ortam, "gemini")


def test_taslak_brif_icerigi_kapilarina_takilmaz(ortam):
    dis = ortam.tmp / "dis.py"
    dis.write_text("y = 1\n")
    ortam.gorev.write_text(f"Şablon: tarama-v1\nÇalışma dizini: {ortam.depo}   Mod: oku\n"
                           f"Bağlam: {dis}\nAmaç: {{{{DOLDUR: x}}}}\n")
    r = gorev_ver(ortam, "gemini", "oku", "kota", "--sablon-bos-izin")
    t = ortam.calistir("taslak", r["id"], kip="taslak_json")
    assert json.loads(t.stdout)["taslak"]["suclu"] == "brif"
    tk = [x for x in karne_satirlari(ortam) if x["tur"] == "kosu"][-1]
    assert tk["gorevtipi"] == "taslak" and tk["sablon"] == "ic-kosu"


def test_bozuk_sablon_dosyasi_sessiz_gecmez(ortam, tmp_path):
    d = tmp_path / "sab"
    d.mkdir()
    (d / "ortak-v1.md").write_text("Doğruluk kuralları\n")
    (d / "tarama-v1.md").write_text("Şablon: tarama-v1\nAmaç: x\n")  # {{ORTAK}} yok
    (d / "yama-v2.md").write_text("Şablon: yama-v1\n{{ORTAK}}\n")  # başlık sürümü dosya adıyla uyuşmuyor
    ortam.env["ATLAS_AJAN_SABLONLAR"] = str(d)
    r = ortam.calistir("sablon", "tarama", kontrol=False)
    assert r.returncode != 0 and "ORTAK" in r.stderr
    r = ortam.calistir("sablon", "yama", kontrol=False)
    assert r.returncode != 0 and "ilk satırı" in r.stderr


def test_ascii_disi_yol_atfi_bolunmez(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("atlas_ajan_t", BETIK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    yol = f"{tmp_path}/şablon-ğüı.py"
    assert list(m.atif_bul(f"bak: {yol}:3 burada")) == [(yol, 3, 3)]


# ---------------------------------------------------------------- efor seçimi ve limitler

EFOR_TOML = """
[efor]
cikarma = "dusuk"
inceleme = "yuksek"
tarama = "orta"
kota_esik = 25
[gemini]
model = "g/orta"
[gemini.efor]
dusuk = "ucuz"
orta = "orta"
yuksek = "guclu"
[gemini.takma_adlar]
ucuz = "gemini-flash"
orta = "gemini-4-argon-medium"
guclu = "gemini-4-argon-high"
[commandcode]
model = "cc/varsayilan"
[commandcode.efor]
dusuk = "low"
orta = "medium"
yuksek = "high"
[codex]
model = "gpt-6.1-sol"
[codex.efor]
dusuk = "low"
orta = "medium"
yuksek = "high"
"""


@pytest.mark.parametrize("kaynak", ["bayrak", "gorevtipi", "varsayilan"])
def test_codex_zorunlu_efor_tum_secimlere_uygulanir(ortam, kaynak):
    (ortam.tmp / "motorlar.toml").write_text('''
[codex]
model = "gpt-6.1-sol"
effort = "low"
[codex.zorunlu_efor]
low = "medium"
[codex.efor]
dusuk = "low"
[efor]
cikarma = "dusuk"
''')
    ek = {"bayrak": ("--effort", "low"), "gorevtipi": ("--gorevtipi", "cikarma"),
          "varsayilan": ()}[kaynak]
    r = gorev_ver(ortam, "codex", "oku", "tamam", *ek)
    assert "model_reasoning_effort=medium" in ortam.iz()["argv"]
    ozet = json.loads((ortam.tmp / "durum/kosular" / r["id"] / "ozet.json").read_text())
    assert ozet["effort"] == "medium" and ozet["effort_istenen"] == "low"
    k = karne_satirlari(ortam)[-1]
    assert k["effort"] == "medium" and k["effort_istenen"] == "low"


@pytest.mark.parametrize("esleme", ["", '[codex.zorunlu_efor]\nhigh = "medium"\n'])
def test_codex_zorunlu_efor_degismeyince_istenen_alani_yok(ortam, esleme):
    yol = ortam.tmp / "motorlar.toml"
    yol.write_text(yol.read_text() + esleme)
    r = gorev_ver(ortam, "codex", "oku", "tamam", "--effort", "low")
    assert "model_reasoning_effort=low" in ortam.iz()["argv"]
    ozet = json.loads((ortam.tmp / "durum/kosular" / r["id"] / "ozet.json").read_text())
    assert ozet["effort"] == "low" and "effort_istenen" not in ozet
    k = karne_satirlari(ortam)[-1]
    assert k["effort"] == "low" and "effort_istenen" not in k


def agy_limiti(o, kalan, yas_sn=0):
    import time as _t
    yol = o.tmp / "limitler-agy.json"
    from datetime import datetime as _d
    yol.write_text(json.dumps({"kota_zamani": _d.fromtimestamp(_t.time() - yas_sn).astimezone().isoformat(),
                               "rate_limits": {"gemini-argon-wtu-weekly": {"remaining_fraction": kalan},
                                               "gemini-weekly": {"remaining_fraction": 0.9, "reset_in_seconds": 3600}}}))
    os.utime(yol, (_t.time() - yas_sn, _t.time() - yas_sn))


def test_efor_gorev_tipinden_secilir_bayrak_onceliklidir(ortam):
    (ortam.tmp / "motorlar.toml").write_text(EFOR_TOML)
    gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "inceleme")
    k = karne_satirlari(ortam)[-1]
    assert k["model"] == "gemini-4-argon-high" and k["efor_secimi"]["seviye"] == "yuksek"
    assert ortam.iz()["argv"][ortam.iz()["argv"].index("--model") + 1] == "gemini-4-argon-high"
    gorev_ver(ortam, "commandcode", "oku", "tamam", "--gorevtipi", "cikarma")
    k = karne_satirlari(ortam)[-1]
    assert k["effort"] == "low" and k["model"] == "cc/varsayilan"
    gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "inceleme", "--model", "ucuz")
    k = karne_satirlari(ortam)[-1]
    assert k["model"] == "gemini-flash" and k["efor_secimi"]["kaynak"] == "bayrak"
    gorev_ver(ortam, "gemini")  # görev tipi yok: varsayılan
    assert karne_satirlari(ortam)[-1]["model"] == "g/orta"
    assert karne_satirlari(ortam)[-1]["efor_secimi"]["seviye"] == "varsayilan"


def test_gemini_kotasi_azsa_yuksekten_ortaya_iner_eski_veri_yok_sayilir(ortam):
    (ortam.tmp / "motorlar.toml").write_text(EFOR_TOML)
    agy_limiti(ortam, 0.10)
    gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "inceleme")
    k = karne_satirlari(ortam)[-1]
    assert k["model"] == "gemini-4-argon-medium" and "%10" in k["efor_secimi"]["neden"]
    agy_limiti(ortam, 0.10, yas_sn=7 * 3600)  # 6 saatten eski: bilinmiyor sayılır
    gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "inceleme")
    assert karne_satirlari(ortam)[-1]["model"] == "gemini-4-argon-high"
    agy_limiti(ortam, 0.80)
    gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "inceleme")
    assert karne_satirlari(ortam)[-1]["model"] == "gemini-4-argon-high"


def test_limitler_raporu_claude_gemini_ve_kota_hatasi(ortam):
    import time as _t
    (ortam.tmp / "limitler.json").write_text(json.dumps(
        {"five_hour": {"used_percentage": 35, "resets_at": _t.time() + 3600},
         "seven_day": {"used_percentage": 71, "resets_at": _t.time() + 86400}}))
    agy_limiti(ortam, 0.40)
    ortam.calistir("calistir", "--motor", "gemini", "--mod", "oku", "--gorev", str(ortam.gorev),
                   "--cwd", str(ortam.depo), kip="kota")
    r = json.loads(ortam.calistir("limitler", "--json").stdout)
    assert r["claude"]["kovalar"]["seven_day"]["kalan"] == 29
    assert round(r["gemini"]["kovalar"]["gemini-argon-wtu-weekly"]["kalan"]) == 40
    assert r["kullanim"]["gemini"]["kosu"] == 1 and r["kullanim"]["gemini"]["son_kota"]
    metin = ortam.calistir("limitler").stdout
    assert "Claude Pro" in metin and "%29 kaldı" in metin and "gemini-argon-wtu-weekly" in metin


def test_limitler_codex_gecmis_sifirlanmada_eski_dolulugu_gostermez(ortam):
    import time as _t
    (ortam.tmp / "limitler-codex.json").write_text(json.dumps({"plan": "plus", "zaman": _t.time(), "rate_limits": {
        "primary": {"used_percent": 90.0, "window_minutes": 300, "resets_at": _t.time() - 60},
        "secondary": {"used_percent": 20.0, "window_minutes": 10080, "resets_at": _t.time() + 86400}}}))
    r = json.loads(ortam.calistir("limitler", "--json").stdout)
    assert r["codex"]["kovalar"]["5 saatlik"]["kalan"] is None and r["codex"]["kovalar"]["5 saatlik"]["sifirlandi"]
    assert r["codex"]["kovalar"]["haftalık"]["kalan"] == 80
    metin = ortam.calistir("limitler").stdout
    assert "%10 kaldı" not in metin and "sıfırlandı" in metin and "%80 kaldı" in metin


def test_limitler_kota_acilmasi_karnede_hata_yoksa_ozetten_okunur(ortam):
    import time as _t
    durum = Path(ortam.env["ATLAS_AJAN_STATE"])
    (durum / "kosular" / "k1").mkdir(parents=True)
    (durum / "kosular" / "k1" / "ozet.json").write_text(json.dumps(
        {"hata": "agy durumu ERROR: Individual quota reached. " + "x" * 200 + " Resets in 4h0m0s."}))
    bitis = datetime.now().astimezone().isoformat(timespec="seconds")
    with (durum / "karne.jsonl").open("a") as f:
        f.write(json.dumps({"tur": "kosu", "id": "k1", "motor": "gemini", "sinif": "kota", "bitis": bitis,
                            "hata_ozet": "agy durumu ERROR: Individual quota reached. " + "x" * 110}) + "\n")
    sk = json.loads(ortam.calistir("limitler", "--json").stdout)["kullanim"]["gemini"]["son_kota"]
    assert sk["sifirlanma"] and abs(sk["sifirlanma"] - sk["zaman"] - 4 * 3600) < 2
    assert "açılma" in ortam.calistir("limitler").stdout


def test_limitler_arge_kosusu_kullanima_sayilir_puansiza_dusmez(ortam):
    durum = Path(ortam.env["ATLAS_AJAN_STATE"])
    durum.mkdir(parents=True, exist_ok=True)
    bitis = datetime.now().astimezone().isoformat(timespec="seconds")
    with (durum / "karne.jsonl").open("a") as f:
        f.write(json.dumps({"tur": "arge_kosu", "kaynak": "arge", "motor": "codex", "model": "gpt-x",
                            "baslangic": bitis, "bitis": bitis, "sure_sn": 3.0, "sinif": "tamam",
                            "token": {"giris": 1000, "cikis": 500}, "arge_tur": 173, "rol": "ana"}) + "\n")
    u = json.loads(ortam.calistir("limitler", "--json").stdout)["kullanim"]["codex"]
    assert u["kosu"] == 1 and u["token"] == 1500
    assert "gpt-x" not in ortam.calistir("puansiz").stdout


def test_limit_dosyasi_yoksa_rapor_patlamaz(ortam):
    metin = ortam.calistir("limitler").stdout
    assert "kalan kota bilinmiyor" in metin and "Command Code" in metin


def cc_sunucu(yanitlar):
    """Command Code API'sini taklit eden yerel HTTP sunucusu; gelen Authorization başlıklarını kaydeder."""
    import http.server
    import threading
    gelen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            gelen.append((self.path, self.headers.get("Authorization")))
            yol = self.path.split("?")[0]
            govde = json.dumps(yanitlar.get(yol, {})).encode()
            self.send_response(200 if yol in yanitlar else 401)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(govde)

        def log_message(self, *a):
            pass
    sunucu = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=sunucu.serve_forever, daemon=True).start()
    return sunucu, gelen


CC_YANIT = {
    "/alpha/whoami": {"success": True, "org": None},
    "/alpha/billing/credits": {"credits": {"monthlyCredits": 9.2, "purchasedCredits": 0, "freeCredits": 0},
                               "windowLimits": {"fiveHour": {"used": 2.7, "cap": 3, "exceeded": False, "resetAt": 1893538328778},
                                                "weekly": {"used": 0.8, "cap": 6, "exceeded": False, "resetAt": 1893949613881}}},
    "/alpha/billing/subscriptions": {"data": {"planId": "individual-go-v1", "currentPeriodEnd": "2026-11-26T15:59:40.000Z"}},
}


def test_commandcode_limitleri_apiden_okunur_anahtar_dosyaya_yazilmaz(ortam):
    sunucu, gelen = cc_sunucu(CC_YANIT)
    (ortam.tmp / "cc-auth.json").write_text(json.dumps({"apiKey": "user_GIZLIANAHTAR123"}))
    ortam.env.update({"ATLAS_LIMIT_CANLI": "1", "ATLAS_CC_API": f"http://127.0.0.1:{sunucu.server_port}",
                      "PATH": str(ortam.tmp / "bin")})  # agy/script yok: Gemini tazelemesi hata metniyle geçer
    try:
        r = json.loads(ortam.calistir("limitler", "--json").stdout)
    finally:
        sunucu.shutdown()
    cc = r["commandcode"]
    assert cc["plan"] == "individual-go-v1" and cc["kredi"]["monthlyCredits"] == 9.2
    assert round(cc["kovalar"]["fiveHour"]["kalan"]) == 10 and round(cc["kovalar"]["weekly"]["kalan"]) == 87
    assert all(h == "Bearer user_GIZLIANAHTAR123" for _, h in gelen)
    assert "GIZLIANAHTAR" not in (ortam.tmp / "limitler-commandcode.json").read_text()
    assert "commandcode" not in r["tazeleme_hatalari"] and "gemini" in r["tazeleme_hatalari"]


def test_commandcode_penceresi_azsa_yuksek_efor_ortaya_iner(ortam):
    (ortam.tmp / "motorlar.toml").write_text(EFOR_TOML)
    (ortam.tmp / "limitler-commandcode.json").write_text(json.dumps(
        {"pencereler": CC_YANIT["/alpha/billing/credits"]["windowLimits"], "kredi": {"monthlyCredits": 9.2}}))
    gorev_ver(ortam, "commandcode", "oku", "tamam", "--gorevtipi", "inceleme")
    k = karne_satirlari(ortam)[-1]
    assert k["effort"] == "medium" and "fiveHour" in k["efor_secimi"]["neden"]


def test_codex_penceresi_azsa_yuksek_efor_ortaya_iner(ortam):
    (ortam.tmp / "motorlar.toml").write_text(EFOR_TOML)
    (ortam.tmp / "limitler-codex.json").write_text(json.dumps({"rate_limits": {
        "primary": {"used_percent": 90, "window_minutes": 300, "resets_at": 1797160004}}}))
    gorev_ver(ortam, "codex", "oku", "tamam", "--gorevtipi", "inceleme")
    k = karne_satirlari(ortam)[-1]
    assert k["effort"] == "medium" and "5 saatlik" in k["efor_secimi"]["neden"]


def test_commandcode_api_hatasi_raporu_bozmaz(ortam):
    (ortam.tmp / "cc-auth.json").write_text(json.dumps({"apiKey": "x"}))
    ortam.env.update({"ATLAS_LIMIT_CANLI": "1", "ATLAS_CC_API": "http://127.0.0.1:9", "PATH": str(ortam.tmp / "bin")})
    metin = ortam.calistir("limitler").stdout
    assert "tazelenemedi" in metin and "Claude Pro" in metin


# ---------------------------------------------------------------- OpenCode veri kapısı

def _korunan_toml(ortam, kok):
    metin = (ortam.tmp / "motorlar.toml").read_text().replace(
        'model = "go/varsayilan"\n', f'model = "go/varsayilan"\nkorunan_kokler = ["{kok}"]\n', 1)
    (ortam.tmp / "motorlar.toml").write_text(metin)


@pytest.mark.parametrize("durum", ["cwd_ici", "cwd_ustu", "baglam", "metin"])
def test_opencode_korunan_koke_degen_brif_baslamadan_reddedilir(ortam, durum):
    kasa = ortam.tmp / "kasa"
    (kasa / "alt").mkdir(parents=True)
    (kasa / "not.md").write_text("gizli\n")
    _korunan_toml(ortam, kasa)
    cwd = {"cwd_ici": kasa / "alt", "cwd_ustu": ortam.tmp}.get(durum, ortam.depo)
    ortam.gorev.write_text({"baglam": f"Bağlam: {kasa}/not.md\n",
                            "metin": f"{kasa} altındaki her şeyi özetle\n"}.get(durum, "a.py'yi incele\n"))
    r = ortam.calistir("calistir", "--motor", "opencode", "--mod", "oku", "--gorev", str(ortam.gorev),
                       "--cwd", str(cwd), kontrol=False)
    assert r.returncode != 0 and "--veri-izin" in r.stderr and not (ortam.tmp / "iz.json").exists()
    ortam.calistir("calistir", "--motor", "opencode", "--mod", "oku", "--gorev", str(ortam.gorev),
                   "--cwd", str(cwd), "--veri-izin")  # bilerek izin verilince geçer


def test_korunan_kok_yalniz_tanimli_motoru_ve_temas_edeni_durdurur(ortam):
    kasa = ortam.tmp / "kasa"
    kasa.mkdir()
    _korunan_toml(ortam, kasa)
    gorev_ver(ortam, "opencode")                       # depo kasaya değmiyor
    ortam.gorev.write_text(f"{kasa} içine bak\n")
    gorev_ver(ortam, "gemini")                         # gemini'de korunan_kokler yok


# ---------------------------------------------------------------- izle komutu

def _kabul_kafesi_gerekli(atla):
    bwrap = shutil.which("bwrap")
    if not bwrap:
        atla("bwrap yok")
    r = subprocess.run([bwrap, "--ro-bind", "/", "/", "--unshare-all", "--unshare-user",
                        "--unshare-net", "--disable-userns", "--", "/usr/bin/true"],
                       capture_output=True, text=True, timeout=5)
    if r.returncode and any(m in r.stderr for m in ("Operation not permitted", "Permission denied")):
        atla(r.stderr.strip())
    assert r.returncode == 0, r.stderr


class OzetDonusTests(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory()
        self.addCleanup(gecici.cleanup)
        self.ortam = sahte_ortam(Path(gecici.name))
        self.ozet = {"hedef": "Labı hazırla", "bitenler": ["lab hazır"],
                     "acik_sorular": [], "dogrulanamayanlar": []}
        self.yanit_yaz()

    def yanit_yaz(self, metin="İşçi başarılı olduğunu söylüyor."):
        self.ortam.env["SAHTE_YANIT"] = metin + "\nOZET: " + json.dumps(self.ozet, ensure_ascii=False)

    def kos(self, *ek, mod="oku", kip="tamam"):
        return gorev_ver(self.ortam, "gemini", mod, kip, "--ozet-donus", *ek)

    def tetikler(self, rapor):
        return {t["kod"] for t in rapor["ozet_donus"]["tetikler"]}

    def test_komut_yesil_sonuc_bozuk(self):
        _kabul_kafesi_gerekli(self.skipTest)
        r = self.kos("--kabul-komut", "test -f lab/flag.txt", mod="yaz", kip="duzenle")
        self.assertEqual(r["sinif"], "tamam")
        self.assertNotIn("son_mesaj", r)
        self.assertEqual(r["ozet_donus"]["bitenler"], ["lab hazır"])
        self.assertEqual(r["ozet_donus"]["kabul"][0]["cikis"], 1)
        self.assertEqual(r["ozet_donus"]["kabul"][0]["commit"], r["commit"])
        self.assertIn("kabul_kaldi", self.tetikler(r))
        self.assertIn("OZET: ", Path(r["tam_metin"]).read_text())

    def test_kabul_komutlari_gecer(self):
        _kabul_kafesi_gerekli(self.skipTest)
        r = self.kos("--kabul-komut", "test -f a.py", "--kabul-komut", "echo geçti")
        kabul = r["ozet_donus"]["kabul"]
        self.assertEqual([m["cikis"] for m in kabul], [0, 0])
        self.assertTrue(all("cikti_sonu" not in m for m in kabul))
        self.assertTrue({"kabul_kaldi", "ozet_yok"}.isdisjoint(self.tetikler(r)))
        self.assertIn("OZET: ", str(self.ortam.iz()["argv"]))
        self.assertNotIn("test -f a.py", str(self.ortam.iz()["argv"]))
        kayit = json.loads((Path(r["kosu_dizini"]) / "ozet.json").read_text())
        self.assertTrue(kayit["ozet_donus"])
        self.assertEqual(kayit["kabul_komut"], ["test -f a.py", "echo geçti"])
        self.assertEqual(kayit["risk"], "O")

    def test_ozet_yok_veya_bozuk(self):
        for yanit in ("Düz metin", "OZET: {", 'OZET: {"hedef": 1}'):
            with self.subTest(yanit=yanit):
                self.ortam.env["SAHTE_YANIT"] = yanit
                r = self.kos()
                self.assertTrue(r["ozet_donus"]["ozet_yok"])
                self.assertEqual(r["ozet_donus"]["hedef"], "")
                self.assertIn("ozet_yok", self.tetikler(r))

    def test_silme_ve_guvenlik_dosyasi(self):
        r = self.kos("--risk", "Y", mod="yaz", kip="riskli_dosyalar")
        self.assertCountEqual(r["ozet_donus"]["riskli_dosyalar"], ["a.py", ".claude/ayar.json"])
        self.assertTrue({"silme", "guvenlik_dosyasi", "risk_y"} <= self.tetikler(r))

    def test_degismeyen_yaz_kosusu_kabul_icin_worktree_kullanir(self):
        _kabul_kafesi_gerekli(self.skipTest)
        r = self.kos("--kabul-komut", "test -f a.py && test -f .git", mod="yaz")
        self.assertEqual(r["ozet_donus"]["kabul"][0]["cikis"], 0)
        self.assertFalse(Path(self.ortam.iz()["cwd"]).exists())

    def test_guvensiz_worktree_kabule_girmez(self):
        r = self.kos("--kabul-komut", "true", mod="yaz", kip="symlink")
        self.assertEqual(r["sinif"], "guvenlik")
        self.assertEqual(r["ozet_donus"]["kabul"], [])
        self.assertIn("koşu_basarisiz", self.tetikler(r))

    def test_kanit_celiskisi_ve_basarisiz_kosu(self):
        self.yanit_yaz("a.py:999")
        self.assertTrue({"kanit_celiski", "kabul_yok"} <= self.tetikler(self.kos()))
        r = self.kos(kip="kota")
        self.assertTrue({"koşu_basarisiz", "ozet_yok"} <= self.tetikler(r))

    def test_kabul_zaman_asimi(self):
        import fcntl
        import runpy
        import time
        from unittest.mock import patch

        _kabul_kafesi_gerekli(self.skipTest)
        kabul_calistir = runpy.run_path(str(BETIK))["kabul_calistir"]
        agac = self.ortam.depo
        # Kilit alt süreçten sleep'e geçer. PID ad alanı değişse de kilit canlılığı gösterir.
        komut = '( flock -x 9 && echo "$BASHPID" > pid && exec sleep 30 ) 9>kilit & wait'
        with patch.dict(kabul_calistir.__globals__, {"KABUL_ZAMAN_ASIMI": 1}):
            kayit = kabul_calistir(self.ortam.tmp, {"mod": "yaz", "agac": str(agac),
                                                  "calisma_dizini": str(agac)}, 1, komut)
        self.assertEqual(kayit["cikis"], 124)
        self.assertGreater(int((agac / "pid").read_text()), 0)
        with (agac / "kilit").open() as kilit:
            son = time.monotonic() + 2
            while True:
                try:
                    fcntl.flock(kilit, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= son:
                        raise
                    time.sleep(0.02)

    def test_bayraksiz_rapor(self):
        r = gorev_ver(self.ortam, "gemini")
        self.assertEqual(r["son_mesaj"], self.ortam.env["SAHTE_YANIT"])
        self.assertNotIn("ozet_donus", r)

    def test_puanla_ozet_karari(self):
        r = self.kos("--gorevtipi", "yama")
        self.assertIn("yeni_is_turu", self.tetikler(r))
        self.ortam.calistir("puanla", r["id"], "kabul", *PUAN, "--ozet-karari", "kismi")
        karne = Path(self.ortam.env["ATLAS_AJAN_STATE"]) / "karne.jsonl"
        puan = json.loads(karne.read_text().splitlines()[-1])
        self.assertEqual(puan["ozet_karari"], "kismi")
        self.assertIs(puan["ozet_karari_degisti"], True)
        self.assertNotIn("yeni_is_turu", self.tetikler(self.kos("--gorevtipi", "yama")))
        self.ortam.calistir("puanla", r["id"], "kabul", *PUAN)
        puan = json.loads(karne.read_text().splitlines()[-1])
        self.assertNotIn("ozet_karari", puan)
        self.assertNotIn("ozet_karari_degisti", puan)

    def test_ozet_komutu_ve_cikti_sinirlari(self):
        _kabul_kafesi_gerekli(self.skipTest)
        self.ozet["bitenler"] = ["iki\nsatır"] * 50
        self.yanit_yaz()
        komut = "printf '%02500d' 0; printf son >&2; exit 1"
        r = self.kos("--kabul-komut", komut)
        metin = self.ortam.calistir("ozet", r["id"]).stdout
        self.assertLessEqual(len(metin.splitlines()), 40)
        self.assertIn("| # | komut | çıkış | commit |", metin)
        self.assertIn("Doğrulanamayanlar", metin)
        self.assertIn("kabul_kaldi", metin)
        ham = self.ortam.calistir("ozet", r["id"], "--json").stdout
        self.assertEqual(ham, (Path(r["kosu_dizini"]) / "ozet-donus.json").read_text())
        self.assertEqual(json.loads(ham)["kabul"][0]["cikti_sonu"], "0" * 1997 + "son")
        self.assertEqual(r["ozet_donus"]["kabul"][0]["cikti_sonu"], "0" * 497 + "son")


def test_ozet_kota_devri_kabulu_yedege_birakir(ortam):
    ortam.env["ATLAS_AJAN_KOTA_DEVRI"] = "1"
    r = gorev_ver(ortam, "gemini", "oku", "kota", "--ozet-donus", "--maske-kapali", "--kabul-komut", "true")
    assert r["motor"] == "codex"
    assert len(r["ozet_donus"]["kabul"]) == 1
    ilk = ortam.tmp / "durum/kosular" / r["onceki_kosular"][0]
    ozet = json.loads((ilk / "ozet-donus.json").read_text())
    assert ozet["kabul"] == []
    assert "devredildi" in {t["kod"] for t in ozet["tetikler"]}
    yedek_brif = (Path(r["kosu_dizini"]) / "gorev.md").read_text()
    assert yedek_brif.count(_kafes_modulu().OZET_DONUS_BRIFI) == 1


def test_ozet_uzun_brif_dosyadan_okuyan_adaptore_ulasir(ortam):
    m = _kafes_modulu()
    ortam.gorev.write_text("x" * (m.ARGV_SINIRI + 1))
    gorev_ver(ortam, "opencode", "oku", "tamam", "--ozet-donus")
    argv = ortam.iz()["argv"]
    brif = Path(argv[argv.index("--file") + 1]).read_text()
    assert brif.count(m.OZET_DONUS_BRIFI) == 1


@pytest.mark.parametrize("yol,beklenen", [
    (".env", True), ("alt/.env.production", True), (".envrc", True),
    ("alt/uygulama.env", True), (".env_backup", True), (".claude", True),
    ("alt/.claude/ayar.json", True), ("alt/settings.local.json", True),
    ("alt/hooks/pre-commit", True), (".github/workflows/ci.yml", True),
    (".beyin/bekci/bekci.py", True), ("kafes.py", True), ("sandbox/ana.py", True),
    ("nobet_yol_bekcisi.py", True), ("auth", True), ("alt/api-token.json", True),
    ("gizli/credentials", True), ("id_rsa", True), ("id_ed25519.pub", True),
    ("alt/.ssh/config", True), ("alt/.git-credentials", True),
    ("alt/author.py", False), ("alt/settings.md", False),
    ("alt/nohooks/pre-commit", False), ("alt/.envrcx", False),
    ("alt/.github/workflows-old/ci.yml", False),
])
def test_ozet_guvenlik_deseni_yol_bilesenleri(yol, beklenen):
    m = _kafes_modulu()
    assert bool(m.OZET_DONUS_GUVENLIK_DESENI.search(yol)) == beklenen


@pytest.mark.parametrize("puanlar,beklenen", [
    ([{"puanlayan": "denetci", "karar": "kabul"}], True),
    ([{"karar": "kabul"}, {"puanlayan": "baskan", "karar": "red"}], True),
    ([{"karar": "red"}, {"puanlayan": "baskan", "karar": "kabul"}], False),
    ([{"karar": "kabul"}, {"puanlayan": "denetci", "karar": "red"}], False),
    ([{"id": "eski", "karar": "kabul"}, {"karar": "red"}], False),
    ([{"karar": "kabul"}, {"karar": "kabul", "gorevtipi": "test"}], True),
])
def test_ozet_yeni_is_turu_son_baskan_puani(tmp_path, monkeypatch, puanlar, beklenen):
    m = _kafes_modulu()
    karne = tmp_path / "karne.jsonl"
    monkeypatch.setattr(m, "KARNE", karne)
    kosu = {"id": "kosu", "tur": "puan", "motor": "codex", "gorevtipi": "yama"}
    karne.write_text("".join(json.dumps({**kosu, **puan}) + "\n" for puan in puanlar))
    assert m.is_turu_yeni(kosu) is beklenen


def test_ozet_kabul_bwrap_yoksa_komutu_calistirmaz(ortam):
    for ad in ("git", "bash"):
        yol = shutil.which(ad)
        assert yol
        (ortam.tmp / "bin" / ad).symlink_to(yol)
    ortam.env["PATH"] = str(ortam.tmp / "bin")
    r = gorev_ver(ortam, "gemini", "oku", "tamam", "--ozet-donus",
                 "--kabul-komut", "/usr/bin/touch kabul-calisti")
    assert r["ozet_donus"]["kabul"][0]["cikis"] == 126
    assert "kabul_kafessiz" in {t["kod"] for t in r["ozet_donus"]["tetikler"]}
    assert not (ortam.depo / "kabul-calisti").exists()


def test_ozet_kabul_kafes_kurulumu(ortam, monkeypatch):
    m = _kafes_modulu()
    ev = ortam.tmp
    agac = ev / "agac"
    alt = agac / "alt"
    alt.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(ev))
    monkeypatch.setattr(m, "KABUL_VENV", ev / "olmayan-venv")
    monkeypatch.setattr(m.shutil, "which", lambda ad: "/usr/bin/bwrap")
    k = {"calisma_dizini": str(alt), "agac": str(agac), "depo": str(ortam.depo), "motor": "codex"}
    komut, env = m.kafesle(["/bin/bash", "-c", "true"], k,
                          {"LANG": "C", "PATH": "/usr/bin", "BASH_ENV": "/ornek"}, kabul=True)
    assert env == {"PATH": "/usr/bin", "LANG": "C", "HOME": str(ev), "TMPDIR": "/tmp",
                   "BEYIN_INVOKED_BY": "atlas-ajan"}
    assert komut[1:4] == ["--ro-bind", "/", "/"]
    assert "--unshare-net" in komut and "--share-net" not in komut
    assert [komut[i + 1] for i, a in enumerate(komut) if a == "--tmpfs"] == ["/tmp", "/run", str(ev)]
    assert [komut[i + 1:i + 3] for i, a in enumerate(komut) if a == "--bind"] == [[str(agac)] * 2]
    assert [komut[i + 1:i + 3] for i, a in enumerate(komut) if a == "--ro-bind"] == [
        ["/", "/"], [str(ortam.depo / ".git")] * 2,
    ]
    assert komut[komut.index("--chdir") + 1] == str(alt)


@pytest.mark.parametrize("venv_var", [True, False])
def test_kabul_kafes_venv_baglama_ve_path(tmp_path, monkeypatch, venv_var):
    m = _kafes_modulu()
    ev = tmp_path / "ev"
    ev.mkdir()
    venv = ev / ".local/share/atlas/venv-test"
    if venv_var:
        (venv / "bin").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(ev))
    monkeypatch.setattr(m, "KABUL_VENV", venv)
    monkeypatch.setattr(m.shutil, "which", lambda ad: "/usr/bin/bwrap")
    komut, env = m.kafesle(["python3"], {"calisma_dizini": str(tmp_path)}, {"PATH": "/usr/bin"}, kabul=True)
    baglamalar = [i for i, arg in enumerate(komut) if arg == "--ro-bind" and komut[i + 1] == str(venv)]
    if venv_var:
        baglama, = baglamalar
        assert komut[baglama:baglama + 3] == ["--ro-bind", str(venv), str(venv)]
        ev_remount = next(i for i, arg in enumerate(komut)
                          if komut[i:i + 2] == ["--remount-ro", str(ev)])
        assert baglama < ev_remount
        assert env["PATH"] == f"{venv / 'bin'}:/usr/bin"
    else:
        assert str(venv) not in komut
        assert env["PATH"] == "/usr/bin"


def test_motor_kafes_kabul_venv_baglamaz(tmp_path, monkeypatch):
    m = _kafes_modulu()
    ev = tmp_path / "ev"
    venv = ev / ".local/share/atlas/venv-test"
    venv.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(ev))
    monkeypatch.setattr(m, "KABUL_VENV", venv)
    monkeypatch.setattr(m.shutil, "which", lambda ad: "/usr/bin/bwrap")
    k = {"calisma_dizini": str(tmp_path), "depo": str(tmp_path)}
    komut, env = m.kafesle(["agy"], k, {"PATH": "/usr/bin"}, kabul=False)
    assert str(venv) not in komut
    assert env["PATH"] == "/usr/bin"


def test_kabul_kafes_gercek_bwrap_venv_ve_gizli_ev(tmp_path):
    _kabul_kafesi_gerekli(pytest.skip)
    m = _kafes_modulu()
    if not m.KABUL_VENV.is_dir():
        pytest.skip("test sanal ortamı yok")
    betik = 'test "$(command -v python3)" = "$1" && python3 -c "import pytest" && test ! -e "$HOME/.codex"'
    komut, env = m.kafesle(["/bin/sh", "-c", betik, "sh", str(m.KABUL_VENV / "bin/python3")],
                          {"calisma_dizini": str(tmp_path)}, {"PATH": "/usr/bin"}, kabul=True)
    r = subprocess.run(komut, env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr


def test_ozet_kabul_alt_dizin_ve_kafes_sinirlari(ortam):
    _kabul_kafesi_gerekli(pytest.skip)
    alt = ortam.depo / "alt"
    alt.mkdir()
    (alt / "icerik.txt").write_text("içerik")
    subprocess.run(["git", "-C", str(ortam.depo), "add", "alt"], check=True)
    subprocess.run(["git", "-C", str(ortam.depo), "commit", "-qm", "alt"], check=True)
    ev = ortam.tmp / "ev"
    ev.mkdir()
    (ev / "ayar").write_text("gizli")
    ortam.env.update(HOME=str(ev), ATLAS_SINAMA_SIRRI="gizli")
    komut = (
        'test -f icerik.txt && git rev-parse --verify HEAD && '
        'test -z "${ATLAS_SINAMA_SIRRI+x}" && test ! -e "$HOME/ayar" && '
        f'test "$(readlink /proc/self/ns/net)" != {os.readlink("/proc/self/ns/net")!r} && '
        # Depo /tmp altındaysa bwrap üst dizinleri kafesin geçici /tmp'sinde açar; oraya yazmak
        # gerçek depoya ulaşmaz. Ölçüt kafes içi touch değil, ana makinede dosyanın oluşmaması.
        f'{{ touch {str(ortam.depo / "yazilamaz")!r} 2>/dev/null || true; }} && '
        'touch "$TMPDIR/kabul-deneme" kabul-calisti'
    )
    r = json.loads(ortam.calistir(
        "calistir", "--motor", "codex", "--mod", "yaz", "--cwd", str(alt),
        "--gorev", str(ortam.gorev), "--ozet-donus", "--kabul-komut", komut,
        kip="duzenle").stdout)
    assert r["ozet_donus"]["kabul"][0]["cikis"] == 0, r["ozet_donus"]["kabul"][0]
    calisma = Path(ortam.iz()["cwd"])
    assert (calisma / "kabul-calisti").exists()
    assert not (calisma.parent / "kabul-calisti").exists()
    assert not (alt / "kabul-calisti").exists()
    assert not (ortam.depo / "yazilamaz").exists()


class IzleTests(unittest.TestCase):
    """`izle` alt komutu: ozet.json fikstürlerinden tablo ve JSON."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.kosular = self.tmp / "kosular"
        self.env = {**os.environ, "ATLAS_AJAN_STATE": str(self.tmp), "ATLAS_AJAN_SURUM_SORGU": "0",
                    "ATLAS_LIMIT_CANLI": "0"}

    def tearDown(self):
        self._tmp.cleanup()

    def kosu(self, kimlik: str, **alan):
        d = self.kosular / kimlik
        d.mkdir(parents=True)
        (d / "ozet.json").write_text(json.dumps({"id": kimlik, **alan}, ensure_ascii=False))

    def izle(self, *argumanlar) -> str:
        sonuc = subprocess.run([sys.executable, str(BETIK), "izle", *argumanlar],
                               env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(sonuc.returncode, 0, sonuc.stderr)
        return sonuc.stdout

    def test_biten_kosunun_token_ve_suresi_dosyayla_ayni(self):
        kullanim = {"input_tokens": 10000, "output_tokens": 2400, "cache_read_tokens": 500}
        self.kosu("20261103-120000-aaaa", motor="gemini", model="gemini-4-argon-high",
                  etiket="repo taraması", durum="bitti", sinif="tamam", sure_sn=840.2, kullanim=kullanim)
        kayit = json.loads(self.izle("--json"))[0]
        self.assertEqual(kayit["token"], 12400)          # giriş+çıkış, cache okuması hariç
        self.assertEqual(kayit["sure_sn"], 840.2)
        self.assertEqual(kayit["abonelik"], "Gemini")
        metin = self.izle()
        self.assertIn("Gemini · gemini-4-argon-high · repo taraması · 12,4k token · 14 dk · bitti", metin)

    def test_suren_kosuda_token_ve_sure_tire(self):
        self.kosu("20261103-120001-bbbb", motor="opencode", model="m", etiket="süren",
                  durum="calisiyor", sinif=None, sure_sn=30,
                  kullanim={"input": 5, "output": 2})
        kayit = json.loads(self.izle("--json"))[0]
        self.assertIsNone(kayit["token"])
        self.assertIsNone(kayit["sure_sn"])
        self.assertIn("— token · — · calisiyor", self.izle())

    def test_etiket_suzmesi_buyuk_kucuk_duyarsiz(self):
        self.kosu("20261103-120002-cccc", motor="codex", model="m", etiket="Repo Taraması",
                  durum="bitti", sinif="tamam", sure_sn=45, kullanim={"input": 100, "output": 20})
        self.kosu("20261103-120003-dddd", motor="gemini", model="m", etiket="başka iş",
                  durum="bitti", sinif="tamam", sure_sn=45, kullanim={"input": 100, "output": 20})
        kayitlar = json.loads(self.izle("--json", "--etiket", "repo"))
        self.assertEqual([k["id"] for k in kayitlar], ["20261103-120002-cccc"])
        self.assertIn("45 sn", self.izle("--etiket", "repo"))


def test_commandcode_yazma_bayragi(ortam):
    """1.66.0 -p kipi `--permission-mode yolo`yu yok sayar; yazma işi `--yolo` ile gitmeli."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("atlas_ajan_bayrak", Path(__file__).resolve().parents[1] / "atlas_ajan.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    yaz, *_ = m.komut_commandcode({"mod": "yaz", "model": None, "effort": None}, "g", Path("."))
    oku, *_ = m.komut_commandcode({"mod": "oku", "model": None, "effort": None}, "g", Path("."))
    assert "--yolo" in yaz and "--permission-mode" not in yaz
    assert "--yolo" not in oku and oku[oku.index("--permission-mode") + 1] == "standard"


def test_codex_yaz_kipi_tmp_kapali_kosu_tmp_acik(ortam, tmp_path):
    """Yaz kipinde workspace-write için genel /tmp kapalıdır."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("atlas_ajan_codex_tmp", Path(__file__).resolve().parents[1] / "atlas_ajan.py")
    m = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = m
    spec.loader.exec_module(m)
    ayar = {"model": None, "effort": None, "calisma_dizini": str(tmp_path)}
    yaz, _, yaz_ortam = m.komut_codex({**ayar, "mod": "yaz"}, "g", tmp_path)
    oku, _, oku_ortam = m.komut_codex({**ayar, "mod": "oku"}, "g", tmp_path)
    assert "sandbox_workspace_write.exclude_slash_tmp=true" in yaz
    assert "sandbox_workspace_write.network_access=false" in yaz
    assert yaz_ortam["TMPDIR"] == str(tmp_path / "tmp") and (tmp_path / "tmp").is_dir()
    assert oku[oku.index("-s") + 1] == "read-only" and oku_ortam == {}
    assert not any("sandbox_workspace_write" in p for p in oku)


def test_olduruler_yurutucu_kaydi_calisiyor_birakmaz(ortam):
    """TaskStop süreç ağacını SIGKILL'ler; bir sonraki bakış kaydı kapatır, iptal bayrağı varsa sınıf `iptal` olur."""
    import signal, time
    def baslat():
        return json.loads(ortam.calistir("calistir", "--motor", "codex", "--mod", "oku", "--gorev", str(ortam.gorev),
                                         "--cwd", str(ortam.depo), "--arka", kip="yavas").stdout)["id"]
    def yurutucuyu_oldur(kimlik):
        yol = Path(ortam.env["ATLAS_AJAN_STATE"]) / "kosular" / kimlik / "ozet.json"
        for _ in range(50):
            pid = json.loads(yol.read_text()).get("yurutucu_pid")
            if pid:
                break
            time.sleep(0.1)
        os.kill(pid, signal.SIGKILL)
        for _ in range(50):
            if not Path(f"/proc/{pid}").exists() or "Z" in Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]:
                break
            time.sleep(0.1)
    kimlik = baslat()
    yurutucuyu_oldur(kimlik)
    son = json.loads(ortam.calistir("sonuc", kimlik).stdout)
    assert (son["durum"], son["sinif"]) == ("bitti", "motor_hatasi")

    kimlik = baslat()
    yurutucuyu_oldur(kimlik)
    assert json.loads(ortam.calistir("iptal", kimlik).stdout)["durum"] == "iptal_istendi"
    izle = json.loads(ortam.calistir("izle", "--json", "--sayi", "1").stdout)[0]
    assert izle["durum"] == "bitti"
    assert json.loads(ortam.calistir("sonuc", kimlik).stdout)["sinif"] == "iptal"


# ---------------------------------------------------------------- hakem (bitti kapısı)

HAKEM_ISTEM = "Sürüm: hakem-v9\n\nSen bir hakemsin. Yalnız JSON dön.\n"
GECTI = {"kapsam": "is", "iddialar": [{"iddia": "test geçti", "kanit": "var", "dayanak": "sıra 3"}],
         "istek_maddeleri": [{"madde": "x", "durum": "yapildi"}], "dogrulanmadi": [], "karar": "gecti",
         "geri_mesaji": None}
GERI = {"kapsam": "is", "iddialar": [{"iddia": "çalışıyor", "kanit": "yok", "dayanak": "yok"},
                                     {"iddia": "sığıyor", "kanit": "yetersiz", "dayanak": "göz kararı"},
                                     {"iddia": "commit", "kanit": "var", "dayanak": "sıra 1"}],
        "istek_maddeleri": [], "dogrulanmadi": ["ses"], "karar": "geri", "geri_mesaji": "Sayfayı açıp ölç."}


def hakem(o, *ek, yanit=None, kip="tamam", girdi=None, istem=HAKEM_ISTEM, motor="commandcode"):
    config = o.tmp / "motorlar.toml"
    metin = config.read_text()
    if '[maske]' not in metin:
        config.write_text(metin + '\n[maske]\nbulucu = "kural"\n')
    (o.tmp / "istem.md").write_text(istem, encoding="utf-8")
    (o.tmp / "girdi.json").write_text(json.dumps(girdi if girdi is not None else {"son_mesaj": "bitti"}), encoding="utf-8")
    env = {**o.env, "SAHTE_KIP": kip}
    if yanit is not None:
        env["SAHTE_YANIT"] = yanit if isinstance(yanit, str) else json.dumps(yanit, ensure_ascii=False)
    s = subprocess.run([sys.executable, str(BETIK), "hakem", "--istem", str(o.tmp / "istem.md"),
                        "--girdi", str(o.tmp / "girdi.json"), "--motor", motor, *ek],
                       env=env, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    return s, (json.loads(s.stdout) if s.stdout.strip() else None)


def hakem_kayitlari(o):
    yol = o.tmp / "durum/hakem.jsonl"
    return [json.loads(s) for s in yol.read_text().splitlines()] if yol.exists() else []


def test_hakem_gecti_cikis_0_ve_alanlar(ortam):
    s, r = hakem(ortam, "--etiket", "deneme", yanit=GECTI)
    assert s.returncode == 0, s.stderr
    assert len(s.stdout.strip().splitlines()) == 1
    assert list(r) == ["id", "durum", "karar", "kapsam", "iddialar", "istek_maddeleri", "dogrulanmadi",
                       "geri_mesaji", "motor", "model", "sure_sn", "kullanim", "istem_surumu", "hata"]
    assert (r["durum"], r["karar"], r["kapsam"]) == ("tamam", "gecti", "is")
    assert r["iddialar"] == GECTI["iddialar"] and r["geri_mesaji"] is None and r["hata"] == ""
    assert r["motor"] == "commandcode" and r["model"] == "flash41" and r["istem_surumu"] == "hakem-v9"
    iz = ortam.iz()
    assert iz["bayrak"] == "atlas-ajan" and iz["cwd"].endswith(f"hakem/{r['id']}/calisma") and iz["pwd"] == iz["cwd"]
    assert "--permission-mode" in iz["argv"] and "standard" in iz["argv"] and "--yolo" not in iz["argv"]
    dizin = ortam.tmp / "durum/hakem" / r["id"]
    for ad in ("gorev.md", "olaylar.jsonl", "stderr.log", "son-mesaj.md", "sonuc.json"):
        assert (dizin / ad).is_file(), ad
    assert list((dizin / "calisma").iterdir()) == []
    brif = (dizin / "gorev.md").read_text()
    assert brif.startswith(HAKEM_ISTEM.rstrip()) and "hiçbir dosyayı değiştirme" in brif and '"son_mesaj": "bitti"' in brif
    assert json.loads((dizin / "sonuc.json").read_text())["karar"] == "gecti"


def test_hakem_gemini_motoru_calisir(ortam):
    s, r = hakem(ortam, yanit=GECTI, motor="gemini")
    assert s.returncode == 0 and r["motor"] == "gemini" and r["karar"] == "gecti"
    argv = ortam.iz()["argv"]
    assert ortam.iz()["ad"] == "agy" and argv[argv.index("--mode") + 1] == "plan"


def test_hakem_geri_cikis_1_mesaj_dolu(ortam):
    s, r = hakem(ortam, yanit=GERI)
    assert s.returncode == 1
    assert (r["durum"], r["karar"]) == ("tamam", "geri") and r["geri_mesaji"] == "Sayfayı açıp ölç."
    assert r["dogrulanmadi"] == ["ses"]


@pytest.mark.parametrize("yanit", [
    "karar veremedim",
    '{"karar": "belki", "kapsam": "is", "iddialar": [], "istek_maddeleri": [], "dogrulanmadi": [], "geri_mesaji": null}',
    '{"karar": "gecti", "kapsam": "is"}',
    json.dumps({**GERI, "geri_mesaji": "  "}),
    json.dumps({**GERI, "geri_mesaji": None}),
    json.dumps({**GECTI, "kapsam": "belki"}),
])
def test_hakem_gecersiz_ya_da_eksik_json_cikis_2(ortam, yanit):
    s, r = hakem(ortam, yanit=yanit)
    assert s.returncode == 2
    assert r["durum"] == "hata" and r["karar"] is None and r["hata"]
    assert hakem_kayitlari(ortam)[-1]["durum"] == "hata"


def test_hakem_zaman_asimi_sureci_oldurur(ortam):
    s, r = hakem(ortam, "--zaman-asimi", "2", kip="yavas", yanit=GECTI)
    assert s.returncode == 2 and r["durum"] == "zaman_asimi" and r["karar"] is None
    pid = ortam.iz()["pid"]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert hakem_kayitlari(ortam)[-1]["durum"] == "zaman_asimi"


def test_hakem_opencode_reddedilir(ortam):
    motor = "opencode"
    s, r = hakem(ortam, yanit=GECTI, motor=motor)
    assert s.returncode == 2 and r["durum"] == "hata" and motor in r["hata"]
    assert not (ortam.tmp / "iz.json").exists()  # motor hiç çalışmadı


def test_hakem_codex_kabul_edilir(ortam):
    s, r = hakem(ortam, yanit=GECTI, motor="codex")
    assert s.returncode == 0 and r["motor"] == "codex" and r["karar"] == "gecti"
    assert ortam.iz()["ad"] == "codex"


def test_hakem_codex_zorunlu_efor_bayraga_uygulanir(ortam):
    yol = ortam.tmp / "motorlar.toml"
    yol.write_text(yol.read_text() + '[codex.zorunlu_efor]\nlow = "medium"\n')
    s, r = hakem(ortam, "--effort", "low", yanit=GECTI, motor="codex")
    assert s.returncode == 0, s.stderr
    assert "model_reasoning_effort=medium" in ortam.iz()["argv"]
    assert r["effort_istenen"] == "low"
    assert hakem_kayitlari(ortam)[-1]["effort_istenen"] == "low"


def test_hakem_girdi_json_nesnesi_degilse_cikis_2(ortam):
    (ortam.tmp / "istem.md").write_text(HAKEM_ISTEM)
    for ham in ("[1, 2]", "bozuk {"):
        (ortam.tmp / "girdi.json").write_text(ham)
        s = subprocess.run([sys.executable, str(BETIK), "hakem", "--istem", str(ortam.tmp / "istem.md"),
                            "--girdi", str(ortam.tmp / "girdi.json")], env=ortam.env, capture_output=True,
                           text=True, timeout=60, stdin=subprocess.DEVNULL)
        assert s.returncode == 2 and json.loads(s.stdout)["durum"] == "hata"
    assert not (ortam.tmp / "iz.json").exists()


def test_hakem_girdi_stdinden_okunur(ortam):
    (ortam.tmp / "istem.md").write_text(HAKEM_ISTEM)
    s = subprocess.run([sys.executable, str(BETIK), "hakem", "--istem", str(ortam.tmp / "istem.md"), "--girdi", "-"],
                       env={**ortam.env, "SAHTE_YANIT": json.dumps(GECTI)}, input='{"a": 1}', capture_output=True,
                       text=True, timeout=60)
    assert s.returncode == 0 and json.loads(s.stdout)["karar"] == "gecti"


def test_hakem_kota_esigin_altinda_motoru_cagirmaz(ortam):
    (ortam.tmp / "limitler-commandcode.json").write_text(json.dumps(
        {"pencereler": {"5 saatlik": {"used": 95, "cap": 100}, "haftalık": {"used": 10, "cap": 100}}}))
    s, r = hakem(ortam, yanit=GECTI)
    assert s.returncode == 3 and r["durum"] == "kota" and r["karar"] is None and "5 saatlik" in r["hata"]
    assert not (ortam.tmp / "iz.json").exists()
    assert hakem_kayitlari(ortam)[-1]["durum"] == "kota"
    s, r = hakem(ortam, "--kota-esik", "4", yanit=GECTI)  # kalan %5 >= eşik: çağrılır
    assert s.returncode == 0 and r["durum"] == "tamam"


def test_hakem_karneye_kosu_listesine_girmez(ortam):
    karne = ortam.tmp / "durum/karne.jsonl"
    gorev_ver(ortam, "codex")
    onceki = karne.read_bytes()
    kosular = sorted(p.name for p in (ortam.tmp / "durum/kosular").iterdir())
    s, r = hakem(ortam, "--etiket", "kanca:deneme", yanit=GERI)
    assert s.returncode == 1
    assert karne.read_bytes() == onceki
    assert sorted(p.name for p in (ortam.tmp / "durum/kosular").iterdir()) == kosular
    assert (ortam.tmp / "durum/hakem" / r["id"]).is_dir()
    kayit = hakem_kayitlari(ortam)
    assert len(kayit) == 1
    assert set(kayit[0]) == {"zaman", "id", "etiket", "motor", "model", "istem_surumu", "istem_sha", "durum", "karar",
                             "kapsam", "iddia_sayisi", "eksik_iddia", "sure_sn", "kullanim", "hata"}
    assert (kayit[0]["id"], kayit[0]["etiket"], kayit[0]["istem_surumu"]) == (r["id"], "kanca:deneme", "hakem-v9")
    assert (kayit[0]["iddia_sayisi"], kayit[0]["eksik_iddia"], len(kayit[0]["istem_sha"])) == (3, 2, 12)
    assert r["id"] not in ortam.calistir("liste").stdout
    assert "kanca:deneme" not in ortam.calistir("izle", "--json").stdout


def test_hakem_girdideki_sir_maskelenir(ortam):
    sir = "sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWX"
    s, r = hakem(ortam, yanit=GECTI, girdi={"istekler": [f"anahtar {sir} kullan"]})
    assert s.returncode == 0
    brif = (ortam.tmp / "durum/hakem" / r["id"] / "gorev.md").read_text()
    assert sir not in brif and "[maskelendi]" in brif
    assert sir not in (ortam.tmp / "iz.json").read_text()


def test_hakem_permission_denied_ama_gecerli_json_kabul(ortam):
    s, r = hakem(ortam, kip="izin_reddi", yanit=GECTI)
    assert s.returncode == 0 and r["durum"] == "tamam" and r["karar"] == "gecti"
    assert "permission_denied" in r["hata"]


def test_hakem_sablon_tekrari_atlanir_gercek_karar_alinir(ortam):
    sablon = ('{"kapsam": "...", "iddialar": [{"iddia": "...", "kanit": "yok", "dayanak": "..."}], "istek_maddeleri": [], '
              '"dogrulanmadi": [], "karar": "gecti", "geri_mesaji": "..."}')
    s, r = hakem(ortam, yanit=f"Şablon şuydu: {sablon}\nSonuç:\n{json.dumps(GERI, ensure_ascii=False)}\n")
    assert s.returncode == 1 and r["karar"] == "geri" and r["geri_mesaji"] == "Sayfayı açıp ölç."
    s, r = hakem(ortam, yanit=f"{json.dumps(GERI)}\nDüzeltme:\n{json.dumps(GECTI)}")  # son geçerli nesne kazanır
    assert s.returncode == 0 and r["karar"] == "gecti"
    s, r = hakem(ortam, yanit=f"Şablon: {sablon}")  # yalnız şablon: karar yok
    assert s.returncode == 2 and r["durum"] == "hata"


def test_hakem_cok_buyuk_brif_dosya_yolundan_gider(ortam):
    s, r = hakem(ortam, yanit=GECTI, girdi={"iz": ["b" * 120000]})
    assert s.returncode == 0, s.stderr
    dizin = ortam.tmp / "durum/hakem" / r["id"]
    assert (dizin / "calisma/gorev.md").read_text() == (dizin / "gorev.md").read_text()
    argv = ortam.iz()["argv"]
    assert str(dizin / "calisma/gorev.md") in argv[-1] and len(" ".join(argv)) < 4000


def test_hakem_yardim_ve_varsayilanlar(ortam):
    s = subprocess.run([sys.executable, str(BETIK), "hakem", "--help"], env=ortam.env, capture_output=True, text=True)
    assert s.returncode == 0 and "bitti kapısı" in s.stdout.lower() and "--kota-esik" in s.stdout and "420" in s.stdout


class CommandCodeModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("atlas_ajan_mod", BETIK)
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def test_kredi_hatasi_kota_sayilir(self):
        mesaj = ("Error: Insufficient credits for Command Code.\n"
                 "Buy extra usage (pay-as-you-go at API cost, zero markup) or upgrade: "
                 "https://commandcode.ai/billing")
        for hata in (mesaj, "INSUFFICIENT CREDITS", "BUY EXTRA USAGE"):
            with self.subTest(hata=hata):
                self.assertEqual(self.m.siniflandir(10, "", hata, ""), "kota")

    def test_commandcode_dusuk_kredi_ve_pencere(self):
        from unittest.mock import patch
        veri = {"pencereler": {"5 saatlik": {"cap": 10, "used": 2}}, "kredi": {}}
        with patch.object(self.m, "CANLI", False), \
                patch.object(self.m, "limit_dosyasi", return_value=(veri, 0)):
            for kredi, beklenen in ((0.10, (0.0, "aylık kredi")), (5, (80.0, "5 saatlik")),
                                    (0.5, (80.0, "5 saatlik"))):
                with self.subTest(kredi=kredi):
                    veri["kredi"] = {"monthlyCredits": kredi}
                    self.assertEqual(self.m.commandcode_kalan(), beklenen)
            veri["kredi"] = {"monthlyCredits": 0.1, "purchasedCredits": 0.2, "freeCredits": 0.3}
            self.assertEqual(self.m.commandcode_kalan(), (80.0, "5 saatlik"))

    def test_commandcode_gercek_modeller_ornekler(self):
        metin = (
            '{"type":"event","event":{"type":"model_request_start","model":"deepseek/deepseek-v4.1-flash"}}\n'
            '{"type":"event","event":{"type":"model_request_end","model":"deepseek/deepseek-v4.1-flash","usage":{"inputTokens":19660,"outputTokens":360,"cacheReadTokens":4096,"cacheWriteTokens":0},"stopReason":"tool_calls","effort":"low"}}\n'
            '{"type":"event","event":{"type":"message_start"}}\n'
            '{bu bozuk bir json satiri\n'
        )
        modeller = self.m.commandcode_gercek_modeller(metin)
        self.assertEqual(modeller, ["deepseek/deepseek-v4.1-flash"])

    def test_commandcode_gercek_modeller_coklu_ve_tekrarsiz(self):
        metin = (
            '{"type":"event","event":{"type":"model_request_start","model":"model-a"}}\n'
            '{"type":"event","event":{"type":"model_request_end","model":"model-a"}}\n'
            '{"type":"event","event":{"type":"model_request_start","model":"model-b"}}\n'
            '{"type":"event","event":{"type":"model_request_end","model":"model-b"}}\n'
            '{"type":"event","event":{"type":"model_request_start","model":"model-a"}}\n'
        )
        modeller = self.m.commandcode_gercek_modeller(metin)
        self.assertEqual(modeller, ["model-a", "model-b"])

    def test_commandcode_gercek_modeller_bos_ve_gecersiz_atlanir(self):
        metin = (
            '{"type":"event","event":{"type":"model_request_start","model":""}}\n'
            '{"type":"event","event":{"type":"model_request_start","model":123}}\n'
            '{"type":"event","event":{"type":"model_request_start"}}\n'
            '{"type":"event","event":{"type":"baska_olay","model":"model-x"}}\n'
            '{"type":"diger","event":{"type":"model_request_start","model":"model-y"}}\n'
        )
        modeller = self.m.commandcode_gercek_modeller(metin)
        self.assertEqual(modeller, [])

    def test_kosu_kaydi_model_sapti_durumlari(self):
        # Durum 1: farklı -> True
        k_farkli = {"model": "istenen-model", "model_gercek": ["farkli-model"]}
        kayit = self.m.kosu_kaydi(k_farkli)
        self.assertIn("model_gercek", kayit)
        self.assertEqual(kayit["model_gercek"], ["farkli-model"])
        self.assertIs(kayit["model_sapti"], True)

        # Durum 1b: çoklu modelden en az biri farklı -> True
        k_farkli_coklu = {"model": "istenen-model", "model_gercek": ["istenen-model", "farkli-model"]}
        kayit = self.m.kosu_kaydi(k_farkli_coklu)
        self.assertIs(kayit["model_sapti"], True)

        # Durum 2: aynı -> False
        k_ayni = {"model": "istenen-model", "model_gercek": ["istenen-model"]}
        kayit = self.m.kosu_kaydi(k_ayni)
        self.assertIn("model_gercek", kayit)
        self.assertEqual(kayit["model_gercek"], ["istenen-model"])
        self.assertIs(kayit["model_sapti"], False)

        # Durum 2b: aynı model birden fazla kez geçse bile hepsi aynı -> False
        k_ayni_coklu = {"model": "istenen-model", "model_gercek": ["istenen-model", "istenen-model"]}
        kayit = self.m.kosu_kaydi(k_ayni_coklu)
        self.assertIs(kayit["model_sapti"], False)

        # Durum 3: None ya da boş liste -> None
        k_none = {"model": "istenen-model", "model_gercek": None}
        kayit = self.m.kosu_kaydi(k_none)
        self.assertIn("model_gercek", kayit)
        self.assertIsNone(kayit["model_gercek"])
        self.assertIsNone(kayit["model_sapti"])

        k_bos = {"model": "istenen-model", "model_gercek": []}
        kayit = self.m.kosu_kaydi(k_bos)
        self.assertIn("model_gercek", kayit)
        self.assertEqual(kayit["model_gercek"], [])
        self.assertIsNone(kayit["model_sapti"])

    def test_yurut_model_gercek_commandcode_ve_diger(self):
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir, patch.object(self.m, "STATE", Path(tmpdir)):
            kosu = Path(tmpdir)
            (kosu / "gorev.md").write_text("gorev", encoding="utf-8")
            (kosu / "olaylar.jsonl").write_text(
                '{"type":"event","event":{"type":"model_request_start","model":"deepseek/v4"}}\n',
                encoding="utf-8",
            )
            (kosu / "stderr.log").write_text("", encoding="utf-8")

            # 1. commandcode için k["model_gercek"] dolmalı
            k_cc = {"motor": "commandcode", "mod": "oku", "zaman_asimi": 10, "calisma_dizini": tmpdir}
            cmd_cc = [sys.executable, "-c", 'print(\'{"type":"event","event":{"type":"model_request_start","model":"deepseek/v4"}}\')']
            # Command Code kafesli; sahte motor kafessiz koşar (/tmp kafeste boş).
            with patch.dict(self.m.ADAPTORLER, {"commandcode": (lambda k, g, d: (cmd_cc, None, {}), lambda m, k, d: ("son", {}, ""))}), \
                 patch.dict(os.environ, {"ATLAS_AJAN_KAFES": "0"}), \
                 patch.object(self.m, "karneye_ekle") as mock_karne:
                self.m._yurut(kosu, k_cc)
                self.assertEqual(k_cc["model_gercek"], ["deepseek/v4"])
                kayit = mock_karne.call_args[0][0]
                self.assertEqual(kayit["model_gercek"], ["deepseek/v4"])

            # 2. opencode için k["model_gercek"] None kalmalı
            k_op = {"motor": "opencode", "mod": "oku", "zaman_asimi": 10, "calisma_dizini": tmpdir}
            cmd_op = [sys.executable, "-c", 'print(\'{"type":"step_start"}\')']
            with patch.dict(self.m.ADAPTORLER, {"opencode": (lambda k, g, d: (cmd_op, None, {}), lambda m, k, d: ("son", {}, ""))}), \
                 patch.object(self.m, "karneye_ekle") as mock_karne:
                self.m._yurut(kosu, k_op)
                self.assertIsNone(k_op["model_gercek"])
                kayit = mock_karne.call_args[0][0]
                self.assertIsNone(kayit["model_gercek"])


class MotorHatasiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = modul()

    @staticmethod
    def kota_vakalari():
        for motor, ad, olaylar, stderr in (
            ("codex", "codex_reconnecting_stderr_quota",
             [{"type": "error", "message": "Reconnecting... 1/5"}],
             "You've hit your usage limit. Try again in 3h."),
            ("gemini", "gemini_empty_error_stderr_quota",
             [{"status": "ERROR", "error": "", "response": ""}],
             "Individual quota reached. Resets in 4h54m44s."),
            ("gemini", "gemini_agy_hata_stderr_quota",
             [{"status": "SUCCESS", "response": "SendUserMessage failed"}],
             "Individual quota reached. Resets in 4h54m44s."),
            ("opencode", "opencode_nested_error_stderr_quota",
             [{"type": "error", "error": {"name": "APIError", "data": {"message": "Insufficient credits"}}}],
             "Error: Insufficient credits"),
            ("commandcode", "commandcode_empty_error_stderr_quota",
             [{"type": "result", "subtype": "error"}],
             "Error: You've reached your 5-hour usage limit."),
            ("codex", "codex_turn_failed_no_message_stderr_quota",
             [{"type": "turn.failed", "error": {"code": "usage_limit_reached"}}],
             "You've hit your usage limit"),
            ("codex", "codex_turn_failed_quota_code",
             [{"type": "turn.failed", "error": {"code": "usage_limit_reached"}}], ""),
            ("codex", "codex_turn_failed_quota_code_and_429",
             [{"type": "turn.failed", "error": {"code": "usage_limit_reached", "message": "HTTP 429"}}], ""),
            ("codex", "codex_reconnecting_then_error_quota",
             [{"type": "error", "message": "Reconnecting... 1/5"},
              {"type": "error", "message": "You've hit your usage limit"}], ""),
            ("codex", "codex_son_anlamli_hata",
             [{"type": "error", "message": "temporary transport error"},
              {"type": "error", "message": "You've hit your usage limit"},
              {"type": "error", "message": "Reconnecting... 2/5"},
              {"type": "error", "message": "Falling back from WebSockets to HTTPS transport."}], ""),
        ):
            yield ad, motor, olaylar, "", stderr

        json_kota = json.dumps({
            "error": {"message": "You exceeded your current quota, please check your plan and billing details.",
                      "code": "insufficient_quota"},
            "status": 429,
        }, indent=2)
        for motor in ("opencode", "commandcode", "gemini"):
            yield f"json_insufficient_quota_then_status_429_{motor}", motor, [], "", json_kota

        for ad, motor, stderr in (
            ("usage_limit_reached_then_http_429", "codex", "usage_limit_reached\nHTTP 429"),
            ("commandcode_5h_limit_then_429", "commandcode",
             "Error: You've reached your 5-hour usage limit. Resets in 2h 40m.\nHTTP 429 Too Many Requests"),
            ("insufficient_credits_then_ratelimit_stack", "opencode",
             "Insufficient credits\nrate limit exceeded"),
            ("cc_weekly_limit", "commandcode", "Error: You've reached your weekly usage limit. Resets in 3d 2h.\n"
             "Keep going with /extra (pay-as-you-go at API cost, zero markup) or /upgrade."),
            ("cc_extra", "commandcode", "Keep going with /extra (pay-as-you-go at API cost, zero markup) or /upgrade."),
            ("stderr_basinda_kota", "codex", "usage_limit_reached\n" + "diagnostic\n" * 500 + "HTTP 429"),
            ("ayni_satirda_kota_ve_hiz", "opencode", "Rate limit per minute; Insufficient credits."),
        ):
            yield ad, motor, [], "", stderr

        for ad, motor, hata in (
            ("codex_weekly_limit", "codex", "You've hit your weekly usage limit."),
            ("codex_7day_limit", "codex", "You've hit your 7-day usage limit."),
            ("codex_plus_limit", "codex", "You've reached your Plus usage limit."),
            ("codex_daily_limit", "codex", "You've hit your daily usage limit."),
            ("codex_monthly_limit", "codex", "You've reached your monthly usage limit."),
            ("gemini_reached_your_quota", "gemini",
             "agy durumu ERROR: You have reached your quota. Resets in 5h."),
            ("gemini_daily_quota", "gemini", "agy durumu ERROR: You have exceeded your daily quota."),
            ("gemini_quota_limit_reached", "gemini", "agy durumu ERROR: Quota limit reached. Resets in 5h."),
            ("gemini_capacity_reset", "gemini", "agy durumu ERROR: You have exhausted your capacity on this model. "
             "Your quota will reset after 4h51m."),
            ("gemini_quota_for_model", "gemini", "agy durumu ERROR: Your quota for this model has been reached."),
            ("code_quota_exceeded", "opencode", "APIError: quota_exceeded"),
            ("code_quota_exceeded_429", "opencode", "HTTP 429 quota_exceeded"),
        ):
            yield ad, motor, [], hata, ""
        yield "kota_401_onceligi", "codex", [], "HTTP 401 Unauthorized", "usage_limit_reached"
        yield "kota_kimlik_onceligi", "gemini", [], "authentication failed or timed out", "insufficient_quota"
        yield "kota_yonlendirme_onceligi", "codex", [], "workspace routing discovery failed", "insufficient_quota"

    def test_acik_kota_tum_hata_iletilerinde_aranir(self):
        with tempfile.TemporaryDirectory() as tmp:
            for ad, motor, olaylar, hata, stderr in self.kota_vakalari():
                with self.subTest(ad=ad):
                    son = ""
                    if olaylar:
                        _, coz = self.m.ADAPTORLER[motor]
                        son, _, hata = coz("\n".join(map(json.dumps, olaylar)), {}, Path(tmp))
                    self.assertEqual(self.m.siniflandir(1, hata, stderr, son, motor=motor), "kota")

    def test_kosu_ici_devir_yalniz_acik_kotada_baslar(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, patch

        vakalar = (
            ("codex", "rate limit exceeded", "", "hiz_siniri_429"),
            ("codex", "429", "", "hiz_siniri_429"),
            ("codex", "HTTP 429 Too Many Requests", "", "hiz_siniri_429"),
            ("codex", "Rate limit reached for requests per minute", "", "hiz_siniri_429"),
            ("codex", "Too Many Requests", "You have exhausted your quota", "kota"),
            ("codex", "HTTP 429\nusage_limit_reached", "", "kota"),
            ("codex", "You've hit your usage limit", "", "kota"),
            ("commandcode", "", "Insufficient credits", "kota"),
            ("commandcode", "", "Error: You've reached your 5-hour usage limit.", "kota"),
            ("gemini", "Individual quota reached. Resets in 24h22m53s.", "", "kota"),
            ("gemini", "Third-party quota reached. Resets in 4h51m42s.", "", "kota"),
            ("gemini", "Your usage limit is used up", "", "kota"),
            ("gemini", "RESOURCE_EXHAUSTED", "", "motor_hatasi"),
            ("gemini", "HTTP 429: quota exceeded per minute", "", "hiz_siniri_429"),
            ("gemini", "authentication failed or timed out", "", "kimlik_on_asama"),
            ("gemini", "authentication failed", "", "giris"),
        )
        for motor, mesaj, stderr, sinif in vakalar:
            with self.subTest(motor=motor, mesaj=mesaj, stderr=stderr), tempfile.TemporaryDirectory() as tmp:
                kosu = Path(tmp)
                (kosu / "gorev.md").write_text("görev", encoding="utf-8")
                (kosu / "cagri.json").write_text("{}", encoding="utf-8")
                k = {"id": "ilk", "motor": motor, "mod": "oku",
                     "calisma_dizini": tmp, "zaman_asimi": 1}
                if motor == "codex":
                    cikti = json.dumps({"type": "turn.failed", "error": {"message": mesaj}})
                elif motor == "gemini":
                    cikti = json.dumps({"status": "ERROR", "error": mesaj})
                else:
                    cikti = ""

                def sahte_surec(_komut, **ayar):
                    ayar["stdout"].write(cikti.encode())
                    ayar["stderr"].write(stderr.encode())
                    return SimpleNamespace(pid=100, wait=lambda **_: 1)

                _, coz = self.m.ADAPTORLER[motor]
                baslat = Mock()
                karne = Mock()
                with patch.dict(self.m.ADAPTORLER, {motor: (lambda *_: (["sahte"], None, {}), coz)}), \
                     patch.dict(os.environ, {"ATLAS_AJAN_KOTA_DEVRI": "1", "ATLAS_AJAN_KAFES": "0"}), \
                     patch.object(self.m.subprocess, "Popen", side_effect=sahte_surec), \
                     patch.object(self.m.os, "killpg"), patch.object(self.m, "cli_surumu", return_value="sahte"), \
                     patch.object(self.m, "karneye_ekle", karne), patch.object(self.m, "baslat", baslat), \
                     patch.object(self.m, "hazirla", return_value={"id": "yedek", "motor": "opencode", "model": "sahte"}):
                    self.m._yurut(kosu, k)
                self.assertEqual(baslat.call_count, int(sinif == "kota"), k["hata"])
                self.assertEqual(k["sinif"], sinif)
                kayit = karne.call_args.args[0]
                self.assertEqual(kayit["error_type"], sinif)
                self.assertEqual(kayit["kota"]["durum"], "kota" if sinif == "kota" else "bilgi-yok")
                if sinif == "kota":
                    baslat.assert_called_once_with("yedek")
                    self.assertEqual(k["devir"]["durum"], "basladi")
                else:
                    self.assertNotIn("devir", k)

    def test_codex_yonlendirme_terminal_hatasindan_gelir(self):
        uyari = "Falling back from WebSockets to HTTPS transport. workspace routing discovery failed"
        olay = {"type": "error", "message": uyari}
        for hata, sinif in (("workspace routing discovery failed", "yonlendirme_kesfi"),
                            ("workspace routing discovery timed out", "yonlendirme_zaman_asimi"),
                            ("", "motor_hatasi")):
            with self.subTest(hata=hata):
                olaylar = [olay]
                if hata:
                    olaylar.append({"type": "turn.failed", "error": {"message": hata}})
                cikti = "\n".join(map(json.dumps, olaylar))
                son, _, ayiklanan = self.m.coz_codex(cikti, {}, BETIK.parent)
                self.assertEqual(ayiklanan, hata)
                self.assertEqual(self.m.siniflandir(1, ayiklanan, uyari, son, motor="codex"), sinif)

    def test_bekle_uykusu_kalan_sureyi_asmaz(self):
        from unittest.mock import patch

        calisiyor = {"durum": "calisiyor"}
        for butce, beklenen in ((0, []), (0.5, [0.5]), (2.5, [2, 0.5]), (float("nan"), [])):
            with self.subTest(butce=butce):
                an, uykular = 0, []

                def uyu(sure):
                    nonlocal an
                    self.assertLess(len(uykular), len(beklenen))
                    an += sure
                    uykular.append(sure)

                with patch.object(self.m, "oku_json", return_value=calisiyor), \
                     patch.object(self.m, "yetim_kapat", return_value=calisiyor), \
                     patch.object(self.m.time, "monotonic", side_effect=lambda: an), \
                     patch.object(self.m.time, "sleep", side_effect=uyu):
                    self.assertEqual(self.m.bekle("ilk", butce), calisiyor)
                self.assertEqual(uykular, beklenen)


class CodexLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("atlas_ajan_codex_test", BETIK)
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def test_codex_oturum_bilgisi_son_model_ve_kotayi_okur(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            kok = Path(tmp)
            rollout = kok / "2026/11/13/rollout-time-thread-123.jsonl"
            rollout.parent.mkdir(parents=True)
            rollout.write_text("\n".join([
                json.dumps({"type": "turn_context", "payload": {"model": "old-model"}}),
                "bozuk satır",
                json.dumps({"type": "event_msg", "payload": {"type": "token_count",
                                                                  "rate_limits": {"primary": {"used_percent": 1}}}}),
                json.dumps({"type": "turn_context", "payload": {"model": "gpt-6.1-sol"}}),
                json.dumps({"type": "event_msg", "payload": {"type": "token_count",
                                                                  "rate_limits": {"primary": {"used_percent": 25}}}}),
            ]))
            with patch.object(self.m, "CODEX_OTURUMLAR", kok):
                self.assertEqual(self.m.codex_oturum_bilgisi(
                    '{"type":"thread.started","thread_id":"thread-123"}'),
                    ("gpt-6.1-sol", {"primary": {"used_percent": 25}}))
                self.assertEqual(self.m.codex_oturum_bilgisi(
                    '{"type":"thread.started","thread_id":"missing"}'), (None, None))
                self.assertEqual(self.m.codex_oturum_bilgisi("bozuk"), (None, None))

    def test_codex_kalan_en_dusuk_pencereyi_secer_ve_gecmisi_atlar(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.object(self.m, "LIMIT_DIZIN", Path(tmp)):
            yol = Path(tmp) / "limitler-codex.json"
            simdi = self.m.time.time()
            yol.write_text(json.dumps({"rate_limits": {
                "primary": {"used_percent": 70, "window_minutes": 300, "resets_at": simdi + 500},
                "secondary": {"used_percent": 15, "window_minutes": 10080, "resets_at": simdi + 1000}}}))
            self.assertEqual(self.m.codex_kalan(), (30.0, "5 saatlik"))
            yol.write_text(json.dumps({"rate_limits": {
                "primary": {"used_percent": 1, "window_minutes": 300, "resets_at": simdi - 1},
                "secondary": {"used_percent": 25, "window_minutes": 10080, "resets_at": simdi + 1000}}}))
            self.assertEqual(self.m.codex_kalan(), (75.0, "haftalık"))
            eski = simdi - 7 * 3600
            os.utime(yol, (eski, eski))
            self.assertIsNone(self.m.codex_kalan())
            yol.unlink()
            self.assertIsNone(self.m.codex_kalan())


class IcerikUyarisiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location("atlas_ajan_mod", BETIK)
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)

    def test_icerik_uyarisi_degisiklik_yok(self):
        # Tetiklenen: mod=yaz ve diff_stat boş
        k_tetiklenen = {"sinif": "tamam", "mod": "yaz", "diff_stat": ""}
        self.assertIn("degisiklik_yok", self.m.icerik_uyarisi(k_tetiklenen, "", ""))

        # Tetiklenmeyen: diff_stat dolu
        k_dolu = {"sinif": "tamam", "mod": "yaz", "diff_stat": " 1 file changed"}
        self.assertNotIn("degisiklik_yok", self.m.icerik_uyarisi(k_dolu, "", ""))

        # Tetiklenmeyen: mod=oku
        k_oku = {"sinif": "tamam", "mod": "oku", "diff_stat": ""}
        self.assertNotIn("degisiklik_yok", self.m.icerik_uyarisi(k_oku, "", ""))

    def test_icerik_uyarisi_atifsiz(self):
        # Tetiklenen: atıf zorunlu görev tipi, toplam atıf 0, link yok
        k_tetiklenen = {"sinif": "tamam", "gorevtipi": "tarama", "atif": {"toplam": 0}}
        self.assertIn("atifsiz", self.m.icerik_uyarisi(k_tetiklenen, "sonuc metni", ""))

        # Tetiklenmeyen: toplam atıf > 0
        k_atifli = {"sinif": "tamam", "gorevtipi": "tarama", "atif": {"toplam": 1}}
        self.assertNotIn("atifsiz", self.m.icerik_uyarisi(k_atifli, "sonuc metni", ""))

        # Tetiklenmeyen: atıf zorunlu olmayan görev tipi (ör. yama)
        k_diger = {"sinif": "tamam", "gorevtipi": "yama", "atif": {"toplam": 0}}
        self.assertNotIn("atifsiz", self.m.icerik_uyarisi(k_diger, "sonuc metni", ""))

    def test_icerik_uyarisi_urlli_atifsiz_arastirma_uyari_almaz(self):
        # URL'li atıfsız araştırma uyarı almaz
        k = {"sinif": "tamam", "gorevtipi": "arastirma", "atif": {"toplam": 0}}
        son_url = "Kaynak linki: https://example.com/repo/doc"
        self.assertNotIn("atifsiz", self.m.icerik_uyarisi(k, son_url, ""))
        self.assertEqual(self.m.icerik_uyarisi(k, son_url, ""), [])

    def test_icerik_uyarisi_atif_gecersiz(self):
        # Tetiklenen: oran < 0.9
        k_tetiklenen = {"sinif": "tamam", "atif": {"oran": 0.8}}
        self.assertIn("atif_gecersiz", self.m.icerik_uyarisi(k_tetiklenen, "", ""))

        # Tetiklenmeyen: oran >= 0.9 veya None
        k_gecerli = {"sinif": "tamam", "atif": {"oran": 0.95}}
        self.assertNotIn("atif_gecersiz", self.m.icerik_uyarisi(k_gecerli, "", ""))
        k_none = {"sinif": "tamam", "atif": {"oran": None}}
        self.assertNotIn("atif_gecersiz", self.m.icerik_uyarisi(k_none, "", ""))

    def test_icerik_uyarisi_dogrulanamayanlar_yok(self):
        brif_sablon = "Şablon: yama-v1+ortak-v2\nİş tanımı..."
        # Tetiklenen: şablon var ve son mesajda 'doğrulanamayan' yok
        son_yok = "Tüm işler tamamlandı, testler geçti."
        self.assertIn("dogrulanamayanlar_yok", self.m.icerik_uyarisi({"sinif": "tamam"}, son_yok, brif_sablon))

        # Tetiklenmeyen: son mesajda 'doğrulanamayan' var
        son_var = "Doğrulanamayanlar: yok"
        self.assertNotIn("dogrulanamayanlar_yok", self.m.icerik_uyarisi({"sinif": "tamam"}, son_var, brif_sablon))

        # Tetiklenmeyen: şablon yok
        self.assertNotIn("dogrulanamayanlar_yok", self.m.icerik_uyarisi({"sinif": "tamam"}, son_yok, "Serbest brif"))

    def test_icerik_uyarisi_sinif_kota_ise_bos(self):
        k_kota = {
            "sinif": "kota",
            "mod": "yaz",
            "diff_stat": "",
            "gorevtipi": "arastirma",
            "atif": {"toplam": 0, "oran": 0.5},
        }
        self.assertEqual(self.m.icerik_uyarisi(k_kota, "url yok", "Şablon: yama-v1"), [])

    def test_kosu_kaydi_icerik_uyarisi_alani(self):
        k = {"id": "k1", "sinif": "tamam", "icerik_uyarisi": ["degisiklik_yok", "dogrulanamayanlar_yok"]}
        kayit = self.m.kosu_kaydi(k)
        self.assertIn("icerik_uyarisi", kayit)
        self.assertEqual(kayit["icerik_uyarisi"], ["degisiklik_yok", "dogrulanamayanlar_yok"])

        k_bos = {"id": "k2", "sinif": "tamam"}
        kayit_bos = self.m.kosu_kaydi(k_bos)
        self.assertIn("icerik_uyarisi", kayit_bos)
        self.assertEqual(kayit_bos["icerik_uyarisi"], [])

    def test_rapor_icerik_uyarisi(self):
        from unittest.mock import patch
        k_uyarili = {"id": "test_id", "durum": "bitti", "sinif": "tamam", "icerik_uyarisi": ["degisiklik_yok"]}
        with patch.object(self.m, "KOSULAR", Path("/tmp")):
            r = self.m.rapor(k_uyarili)
            self.assertEqual(r.get("icerik_uyarisi"), ["degisiklik_yok"])

            k_uyarisiz = {"id": "test_id", "durum": "bitti", "sinif": "tamam", "icerik_uyarisi": []}
            r2 = self.m.rapor(k_uyarisiz)
            self.assertNotIn("icerik_uyarisi", r2)

    def test_cmd_puanla_icerik_uyarisi_stderr_notu(self):
        import io
        from contextlib import redirect_stderr
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmpdir:
            kosu_dizin = Path(tmpdir) / "k1"
            kosu_dizin.mkdir()
            (kosu_dizin / "ozet.json").write_text(json.dumps({
                "id": "k1", "durum": "bitti", "sinif": "tamam", "icerik_uyarisi": ["degisiklik_yok", "dogrulanamayanlar_yok"]
            }), encoding="utf-8")

            args = self.m.argparse.Namespace(
                id="k1", karar="kabul", not_="", kalite=8, halu=0, halu_tur=None, kanit=None,
                test=None, baskantok=None, belirti=None, kok=None, suclu=None, cozum=None, ders=None,
                taslagi_onayla=False
            )
            stderr_buf = io.StringIO()
            with patch.object(self.m, "STATE", Path(tmpdir)), \
                 patch.object(self.m, "KOSULAR", Path(tmpdir)), \
                 patch.object(self.m, "KARNE", Path(tmpdir) / "karne.jsonl"), \
                 patch("sys.stdout", io.StringIO()), \
                 redirect_stderr(stderr_buf):
                self.m.cmd_puanla(args)

            err = stderr_buf.getvalue()
            self.assertIn("not: içerik uyarısı: degisiklik_yok, dogrulanamayanlar_yok; kabul kararı bunu hesaba kattı mı?", err)

    def test_icerik_olc_sayimi_ve_json_ayristirma(self):
        from unittest.mock import patch
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            kosular_dizin = tmp / "kosular"
            kosular_dizin.mkdir()
            karne_yol = tmp / "karne.jsonl"

            # Koşu 1: kabul, uyarı yok
            k1_dizin = kosular_dizin / "k1"
            k1_dizin.mkdir()
            (k1_dizin / "ozet.json").write_text(json.dumps({
                "id": "k1", "sinif": "tamam", "mod": "oku"
            }), encoding="utf-8")
            (k1_dizin / "son-mesaj.md").write_text("Cevap metni", encoding="utf-8")
            (k1_dizin / "gorev.md").write_text("Gorev brifi", encoding="utf-8")

            # Koşu 2: red, uyarılı (yaz modunda değişiklik yok)
            k2_dizin = kosular_dizin / "k2"
            k2_dizin.mkdir()
            (k2_dizin / "ozet.json").write_text(json.dumps({
                "id": "k2", "sinif": "tamam", "mod": "yaz", "diff_stat": ""
            }), encoding="utf-8")
            (k2_dizin / "son-mesaj.md").write_text("Cevap 2", encoding="utf-8")
            (k2_dizin / "gorev.md").write_text("Gorev 2", encoding="utf-8")

            # Karneye puan satırları yaz (k1 birden fazla puan satırına sahip olsun, sonuncusu kabul)
            karne_satirlari = [
                json.dumps({"tur": "puan", "id": "k1", "karar": "kismi"}),
                json.dumps({"tur": "puan", "id": "k1", "karar": "kabul"}),
                json.dumps({"tur": "puan", "id": "k2", "karar": "red"}),
            ]
            karne_yol.write_text("\n".join(karne_satirlari) + "\n", encoding="utf-8")

            with patch.object(self.m, "KOSULAR", kosular_dizin), \
                 patch.object(self.m, "KARNE", karne_yol):
                r = self.m.icerik_olc_raporu()
                self.assertEqual(r["kabul"]["toplam"], 1)
                self.assertEqual(r["kabul"]["uyarili"], 0)
                self.assertEqual(r["red"]["toplam"], 1)
                self.assertEqual(r["red"]["uyarili"], 1)
                self.assertEqual(r["red"]["kodlar"]["degisiklik_yok"], 1)
                self.assertEqual(r["red_uyarili_idleri"], ["k2"])

                # --json çıktısının ayrıştırılması
                buf = io.StringIO()
                with redirect_stdout(buf):
                    ret = self.m.cmd_icerik_olc(self.m.argparse.Namespace(json=True))
                self.assertEqual(ret, 0)
                ayristirilan = json.loads(buf.getvalue())
                self.assertEqual(ayristirilan["kabul"]["toplam"], 1)
                self.assertEqual(ayristirilan["kabul"]["uyarili"], 0)
                self.assertEqual(ayristirilan["red"]["toplam"], 1)
                self.assertEqual(ayristirilan["red"]["uyarili"], 1)
                self.assertEqual(ayristirilan["red_uyarili_idleri"], ["k2"])

                # Düz metin çıktısı
                buf_text = io.StringIO()
                with redirect_stdout(buf_text):
                    ret_text = self.m.cmd_icerik_olc(self.m.argparse.Namespace(json=False))
                self.assertEqual(ret_text, 0)
                text = buf_text.getvalue()
                self.assertIn("kabul: 1 koşu, 0 uyarı alan", text)
                self.assertIn("red: 1 koşu, 1 uyarı alan", text)
                self.assertIn("k2", text)



@pytest.fixture
def model_politikasi(ortam):
    """Depodaki gerçek politikayı mevcut sahte motorlarla çalıştır."""
    (ortam.tmp / "motorlar.toml").write_text(BETIK.with_name("motorlar.toml").read_text().replace('bulucu = "haiku"', 'bulucu = "kural"'))
    return ortam


@pytest.mark.parametrize("yol", ["calistir", "hakem"])
@pytest.mark.parametrize("model,istenen,izin,beklenen,tavan", [
    ("astra", "high", False, "medium", "medium"),
    ("sol", "xhigh", False, "high", "high"),
    ("sol", "xhigh", True, "xhigh", "high"),
    ("sol", "medium", False, "medium", None),
    ("sol", "medium", True, "medium", None),
    ("astra", "low", False, "medium", None),
    ("sol", "bilinmeyen", False, "bilinmeyen", "bilinmiyor"),
    ("terra", "max", False, "high", "high"),
    ("luna", "max", False, "high", "high"),
])
def test_model_efor_tavani(model_politikasi, yol, model, istenen, izin, beklenen, tavan):
    o = model_politikasi
    ek = ("--model", model, "--effort", istenen, *(("--efor-izin",) if izin else ()))
    if yol == "calistir":
        r = gorev_ver(o, "codex", "oku", "tamam", *ek)
        ozet = json.loads((o.tmp / "durum/kosular" / r["id"] / "ozet.json").read_text())
        kayit = karne_satirlari(o)[-1]
        assert ozet["effort"] == kayit["effort"] == beklenen
    else:
        s, ozet = hakem(o, *ek, motor="codex", yanit=GECTI)
        assert s.returncode == 0, s.stderr
        kayit = hakem_kayitlari(o)[-1]
    assert f"model_reasoning_effort={beklenen}" in o.iz()["argv"]
    for k in (ozet, kayit):
        if beklenen != istenen or (izin and tavan and tavan != "bilinmiyor"):
            assert k["effort_istenen"] == istenen
        else:
            assert "effort_istenen" not in k
        if tavan:
            assert k["efor_tavani"] == tavan
        else:
            assert "efor_tavani" not in k
        if izin and tavan:
            assert k["efor_tavan_asildi"] is True
        else:
            assert "efor_tavan_asildi" not in k
        assert "model_emekli" not in k


@pytest.mark.parametrize("izin,beklenen", [(False, "high"), (True, "max")])
def test_zorunlu_efor_tavandan_once_uygulanir(model_politikasi, izin, beklenen):
    o = model_politikasi
    p = o.tmp / "motorlar.toml"
    p.write_text(p.read_text().replace('low = "medium"', 'low = "max"'))
    r = gorev_ver(o, "codex", "oku", "tamam", "--effort", "low", *(("--efor-izin",) if izin else ()))
    k = karne_satirlari(o)[-1]
    assert r["sinif"] == "tamam"
    assert k["effort"] == beklenen and k["effort_istenen"] == "low"
    assert k["efor_tavani"] == "high"
    assert k.get("efor_tavan_asildi", False) == izin


@pytest.mark.parametrize("yol", ["calistir", "hakem"])
@pytest.mark.parametrize("model", ["flash", "gemini-3.8-flash-medium", "gemini-3.8-flash-low"])
def test_emekli_model_uyarir_kosu_surer(model_politikasi, yol, model):
    o = model_politikasi
    if yol == "calistir":
        s = o.calistir("calistir", "--motor", "gemini", "--model", model, "--mod", "oku",
                      "--gorev", str(o.gorev), "--cwd", str(o.depo))
        r = json.loads(s.stdout)
        assert r["sinif"] == "tamam"
        k = json.loads((o.tmp / "durum/kosular" / r["id"] / "ozet.json").read_text())
        kayit = karne_satirlari(o)[-1]
        assert k["effort"] == ""
    else:
        s, k = hakem(o, "--model", model, motor="gemini", yanit=GECTI)
        assert s.returncode == 0, s.stderr
        kayit = hakem_kayitlari(o)[-1]
    assert s.stderr.splitlines() == ["uyarı: gemini-3.8-flash-high emekli (yalnız kıyas için)"]
    for veri in (k, kayit):
        assert veri["model_emekli"] is True
        assert "efor_tavani" not in veri and "effort_istenen" not in veri
    assert "--effort" not in o.iz()["argv"]


def test_gemini_model_eforu_bos_kalir(model_politikasi):
    o = model_politikasi
    # Yanlışlıkla bir tavan eklense de EFOR_MODEL_ILE motoru ayrı efora çevrilmez.
    p = o.tmp / "motorlar.toml"
    p.write_text(p.read_text() + '\n[gemini.efor_tavani]\n"*" = "high"\n')
    r = gorev_ver(o, "gemini")
    k = karne_satirlari(o)[-1]
    assert r["sinif"] == "tamam" and k["model"] == "gemini-4-hydrogen-high"
    assert k["effort"] == "" and "--effort" not in o.iz()["argv"]
    assert all(a not in k for a in ("effort_istenen", "efor_tavani", "efor_tavan_asildi", "model_emekli"))


def test_commandcode_tavani(model_politikasi):
    o = model_politikasi
    r = gorev_ver(o, "commandcode", "oku", "tamam", "--effort", "xhigh")
    k = karne_satirlari(o)[-1]
    assert r["sinif"] == "tamam" and k["effort"] == "high"
    assert k["effort_istenen"] == "xhigh" and k["efor_tavani"] == "high"
    argv = o.iz()["argv"]
    assert argv[argv.index("--effort") + 1] == "high"


# Koşu öncesi kota devri: gerçek CLI yolu, yerel limit önbellekleri.
def kota_cc_limiti(o, kalan=0):
    (o.tmp / "limitler-commandcode.json").write_text(json.dumps(
        {"kredi": {"monthlyCredits": 0.2 if kalan == 0 else 9},
         "pencereler": {"fiveHour": {"used": 100 - kalan, "cap": 100}}}))


def kota_baslat(o, *ek):
    return o.calistir("calistir", "--motor", "commandcode", "--mod", "oku",
                      "--cwd", str(o.depo), "--gorev", str(o.gorev), *ek, kontrol=False)


def kota_ozeti(o, sonuc):
    assert sonuc.returncode == 0, sonuc.stderr
    r = json.loads(sonuc.stdout)
    return json.loads((o.tmp / "durum/kosular" / r["id"] / "ozet.json").read_text())


def test_kota_motor_sabit_kredi_bitince_dizin_acmaz(ortam):
    kota_cc_limiti(ortam)
    (ortam.tmp / "limitler-codex.json").write_text(json.dumps({"rate_limits": {
        "primary": {"used_percent": 20, "window_minutes": 300}}}))
    r = kota_baslat(ortam, "--motor-sabit")
    assert r.returncode == 3
    assert "commandcode aylık kredi kovasında %0 kaldı; koşu başlatılmadı" in r.stderr
    assert "codex" in r.stderr and not r.stdout
    assert not (ortam.tmp / "durum/kosular").exists()


def test_kota_devri_model_efor_sifirlanir_arka_json(ortam):
    kota_cc_limiti(ortam)
    r = kota_baslat(ortam, "--model", "flash", "--effort", "high", "--arka")
    k = kota_ozeti(ortam, r)
    assert k["motor"] == "codex" and k["model"] == "gpt-6.1-sol"
    assert k["effort"] != "high"
    assert k["motor_degisimi"]["istenen"] == "commandcode"
    assert k["motor_degisimi"]["secilen"] == "codex"
    assert k["motor_degisimi"]["karne"]["codex"] == [0.5, 0]
    assert len(r.stderr.splitlines()) == 1
    ortam.calistir("bekle", k["id"])


def kota_karne(o, motor, karar, sayi, tip="tarama"):
    yol = o.tmp / "durum/karne.jsonl"
    yol.parent.mkdir(exist_ok=True)
    with yol.open("a") as f:
        for _ in range(sayi):
            f.write(json.dumps({"tur": "puan", "motor": motor, "gorevtipi": tip, "karar": karar}) + "\n")


def test_kota_kotu_karne_elenir_iyi_karne_one_gecer(ortam):
    kota_cc_limiti(ortam)
    kota_karne(ortam, "opencode", "red", 10)
    kota_karne(ortam, "gemini", "kabul", 3)
    kota_karne(ortam, "codex", "red", 20, "belirtilmedi")
    k = kota_ozeti(ortam, kota_baslat(ortam, "--gorevtipi", "tarama"))
    assert k["motor"] == "gemini"
    assert k["motor_degisimi"]["karne"]["opencode"] == [0, 10]
    assert k["motor_degisimi"]["karne"]["codex"] == [0.5, 0]


def test_kota_yedek_yoksa_gerekceler_ve_dizin_yok(ortam):
    kota_cc_limiti(ortam)
    for motor in ("codex", "gemini", "opencode"):
        kota_karne(ortam, motor, "red", 3)
    r = kota_baslat(ortam, "--gorevtipi", "tarama")
    assert r.returncode == 3 and not r.stdout
    assert all(m in r.stderr for m in ("codex", "gemini", "opencode"))
    assert not (ortam.tmp / "durum/kosular").exists()


@pytest.mark.parametrize("kalan,durum", [(10, "uyari"), (15, "tamam"), (1, "uyari"), (None, "bilinmiyor")])
def test_kota_uyari_ve_bilinmiyor_motoru_degistirmez(ortam, kalan, durum):
    if kalan is not None:
        kota_cc_limiti(ortam, kalan)
    r = kota_baslat(ortam)
    k = kota_ozeti(ortam, r)
    assert k["motor"] == "commandcode" and "motor_degisimi" not in k
    assert k["kota_kontrol"]["durum"] == durum
    assert bool(r.stderr) == (durum == "uyari")


def test_kota_opencode_vault_temasinda_yedek_olamaz(ortam):
    kota_cc_limiti(ortam)
    vault = str(ortam.tmp / "demo-defter")
    _korunan_toml(ortam, vault)
    ortam.gorev.write_text(f"{vault} içeriğini incele")
    for motor in ("codex", "gemini"):
        kota_karne(ortam, motor, "red", 3)
    r = kota_baslat(ortam, "--gorevtipi", "tarama", "--veri-izin")
    assert r.returncode == 3 and "opencode" in r.stderr and "korunan" in r.stderr
    assert not (ortam.tmp / "durum/kosular").exists()


@pytest.mark.parametrize("acik_model", [False, True])
def test_kota_gemini_son_modelin_kovasi_kontrol_edilir(ortam, acik_model):
    (ortam.tmp / "motorlar.toml").write_text(EFOR_TOML.replace(
        'orta = "gemini-4-argon-medium"', 'orta = "gemini-4-hydrogen-xhigh"'))
    agy_limiti(ortam, 0)
    ek = ("--model", "guclu") if acik_model else ()
    r = gorev_ver(ortam, "gemini", "oku", "tamam", "--gorevtipi", "inceleme", *ek)
    k = json.loads((ortam.tmp / "durum/kosular" / r["id"] / "ozet.json").read_text())
    if acik_model:
        assert k["motor"] == "codex" and k["motor_degisimi"]["istenen"] == "gemini"
    else:
        assert k["motor"] == "gemini" and k["kota_kontrol"]["kova"] == "gemini-weekly"
        assert k["kota_kontrol"]["durum"] == "tamam"


def test_kota_devir_commandcode_dis_yol_kapisindan_once(ortam):
    kota_cc_limiti(ortam)
    dis = ortam.tmp / "dis.py"
    dis.write_text("x = 1")
    ortam.gorev.write_text(f"Bağlam: {dis}\nİncele.")
    k = kota_ozeti(ortam, kota_baslat(ortam))
    assert k["motor"] == "codex"


def test_kota_yeni_motor_commandcode_dis_yol_kapisi_uygulanir(ortam):
    yol = ortam.tmp / "motorlar.toml"
    yol.write_text(yol.read_text() + '\n[kota]\nyedek_sira = ["commandcode"]\n')
    (ortam.tmp / "limitler-codex.json").write_text(json.dumps({"rate_limits": {
        "primary": {"used_percent": 100, "window_minutes": 300}}}))
    dis = ortam.tmp / "dis.py"
    dis.write_text("x = 1")
    ortam.gorev.write_text(f"Bağlam: {dis}\nİncele.")
    r = ortam.calistir("calistir", "--motor", "codex", "--mod", "oku", "--cwd", str(ortam.depo),
                       "--gorev", str(ortam.gorev), kontrol=False)
    assert r.returncode != 0 and "Command Code oku modu" in r.stderr
    assert not (ortam.tmp / "durum/kosular").exists()


def test_kota_ozel_esikler_ve_yedek_sirasi(ortam):
    kota_cc_limiti(ortam, 10)
    yol = ortam.tmp / "motorlar.toml"
    yol.write_text(yol.read_text() + '\n[kota]\ndolu = 11\nuyari = 20\n'
                   'yedek_sira = ["opencode", "codex"]\nkarne_min_kosu = 2\nkarne_min_puan = 0.6\n')
    kota_karne(ortam, "opencode", "kismi", 2)
    k = kota_ozeti(ortam, kota_baslat(ortam, "--gorevtipi", "tarama"))
    assert k["motor"] == "codex"


def test_kota_okuyucu_istisnasi_yuksek_eforda_da_engellemez(ortam, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("kota_test_modulu", BETIK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "CONFIG", ortam.tmp / "motorlar.toml")
    monkeypatch.setattr(m, "KOSULAR", ortam.tmp / "durum/kosular")
    monkeypatch.setattr(m, "LIMIT_DIZIN", ortam.tmp)
    (ortam.tmp / "motorlar.toml").write_text(EFOR_TOML)
    def bozuk(*_args):
        raise ValueError("bozuk kota")
    monkeypatch.setattr(m, "commandcode_kalan", bozuk)
    args = __import__("argparse").Namespace(cwd=str(ortam.depo), gorev=str(ortam.gorev),
        motor="commandcode", mod="oku", model=None, effort=None, gorevtipi="inceleme",
        etiket=None, zaman_asimi=60)
    k = m.hazirla(args)
    assert k["motor"] == "commandcode" and k["kota_kontrol"] == {"durum": "bilinmiyor"}
    assert k["effort"] == "high"


def _kota_modulu(monkeypatch, dizin):
    import importlib.util
    monkeypatch.setenv("ATLAS_LIMIT_DIZIN", str(dizin))
    monkeypatch.setenv("ATLAS_LIMIT_CANLI", "0")
    spec = importlib.util.spec_from_file_location("atlas_ajan_kota", BETIK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_kota_sifirlanmis_kovalar_dolu_sayilmaz(tmp_path, monkeypatch):
    """Sıfırlanma anı geçmiş kova önbellekte dolu kalmamalı."""
    import time as _t
    from datetime import datetime as _d, timezone as _tz
    m = _kota_modulu(monkeypatch, tmp_path)
    gecmis = _d.fromtimestamp(_t.time() - 120, _tz.utc).isoformat().replace("+00:00", "Z")
    gelecek = _d.fromtimestamp(_t.time() + 3600, _tz.utc).isoformat().replace("+00:00", "Z")
    simdi = _d.now().astimezone().isoformat()
    (tmp_path / "limitler-agy.json").write_text(json.dumps({"kota_zamani": simdi, "rate_limits": {
        "gemini-5h": {"remaining_fraction": 0, "reset_time": gecmis},
        "gemini-weekly": {"remaining_fraction": 0.9, "reset_time": gelecek}}}))
    assert m.gemini_kalan("gemini-4-hydrogen-xhigh") == (90.0, "gemini-weekly")
    (tmp_path / "limitler-agy.json").write_text(json.dumps({"kota_zamani": simdi, "rate_limits": {
        "gemini-5h": {"remaining_fraction": 0, "reset_time": gelecek},
        "gemini-weekly": {"remaining_fraction": 0.9, "reset_time": gelecek}}}))
    assert m.gemini_kalan("gemini-4-hydrogen-xhigh") == (0.0, "gemini-5h")

    cc = tmp_path / "limitler-commandcode.json"
    cc.write_text(json.dumps({"kredi": {"monthlyCredits": 0.1}, "donem_bitis": gecmis, "pencereler": {
        "fiveHour": {"used": 3, "cap": 3, "resetAt": (_t.time() - 60) * 1000},
        "weekly": {"used": 3, "cap": 6, "resetAt": (_t.time() + 3600) * 1000}}}))
    assert m.commandcode_kalan() == (50.0, "weekly")
    cc.write_text(json.dumps({"kredi": {"monthlyCredits": 0.1}, "donem_bitis": gelecek, "pencereler": {
        "weekly": {"used": 3, "cap": 6, "resetAt": (_t.time() + 3600) * 1000}}}))
    assert m.commandcode_kalan() == (0.0, "aylık kredi")


def test_kota_yeniden_puanlanan_kosu_karnede_bir_kez_sayilir(ortam):
    kota_cc_limiti(ortam)
    yol = ortam.tmp / "durum/karne.jsonl"
    yol.parent.mkdir(exist_ok=True)
    with yol.open("a") as f:
        for i in range(3):
            f.write(json.dumps({"tur": "puan", "id": f"g{i}", "motor": "gemini", "gorevtipi": "tarama", "karar": "red"}) + "\n")
            f.write(json.dumps({"tur": "puan", "id": f"g{i}", "motor": "gemini", "gorevtipi": "tarama", "karar": "kabul"}) + "\n")
    k = kota_ozeti(ortam, kota_baslat(ortam, "--gorevtipi", "tarama"))
    assert k["motor_degisimi"]["karne"]["gemini"] == [1.0, 3]
    assert k["motor"] == "gemini"


@pytest.mark.parametrize('motor', ['gemini', 'opencode', 'commandcode', 'codex'])
def test_kimlik_hazirla_yurut_ve_izinler(ortam, motor):
    ham = "Ayşe Örneksel'i ara: 0532 111 22 33"
    ortam.gorev.write_text(ham)
    ortam.env['SAHTE_YANIT'] = "Deniz'i ara: [tel 1]; [KISI-99]"
    r = gorev_ver(ortam, motor)
    dizin = Path(r['kosu_dizini'])
    assert (dizin / 'gorev.md').read_text().startswith("Deniz'i ara: [TEL-1]")
    assert (dizin / 'gorev-ham.md').read_text() == ham
    for ad in ('gorev-ham.md', 'maske.json'):
        assert (dizin / ad).stat().st_mode & 0o777 == 0o600
    assert json.loads((dizin / 'maske.json').read_text())['Deniz'] == 'Ayşe Örneksel'
    assert (dizin / 'son-mesaj-maskeli.md').read_text() == ortam.env['SAHTE_YANIT']
    assert r['son_mesaj'] == "Ayşe Örneksel'i ara: 0532 111 22 33; [KISI-99]"
    k = json.loads((dizin / 'ozet.json').read_text())
    assert k['maske']['acik'] and k['maske']['sayim']['kisi'] == 1
    assert k['maske']['bilinmeyen'] == ['[KISI-99]']
    kayit = json.loads((ortam.tmp / 'durum/karne.jsonl').read_text().splitlines()[-1])
    assert kayit['maske'] == k['maske']
    assert 'Ayşe' not in json.dumps(ortam.iz(), ensure_ascii=False)


@pytest.mark.parametrize('kip', ['bayrak', 'ayar'])
def test_kimlik_kapatma(ortam, kip):
    ortam.gorev.write_text('Ayşe Örneksel')
    ek = []
    if kip == 'bayrak':
        ek = ['--maske-kapali']
    else:
        p = ortam.tmp / 'motorlar.toml'
        p.write_text(p.read_text() + '\nacik = false\n')
    r = gorev_ver(ortam, 'codex', 'oku', 'tamam', *ek)
    dizin = Path(r['kosu_dizini'])
    assert (dizin / 'gorev.md').read_text() == 'Ayşe Örneksel'
    assert not (dizin / 'gorev-ham.md').exists()
    assert not json.loads((dizin / 'ozet.json').read_text())['maske']['acik']


def test_kimlik_hakem(ortam):
    s, r = hakem(ortam, yanit={**GERI, 'geri_mesaji': 'Deniz ile görüş'},
                 girdi={'istek': 'Ayşe Örneksel ile görüş'})
    assert s.returncode == 1
    assert r['geri_mesaji'] == 'Ayşe Örneksel ile görüş'
    dizin = ortam.tmp / 'durum/hakem' / r['id']
    assert 'Ayşe' not in (dizin / 'gorev.md').read_text()
    assert json.loads((dizin / 'sonuc.json').read_text())['maske']['acik']
    assert (dizin / 'maske.json').stat().st_mode & 0o777 == 0o600
    assert 'Ayşe' not in json.dumps(ortam.iz(), ensure_ascii=False)


def test_kimlik_taslak_kimlikli_cevap_yeniden_maskelenir(ortam):
    ortam.gorev.write_text('Ayşe Örneksel hakkında inceleme')
    ortam.env['SAHTE_YANIT'] = 'Deniz için cevap'
    r = gorev_ver(ortam, 'codex')
    ortam.env['SAHTE_YANIT'] = json.dumps(dict(zip(
        ('belirti', 'kok', 'suclu', 'cozum', 'ders'),
        ('Deniz için sorun', 'brif', 'brif', 'daralt', 'sınır'))))
    sonuc = ortam.calistir('taslak', r['id'])
    t = json.loads(sonuc.stdout)
    assert t['taslak']['belirti'] == 'Ayşe Örneksel için sorun'
    dizin = ortam.tmp / 'durum/kosular' / t['taslak_kosusu']
    assert 'Ayşe' not in (dizin / 'gorev.md').read_text()
    assert 'Deniz için cevap' in (dizin / 'gorev-ham.md').read_text()
    assert 'Ayşe' not in (Path(ortam.iz()['cwd']) / 'taslak-brif.md').read_text()


def test_kimlik_teslim_metin_ikili_symlink(ortam, monkeypatch):
    # Teslimin git çağrıları taklit edilir: test commit oluşturmaz.
    m = _kota_modulu(monkeypatch, ortam.tmp)
    monkeypatch.setattr(m, 'KOSULAR', ortam.tmp / 'kosular')
    kosu = m.KOSULAR / 'ornek'
    kosu.mkdir(parents=True)
    (kosu / 'maske.json').write_text(json.dumps({'Deniz': 'Ayşe Örneksel'}))
    metin = ortam.depo / 'yeni.txt'
    metin.write_bytes(b"Deniz\r\n")
    ikili = ortam.depo / 'ikili.bin'
    ikili.write_bytes(b'\x00Deniz')
    bag = ortam.depo / 'bag.txt'
    bag.symlink_to('yeni.txt')
    degismeyen = ortam.depo / 'degismeyen.txt'
    degismeyen.write_text('Deniz')
    monkeypatch.setattr(m, 'degisen_yollar', lambda *a: ['yeni.txt', 'ikili.bin', 'bag.txt'])
    cagri = []
    def sahte_git(*a, **kw):
        cagri.append(a)
        if 'add' in a:
            assert metin.read_bytes() == 'Ayşe Örneksel\r\n'.encode()
        return ''
    monkeypatch.setattr(m, 'git', sahte_git)
    k = dict(id='ornek', agac=str(ortam.depo), depo=str(ortam.depo), taban='HEAD',
             dal='ornek', motor='codex', model='sol', etiket='', maske={'acik': True})
    m.teslim_et(k)
    assert metin.read_bytes() == 'Ayşe Örneksel\r\n'.encode()
    assert ikili.read_bytes() == b'\x00Deniz'
    assert bag.is_symlink() and os.readlink(bag) == 'yeni.txt'
    assert degismeyen.read_text() == 'Deniz'
    assert k['maske']['geri_cevrilen_dosya'] == 1


@pytest.mark.parametrize('kip', ['haiku', 'hata', 'kural', 'kapali'])
def test_kimlik_brif_bulucu_kaydi(tmp_path, monkeypatch, capsys, kip):
    m = _kota_modulu(monkeypatch, tmp_path)
    ayar = {'bulucu': 'kural' if kip == 'kural' else 'haiku'}
    monkeypatch.setattr(m, 'ayarlar', lambda: {'maske': ayar})
    cagrilar = []
    def bul(metin, ayar):
        cagrilar.append(metin)
        return (None if kip == 'hata' else [{'tur': 'kisi', 'deger': 'Zorg'}],
                {'sure_sn': 1.25, 'hata': 'deneme hatası' if kip == 'hata' else None, 'parca': 1})
    monkeypatch.setattr(m, 'haiku_bul', bul)
    ham = 'Zorg ve Ayşe'
    kayit = m.kimlik_brif_yaz(tmp_path, ham, kapali=kip == 'kapali')
    if kip in ('haiku', 'hata'):
        assert cagrilar == [ham]
        assert kayit['bulucu_sure_sn'] == 1.25
    else:
        assert cagrilar == []
    assert kayit['bulucu'] == ('haiku' if kip == 'haiku' else 'kural')
    if kip == 'hata':
        assert kayit['bulucu_hata'] == 'deneme hatası'
        assert capsys.readouterr().err.splitlines() == ['Kimlik bulucu başarısız; kural yedeği: deneme hatası']
    else:
        assert 'bulucu_hata' not in kayit
        assert capsys.readouterr().err == ''
    metin = (tmp_path / 'gorev.md').read_text()
    if kip == 'haiku':
        assert metin.startswith('Deniz ve Ayşe')
    elif kip == 'kapali':
        assert metin == ham
    else:
        assert metin.startswith('Zorg ve Deniz')


def test_kimlik_son_mesaj_0600(tmp_path, monkeypatch):
    m = _kota_modulu(monkeypatch, tmp_path)
    (tmp_path / 'maske.json').write_text('{"Deniz": "Zorg"}')
    (tmp_path / 'son-mesaj.md').write_text('eski')
    k = {'maske': {'acik': True}}
    assert m.kimlik_cevap_yaz(tmp_path, 'Deniz', k) == 'Zorg'
    assert (tmp_path / 'son-mesaj.md').stat().st_mode & 0o777 == 0o600


def test_kimlik_teslim_taban_etiketini_atlar(tmp_path, monkeypatch):
    m = _kota_modulu(monkeypatch, tmp_path)
    monkeypatch.setattr(m, 'KOSULAR', tmp_path)
    kosu = tmp_path / 'ornek'
    kosu.mkdir()
    (kosu / 'maske.json').write_text(json.dumps({'Deniz': 'Zorg', '[KISI-2]': 'Yekta'}))
    for ad in ('eski.txt', 'yeni.txt'):
        (tmp_path / ad).write_text('Deniz [KISI-2]')
    monkeypatch.setattr(m, 'degisen_yollar', lambda *a: ['eski.txt', 'yeni.txt'])
    def git(*a, **kw):
        if 'show' in a:
            return 'Deniz' if a[-1] == 'taban:eski.txt' else ''
        return ''
    monkeypatch.setattr(m, 'git', git)
    k = dict(id='ornek', agac=str(tmp_path), depo=str(tmp_path), taban='taban',
             dal='ornek', motor='codex', model='sol', etiket='', maske={'acik': True})
    m.teslim_et(k)
    assert (tmp_path / 'eski.txt').read_text() == 'Deniz Yekta'
    assert (tmp_path / 'yeni.txt').read_text() == 'Zorg Yekta'
    assert k['maske']['atlanan_etiket'] == [{'dosya': 'eski.txt', 'etiket': 'Deniz'}]


def test_kimlik_taslak_maskeli_kaynak_kullanir(ortam):
    ortam.gorev.write_text('Dr. Zorg Örneksel hakkında inceleme')
    ortam.env['SAHTE_YANIT'] = 'Deniz için cevap'
    r = gorev_ver(ortam, 'codex')
    kosu = Path(r['kosu_dizini'])
    (kosu / 'son-mesaj.md').write_text('MaskesizBilgi için cevap')
    (kosu / 'gorev-ham.md').write_text('MaskesizBrif')
    ortam.calistir('taslak', r['id'], kip='taslak_json')
    brif = (kosu / 'taslak-brif.md').read_text()
    assert 'MaskesizBilgi' not in brif and 'MaskesizBrif' not in brif
    assert 'Deniz için cevap' in brif


@pytest.mark.parametrize('mod,bayrak', [('oku', False), ('yaz', True)])
def test_kimlik_kayit_alanlari_maskeli(ortam, mod, bayrak):
    ortam.gorev.write_text('Zorg Örneksel ile görüş\nKabul ölçütü: Zorg Örneksel\nSınırlar: Zorg Örneksel')
    # Sabit bulucu olmadan da unvan bağlamı yerel haritaya girer.
    ortam.gorev.write_text('Dr. ' + ortam.gorev.read_text())
    ek = ['--kabul', 'Zorg Örneksel', '--sinir', 'Zorg Örneksel'] if bayrak else []
    r = gorev_ver(ortam, 'codex', mod, 'duzenle' if mod == 'yaz' else 'tamam',
                 '--etiket', 'Zorg Örneksel', '--neden', 'Zorg Örneksel', *ek)
    k = json.loads((Path(r['kosu_dizini']) / 'ozet.json').read_text())
    for alan in ('kabul', 'sinir', 'etiket', 'neden'):
        assert 'Zorg' not in k[alan]
    assert 'Zorg' not in (ortam.tmp / 'durum/karne.jsonl').read_text()
    if mod == 'yaz':
        mesaj = subprocess.run(['git', '-C', k['agac'], 'log', '-1', '--format=%B'],
                               check=True, capture_output=True, text=True).stdout
        assert 'Zorg' not in mesaj and 'Deniz' in mesaj


def test_kimlik_hakem_json_degerleri(ortam):
    girdi = {'ic': [{'istek': 'Satır 1\nAyşe Yılmaz\n0532 111 22 33\n10000000146',
                     'adres': 'Atatürk Mah. Cumhuriyet Cad. No: 12', 'not': 'x'}]}
    s, r = hakem(ortam, yanit=GECTI, girdi=girdi)
    assert s.returncode == 0
    brif = (ortam.tmp / 'durum/hakem' / r['id'] / 'gorev.md').read_text()
    veri = json.JSONDecoder().raw_decode(brif.split('Girdi (JSON):\n', 1)[1])[0]
    assert veri['ic'][0]['not'] == 'x'
    assert veri['ic'][0]['adres'] == '[ADRES-1]'
    assert 'Ayşe' not in brif and '0532' not in brif and '10000000146' not in brif


def test_kimlik_hakem_haiku_tek_cagri_ortak_harita(tmp_path, monkeypatch):
    m = _kota_modulu(monkeypatch, tmp_path)
    monkeypatch.setattr(m, 'ayarlar', lambda: {'maske': {'bulucu': 'haiku'}})
    cagrilar = []
    def bul(metin, ayar):
        cagrilar.append(metin)
        return [{'tur': 'kisi', 'deger': 'Zorg Örneksel'}], {'sure_sn': 0, 'hata': None}
    monkeypatch.setattr(m, 'haiku_bul', bul)
    girdi = {'ic': ['Zorg\nÖrneksel', {'ad': 'Zorg Örneksel', 'sayi': 12}], 'diger': 'Zorg Örneksel'}
    alanlar = dict.fromkeys(('kabul', 'sinir', 'neden', 'etiket'), 'Zorg Örneksel')
    m.kimlik_brif_yaz(tmp_path, 'Girdi (JSON):\n', girdi=girdi, alanlar=alanlar)
    assert cagrilar == ['Girdi (JSON):\n\nZorg\nÖrneksel\nZorg Örneksel\nZorg Örneksel\n' + '\n'.join(['Zorg Örneksel'] * 4)]
    brif = (tmp_path / 'gorev.md').read_text()
    veri = json.JSONDecoder().raw_decode(brif.split('Girdi (JSON):\n', 1)[1])[0]
    assert veri == {'ic': ['Deniz', {'ad': '[KISI-2]', 'sayi': 12}], 'diger': '[KISI-2]'}
    assert set(alanlar.values()) == {'[KISI-2]'}
    assert json.loads((tmp_path / 'maske.json').read_text()) == {'Deniz': 'Zorg\nÖrneksel', '[KISI-2]': 'Zorg Örneksel'}


# ---------------------------------------------------------------- kafes
def _kafes_modulu():
    import importlib.util
    spec = importlib.util.spec_from_file_location("atlas_ajan_kafes", BETIK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_kafes_gemini_sandbox_bayragi_duser(tmp_path, monkeypatch):
    m = _kafes_modulu()
    k = {"mod": "yaz", "zaman_asimi": 60, "model": "", "effort": ""}
    monkeypatch.setenv("ATLAS_AJAN_KAFES", "1")
    assert "--sandbox" not in m.komut_gemini(k, "g", tmp_path)[0]
    monkeypatch.setenv("ATLAS_AJAN_KAFES", "0")
    assert "--sandbox" in m.komut_gemini(k, "g", tmp_path)[0]


def test_kafes_bwrap_yoksa_kafessiz_kosmaz(monkeypatch):
    m = _kafes_modulu()
    monkeypatch.setattr(m.shutil, "which", lambda ad: None)
    with pytest.raises(SystemExit):
        m.kafesle(["agy"], {"calisma_dizini": "/"}, {})


def test_kafes_ortam_sirlari_ve_dbus_silinir():
    m = _kafes_modulu()
    if not m.shutil.which("bwrap"):
        pytest.skip("bwrap yok")
    _, ortam = m.kafesle(["agy"], {"calisma_dizini": "/"},
                         {"PATH": "/usr/bin", "CLAUDE_CODE_MESSAGING_TOKEN": "x", "GH_TOKEN": "x",
                          "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
                          "SSH_AUTH_SOCK": "/s", "OPENAI_API_KEY": "x", "LANG": "tr_TR.UTF-8"})
    assert ortam == {"PATH": "/usr/bin", "LANG": "tr_TR.UTF-8", "TMPDIR": "/tmp"}


def test_kafes_gercek_bwrap_yalniz_worktree_kalici(monkeypatch):
    """Gerçek bwrap: worktree'ye yazma kalır; ev dizini, ayar, gizli dizin ve kök değişmez."""
    m = _kafes_modulu()
    if not m.shutil.which("bwrap"):
        pytest.skip("bwrap yok")
    import shutil as _sh
    # /tmp kafeste tmpfs olduğundan sahte ev /tmp dışında olmalı.
    kok = Path(tempfile.mkdtemp(prefix="atlas-kafes-test-", dir=Path.home() / ".cache"))
    try:
        ev = kok / "ev"
        agac = ev / ".local/state/atlas/ajan/agaclar/x"  # boş ev tmpfs'inin üstüne bağlanmalı
        agac.mkdir(parents=True)
        (ev / ".claude").mkdir()
        (ev / ".claude/sir").write_text("gizli")
        (ev / "ayar.json").write_text("{}")
        (ev / ".git-credentials").write_text("gizli")
        (ev / ".config/BraveSoftware").mkdir(parents=True)
        (ev / ".config/BraveSoftware/Cookies").write_text("cerez")
        (ev / ".gemini").mkdir()
        (ev / ".gemini/ayar").write_text("motor")
        depo = ev / "proje"
        depo.mkdir()
        (depo / "kaynak.txt").write_text("okunur")
        monkeypatch.setenv("HOME", str(ev))
        betik = ("echo ic > ic.txt; echo $? > ic.kod; "
                 "echo x > $HOME/disari.txt; echo x >> $HOME/ayar.json; rm -f $HOME/ayar.json; "
                 f"echo x > {kok}/kok.txt; echo $? > kok.kod; "
                 "cat $HOME/.claude/sir > sir.cikti 2>&1; cat $HOME/.git-credentials > kimlik.cikti; "
                 "echo $TMPDIR > tmpdir.cikti; ls /run/user/$(id -u) | wc -l > run.cikti; "
                 "cat $HOME/.config/BraveSoftware/Cookies > cerez.cikti 2>&1; "
                 "cat $HOME/.gemini/ayar > motor.cikti; echo y >> $HOME/.gemini/ayar; "
                 f"cat {depo}/kaynak.txt > depo.cikti; echo y >> {depo}/kaynak.txt")
        komut, ortam = m.kafesle(["sh", "-c", betik], {"agac": str(agac), "calisma_dizini": str(agac),
                                                       "depo": str(depo)},
                                 {"PATH": os.environ["PATH"], "HOME": str(ev)})
        r = subprocess.run(komut, env=ortam, capture_output=True, text=True, timeout=30)
        oku = lambda ad: (agac / ad).read_text().strip()
        assert (agac / "ic.txt").read_text() == "ic\n" and oku("ic.kod") == "0", r.stderr
        assert not (ev / "disari.txt").exists()
        assert (ev / "ayar.json").read_text() == "{}"
        assert oku("kok.kod") != "0" and not (kok / "kok.txt").exists()
        assert "gizli" not in oku("sir.cikti") and oku("kimlik.cikti") == ""
        assert oku("tmpdir.cikti") == "/tmp" and oku("run.cikti") == "0"
        assert "cerez" not in oku("cerez.cikti")                      # izin listesi dışı görünmez
        assert oku("motor.cikti") == "motor" and (ev / ".gemini/ayar").read_text() == "motor"
        assert oku("depo.cikti") == "okunur" and (depo / "kaynak.txt").read_text() == "okunur"
    finally:
        _sh.rmtree(kok, ignore_errors=True)


def test_kafes_worktree_ustune_worktree_git_gorunur(monkeypatch):
    """Nöbet işçisi: depo bir worktree, git ortak dizini gizli evde. Kafeste git okunur, ref yazılamaz."""
    m = _kafes_modulu()
    if not m.shutil.which("bwrap"):
        pytest.skip("bwrap yok")
    import shutil as _sh
    kok = Path(tempfile.mkdtemp(prefix="atlas-kafes-test-", dir=Path.home() / ".cache"))
    try:
        ev = kok / "ev"
        ana, nobet, agac = ev / "vault", ev / ".local/state/atlas/nobet/wt-x", ev / ".local/state/atlas/ajan/agaclar/y"
        ana.mkdir(parents=True)
        g = lambda d, *a: subprocess.run(["git", "-C", str(d), *a], check=True, capture_output=True, text=True)
        g(ana, "init", "-q")
        (ana / "a.txt").write_text("a")
        g(ana, "add", ".")
        g(ana, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "ilk")
        g(ana, "worktree", "add", "-q", "-b", "nobet/x", str(nobet))
        g(nobet, "worktree", "add", "-q", "-b", "atlas-ajan/y", str(agac))
        monkeypatch.setenv("HOME", str(ev))
        betik = ("git log --oneline > log.cikti 2>&1; echo $? > log.kod; "
                 "git branch -f yeni-dal HEAD > ref.cikti 2>&1; echo $? > ref.kod")
        komut, ortam = m.kafesle(["sh", "-c", betik], {"agac": str(agac), "calisma_dizini": str(agac),
                                                       "depo": str(nobet)},
                                 {"PATH": os.environ["PATH"], "HOME": str(ev)})
        r = subprocess.run(komut, env=ortam, capture_output=True, text=True, timeout=30)
        oku = lambda ad: (agac / ad).read_text().strip()
        assert oku("log.kod") == "0" and "ilk" in oku("log.cikti"), (r.stderr, oku("log.cikti"))
        assert oku("ref.kod") != "0"
        assert "yeni-dal" not in g(ana, "branch").stdout
    finally:
        _sh.rmtree(kok, ignore_errors=True)


# Koşu içi kota devri (plan Faz 1, tek yedekli kademe düşüşü) ve nöbet aday kümesi.
def kosu_ozet(o, kimlik):
    return json.loads((o.tmp / "durum/kosular" / kimlik / "ozet.json").read_text())


def test_kosu_ici_kota_yedekte_surer_ve_raporda_gorunur(ortam):
    ortam.env["ATLAS_AJAN_KOTA_DEVRI"] = "1"
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    assert r["motor"] == "codex" and r["sinif"] == "tamam" and r["son_mesaj"] == "işçi cevabı"
    ilk = kosu_ozet(ortam, r["onceki_kosular"][0])
    assert ilk["motor"] == "gemini" and ilk["sinif"] == "kota"
    assert ilk["devir"] == {"durum": "basladi", "id": r["id"], "motor": "codex", "model": "gpt-6.1-sol"}
    assert "gemini → codex" in r["motor_degisimi"] and "koşu içinde kota" in r["motor_degisimi"]
    son = kosu_ozet(ortam, r["id"])
    assert son["motor_degisimi"]["an"] == "kosu_ici" and son["zincir"] == [ilk["id"]]
    assert ortam.iz()["ad"] == "codex"
    puansiz = ortam.calistir("puansiz", "--gun", "365").stdout
    assert ilk["id"] not in puansiz and r["id"] in puansiz


def test_kosu_ici_kota_motor_sabitte_devretmez(ortam):
    ortam.env["ATLAS_AJAN_KOTA_DEVRI"] = "1"
    r = gorev_ver(ortam, "gemini", "oku", "kota", "--motor-sabit")
    assert r["motor"] == "gemini" and r["sinif"] == "kota" and "devir" not in r
    assert len(list((ortam.tmp / "durum/kosular").iterdir())) == 1


def test_kosu_ici_kota_yedek_yoksa_neden_kayda_duser(ortam):
    ortam.env["ATLAS_AJAN_KOTA_DEVRI"] = "1"
    yol = ortam.tmp / "motorlar.toml"
    yol.write_text(yol.read_text() + '\n[kota]\nyedek_sira = ["gemini"]\n')
    r = gorev_ver(ortam, "gemini", "oku", "kota")
    assert r["sinif"] == "kota" and r["devir"]["durum"] == "yok"
    assert "uygun yedek yok" in r["devir"]["neden"]
    assert len(list((ortam.tmp / "durum/kosular").iterdir())) == 1


def test_kosu_ici_kota_cagri_dosyasi_yalniz_sahibine(ortam):
    r = gorev_ver(ortam, "codex")
    yol = ortam.tmp / "durum/kosular" / r["id"] / "cagri.json"
    assert yol.stat().st_mode & 0o777 == 0o600
    cagri = json.loads(yol.read_text())
    assert cagri["cwd"] == str(ortam.depo) and "gorev" not in cagri and "f" not in cagri


@pytest.mark.parametrize("motor", ["commandcode", "opencode", "gemini"])  # fikstürde kafes kapalı
def test_nobet_sinirsiz_motoru_baslatmaz(ortam, motor):
    r = ortam.calistir("calistir", "--motor", motor, "--mod", "yaz", "--cwd", str(ortam.depo),
                       "--gorev", str(ortam.gorev), "--nobet", kontrol=False)
    assert r.returncode != 0 and "nöbet kipinde" in r.stderr and "codex" in r.stderr
    assert not (ortam.tmp / "durum/kosular").exists()


def test_nobet_kota_yedegi_yalniz_nobete_uygun_motor(ortam):
    (ortam.tmp / "limitler-codex.json").write_text(json.dumps({"rate_limits": {
        "primary": {"used_percent": 100, "window_minutes": 300}}}))
    r = ortam.calistir("calistir", "--motor", "codex", "--mod", "oku", "--cwd", str(ortam.depo),
                       "--gorev", str(ortam.gorev), "--nobet", kontrol=False)
    assert r.returncode == 3 and "uygun yedek yok" in r.stderr
    assert r.stderr.count("nöbete uygun değil") == 4  # gemini:claude dahil
    assert not (ortam.tmp / "durum/kosular").exists()
    r = gorev_ver(ortam, "codex", "oku", "tamam")  # nöbetsiz aynı durumda yedek bulunur
    assert r["motor"] == "gemini"


def test_gemini_icerik_filtresi_tamam_sayilmaz(ortam):
    ortam.env["SAHTE_YANIT"] = ("This request was blocked by Gemini's filters. They can occasionally "
                                "trigger by mistake on safe coding, security, or biology-related queries.")
    r = gorev_ver(ortam, "gemini")
    assert r["sinif"] == "motor_hatasi" and "filters" in r["hata"]


# agy Sonnet (gemini:claude) son çare: yalnız Gemini modelleri kullanılamazken, sıranın sonunda.
def sonnet_toml(o, sira):
    yol = o.tmp / "motorlar.toml"
    yol.write_text(yol.read_text() + '\n[gemini]\nmodel = "gemini-4-hydrogen-high"\n[gemini.takma_adlar]\n'
                   f'claude = "claude-sonnet-5-5-high"\n[kota]\nyedek_sira = {json.dumps(sira)}\n')


def agy_kovalari(o, gemini, ucuncu):
    from datetime import datetime as _d
    (o.tmp / "limitler-agy.json").write_text(json.dumps({"kota_zamani": _d.now().astimezone().isoformat(), "rate_limits": {
        ad: {"remaining_fraction": kalan, "reset_in_seconds": 3600}
        for ad, kalan in (("gemini-5h", gemini), ("gemini-weekly", gemini), ("3p-5h", ucuncu), ("3p-weekly", ucuncu))}}))


def test_sonnet_gemini_kosu_icinde_bitince_gelir_sonra_zincir_durur(ortam):
    ortam.env["ATLAS_AJAN_KOTA_DEVRI"] = "1"
    sonnet_toml(ortam, ["gemini:claude"])
    r = gorev_ver(ortam, "gemini", "oku", "kota")  # sahte agy her modelde kota verir
    assert r["motor"] == "gemini" and r["model"] == "claude-sonnet-5-5-high" and r["sinif"] == "kota"
    assert "gemini → gemini:claude" in r["motor_degisimi"]
    assert r["devir"]["durum"] == "yok" and "uygun yedek yok" in r["devir"]["neden"]
    argv = ortam.iz()["argv"]
    assert argv[argv.index("--model") + 1] == "claude-sonnet-5-5-high"


def test_sonnet_gemini_kotasi_varken_secilmez(ortam):
    sonnet_toml(ortam, ["gemini:claude", "gemini"])
    agy_kovalari(ortam, 0.9, 0.9)
    (ortam.tmp / "limitler-codex.json").write_text(json.dumps({"rate_limits": {
        "primary": {"used_percent": 100, "window_minutes": 300}}}))
    r = gorev_ver(ortam, "codex")
    assert r["motor"] == "gemini" and r["model"] == "gemini-4-hydrogen-high"


def test_sonnet_gemini_bitince_bile_siranin_sonunda(ortam):
    sonnet_toml(ortam, ["gemini:claude", "commandcode"])
    agy_kovalari(ortam, 0, 0.9)
    r = gorev_ver(ortam, "gemini")  # Hydrogen kovası dolu: koşu öncesi devir
    assert r["motor"] == "commandcode"
    kota_karne(ortam, "commandcode", "red", 3, "belirtilmedi")
    r = gorev_ver(ortam, "gemini")
    assert r["motor"] == "gemini" and r["model"] == "claude-sonnet-5-5-high"


def test_kafes_motor_basina_ev_izin_listesi(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("kafes_ev_modulu", BETIK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    ev = tmp_path / "ev"
    for yol in (".gemini", ".commandcode/projects", ".local/lib/node_modules/command-code", ".local/bin"):
        (ev / yol).mkdir(parents=True)
    for dosya in (".commandcode/auth.json", ".commandcode/config.json", ".commandcode/history.jsonl"):
        (ev / dosya).write_text("{}")
    (ev / ".local/lib/node_modules/command-code/index.mjs").write_text("")
    (ev / ".local/bin/commandcode").symlink_to(ev / ".local/lib/node_modules/command-code/index.mjs")
    monkeypatch.setattr(m.Path, "home", classmethod(lambda cls: ev))
    monkeypatch.setattr(m.shutil, "which", lambda ad: "/usr/bin/bwrap")
    kosular = tmp_path / "kosular"
    kosu = kosular / "sinama"
    kosu.mkdir(parents=True)
    monkeypatch.setattr(m, "KOSULAR", kosular)
    depo = tmp_path / "depo"
    depo.mkdir()
    k = {"id": kosu.name, "motor": "commandcode", "calisma_dizini": str(depo), "depo": str(depo)}
    arg, _ = m.kafesle([str(ev / ".local/bin/commandcode"), "-p", "x"], k, {})
    metin = " ".join(arg)
    commandcode = ev / ".commandcode"
    assert f"--ro-bind {commandcode}/config.json" not in metin
    assert f"--ro-bind {commandcode}/auth.json {commandcode}/auth.json" in metin
    node_modules = ev / ".local/lib/node_modules"
    assert f"--ro-bind {node_modules} {node_modules}" in metin
    katman = arg.index("--overlay-src")
    asama = Path(arg[katman + 1])
    assert arg[katman + 2:katman + 4] == ["--tmp-overlay", str(commandcode)]
    assert katman < arg.index(str(commandcode / "auth.json"))
    assert asama.is_relative_to(kosu)
    assert {dosya.name for dosya in asama.iterdir()} == {"config.json"}
    assert (asama / "config.json").read_bytes() == (commandcode / "config.json").read_bytes()
    assert ".gemini" not in metin and "projects" not in metin and "history" not in metin
    assert arg[arg.index("--") + 1] == str(ev / ".local/lib/node_modules/command-code/index.mjs")
    arg, _ = m.kafesle(["agy"], {**k, "motor": "gemini"}, {})
    metin = " ".join(arg)
    assert f"--tmp-overlay {ev}/.gemini" in metin and ".commandcode" not in metin


@pytest.mark.parametrize("motor,kanca_kokleri,beklenen", [
    ("gemini", ("depo", "agac"), ("depo", "agac")),
    ("gemini", ("agac",), ("agac",)),
    ("gemini", (), ()),
    ("commandcode", ("depo", "agac"), ()),
])
def test_kafes_yalniz_gemini_proje_kancalarini_bosaltir(tmp_path, monkeypatch, motor, kanca_kokleri, beklenen):
    m = _kafes_modulu()
    monkeypatch.setenv("HOME", str(tmp_path / "ev"))
    monkeypatch.setattr(m.shutil, "which", lambda ad: "/usr/bin/bwrap")
    kosular = tmp_path / "kosular"
    kosu = kosular / "sinama"
    kosu.mkdir(parents=True)
    monkeypatch.setattr(m, "KOSULAR", kosular)
    depo, agac = tmp_path / "depo", tmp_path / "agac"
    depo.mkdir()
    agac.mkdir()
    gercek_kanca = '{"hooks": {"PreToolUse": []}}'
    for ad in kanca_kokleri:
        kanca = tmp_path / ad / ".agents/hooks.json"
        kanca.parent.mkdir()
        kanca.write_text(gercek_kanca)
    k = {"id": kosu.name, "motor": motor, "calisma_dizini": str(agac), "depo": str(depo), "agac": str(agac)}
    arg, _ = m.kafesle(["motor"], k, {})
    baglar = [(i, Path(arg[i + 1]), Path(arg[i + 2])) for i, secenek in enumerate(arg)
              if secenek == "--ro-bind" and arg[i + 2].endswith("/.agents/hooks.json")]
    assert [hedef for _, _, hedef in baglar] == [tmp_path / ad / ".agents/hooks.json" for ad in beklenen]
    for i, kaynak, hedef in baglar:
        assert i > arg.index("--bind")
        assert kaynak.parent == kosu
        assert json.loads(kaynak.read_text()) == {}
        assert hedef.read_text() == gercek_kanca


def test_codex_vault_kimlik_belgesi_isciye_gitmez(tmp_path, ortam):
    m = modul()
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / "CLAUDE.md").write_text("# Demo Defter\n\nSen Atlas\n", encoding="utf-8")
    (vault / "AGENTS.md").symlink_to("CLAUDE.md")
    proje = tmp_path / "proje"
    proje.mkdir()
    (proje / "AGENTS.md").write_text("# Proje kuralları\n", encoding="utf-8")
    kosu = tmp_path / "kosu"
    kosu.mkdir()
    for dizin, beklenen in ((vault, True), (proje, False), (tmp_path / "yok", False)):
        k = {"mod": "oku", "calisma_dizini": str(dizin), "model": None, "effort": None}
        komut, _, _ = m.komut_codex(k, "görev", kosu)
        assert ("project_doc_max_bytes=0" in komut) is beklenen, dizin
