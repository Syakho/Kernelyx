"""Sekme 5: Uygulama Yükleyici."""
import getpass
import os
import shlex
import shutil

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLineEdit, QListWidget, QMessageBox, QProgressBar,
                             QScrollArea, QVBoxLayout, QWidget)

from utils import system_info as si
from utils.i18n import tr
from utils.sudo_helper import Cmd, run_commands
from utils.widgets import Card, LogView, label, make_button, set_prop
from utils.workers import run_async

CURL = "command -v curl >/dev/null || apt-get install -y curl"
GPG = "command -v gpg >/dev/null || apt-get install -y gnupg"
USER = getpass.getuser()


def repo(key_url, keyring, line, listfile, pkg, dearmor=True):
    key = f"curl -fsSL {key_url} | gpg --dearmor --yes -o {keyring}" if dearmor else f"curl -fsSLo {keyring} {key_url}"
    return "\n".join(["set -e", CURL, GPG, key, f"echo '{line}' > /etc/apt/sources.list.d/{listfile}",
                      "apt-get update", f"apt-get install -y {pkg}"])


def A(id_, name, emoji, desc, cat, method, pkg, check=None, tags=(), script=None, sudo=True):
    return {"id": id_, "name": name, "emoji": emoji, "desc": desc, "cat": cat, "method": method, "pkg": pkg,
            "check": check or [(method if method in ("apt", "flatpak", "snap") else "bin", pkg.split()[0] if pkg else id_)],
            "tags": set(tags), "script": script, "sudo": sudo}


P, G = "personal", "general"
NOTION_DESKTOP = ("mkdir -p ~/.local/share/applications && cat > ~/.local/share/applications/notion-web.desktop <<'EOF'\n"
                  "[Desktop Entry]\nType=Application\nName=Notion (Web)\nExec=xdg-open https://www.notion.so\n"
                  "Icon=web-browser\nCategories=Office;\nEOF")

