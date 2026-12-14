#!/usr/bin/env python3
"""Kernelyx — giriş noktası, ana pencere, tema, dil ve ayarlar."""
import getpass
import json
import os
import socket
import sys
from pathlib import Path
from string import Template

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPalette, QPixmap
    from PyQt6.QtWidgets import (QApplication, QButtonGroup, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
                                 QMainWindow, QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)
    import psutil  # noqa: F401
except ImportError as exc:
    sys.stderr.write(f"Eksik bağımlılık: {exc}\nLütfen install.sh betiğini çalıştırın veya: pip install PyQt6 psutil\n")
    sys.exit(1)

from utils import i18n
from utils.i18n import APP_NAME, APP_VERSION, LANGS, tr
from utils.system_info import distro_name
from utils.widgets import Card, label, make_button
from utils.workers import active_count

SETTINGS_FILE = Path.home() / ".config" / "kernelyx" / "settings.json"
DEFAULTS = {"theme": "dark", "refresh_interval": 2, "language": "tr"}
ICON_PNG = APP_DIR / "assets" / "icon.png"
ICON_SVG = APP_DIR / "assets" / "icon.svg"

THEMES = {
    "dark": dict(base="#16161f", mantle="#1c1c28", crust="#101018", card="#22222f", alt_row="#262634", border="#31313f",
                 text="#e2e5f2", subtext="#a3a9c2", overlay0="#6c7086", btn="#2b2b3b", btn_hover="#3a3a4e",
                 btn_pressed="#4a4a60", accent="#8b7cf6", accent_hover="#a78bfa", on_accent="#12121a", sel_bg="#3b3560",
                 red="#f38ba8", green="#a6e3a1", yellow="#f9e2af", peach="#fab387", mauve="#cba6f7", teal="#94e2d5"),
    "light": dict(base="#f4f5fa", mantle="#eceef6", crust="#e2e5f0", card="#ffffff", alt_row="#f7f8fc", border="#e0e3ee",
                  text="#3c4055", subtext="#6b7089", overlay0="#9ca0b0", btn="#eceef6", btn_hover="#e0e3ee",
                  btn_pressed="#d3d7e6", accent="#6d5ce7", accent_hover="#8b7cf6", on_accent="#ffffff", sel_bg="#ddd8fb",
                  red="#d20f39", green="#40a02b", yellow="#df8e1d", peach="#fe640b", mauve="#8839ef", teal="#179299"),
}

