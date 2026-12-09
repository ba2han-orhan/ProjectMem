#!/usr/bin/env bash
# Atlas bekçisi kurulum/kaldırma betiği.
# Kaynak dizini bu betiğin kendi dizinidir. Varsayılan kök `/` (root gerekli,
# chown yapılır); `--kok <dizin>` test için öneki değiştirir (root şartı ve
# chown yok). `--kaldir` yalnız kurulan dosyaları ve manifesti siler.
set -euo pipefail

KAYNAK="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KOK="/"
KOMUT="kur"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --kok)
      if [ "$#" -lt 2 ]; then
        echo "--kok bir değer ister" >&2
        exit 2
      fi
      KOK="$2"
      shift 2
      ;;
    --kaldir)
      KOMUT="kaldir"
      shift
      ;;
    *)
      echo "bilinmeyen argüman: $1" >&2
      exit 2
      ;;
  esac
done

if [ -z "$KOK" ]; then
  echo "--kok boş olamaz" >&2
  exit 2
fi
KOK="$(realpath -m -- "$KOK")"

# Kök `/` ise önek boş; yollar tek `/` ile birleşsin diye.
if [ "$KOK" = "/" ]; then
  PREFIX=""
else
  PREFIX="$KOK"
fi

CHOWN=0
if [ "$KOK" = "/" ]; then
  if [ "$(id -u)" -ne 0 ]; then
    echo "kök / kurulumu için root gerekli (sudo)" >&2
    exit 1
  fi
  CHOWN=1
fi

LIB_DIR="$PREFIX/usr/local/lib/atlas-bekci"
ETC_DIR="$PREFIX/etc/claude-code"
GITCONFIG="$PREFIX/etc/gitconfig"
MANIFEST="$LIB_DIR/manifest.json"

BEKCI_KAYNAK="$KAYNAK/bekci.py"
IZINLI_KAYNAK="$KAYNAK/izinli-uzaklar.txt"
AYAR_KAYNAK="$KAYNAK/managed-settings.json"
PREPUSH_KAYNAK="$KAYNAK/pre-push"
KALDIR_KAYNAK="$KAYNAK/kur.sh"

kaynak_dogrula() {
  for f in "$BEKCI_KAYNAK" "$IZINLI_KAYNAK" "$AYAR_KAYNAK" "$PREPUSH_KAYNAK" "$KALDIR_KAYNAK"; do
    if [ -L "$f" ] || [ ! -f "$f" ]; then
      echo "kaynak dosya güvenli değil (sembolik bağ ya da düzenli dosya değil): $f" >&2
      return 1
    fi
  done
}

hedef_dogrula() {
  if [ -L "$LIB_DIR" ]; then
    echo "hedef dizin sembolik bağ: $LIB_DIR" >&2
    return 1
  fi
  for f in "$LIB_DIR/bekci.py" "$LIB_DIR/izinli-uzaklar.txt" "$LIB_DIR/kaldir.sh" \
           "$LIB_DIR/pre-push" "$LIB_DIR/manifest.json"; do
    if [ -L "$f" ]; then
      echo "hedef dosya sembolik bağ: $f" >&2
      return 1
    fi
  done
}

# Hedef managed-settings, manifestte kayıtlı (bizim kurduğumuz) hash'le aynı mı?
bizim_ayar_mi() {
  [ -f "$MANIFEST" ] && [ ! -L "$MANIFEST" ] || return 1
  local beklenen mevcut
  beklenen="$(python3 -I - "$MANIFEST" "$ETC_DIR/managed-settings.json" <<'PY'
import json, os, sys
try:
    veri = json.load(open(sys.argv[1], encoding="utf-8"))
    for k, v in (veri.get("dosyalar") or {}).items():
        if os.path.normpath(str(k)) == os.path.normpath(sys.argv[2]):
            print(v)
            break
except Exception:
    pass
PY
)" || return 1
  mevcut="$(sha256sum -- "$ETC_DIR/managed-settings.json" | cut -d' ' -f1)" || return 1
  [ -n "$beklenen" ] && [ "$mevcut" = "$beklenen" ]
}

