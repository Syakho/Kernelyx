"""Sekme 3: Güncelleyici."""
import re
import shlex

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QHBoxLayout, QHeaderView, QMessageBox, QProgressBar,
                             QTableWidget, QVBoxLayout, QWidget)

from utils import system_info as si
from utils.i18n import tr
from utils.sudo_helper import Cmd, run_commands
from utils.widgets import Card, LogView, SortItem, label, make_button
from utils.workers import run_async


def scan_updates():
    ups = []
    if si.has_cmd("apt"):
        _, out, _ = si.run_cmd(["apt", "list", "--upgradable"])
        for ln in out.splitlines():
            m = re.match(r"^(\S+?)/(\S+)\s+(\S+)\s+\S+\s+\[upgradable from: ([^\]]+)\]", ln)
            if m:
                ups.append({"type": "apt", "id": m.group(1), "cur": m.group(4), "new": m.group(3), "src": m.group(2)})
    if si.has_cmd("flatpak"):
        _, inst, _ = si.run_cmd(["flatpak", "list", "--columns=application,version,installation"])
        info = {}
        for ln in inst.splitlines():
            p = ln.split("\t")
            if len(p) >= 3:
                info.setdefault(p[0], (p[1], p[2]))
        _, out, _ = si.run_cmd(["flatpak", "remote-ls", "--updates", "--columns=application,version,branch"], timeout=120)
        for ln in out.splitlines():
            p = ln.split("\t")
            if p and p[0]:
                cur, inst_name = info.get(p[0], ("?", "system"))
                ups.append({"type": "flatpak", "id": p[0], "cur": cur or "?", "new": (p[1] if len(p) > 1 else "") or
                            (p[2] if len(p) > 2 else "yeni"), "src": inst_name})
    if si.has_cmd("snap"):
        _, cur, _ = si.run_cmd(["snap", "list"])
        curv = {p.split()[0]: p.split()[1] for p in cur.splitlines()[1:] if len(p.split()) > 1}
        _, out, _ = si.run_cmd(["snap", "refresh", "--list"], timeout=120)
        for ln in out.splitlines()[1:]:
            p = ln.split()
            if len(p) >= 2:
                ups.append({"type": "snap", "id": p[0], "cur": curv.get(p[0], "?"), "new": p[1], "src": "snap"})
    return ups


