#!/usr/bin/env python3
"""Puanlanmamış atlas-ajan koşuları için test kancası.

- Argümansız (SessionStart): puansız koşuları ve süresi dolanların sayısını hatırlatır.
- `stop` (Stop): bu oturumda bitmiş ama puanlanmamış koşu varsa turu bir kez geri çevirir.
  `stop_hook_active` doluysa ikinci kez çevirmez.
  Koşunun `oturum` alanı `CLAUDE_CODE_SESSION_ID`'dir, Stop girdisindeki `session_id` ile eşleşir.

İkisi de `BEYIN_INVOKED_BY` doluysa (işçi/hafıza koşusu) sessiz kalır ve asla oturumu bozmaz.
"""
import json
import os
import subprocess
import sys

ATLAS_AJAN = "atlas-ajan"
KAPAT = ("`atlas-ajan puanla <id> kabul|kismi|red ... --kalite N --halu N` ya da "
         "`atlas-ajan muaf <id> \"neden\"`")


def ajan(*arg: str) -> str:
    try:
        sonuc = subprocess.run([ATLAS_AJAN, "puansiz", *arg], capture_output=True, text=True, timeout=4)
    except (OSError, subprocess.SubprocessError):
        return ""
    return sonuc.stdout.strip() if sonuc.returncode == 0 else ""


def acilis() -> int:
    metin = ajan("--kisa")
    if not metin:
        return 0
    metin = "[Puansız Koşu] " + metin + "\nDeniz'e ilk yanıtta tek satırla söyle. Kapatmak için: " + KAPAT + "."
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": metin}},
                     ensure_ascii=False))
    return 0


def stop() -> int:
    try:
        girdi = json.loads(sys.stdin.read() or "{}")
    except (ValueError, OSError):
        return 0
    if not isinstance(girdi, dict) or girdi.get("stop_hook_active") is True:
        return 0
    oturum = str(girdi.get("session_id") or "").strip()
    if not oturum:
        return 0
    try:
        liste = json.loads(ajan("--oturum", oturum) or "[]")
    except ValueError:
        return 0
    if not liste:
        return 0
    satirlar = [f"- {x.get('id')} {x.get('motor')} {x.get('gorevtipi')} {x.get('etiket') or ''}".rstrip()
                for x in liste[-8:]]
    neden = (f"[Puan kapısı] Bu oturumda {len(liste)} dış koşu bitti ama puanlanmadı:\n" + "\n".join(satirlar)
             + "\nÇıktıyı okuduysan puanla; okumadıysan ya da yapay koşuysa gerekçeyle muaf tut: " + KAPAT
             + ". Puanlanmamış koşu 'bitti' sayılmaz.")
    print(json.dumps({"decision": "block", "reason": neden}, ensure_ascii=False))
    return 0


def main() -> int:
    if os.environ.get("BEYIN_INVOKED_BY"):
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == "stop":
        return stop()
    return acilis()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)  # hook asla oturumu bozmasın