QSS = Template("""
QWidget { color: $text; font-size: 10pt; }
QMainWindow, QDialog { background: $base; }
QLabel, QCheckBox, QRadioButton { background: transparent; }
QFrame#header { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $mantle, stop:1 $base);
    border-bottom: 1px solid $border; }
QLabel#appTitle { font-size: 17pt; font-weight: 800; }
QLabel#muted { color: $subtext; }
QLabel#sectionTitle { font-size: 13pt; font-weight: 700; }
QLabel#cardTitle { font-weight: 700; font-size: 10.5pt; }
QLabel#statValue { font-size: 13pt; font-weight: 700; color: $accent; }
QLabel#bigValue { font-size: 26pt; font-weight: 800; color: $accent; }
QLabel#appEmoji { font-size: 26pt; }
QLabel#warnText { color: $peach; font-weight: 600; }
QLabel#dangerText { color: $red; font-weight: 700; }
QLabel#badgeLabel { color: $yellow; font-size: 8.5pt; font-weight: 700; }
QLabel#boostHint { color: $subtext; font-size: 9pt; }
QFrame#card, QFrame#appCard { background: $card; border: 1px solid $border; border-radius: 16px; }
QFrame#appCard:hover { border: 1px solid $accent; }
QFrame#appCard[selected="true"] { border: 2px solid $accent; }
QFrame#boostCard { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 $card, stop:1 $sel_bg);
    border: 1px solid $accent; border-radius: 16px; }
QLabel[badge] { border-radius: 6px; padding: 2px 8px; font-size: 8pt; font-weight: 700; color: $on_accent; }
QLabel[badge=""] { padding: 0; }
QLabel[badge="apt"] { background: $peach; }
QLabel[badge="flatpak"] { background: $accent; }
QLabel[badge="snap"] { background: $green; }
QLabel[badge="deb"] { background: $mauve; }
QLabel[badge="script"] { background: $teal; }
QLabel[badge="web"] { background: $yellow; }
QLabel[badge="installed"] { background: $green; }
QLabel[badge="failed"] { background: $red; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: transparent; color: $subtext; padding: 10px 20px; margin: 4px 3px;
    border-radius: 10px; font-weight: 600; }
QTabBar::tab:selected { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $accent, stop:1 $accent_hover);
    color: $on_accent; }
QTabBar::tab:hover:!selected { background: $btn; color: $text; }
QPushButton { background: $btn; border: 1px solid $border; border-radius: 10px; padding: 8px 16px; font-weight: 600; }
QPushButton:hover { background: $btn_hover; border-color: $accent; }
QPushButton:pressed { background: $btn_pressed; }
QPushButton:disabled { color: $overlay0; background: $mantle; border-color: $border; }
QPushButton:checked { background: $accent; color: $on_accent; border-color: $accent; }
QPushButton[variant="primary"] { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $accent, stop:1 $accent_hover);
    color: $on_accent; border: none; }
QPushButton[variant="primary"]:hover { background: $accent_hover; }
QPushButton[variant="danger"] { background: $red; color: $on_accent; border: none; }
QPushButton[variant="success"] { background: $green; color: $on_accent; border: none; }
QPushButton[variant="boost"] { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $peach, stop:1 $red);
    color: $on_accent; border: none; font-size: 11pt; font-weight: 800; padding: 11px 24px; border-radius: 12px; }
QPushButton[variant="boost"]:hover { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $yellow, stop:1 $peach); }
QPushButton[variant="primary"]:disabled, QPushButton[variant="danger"]:disabled,
QPushButton[variant="success"]:disabled, QPushButton[variant="boost"]:disabled { background: $btn; color: $overlay0; }
QPushButton#iconButton { font-size: 15pt; padding: 4px 12px; background: transparent; border: none; }
QPushButton#iconButton:hover { background: $btn; }
QLineEdit, QComboBox, QSpinBox { background: $card; border: 1px solid $border; border-radius: 10px; padding: 7px 12px; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border: 1px solid $accent; }
QComboBox QAbstractItemView { background: $card; selection-background-color: $sel_bg; selection-color: $text;
    border: 1px solid $border; border-radius: 8px; }
QTableView, QTableWidget, QListWidget, QPlainTextEdit { background: $card; alternate-background-color: $alt_row;
    border: 1px solid $border; border-radius: 14px; gridline-color: transparent;
    selection-background-color: $sel_bg; selection-color: $text; }
QHeaderView::section { background: $mantle; color: $subtext; padding: 7px 9px; border: none;
    border-bottom: 1px solid $border; font-weight: 600; }
QTableCornerButton::section { background: $mantle; border: none; }
QListWidget#sidebar { background: $mantle; border: 1px solid $border; border-radius: 14px; padding: 8px; font-size: 10.5pt; }
QListWidget#sidebar::item { padding: 11px 13px; border-radius: 10px; margin: 2px 0; }
QListWidget#sidebar::item:selected { background: $accent; color: $on_accent; }
QListWidget#sidebar::item:hover:!selected { background: $btn; }
QProgressBar { background: $btn; border: none; border-radius: 6px; }
QProgressBar::chunk { background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 $accent, stop:1 $accent_hover);
    border-radius: 6px; }
QProgressBar[level="warn"]::chunk { background: $yellow; }
QProgressBar[level="crit"]::chunk { background: $red; }
QScrollArea { border: none; background: transparent; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle { background: $btn_hover; border-radius: 5px; min-height: 30px; min-width: 30px; }
QScrollBar::handle:hover { background: $accent; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QCheckBox::indicator, QTableView::indicator, QListWidget::indicator { width: 16px; height: 16px; border-radius: 5px;
    border: 2px solid $overlay0; background: $card; }
QCheckBox::indicator:checked, QTableView::indicator:checked, QListWidget::indicator:checked {
    background: $accent; border-color: $accent; }
QStatusBar { background: $mantle; color: $subtext; border-top: 1px solid $border; }
QToolTip { background: $card; color: $text; border: 1px solid $border; padding: 5px; border-radius: 6px; }
QSplitter::handle { background: transparent; height: 8px; }
""")


def load_settings():
    try:
        data = json.loads(SETTINGS_FILE.read_text())
        return {**DEFAULTS, **(data if isinstance(data, dict) else {})}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def save_settings(s):
    try:
        SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_FILE.write_text(json.dumps(s, indent=2, ensure_ascii=False))
    except OSError as exc:
        sys.stderr.write(f"Ayarlar kaydedilemedi: {exc}\n")


def apply_theme(app, name):
    p = THEMES.get(name, THEMES["dark"])
    pal = QPalette()
    for role, key in ((QPalette.ColorRole.Window, "base"), (QPalette.ColorRole.WindowText, "text"),
                      (QPalette.ColorRole.Base, "card"), (QPalette.ColorRole.AlternateBase, "alt_row"),
                      (QPalette.ColorRole.Text, "text"), (QPalette.ColorRole.Button, "btn"),
                      (QPalette.ColorRole.ButtonText, "text"), (QPalette.ColorRole.Highlight, "accent"),
                      (QPalette.ColorRole.HighlightedText, "on_accent"), (QPalette.ColorRole.ToolTipBase, "card"),
                      (QPalette.ColorRole.ToolTipText, "text"), (QPalette.ColorRole.PlaceholderText, "overlay0")):
        pal.setColor(role, QColor(p[key]))
    app.setPalette(pal)
    app.setStyleSheet(QSS.substitute(p))
    return p


class SettingsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setMinimumWidth(480)
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        self.title = label("⚙️ " + tr("Ayarlar"), "sectionTitle")
        lay.addWidget(self.title)
        theme_card = Card()
        tl = QVBoxLayout(theme_card)
        self.theme_title = label(tr("Tema"), "cardTitle")
        tl.addWidget(self.theme_title)
        row = QHBoxLayout()
        self.group = QButtonGroup(self)
        self.theme_buttons = {}
        for key in ("light", "dark"):
            b = QPushButton()
            b.setCheckable(True)
            b.setChecked(window.settings["theme"] == key)
            b.clicked.connect(lambda _=False, k=key: window.set_theme(k))
            self.group.addButton(b)
            self.theme_buttons[key] = b
            row.addWidget(b)
        tl.addLayout(row)
        lay.addWidget(theme_card)
        lang_card = Card()
        ll = QVBoxLayout(lang_card)
        self.lang_title = label(tr("Dil ve bölge"), "cardTitle")
        ll.addWidget(self.lang_title)
        grid = QGridLayout()
        self.lang_group = QButtonGroup(self)
        self.lang_buttons = {}
        for i, (code, name, flag) in enumerate(LANGS):
            b = QPushButton(f"{flag}  {name}")
            b.setCheckable(True)
            b.setChecked(window.settings.get("language", "tr") == code)
            b.clicked.connect(lambda _=False, c=code: window.set_language(c))
            self.lang_group.addButton(b)
            self.lang_buttons[code] = b
            grid.addWidget(b, i // 2, i % 2)
        ll.addLayout(grid)
        lay.addWidget(lang_card)
        int_card = Card()
        il = QVBoxLayout(int_card)
        self.int_title = label(tr("Görev Yöneticisi yenileme aralığı"), "cardTitle")
        il.addWidget(self.int_title)
        self.spin = QSpinBox()
        self.spin.setRange(1, 10)
        self.spin.setSuffix(" " + tr("sn"))
        self.spin.setValue(int(window.settings.get("refresh_interval", 2)))
        self.spin.valueChanged.connect(window.set_interval)
        il.addWidget(self.spin)
        lay.addWidget(int_card)
        pw_card = Card()
        pl = QVBoxLayout(pw_card)
        self.pw_title = label(tr("Şifre önbelleği"), "cardTitle")
        pl.addWidget(self.pw_title)
        self.pw_desc = label(tr("Yönetici şifresi bu oturum için hatırlanıyor. Sıfırlarsanız bir sonraki işlemde yeniden sorulur."),
                             "muted", True)
        pl.addWidget(self.pw_desc)
        self.pw_status = label("", "muted")
        pl.addWidget(self.pw_status)
        self.pw_btn = make_button(tr("🔑 Şifre önbelleğini sıfırla"))
        self.pw_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pw_btn.clicked.connect(self.reset_password_cache)
        pl.addWidget(self.pw_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        lay.addWidget(pw_card)
        self.footer = label(f"{APP_NAME} v{APP_VERSION}\n{SETTINGS_FILE}", "muted", True)
        lay.addWidget(self.footer)
        self.close_btn = make_button(tr("Kapat"), "primary")
        self.close_btn.clicked.connect(self.accept)
        lay.addWidget(self.close_btn, alignment=Qt.AlignmentFlag.AlignRight)
        self.retranslate()

    def reset_password_cache(self):
        from utils import sudo_helper
        had = sudo_helper.session_password() is not None
        sudo_helper.clear_session_password()
        self.pw_status.setText(tr("Şifre önbelleği temizlendi.") if had else tr("Şifre önbelleğinde kayıtlı şifre yok."))

    def retranslate(self):
        self.setWindowTitle(tr("Ayarlar"))
        self.title.setText("⚙️ " + tr("Ayarlar"))
        self.theme_title.setText(tr("Tema"))
        self.theme_buttons["light"].setText(tr("☀️ Aydınlık"))
        self.theme_buttons["dark"].setText(tr("🌙 Karanlık"))
        self.lang_title.setText(tr("Dil ve bölge"))
        self.int_title.setText(tr("Görev Yöneticisi yenileme aralığı"))
        self.pw_title.setText(tr("Şifre önbelleği"))
        self.pw_desc.setText(tr("Yönetici şifresi bu oturum için hatırlanıyor. Sıfırlarsanız bir sonraki işlemde yeniden sorulur."))
        self.pw_btn.setText(tr("🔑 Şifre önbelleğini sıfırla"))
        self.spin.setSuffix(" " + tr("sn"))
        self.close_btn.setText(tr("Kapat"))


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app, self.settings = app, load_settings()
        i18n.set_language(self.settings.get("language", "tr"))
        self.pages = []
        self.resize(1340, 900)
        self.setWindowTitle(APP_NAME)
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame()
        header.setObjectName("header")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(20, 12, 14, 12)
        hl.setSpacing(12)
        self.logo = QLabel()
        self.logo.setFixedSize(44, 44)
        self.logo.setScaledContents(True)
        pix = QPixmap(str(ICON_PNG)) if ICON_PNG.exists() else QPixmap(str(ICON_SVG))
        if not pix.isNull():
            self.logo.setPixmap(pix.scaled(44, 44, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))
        hl.addWidget(self.logo)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title_label = label(APP_NAME, "appTitle")
        col.addWidget(self.title_label)
        self.sub_label = label(f"{getpass.getuser()}@{socket.gethostname()} • {distro_name()}", "muted")
        col.addWidget(self.sub_label)
        hl.addLayout(col)
        hl.addStretch()
        self.gear = QPushButton("⚙️")
        self.gear.setObjectName("iconButton")
        self.gear.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gear.clicked.connect(self.open_settings)
        hl.addWidget(self.gear)
        root.addWidget(header)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        body = QWidget()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.addWidget(self.tabs)
        root.addWidget(body, 1)
        self.setCentralWidget(central)
        self._build_pages()
        self.statusBar().showMessage(tr("Hazır"))
        self.set_theme(self.settings["theme"], save=False)

    def _build_pages(self):
        from tabs.app_installer import AppInstallerTab
        from tabs.cleaner import CleanerTab
        from tabs.task_manager import TaskManagerTab
        from tabs.uninstaller import UninstallerTab
        from tabs.updater import UpdaterTab
        self.task = TaskManagerTab(int(self.settings.get("refresh_interval", 2)))
        self.pages = [(self.task, tr("📊 Görev Yöneticisi")), (UninstallerTab(), tr("🗑️ Kaldırıcı")),
                      (UpdaterTab(), tr("🔄 Güncelleyici")), (CleanerTab(), tr("🧹 Sistem Bakımı")),
                      (AppInstallerTab(), tr("📦 Uygulama Yükleyici"))]
        for w, title in self.pages:
            self.tabs.addTab(w, title)
            w.status_message.connect(lambda m: self.statusBar().showMessage(m, 8000))

    def open_settings(self):
        dlg = SettingsDialog(self)
        dlg.exec()

    def reload_ui(self):
        idx = self.tabs.currentIndex()
        self.task.shutdown()
        for w, _t in self.pages:
            w.setParent(None)
            w.deleteLater()
        self.tabs.clear()
        self.pages = []
        self._build_pages()
        self.tabs.setCurrentIndex(max(0, min(idx, self.tabs.count() - 1)))
        self.title_label.setText(APP_NAME)
        self.setWindowTitle(APP_NAME)
        self.gear.setToolTip(tr("Ayarlar"))
        self.set_theme(self.settings["theme"], save=False)
        self.statusBar().showMessage(tr("Hazır"), 5000)

    def set_language(self, code):
        self.settings["language"] = code
        i18n.set_language(code)
        save_settings(self.settings)
        self.reload_ui()
        for dlg in self.findChildren(SettingsDialog):
            dlg.retranslate()

    def set_theme(self, name, save=True):
        p = apply_theme(self.app, name)
        for w, _t in self.pages:
            if hasattr(w, "apply_theme"):
                w.apply_theme(p)
        if save:
            self.settings["theme"] = name
            save_settings(self.settings)

    def set_interval(self, sec):
        self.settings["refresh_interval"] = sec
        self.task.set_interval(sec)
        save_settings(self.settings)

    def closeEvent(self, e):
        if active_count() and QMessageBox.question(
                self, tr("Devam Eden İşlem"), tr("Arka planda devam eden işlemler var. Yine de çıkılsın mı?")) != QMessageBox.StandardButton.Yes:
            e.ignore()
            return
        self.task.shutdown()
        e.accept()
        if active_count():
            os._exit(0)


def main():
    if "--version" in sys.argv or "-v" in sys.argv:
        print(f"{APP_NAME} {APP_VERSION}")
        return
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("kernelyx")
    app.setStyle("Fusion")
    fams = set(QFontDatabase.families())
    for f in ("Inter", "Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans"):
        if f in fams:
            app.setFont(QFont(f, 10))
            break
    icon = ICON_PNG if ICON_PNG.exists() else ICON_SVG
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    win = MainWindow(app)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