APPS = [
    # Tarayıcılar
    A("brave", "Brave", "🦁", "Gizlilik odaklı, reklam engelleyicili hızlı tarayıcı.", "Tarayıcılar", "script", "brave-browser",
      [("apt", "brave-browser"), ("flatpak", "com.brave.Browser")], (P,),
      repo("https://brave-browser-apt-release.s3.brave.com/brave-browser-archive-keyring.gpg",
           "/usr/share/keyrings/brave-browser-archive-keyring.gpg",
           "deb [signed-by=/usr/share/keyrings/brave-browser-archive-keyring.gpg] https://brave-browser-apt-release.s3.brave.com/ stable main",
           "brave-browser-release.list", "brave-browser", dearmor=False)),
    A("chrome", "Google Chrome", "🌐", "Google'ın popüler web tarayıcısı.", "Tarayıcılar", "deb", "google-chrome-stable",
      [("apt", "google-chrome-stable")], (), "set -e\n" + CURL + "\ncurl -fsSL -o /tmp/google-chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb"
      "\napt-get install -y /tmp/google-chrome.deb\nrm -f /tmp/google-chrome.deb"),
    A("firefox", "Firefox", "🦊", "Mozilla'nın açık kaynaklı tarayıcısı.", "Tarayıcılar", "apt", "firefox",
      [("apt", "firefox"), ("snap", "firefox"), ("flatpak", "org.mozilla.firefox")], (G,)),
    A("edge", "Microsoft Edge", "🌊", "Microsoft'un Chromium tabanlı tarayıcısı.", "Tarayıcılar", "script", "microsoft-edge-stable",
      [("apt", "microsoft-edge-stable")], (), repo("https://packages.microsoft.com/keys/microsoft.asc", "/usr/share/keyrings/microsoft-edge.gpg",
      "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-edge.gpg] https://packages.microsoft.com/repos/edge stable main",
      "microsoft-edge.list", "microsoft-edge-stable")),
    A("vivaldi", "Vivaldi", "🎻", "Son derece özelleştirilebilir tarayıcı.", "Tarayıcılar", "script", "vivaldi-stable",
      [("apt", "vivaldi-stable")], (), repo("https://repo.vivaldi.com/archive/linux_signing_key.pub", "/usr/share/keyrings/vivaldi.gpg",
      "deb [arch=amd64 signed-by=/usr/share/keyrings/vivaldi.gpg] https://repo.vivaldi.com/archive/deb/ stable main",
      "vivaldi.list", "vivaldi-stable")),
    # Medya
    A("spotify", "Spotify", "🎧", "Milyonlarca şarkı ve podcast.", "Medya", "flatpak", "com.spotify.Client", tags=(P,)),
    A("vlc", "VLC", "🎬", "Neredeyse her formatı oynatan medya oynatıcı.", "Medya", "apt", "vlc", tags=(P, G)),
    A("mpv", "MPV", "▶️", "Hafif ve güçlü komut satırı tabanlı oynatıcı.", "Medya", "apt", "mpv"),
    A("celluloid", "Celluloid", "🎞️", "MPV için modern GTK arayüzü.", "Medya", "apt", "celluloid"),
    A("rhythmbox", "Rhythmbox", "🎵", "GNOME müzik çalar ve kitaplık yöneticisi.", "Medya", "apt", "rhythmbox"),
    A("obs", "OBS Studio", "🔴", "Ekran kaydı ve canlı yayın.", "Medya", "flatpak", "com.obsproject.Studio", tags=(G,)),
    A("gimp", "GIMP", "🖌️", "Gelişmiş görüntü düzenleyici.", "Medya", "flatpak", "org.gimp.GIMP", tags=(G,)),
    # Oyun
    A("steam", "Steam", "🎮", "Valve'ın oyun platformu (32-bit destekli).", "Oyun", "script", "steam-installer",
      [("apt", "steam-installer"), ("apt", "steam"), ("flatpak", "com.valvesoftware.Steam"), ("bin", "steam")], (P,),
      "set -e\ndpkg --add-architecture i386\necho 'steam steam/question select I AGREE' | debconf-set-selections\n"
      "echo 'steam steam/license note ' | debconf-set-selections\napt-get update\napt-get install -y steam-installer"),
    A("bottles", "Bottles", "🍷", "Windows uygulamalarını Wine ile çalıştırın.", "Oyun", "flatpak", "com.usebottles.bottles"),
    A("lutris", "Lutris", "🕹️", "Açık oyun platformu yöneticisi.", "Oyun", "flatpak", "net.lutris.Lutris"),
    A("gamemode", "GameMode", "⚡", "Oyun sırasında sistem performansını artırır.", "Oyun", "apt", "gamemode", tags=(P,)),
    A("protonup", "ProtonUp-Qt", "🧪", "Proton-GE / Wine-GE sürümlerini yönetin.", "Oyun", "flatpak", "net.davidotek.pupgui2", tags=(P,)),
    A("heroic", "Heroic Games Launcher", "🛡️", "Epic, GOG ve Amazon oyunları için başlatıcı.", "Oyun", "flatpak", "com.heroicgameslauncher.hgl", tags=(P,)),
    A("mangohud", "MangoHud", "📈", "Oyun içi FPS ve donanım göstergesi.", "Oyun", "apt", "mangohud", tags=(P,)),
    # Üretkenlik
    A("libreoffice", "LibreOffice", "📄", "Eksiksiz ücretsiz ofis paketi.", "Üretkenlik", "apt", "libreoffice", tags=(G,)),
    A("onlyoffice", "OnlyOffice", "📊", "MS Office uyumlu ofis paketi.", "Üretkenlik", "flatpak", "org.onlyoffice.desktopeditors"),
    A("obsidian", "Obsidian", "💎", "Markdown tabanlı not alma ve bilgi yönetimi.", "Üretkenlik", "flatpak", "md.obsidian.Obsidian"),
    A("notion", "Notion (Web)", "🗒️", "Notion'u tarayıcıda açan masaüstü kısayolu.", "Üretkenlik", "web", "",
      [("file", "~/.local/share/applications/notion-web.desktop")], (), NOTION_DESKTOP, sudo=False),
    A("thunderbird", "Thunderbird", "📧", "Açık kaynaklı e-posta istemcisi.", "Üretkenlik", "apt", "thunderbird"),
    # Geliştirme
    A("vscode", "VS Code", "💻", "Microsoft'un popüler kod düzenleyicisi.", "Geliştirme", "script", "code",
      [("apt", "code"), ("flatpak", "com.visualstudio.code")], (P,),
      repo("https://packages.microsoft.com/keys/microsoft.asc", "/usr/share/keyrings/packages.microsoft.gpg",
           "deb [arch=amd64,arm64,armhf signed-by=/usr/share/keyrings/packages.microsoft.gpg] https://packages.microsoft.com/repos/code stable main",
           "vscode.list", "code")),
    A("neovim", "Neovim", "📝", "Modern Vim tabanlı metin düzenleyici.", "Geliştirme", "apt", "neovim"),
    A("git", "Git", "🌿", "Dağıtık sürüm kontrol sistemi.", "Geliştirme", "apt", "git", tags=(G,)),
    A("docker", "Docker", "🐳", "Konteyner platformu (kullanıcınız docker grubuna eklenir).", "Geliştirme", "script", "docker.io",
      [("apt", "docker.io"), ("apt", "docker-ce")], (), f"set -e\napt-get install -y docker.io\nusermod -aG docker {shlex.quote(USER)}"),
    A("pip", "Python pip", "🐍", "Python paket yöneticisi ve venv.", "Geliştirme", "apt", "python3-pip python3-venv", [("apt", "python3-pip")]),
    # Güvenlik
    A("gufw", "Gufw", "🧱", "Kolay kullanımlı grafik güvenlik duvarı.", "Güvenlik", "apt", "gufw", tags=(G,)),
    A("clamav", "ClamAV", "🦠", "Açık kaynaklı antivirüs (ClamTk arayüzüyle).", "Güvenlik", "apt", "clamav clamtk", [("apt", "clamav")]),
    A("keepassxc", "KeePassXC", "🔑", "Çevrimdışı şifre yöneticisi.", "Güvenlik", "apt", "keepassxc", tags=(G,)),
    A("bitwarden", "Bitwarden", "🔐", "Bulut senkronizasyonlu şifre yöneticisi.", "Güvenlik", "flatpak", "com.bitwarden.desktop"),
    # İletişim
    A("discord", "Discord", "💬", "Oyuncular ve topluluklar için sohbet.", "İletişim", "flatpak", "com.discordapp.Discord", tags=(P,)),
    A("telegram", "Telegram", "✈️", "Hızlı ve güvenli mesajlaşma.", "İletişim", "flatpak", "org.telegram.desktop", tags=(P,)),
    A("signal", "Signal", "🔵", "Uçtan uca şifreli mesajlaşma.", "İletişim", "flatpak", "org.signal.Signal"),
    A("slack", "Slack", "💼", "Ekip iletişim platformu.", "İletişim", "flatpak", "com.slack.Slack"),
    # Sistem Araçları
    A("abdm", "AB Download Manager", "⬇️", "Hızlı ve modern indirme yöneticisi.", "Sistem Araçları", "flatpak",
      "com.abdownloadmanager.DownloadManager", tags=(P,)),
    A("timeshift", "Timeshift", "⏱️", "Sistem anlık görüntüsü ve geri yükleme.", "Sistem Araçları", "apt", "timeshift", tags=(P, G)),
    A("bleachbit", "BleachBit", "🧽", "Disk alanı temizleyici ve gizlilik aracı.", "Sistem Araçları", "apt", "bleachbit"),
    A("htop", "htop", "📟", "Etkileşimli terminal süreç görüntüleyici.", "Sistem Araçları", "apt", "htop"),
    A("neofetch", "Neofetch", "🖥️", "Terminalde sistem bilgisi gösterir.", "Sistem Araçları", "apt", "neofetch"),
    A("stacer", "Stacer", "📉", "Sistem optimize edici ve izleyici.", "Sistem Araçları", "apt", "stacer"),
    A("nvidia", "NVIDIA Sürücüleri", "🟩", "RTX ekran kartınız için önerilen sürücüyü kurar (ubuntu-drivers).", "Sistem Araçları",
      "script", "", [("bin", "nvidia-smi")], (P,), "command -v ubuntu-drivers >/dev/null || apt-get install -y ubuntu-drivers-common\n"
      "ubuntu-drivers install || ubuntu-drivers autoinstall"),
    A("flameshot", "Flameshot", "📸", "Güçlü ekran görüntüsü aracı.", "Sistem Araçları", "apt", "flameshot", tags=(G,)),
    A("qbittorrent", "qBittorrent", "🧲", "Reklamsız torrent istemcisi.", "Sistem Araçları", "apt", "qbittorrent", tags=(G,)),
]