kur() {
  kaynak_dogrula || exit 1
  hedef_dogrula || exit 1

  # managed-settings hedefte varsa ve kaynağımızla aynı değilse üzerine yazma.
  if [ -e "$ETC_DIR/managed-settings.json" ] || [ -L "$ETC_DIR/managed-settings.json" ]; then
    if [ -L "$ETC_DIR/managed-settings.json" ]; then
      echo "hedef managed-settings.json sembolik bağ; üzerine yazılmadı" >&2
      exit 1
    fi
    # Kaynakla aynı değilse yalnız önceki kurulumumuzun (manifest hash'i) üstüne yazılır.
    if ! cmp -s "$ETC_DIR/managed-settings.json" "$AYAR_KAYNAK" && ! bizim_ayar_mi; then
      echo "hedef managed-settings.json farklı; üzerine yazılmadı" >&2
      exit 1
    fi
  fi

  mkdir -p "$LIB_DIR" "$ETC_DIR"

  # install -T hedefi dosya sayar; sembolik bağı izlemez.
  install -m 0755 -T "$BEKCI_KAYNAK" "$LIB_DIR/bekci.py"
  install -m 0644 -T "$IZINLI_KAYNAK" "$LIB_DIR/izinli-uzaklar.txt"
  install -m 0755 -T "$KALDIR_KAYNAK" "$LIB_DIR/kaldir.sh"
  install -m 0755 -T "$PREPUSH_KAYNAK" "$LIB_DIR/pre-push"
  install -m 0644 -T "$AYAR_KAYNAK" "$ETC_DIR/managed-settings.json"

  if [ "$CHOWN" -eq 1 ]; then
    chown root:root "$LIB_DIR/bekci.py" "$LIB_DIR/izinli-uzaklar.txt" \
      "$LIB_DIR/kaldir.sh" "$LIB_DIR/pre-push" "$ETC_DIR/managed-settings.json"
  fi

  # git pre-push kancası (yapılandırma tabanlı); diğer ayarlara dokunmaz.
  git config --file "$GITCONFIG" hook.atlas-bekci.event pre-push
  git config --file "$GITCONFIG" hook.atlas-bekci.command /usr/local/lib/atlas-bekci/pre-push
  if [ "$CHOWN" -eq 1 ]; then
    chown root:root "$GITCONFIG"
  fi

  {
    echo "{"
    echo "  \"kurulum\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\","
    echo "  \"dosyalar\": {"
    echo "    \"$LIB_DIR/bekci.py\": \"$(sha256sum "$LIB_DIR/bekci.py" | cut -d' ' -f1)\","
    echo "    \"$LIB_DIR/izinli-uzaklar.txt\": \"$(sha256sum "$LIB_DIR/izinli-uzaklar.txt" | cut -d' ' -f1)\","
    echo "    \"$LIB_DIR/kaldir.sh\": \"$(sha256sum "$LIB_DIR/kaldir.sh" | cut -d' ' -f1)\","
    echo "    \"$LIB_DIR/pre-push\": \"$(sha256sum "$LIB_DIR/pre-push" | cut -d' ' -f1)\","
    echo "    \"$ETC_DIR/managed-settings.json\": \"$(sha256sum "$ETC_DIR/managed-settings.json" | cut -d' ' -f1)\""
    echo "  }"
    echo "}"
  } > "$MANIFEST"
  chmod 0644 "$MANIFEST"
  if [ "$CHOWN" -eq 1 ]; then
    chown root:root "$MANIFEST"
  fi
}

kaldir() {
  hata=0

  # managed-settings yalnız bizim kurulumumuza aitse silinir.
  if [ -e "$ETC_DIR/managed-settings.json" ] || [ -L "$ETC_DIR/managed-settings.json" ]; then
    beklenen=""
    if [ -f "$MANIFEST" ] && [ ! -L "$MANIFEST" ]; then
      beklenen="$(python3 - "$MANIFEST" "$ETC_DIR/managed-settings.json" <<'PY'
import json
import os
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as f:
        veri = json.load(f)
    dosyalar = veri.get("dosyalar", {}) if isinstance(veri, dict) else {}
    hedef = os.path.normpath(sys.argv[2])
    for anahtar, ozet in dosyalar.items():
        if os.path.normpath(str(anahtar)) == hedef:
            print(ozet)
            break
except Exception:
    pass
PY
)" || beklenen=""
    fi
    mevcut="$(sha256sum -- "$ETC_DIR/managed-settings.json" 2>/dev/null | cut -d' ' -f1)" || mevcut=""
    if [ -z "$beklenen" ] || [ "$mevcut" != "$beklenen" ]; then
      echo "managed-settings.json bizim kurulumumuza ait değil; silinmedi: $ETC_DIR/managed-settings.json" >&2
      hata=1
    else
      rm -f -- "$ETC_DIR/managed-settings.json"
    fi
  fi

  rm -f -- "$LIB_DIR/bekci.py" "$LIB_DIR/izinli-uzaklar.txt" "$LIB_DIR/kaldir.sh" \
    "$LIB_DIR/pre-push" "$MANIFEST"

  if [ -f "$GITCONFIG" ]; then
    git config --file "$GITCONFIG" --remove-section hook.atlas-bekci 2>/dev/null || true
    if [ ! -s "$GITCONFIG" ]; then
      rm -f -- "$GITCONFIG"
    fi
  fi

  rmdir -- "$LIB_DIR" 2>/dev/null || true
  rmdir -- "$ETC_DIR" 2>/dev/null || true

  return "$hata"
}

case "$KOMUT" in
  kur) kur ;;
  kaldir) kaldir ;;
esac
