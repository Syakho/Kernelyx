"""Sekme 4: Sistem Bakımı (PC Manager benzeri temizleyici)."""
import os
import re
import shlex
from pathlib import Path

from PyQt6.QtCore import QPropertyAnimation, pyqtSignal
from PyQt6.QtWidgets import (QGridLayout, QHBoxLayout, QMessageBox, QProgressBar, QScrollArea, QVBoxLayout, QWidget)

from utils import system_info as si
from utils.i18n import tr
from utils.sudo_helper import Cmd, run_commands
from utils.widgets import Card, LogView, label, make_button
from utils.workers import run_async

HOME = Path.home()
TRASH = HOME / ".local/share/Trash"
DAY = 86400

CATEGORIES = [
    ("user_cache", "🗂️", "Kullanıcı Önbelleği", "~/.cache içindeki uygulama önbellekleri ve küçük resimler. Açık uygulamaları kapatmanız önerilir.", False),
    ("tmp", "⏳", "Geçici Dosyalar", "/tmp içindeki 24 saatten eski geçici dosyalar.", True),
    ("apt_cache", "📦", "APT Paket Önbelleği", "İndirilmiş .deb paket dosyaları (apt clean).", True),
    ("logs", "📜", "Eski Sistem Günlükleri", "/var/log içindeki arşivlenmiş günlükler ve 7 günden eski journal kayıtları.", True),
    ("trash", "🗑️", "Çöp Kutusu", "~/.local/share/Trash içindeki silinmiş dosyalar.", False),
    ("orphans", "🧩", "Yetim Paketler", "Artık gerekmeyen bağımlılıklar (apt autoremove, deborphan, kullanılmayan Flatpak çalışma zamanları).", True),
    ("snap_old", "🕰️", "Eski Snap Sürümleri", "Devre dışı kalmış eski Snap revizyonları.", True),
]
ROTATED = re.compile(r"(\.gz|\.xz|\.old|\.\d+)$")


def estimate():
    res = {"user_cache": {"bytes": si.dir_size(str(HOME / ".cache"))},
           "tmp": {"bytes": si.dir_size("/tmp", DAY)},
           "apt_cache": {"bytes": si.dir_size("/var/cache/apt/archives")},
           "trash": {"bytes": si.dir_size(str(TRASH))}}
    logs = 0
    for root, _d, files in os.walk("/var/log"):
        for f in files:
            if ROTATED.search(f):
                try:
                    logs += os.lstat(os.path.join(root, f)).st_size
                except OSError:
                    pass
    _, out, _ = si.run_cmd(["journalctl", "--disk-usage"])
    m = re.search(r"take up ([\d.]+\s*[KMGT]?)", out)
    if m:
        logs += si.parse_size(m.group(1).strip() + "B")
    res["logs"] = {"bytes": logs, "detail": tr("yaklaşık (journal dahil)")}
    _, out, _ = si.run_cmd(["apt-get", "-s", "autoremove"])
    count = sum(1 for ln in out.splitlines() if ln.startswith("Remv "))
    freed = 0
    m = re.search(r"After this operation, ([\d.,]+ [kMG]?B) disk space will be freed", out)
    if m:
        freed = si.parse_size(m.group(1))
    orph = []
    if si.has_cmd("deborphan"):
        _, o, _ = si.run_cmd(["deborphan"])
        orph = o.split()
    res["orphans"] = {"bytes": freed, "detail": tr("{n} paket").format(n=count + len(orph)), "deborphan": orph}
    snaps, size = [], 0
    if si.has_cmd("snap"):
        _, out, _ = si.run_cmd(["snap", "list", "--all"])
        for ln in out.splitlines()[1:]:
            p = ln.split()
            if len(p) >= 3 and "disabled" in ln:
                snaps.append((p[0], p[2]))
                size += si.path_size(f"/var/lib/snapd/snaps/{p[0]}_{p[2]}.snap")
    res["snap_old"] = {"bytes": size, "detail": tr("{n} eski sürüm").format(n=len(snaps)), "items": snaps}
    try:
        res["_root"] = si.disk_partitions_usage()
    except OSError:
        res["_root"] = []
    return res