CATEGORIES = [("⭐ Sana Özel", "personal"), ("👍 Genel Öneriler", "general"), ("🌐 Tarayıcılar", "Tarayıcılar"),
              ("🎵 Medya", "Medya"), ("🎮 Oyun", "Oyun"), ("📝 Üretkenlik", "Üretkenlik"), ("💻 Geliştirme", "Geliştirme"),
              ("🛡️ Güvenlik", "Güvenlik"), ("💬 İletişim", "İletişim"), ("🛠️ Sistem Araçları", "Sistem Araçları"),
              ("📋 Tümü", "all")]
BADGE = {"apt": "APT", "flatpak": "FLATPAK", "snap": "SNAP", "deb": "DEB", "script": "DEPO", "web": "WEB"}


def detect_installed():
    _, out, _ = si.run_cmd(["dpkg-query", "-W", "-f", "${Package} ${db:Status-Abbrev}\n"])
    dpkg = {ln.split()[0] for ln in out.splitlines() if len(ln.split()) > 1 and ln.split()[1].startswith("ii")}
    _, out, _ = si.run_cmd(["flatpak", "list", "--columns=application"])
    flat = set(out.split())
    _, out, _ = si.run_cmd(["snap", "list"])
    snaps = {ln.split()[0] for ln in out.splitlines()[1:] if ln.split()}
    found = set()
    for a in APPS:
        for kind, val in a["check"]:
            if (kind == "apt" and val in dpkg) or (kind == "flatpak" and val in flat) or (kind == "snap" and val in snaps) \
                    or (kind == "bin" and shutil.which(val)) or (kind == "file" and os.path.exists(os.path.expanduser(val))):
                found.add(a["id"])
                break
    return found