class UpdaterTab(QWidget):
    status_message = pyqtSignal(str)
    @staticmethod
    def cols():
        return [tr("Paket"), tr("Tür"), tr("Mevcut Sürüm"), tr("Yeni Sürüm"), tr("Depo / Kurulum")]

    def __init__(self):
        super().__init__()
        self.updates = []
        lay = QVBoxLayout(self)
        card = Card(shadow=True)
        cl = QVBoxLayout(card)
        row = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(label(tr("🔄 Sistem Güncellemeleri"), "sectionTitle"))
        self.summary = label(tr("Güncellemeleri görmek için 'Güncellemeleri Tara' düğmesine basın."), "muted")
        col.addWidget(self.summary)
        row.addLayout(col, 1)
        self.btn_scan = make_button(tr("🔍 Güncellemeleri Tara"), "primary")
        self.btn_all = make_button(tr("☑ Tümünü Seç"))
        self.btn_none = make_button(tr("☐ Seçimi Kaldır"))
        self.btn_update = make_button(tr("⬆️ Seçilenleri Güncelle"), "success")
        for b in (self.btn_scan, self.btn_all, self.btn_none, self.btn_update):
            row.addWidget(b)
        cl.addLayout(row)
        self.refresh_repo = QCheckBox(tr("Taramadan önce depo listelerini yenile (apt update — şifre gerekir)"))
        self.refresh_repo.setChecked(True)
        cl.addWidget(self.refresh_repo)
        lay.addWidget(card)
        self.table = QTableWidget(0, len(self.cols()))
        self.table.setHorizontalHeaderLabels(self.cols())
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table, 3)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(10)
        self.progress.setTextVisible(False)
        self.progress.hide()
        lay.addWidget(self.progress)
        self.log = LogView()
        self.log.setMaximumHeight(180)
        lay.addWidget(self.log, 1)
        self.btn_scan.clicked.connect(self.start_scan)
        self.btn_all.clicked.connect(lambda: self._check_all(True))
        self.btn_none.clicked.connect(lambda: self._check_all(False))
        self.btn_update.clicked.connect(self._update)

    def _busy(self, busy, msg=""):
        for b in (self.btn_scan, self.btn_update):
            b.setEnabled(not busy)
        self.progress.setVisible(busy)
        if busy:
            self.progress.setRange(0, 0)
        if msg:
            self.summary.setText(msg)
            self.status_message.emit(msg)

    def start_scan(self):
        if self.refresh_repo.isChecked() and si.has_cmd("apt-get"):
            self.log.clear()
            w = run_commands(self, [Cmd("apt-get update", True, tr("Depo listeleri yenileniyor"), allow_fail=True)],
                             reason=tr("Paket depoları yenilenecek."), on_output=self.log.append_line,
                             on_done=lambda ok, f: self._scan())
            if w:
                self._busy(True, tr("Depo listeleri yenileniyor..."))
            return
        self._scan()

    def _scan(self):
        self._busy(True, tr("Güncellemeler taranıyor (apt, Flatpak, Snap)..."))
        run_async(scan_updates, on_result=self._scanned,
                  on_error=lambda m: (self._busy(False, tr("Tarama başarısız.")),
                                      QMessageBox.warning(self, tr("Hata"), m)))

    def _scanned(self, ups):
        self.updates = ups
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(ups))
        for i, u in enumerate(ups):
            first = SortItem(u["id"])
            first.setFlags(first.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            first.setCheckState(Qt.CheckState.Checked)
            first.setData(Qt.ItemDataRole.UserRole, u)
            self.table.setItem(i, 0, first)
            for c, v in enumerate([u["type"].upper(), u["cur"], u["new"], u["src"]], 1):
                self.table.setItem(i, c, SortItem(v))
        self.table.setSortingEnabled(True)
        cnt = {t: sum(1 for u in ups if u["type"] == t) for t in ("apt", "flatpak", "snap")}
        self._busy(False, (f"{len(ups)} " + tr("güncelleme bulundu") +
                           f" — APT: {cnt['apt']} • Flatpak: {cnt['flatpak']} • Snap: {cnt['snap']}"
                           if ups else tr("🎉 Sisteminiz güncel! Güncelleme bulunamadı.")))

    def _check_all(self, state):
        for i in range(self.table.rowCount()):
            self.table.item(i, 0).setCheckState(Qt.CheckState.Checked if state else Qt.CheckState.Unchecked)

    def _update(self):
        sel = [self.table.item(i, 0).data(Qt.ItemDataRole.UserRole) for i in range(self.table.rowCount())
               if self.table.item(i, 0).checkState() == Qt.CheckState.Checked]
        if not sel:
            QMessageBox.information(self, tr("Seçim Yok"), tr("Güncellenecek paket seçilmedi."))
            return
        cmds = []
        apt = [u["id"] for u in sel if u["type"] == "apt"]
        if apt:
            cmds.append(Cmd("apt-get install --only-upgrade -y -o Dpkg::Options::=--force-confdef "
                            "-o Dpkg::Options::=--force-confold " + " ".join(map(shlex.quote, apt)), True,
                            tr("{n} APT paketi güncelleniyor").format(n=len(apt))))
        for u in (u for u in sel if u["type"] == "flatpak"):
            user = u["src"] == "user"
            cmds.append(Cmd(f"flatpak update {'--user ' if user else ''}-y --noninteractive {shlex.quote(u['id'])}",
                            not user, f"{u['id']} (Flatpak) güncelleniyor"))
        snaps = [u["id"] for u in sel if u["type"] == "snap"]
        if snaps:
            cmds.append(Cmd("snap refresh " + " ".join(map(shlex.quote, snaps)), True, tr("Snap paketleri güncelleniyor")))
        self.log.clear()
        self._total = len(cmds)
        w = run_commands(self, cmds, reason=tr("{n} paket güncellenecek.").format(n=len(sel)),
                         on_output=self.log.append_line, on_step_started=self._step, on_done=self._done)
        if w:
            self._busy(True, tr("Güncelleme sürüyor..."))
            self.progress.setRange(0, self._total)
            self.progress.setValue(0)

    def _step(self, i, total, desc, _tag):
        self.progress.setValue(i)
        self.summary.setText(f"[{i + 1}/{total}] {desc}")

    def _done(self, ok, failed):
        self._busy(False, tr("✅ Güncelleme tamamlandı.") if ok
                   else tr("⚠️ Güncelleme {n} hatayla tamamlandı.").format(n=failed))
        if not ok:
            QMessageBox.warning(self, tr("Uyarı"), tr("Bazı güncellemeler başarısız oldu. Ayrıntılar günlükte."))
        self._scan()