def commands_for(key, est):
    q = shlex.quote
    if key == "user_cache":
        return [Cmd(f"find {q(str(HOME / '.cache'))} -mindepth 1 -maxdepth 1 -exec rm -rf -- {{}} + 2>/dev/null; true", False, tr("Kullanıcı önbelleği temizleniyor"), key)]
    if key == "tmp":
        return [Cmd("find /tmp -mindepth 1 -maxdepth 1 -mtime +0 ! -name '.X11-unix' ! -name '.ICE-unix' ! -name '.XIM-unix' "
                    "! -name '.font-unix' ! -name 'systemd-private-*' ! -name '.X*-lock' -exec rm -rf -- {} + 2>/dev/null; true",
                    True, tr("Geçici dosyalar temizleniyor"), key)]
    if key == "apt_cache":
        return [Cmd("apt-get clean", True, tr("APT önbelleği temizleniyor"), key)]
    if key == "logs":
        return [Cmd("journalctl --vacuum-time=7d || true; find /var/log -type f \\( -name '*.gz' -o -name '*.xz' -o -name '*.old' "
                    "-o -regex '.*\\.[0-9]+$' \\) -delete; true", True, tr("Eski günlükler temizleniyor"), key)]
    if key == "trash":
        paths = " ".join(q(str(TRASH / d)) for d in ("files", "info", "expunged"))
        return [Cmd(f"for d in {paths}; do [ -d \"$d\" ] && find \"$d\" -mindepth 1 -maxdepth 1 -exec rm -rf -- {{}} +; done; true",
                    False, tr("Çöp kutusu boşaltılıyor"), key)]
    if key == "orphans":
        c = "apt-get autoremove --purge -y"
        orph = (est.get("orphans") or {}).get("deborphan") or []
        if orph:
            c += " && apt-get purge -y " + " ".join(map(q, orph))
        c += "; command -v flatpak >/dev/null && flatpak uninstall --unused -y --noninteractive; true"
        return [Cmd(c, True, tr("Yetim paketler kaldırılıyor"), key)]
    if key == "snap_old":
        items = (est.get("snap_old") or {}).get("items") or []
        if not items:
            return []
        return [Cmd("; ".join(f"snap remove {q(n)} --revision={q(r)}" for n, r in items), True, tr("Eski Snap sürümleri kaldırılıyor"), key)]
    return []


class CategoryCard(Card):
    def __init__(self, key, emoji, title, desc, sudo, on_clean):
        super().__init__(shadow=True)
        self.key = key
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(label(f"{emoji}  {tr(title)}", "cardTitle"))
        top.addStretch()
        if sudo:
            top.addWidget(label(tr("🔒 Yönetici"), "badgeLabel"))
        lay.addLayout(top)
        lay.addWidget(label(tr(desc), "muted", True))
        row = QHBoxLayout()
        self.size = label(tr("Hesaplanıyor..."), "statValue")
        row.addWidget(self.size)
        row.addStretch()
        self.btn = make_button(tr("🧹 Temizle"), "primary")
        self.btn.clicked.connect(lambda: on_clean([key]))
        row.addWidget(self.btn)
        lay.addLayout(row)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.hide()
        lay.addWidget(self.bar)

    def busy(self, on):
        self.bar.setVisible(on)
        self.bar.setRange(0, 0 if on else 1)


