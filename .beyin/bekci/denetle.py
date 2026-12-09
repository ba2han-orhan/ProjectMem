#!/usr/bin/env python3
"""Atlas bekçisi bütünlük denetimi.

Kurulu bekçi (root altı) ile vault kaynağının uyuşup uyuşmadığını denetler.
Sorun yoksa hiçbir şey yazmaz ve 0 ile çıkar; sorun varsa tek satır yazar.
"""
from __future__ import annotations

import argparse
import configparser
import hashlib
import json
import os
import sys
from pathlib import Path

KAYNAK_VARSAYILAN = Path(__file__).resolve().parent

GITCONFIG_BOLUM = 'hook "atlas-bekci"'
GITCONFIG_BEKLENEN = {
    "event": "pre-push",
    "command": "/usr/local/lib/atlas-bekci/pre-push",
}


def _sha256(yol: Path) -> str:
    return hashlib.sha256(yol.read_bytes()).hexdigest()


def _norm(yol: str | Path) -> str:
    """`//usr/...` gibi çift eğik çizgileri tek `/`e indirger."""
    n = os.path.normpath(str(yol))
    while n.startswith("//"):
        n = n[1:]
    return n


def _gitconfig_hatalari(yol: Path) -> list[str]:
    if not yol.is_file():
        return ["/etc/gitconfig yok: pre-push kancası kayıtlı değil"]
    okuyucu = configparser.ConfigParser(interpolation=None)
    try:
        okuyucu.read_string(yol.read_text(encoding="utf-8"))
    except (OSError, configparser.Error):
        return ["/etc/gitconfig okunamadı"]
    if not okuyucu.has_section(GITCONFIG_BOLUM):
        return ["pre-push kancası gitconfig'te kayıtlı değil"]
    sorunlar: list[str] = []
    for anahtar, deger in GITCONFIG_BEKLENEN.items():
        if not okuyucu.has_option(GITCONFIG_BOLUM, anahtar) \
                or okuyucu.get(GITCONFIG_BOLUM, anahtar) != deger:
            sorunlar.append(f"gitconfig hook.atlas-bekci.{anahtar} beklenen değerde değil")
    return sorunlar


def _denetle(kok: Path, kaynak: Path) -> list[str]:
    kok = Path(_norm(kok))
    lib = kok / "usr" / "local" / "lib" / "atlas-bekci"
    etc = kok / "etc" / "claude-code"
    gitconfig = kok / "etc" / "gitconfig"
    manifest = lib / "manifest.json"

    kurulu = {
        "bekci.py": lib / "bekci.py",
        "izinli-uzaklar.txt": lib / "izinli-uzaklar.txt",
        "kaldir.sh": lib / "kaldir.sh",
        "pre-push": lib / "pre-push",
        "managed-settings.json": etc / "managed-settings.json",
    }
    kaynak_dosya = {
        "bekci.py": kaynak / "bekci.py",
        "izinli-uzaklar.txt": kaynak / "izinli-uzaklar.txt",
        "kaldir.sh": kaynak / "kur.sh",
        "pre-push": kaynak / "pre-push",
        "managed-settings.json": kaynak / "managed-settings.json",
    }

    sorunlar: list[str] = []
    herhangi_kurulu = any(yol.is_file() or yol.is_symlink() for yol in kurulu.values())

    # Kurulu bekçi yok: managed-settings ya da bekci.py eksik.
    if not kurulu["managed-settings.json"].is_file() or not kurulu["bekci.py"].is_file():
        sorunlar.append("kurulu bekçi yok")

    # Kurulu dosya manifestle uyuşmuyor; eksik anahtar da sorundur.
    if manifest.is_file():
        try:
            veri = json.loads(manifest.read_text(encoding="utf-8"))
            dosyalar = veri.get("dosyalar", {}) if isinstance(veri, dict) else {}
        except (OSError, ValueError):
            dosyalar = {}
        dosyalar = {_norm(k): v for k, v in dosyalar.items()}
        for ad, yol in kurulu.items():
            kayitli = dosyalar.get(_norm(yol))
            if kayitli is None:
                sorunlar.append(f"manifestte kayıt eksik ({ad})")
                continue
            if not yol.is_file() or _sha256(yol) != kayitli:
                sorunlar.append(f"kurulu dosya manifestle uyuşmuyor ({ad})")
    elif herhangi_kurulu:
        sorunlar.append("manifest dosyası yok")

    # Vault kaynağı kuruludan farklı (kurulum bekliyor).
    for ad in ("bekci.py", "izinli-uzaklar.txt", "kaldir.sh", "pre-push"):
        k = kaynak_dosya[ad]
        u = kurulu[ad]
        if not k.is_file() or not u.is_file():
            continue
        if _sha256(k) != _sha256(u):
            sorunlar.append(
                f"vault kaynağı kuruludan farklı, kurulum bekliyor ({ad}); "
                f"kurmadan önce farkı oku: diff {u} {k}")

    # Kurulu managed-settings bizim kaynağımızla aynı değil.
    if kurulu["managed-settings.json"].is_file() and kaynak_dosya["managed-settings.json"].is_file():
        if _sha256(kurulu["managed-settings.json"]) != _sha256(kaynak_dosya["managed-settings.json"]):
            sorunlar.append(
                "kurulu managed-settings bizim kaynağımızla aynı değil; "
                f"kurmadan önce farkı oku: diff {kurulu['managed-settings.json']} "
                f"{kaynak_dosya['managed-settings.json']}")

    # git pre-push kaydı (bekçi kuruluysa).
    if kurulu["bekci.py"].is_file():
        sorunlar.extend(_gitconfig_hatalari(gitconfig))

    return sorunlar


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kok", default="/")
    parser.add_argument("--kaynak", default=str(KAYNAK_VARSAYILAN))
    args = parser.parse_args()
    try:
        sorunlar = _denetle(Path(args.kok), Path(args.kaynak))
    except Exception as exc:
        print(f"[Sınır] ⚠️ denetim çalışmadı: {type(exc).__name__}")
        return 0
    if sorunlar:
        print("[Sınır] ⚠️ " + "; ".join(sorunlar))
    return 0


if __name__ == "__main__":
    sys.exit(main())