def build_commands(apps):
    cmds = []
    if any(a["method"] == "flatpak" for a in apps):
        cmds += [Cmd("command -v flatpak >/dev/null || apt-get install -y flatpak", True, tr("Flatpak hazırlanıyor")),
                 Cmd("flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo", True, tr("Flathub deposu ekleniyor"))]
    if any(a["method"] in ("apt", "deb") for a in apps):
        cmds.append(Cmd("apt-get update", True, tr("Paket listeleri güncelleniyor"), allow_fail=True))
    for a in apps:
        m, d = a["method"], tr("{name} yükleniyor").format(name=a["name"])
        if m == "apt":
            cmds.append(Cmd(f"apt-get install -y {a['pkg']}", True, d, a["id"]))
        elif m == "flatpak":
            cmds.append(Cmd(f"flatpak install -y --noninteractive flathub {a['pkg']}", True, d, a["id"]))
        elif m == "snap":
            cmds.append(Cmd(f"snap install {a['pkg']}", True, d, a["id"]))
        else:
            cmds.append(Cmd(a["script"], a["sudo"], d, a["id"]))
    return cmds


class AppCard(Card):
    def __init__(self, app, on_toggle):
        super().__init__(obj="appCard")
        self.app = app
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumSize(280, 130)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        icon = label(app["emoji"], "appEmoji")
        icon.setFixedWidth(52)
        top.addWidget(icon)
        col = QVBoxLayout()
        col.addWidget(label(app["name"], "cardTitle"))
        col.addWidget(label(tr(app["desc"]), "muted", True))
        top.addLayout(col, 1)
        lay.addLayout(top)
        bottom = QHBoxLayout()
        badge = label(BADGE[app["method"]])
        badge.setProperty("badge", app["method"])
        bottom.addWidget(badge)
        self.state = label("")
        bottom.addWidget(self.state)
        bottom.addStretch()
        self.check = QCheckBox(tr("Seç"))
        self.check.toggled.connect(lambda v: (set_prop(self, "selected", "true" if v else "false"), on_toggle()))
        bottom.addWidget(self.check)
        lay.addLayout(bottom)

    def set_installed(self, yes, text=None):
        self.state.setText(text or (tr("✓ Yüklü") if yes else ""))
        set_prop(self.state, "badge", "installed" if yes else ("failed" if text else ""))
        if yes:
            self.check.setChecked(False)
        self.check.setEnabled(not yes)

    def mousePressEvent(self, e):
        if self.check.isEnabled():
            self.check.toggle()
        super().mousePressEvent(e)


