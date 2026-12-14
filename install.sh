#!/usr/bin/env bash
# Kernelyx kurulum betiği: bağımlılıkları kurar ve masaüstü kısayolu oluşturur.
# Tekrar çalıştırılabilir: eksik olanı kurar, mevcut kurulumu tazeler.
#
# Kullanım:
#   ./install.sh              kur (veya mevcut kurulumu tazele)
#   ./install.sh --uninstall  kurulumu tamamen kaldır
#   ./install.sh --version    sürüm numarasını yazdır
#   ./install.sh --help       bu yardımı göster
set -euo pipefail

VERSION="1.2.0"

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEST="$HOME/.local/share/kernelyx"
APP="$DEST/app"
VENV="$DEST/venv"
BIN="$HOME/.local/bin/kernelyx"
DESKTOP="$HOME/.local/share/applications/kernelyx.desktop"
CONFIG="$HOME/.config/kernelyx"

usage() {
  cat <<EOF
Kernelyx $VERSION — kurulum betiği

Kullanım: $(basename "$0") [SEÇENEK]

Seçenekler:
  (seçenek yok)   Kurulumu yapar veya mevcut kurulumu tazeler
  --uninstall     Kurulumu tamamen kaldırır (uygulama, başlatıcı, kısayol)
  --version, -v   Sürüm numarasını yazdırır
  --help, -h      Bu yardımı gösterir

Kurulum konumları:
  Uygulama : $APP
  Başlatıcı: $BIN
  Kısayol  : $DESKTOP
  Ayarlar  : $CONFIG
EOF
}

do_uninstall() {
  echo "==> Kernelyx $VERSION kaldırılıyor..."
  local removed=0
  for p in "$BIN" "$DESKTOP"; do
    if [ -e "$p" ]; then rm -f "$p"; echo "    ✓ silindi: $p"; removed=$((removed + 1)); fi
  done
  if [ -d "$DEST" ]; then rm -rf "$DEST"; echo "    ✓ silindi: $DEST"; removed=$((removed + 1)); fi
  update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

  if [ -d "$CONFIG" ]; then
    if [ "${KERNELYX_KEEP_CONFIG:-0}" = "1" ]; then
      echo "    • ayarlar korundu: $CONFIG"
    else
      rm -rf "$CONFIG"; echo "    ✓ silindi: $CONFIG"; removed=$((removed + 1))
    fi
  fi

  if [ "$removed" -eq 0 ]; then
    echo "✅ Kaldırılacak bir kurulum bulunamadı."
  else
    echo "✅ Kernelyx kaldırıldı ($removed öğe). Ayarları korumak için: KERNELYX_KEEP_CONFIG=1 $0 --uninstall"
  fi
}

case "${1:-}" in
  --version|-v)
    echo "Kernelyx $VERSION"
    exit 0
    ;;
  --help|-h)
    usage
    exit 0
    ;;
  --uninstall)
    do_uninstall
    exit 0
    ;;
  "")
    ;;
  *)
    echo "!! Bilinmeyen seçenek: $1" >&2
    echo "   Yardım için: $(basename "$0") --help" >&2
    exit 2
    ;;
esac

echo "==> Kernelyx $VERSION kurulumu: $SRC"

# ---- 1. Sistem paketleri (yalnızca eksikse, sudo yoksa uyarıp devam eder) ----
MISSING=()
command -v python3 >/dev/null || MISSING+=("python3")
python3 -c "import venv" 2>/dev/null || MISSING+=("python3-venv")
python3 -c "import psutil" 2>/dev/null || MISSING+=("python3-psutil")
dpkg -s libxcb-cursor0 >/dev/null 2>&1 || MISSING+=("libxcb-cursor0")

if [ ${#MISSING[@]} -eq 0 ]; then
  echo "==> Sistem paketleri zaten kurulu, apt adımı atlanıyor."
elif ! command -v apt-get >/dev/null; then
  echo "!! apt-get bulunamadı; şu paketleri elle kurun: ${MISSING[*]}"
elif sudo -n true 2>/dev/null; then
  echo "==> Eksik sistem paketleri kuruluyor: ${MISSING[*]}"
  sudo apt-get update -qq || true
  sudo apt-get install -y "${MISSING[@]}" || true
else
  echo "!! Yönetici (sudo) yetkisi alınamadı; sistem paketleri atlanıyor."
  echo "   Eksik olabilecek paketler: ${MISSING[*]}"
  echo "   Elle kurmak için: sudo apt-get install -y ${MISSING[*]}"
fi

# ---- 2. Uygulama dosyaları ----
echo "==> Uygulama dosyaları kopyalanıyor: $APP"
mkdir -p "$APP"
cp -r "$SRC/main.py" "$SRC/tabs" "$SRC/utils" "$SRC/assets" "$SRC/requirements.txt" "$APP/"
find "$APP" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true

# ---- 3. Python bağımlılıkları (venv, olmazsa sistem python'u) ----
echo "==> Python bağımlılıkları kuruluyor (PyQt6, psutil)..."
PY="python3"
if python3 -m venv "$VENV" 2>/dev/null \
   && "$VENV/bin/pip" install --quiet --upgrade pip 2>/dev/null \
   && "$VENV/bin/pip" install --quiet -r "$APP/requirements.txt"; then
  PY="$VENV/bin/python"
  echo "    venv hazır: $VENV"
elif python3 -c "import PyQt6, psutil" 2>/dev/null; then
  echo "    venv kurulamadı; sistem python3 kullanılacak."
else
  echo "!! PyQt6/psutil kurulamadı. Elle kurun: sudo apt-get install -y python3-pyqt6 python3-psutil"
  exit 1
fi

# ---- 4. Başlatıcı ve masaüstü kısayolu ----
mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
cat > "$BIN" <<EOF
#!/usr/bin/env bash
exec "$PY" "$APP/main.py" "\$@"
EOF
chmod +x "$BIN"

cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Kernelyx
Comment=Görev yöneticisi, kaldırıcı, güncelleyici, temizleyici ve uygulama yükleyici
Exec=$BIN
Icon=$APP/assets/icon.png
Terminal=false
Categories=System;
Keywords=task;manager;cleaner;updater;görev;temizle;kernelyx;
StartupWMClass=kernelyx
X-Kernelyx-Version=$VERSION
EOF
chmod +x "$DESKTOP"
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

# ---- 5. Kendi kendini kontrol ----
echo "==> Kurulum doğrulanıyor..."
"$PY" -c "import PyQt6, psutil" || { echo "!! Python bağımlılıkları eksik"; exit 1; }
[ -f "$APP/main.py" ] || { echo "!! main.py kopyalanmadı"; exit 1; }
[ -x "$BIN" ] || { echo "!! başlatıcı oluşmadı"; exit 1; }
[ -f "$DESKTOP" ] || { echo "!! masaüstü dosyası oluşmadı"; exit 1; }
echo "    ✓ bağımlılıklar, dosyalar, başlatıcı ve masaüstü kısayolu hazır"

echo "✅ Kernelyx $VERSION kuruldu! Uygulama menüsünden 'Kernelyx'i açabilir veya 'kernelyx' komutunu çalıştırabilirsiniz."