class CleanerTab(QWidget):
    status_message = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.est, self.before = {}, 0
        lay = QVBoxLayout(self)
        head = Card(shadow=True)
        hl = QHBoxLayout(head)
        col = QVBoxLayout()
        self.total = label("—", "bigValue")
        col.addWidget(label(tr("✨ Temizlenebilir Alan"), "cardTitle"))
        col.addWidget(self.total)
        self.disk = label("", "muted")
        col.addWidget(self.disk)
        hl.addLayout(col, 1)
        self.btn_scan = make_button(tr("🔍 Yeniden Tara"))
        self.btn_all = make_button(tr("✨ Hepsini Temizle"), "primary")
        self.btn_all.setMinimumHeight(44)
        hl.addWidget(self.btn_scan)
        hl.addWidget(self.btn_all)
        lay.addWidget(head)
        self.overall = QProgressBar()
        self.overall.setFixedHeight(12)
        self.overall.setTextVisible(False)
        self.overall.hide()
        self.anim = QPropertyAnimation(self.overall, b"value", self)
        self.anim.setDuration(500)
        lay.addWidget(self.overall)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        grid = QGridLayout(inner)
        self.cards = {}
        for i, (key, emoji, title, desc, sudo) in enumerate(CATEGORIES):
            c = CategoryCard(key, emoji, title, desc, sudo, self.clean)
            self.cards[key] = c
            grid.addWidget(c, i // 2, i % 2)
        hint = Card()
        hll = QVBoxLayout(hint)
        hll.addWidget(label(tr("🔁  Yinelenen Dosya Bulucu (İpucu)"), "cardTitle"))
        hll.addWidget(label(tr("Yinelenen dosyaları güvenle bulmak için 'Czkawka' (Flatpak) veya terminalde 'fdupes -r ~' "
                               "kullanabilirsiniz. Otomatik silme veri kaybına yol açabileceği için bu araç yalnızca öneri sunar."), "muted", True))
        grid.addWidget(hint, (len(CATEGORIES)) // 2, len(CATEGORIES) % 2)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 3)
        self.log = LogView()
        self.log.setMaximumHeight(140)
        lay.addWidget(self.log, 1)
        self.btn_scan.clicked.connect(self.scan)
        self.btn_all.clicked.connect(lambda: self.clean([k for k, *_ in CATEGORIES]))
        self.scan()

    def _enable(self, on):
        for w in [self.btn_scan, self.btn_all] + [c.btn for c in self.cards.values()]:
            w.setEnabled(on)

    def scan(self):
        self._enable(False)
        self.total.setText(tr("Taranıyor..."))
        for c in self.cards.values():
            c.size.setText(tr("Hesaplanıyor..."))
            c.busy(True)
        run_async(estimate, on_result=self._scanned,
                  on_error=lambda m: (self._enable(True), self.total.setText(tr("Hata"))))

    def _scanned(self, est):
        self.est = est
        total = 0
        for key, c in self.cards.items():
            e = est.get(key, {})
            total += e.get("bytes", 0)
            txt = si.human_bytes(e.get("bytes", 0))
            if e.get("detail"):
                txt += f"  ({e['detail']})"
            c.size.setText(txt)
            c.busy(False)
        self.total.setText(si.human_bytes(total))
        root = next((p for p in est.get("_root", []) if p["mount"] == "/"), None)
        if root:
            self.disk.setText(f"{tr('Kök disk (/):')} {si.human_bytes(root['used'])} / {si.human_bytes(root['total'])} "
                              f"{tr('kullanılıyor')} (%{root['percent']:.0f})")
        self._enable(True)
        self.status_message.emit(f"{tr('Tarama bitti:')} {si.human_bytes(total)} {tr('temizlenebilir.')}")
        if self.before:
            freed = max(0, self.before - total)
            QMessageBox.information(self, tr("Temizlik Tamamlandı"),
                                    tr("✨ Yaklaşık {x} alan boşaltıldı.").format(x=si.human_bytes(freed)))
            self.before = 0

    def clean(self, keys):
        cmds = [c for k in keys for c in commands_for(k, self.est)]
        if not cmds:
            QMessageBox.information(self, tr("Bilgi"), tr("Temizlenecek bir şey yok."))
            return
        names = ", ".join(tr(t) for k, _e, t, *_ in CATEGORIES if k in keys)
        if QMessageBox.question(self, tr("Onay"), tr("Şu kategoriler temizlenecek:") + f"\n{names}\n\n"
                                + tr("Devam edilsin mi?")) != QMessageBox.StandardButton.Yes:
            return
        self.before = sum(self.est.get(k, {}).get("bytes", 0) for k, *_ in CATEGORIES)
        self.log.clear()
        self._total = len(cmds)
        w = run_commands(self, cmds, reason=tr("Sistem genelinde temizlik yapılacak."), on_output=self.log.append_line,
                         on_step_started=self._step, on_step_finished=self._step_done, on_done=self._done)
        if w:
            self._enable(False)
            self.overall.setRange(0, 100)
            self.overall.setValue(0)
            self.overall.show()

    def _animate(self, value):
        self.anim.stop()
        self.anim.setStartValue(self.overall.value())
        self.anim.setEndValue(value)
        self.anim.start()

    def _step(self, i, total, desc, tag):
        if tag in self.cards:
            self.cards[tag].busy(True)
        self.status_message.emit(f"[{i + 1}/{total}] {desc}")

    def _step_done(self, i, ok, tag):
        if tag in self.cards:
            self.cards[tag].busy(False)
            self.cards[tag].size.setText(tr("✓ Temizlendi") if ok else tr("✗ Hata"))
        self._animate(int((i + 1) * 100 / max(self._total, 1)))

    def _done(self, ok, failed):
        self._animate(100)
        self.overall.hide() if not ok else None
        if not ok:
            QMessageBox.warning(self, tr("Uyarı"), f"{failed} " + tr("temizlik adımı başarısız oldu. Ayrıntılar günlükte."))
        self.scan()