class AppInstallerTab(QWidget):
    status_message = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        root = QHBoxLayout(self)
        self.sidebar = QListWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(210)
        for name, _ in CATEGORIES:
            self.sidebar.addItem(tr(name))
        root.addWidget(self.sidebar)
        right = QVBoxLayout()
        bar = QHBoxLayout()
        self.title = label("", "sectionTitle")
        bar.addWidget(self.title)
        bar.addStretch()
        self.search = QLineEdit(placeholderText=tr("🔍 Uygulama ara..."))
        self.search.setMinimumWidth(240)
        self.btn_clear = make_button(tr("Seçimi Temizle"))
        self.btn_install = make_button(tr("📥 Seçilenleri Yükle ({n})").format(n=0), "primary")
        for w in (self.search, self.btn_clear, self.btn_install):
            bar.addWidget(w)
        right.addLayout(bar)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        inner = QWidget()
        self.grid = QGridLayout(inner)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(inner)
        right.addWidget(self.scroll, 3)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(10)
        self.progress.setTextVisible(False)
        self.progress.hide()
        right.addWidget(self.progress)
        self.log = LogView()
        self.log.setMaximumHeight(140)
        right.addWidget(self.log, 1)
        root.addLayout(right, 1)
        self.cards = [AppCard(a, self._update_count) for a in APPS]
        self.sidebar.currentRowChanged.connect(self.relayout)
        self.search.textChanged.connect(self.relayout)
        self.btn_clear.clicked.connect(lambda: [c.check.setChecked(False) for c in self.cards])
        self.btn_install.clicked.connect(self._install)
        self.sidebar.setCurrentRow(0)
        self.refresh_installed()

    def refresh_installed(self):
        run_async(detect_installed, on_result=lambda s: [c.set_installed(c.app["id"] in s) for c in self.cards])

    def _visible(self):
        key = CATEGORIES[max(self.sidebar.currentRow(), 0)][1]
        q = self.search.text().lower().strip()
        return [c for c in self.cards if (key == "all" or key in c.app["tags"] or c.app["cat"] == key)
                and (not q or q in c.app["name"].lower() or q in c.app["desc"].lower())]

    def relayout(self, *_):
        self.title.setText(tr(CATEGORIES[max(self.sidebar.currentRow(), 0)][0]))
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.hide()
        cols = max(1, (self.scroll.viewport().width() - 10) // 300)
        for i, c in enumerate(self._visible()):
            self.grid.addWidget(c, i // cols, i % cols)
            c.show()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self.relayout)

    def _selected(self):
        return [c.app for c in self.cards if c.check.isChecked()]

    def _update_count(self):
        self.btn_install.setText(tr("📥 Seçilenleri Yükle ({n})").format(n=len(self._selected())))

    def _install(self):
        apps = self._selected()
        if not apps:
            QMessageBox.information(self, tr("Seçim Yok"), tr("Lütfen yüklemek için en az bir uygulama seçin."))
            return
        names = "\n".join(f"• {a['name']} ({BADGE[a['method']]})" for a in apps)
        if QMessageBox.question(self, tr("Yükleme Onayı"), tr("Şu uygulamalar yüklenecek:") + f"\n\n{names}\n\n"
                                + tr("Devam edilsin mi?")) != QMessageBox.StandardButton.Yes:
            return
        cmds = build_commands(apps)
        self.log.clear()
        self._total = len(cmds)
        w = run_commands(self, cmds, reason=tr("{n} uygulama yüklenecek.").format(n=len(apps)),
                         on_output=self.log.append_line,
                         on_step_started=lambda i, t, d, _g: (self.progress.setValue(i), self.status_message.emit(f"[{i + 1}/{t}] {d}")),
                         on_step_finished=self._step_done, on_done=self._done)
        if w:
            self.btn_install.setEnabled(False)
            self.progress.setRange(0, self._total)
            self.progress.setValue(0)
            self.progress.show()

    def _step_done(self, i, ok, tag):
        self.progress.setValue(i + 1)
        for c in self.cards:
            if c.app["id"] == tag:
                c.set_installed(ok, None if ok else tr("✗ Başarısız"))

    def _done(self, ok, failed):
        self.btn_install.setEnabled(True)
        self.progress.hide()
        self._update_count()
        msg = tr("✅ Tüm uygulamalar yüklendi.") if ok else tr("⚠️ {n} adım başarısız oldu. Ayrıntılar günlükte.").format(n=failed)
        self.status_message.emit(msg)
        (QMessageBox.information if ok else QMessageBox.warning)(self, tr("Yükleme Bitti"), msg)
        self.refresh_installed()
