"""Sekme 1: Görev Yöneticisi."""
import os
import shlex
from pathlib import Path

import psutil
from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                             QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar,
                             QSplitter, QTableView, QTableWidget, QTabWidget, QVBoxLayout, QWidget)

from utils import system_info as si
from utils.i18n import tr
from utils.sudo_helper import Cmd, run_commands
from utils.widgets import Card, HistoryGraph, SortItem, label, level_for, make_button, set_prop
from utils.workers import connect_main, run_async


class MonitorWorker(QThread):
    snapshot = pyqtSignal(object)

    def __init__(self, interval_ms=2000):
        super().__init__()
        self.interval_ms, self._running = interval_ms, True
        self._now = False

    def request_now(self):
        """Beklemeyi atlayıp hemen yeni bir örnek üretir."""
        self._now = True

    def run(self):
        tracker = si.RateTracker()
        psutil.cpu_percent(percpu=True)
        tracker.sample()
        self.msleep(300)
        while self._running:
            try:
                data = si.collect_snapshot(tracker)
            except Exception as exc:  # noqa: BLE001
                data = {"error": str(exc)}
            self.snapshot.emit(data)
            waited = 0
            while self._running and waited < self.interval_ms:
                if self._now:
                    self._now = False
                    break
                self.msleep(100)
                waited += 100

    def stop(self):
        self._running = False
        self.wait(5000)


class StatCard(Card):
    def __init__(self, title, series=1, fixed_max=100.0):
        super().__init__(shadow=True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        top = QHBoxLayout()
        top.addWidget(label(title, "cardTitle"))
        top.addStretch()
        self.value = label("—", "statValue")
        top.addWidget(self.value)
        lay.addLayout(top)
        self.sub = label("", "muted")
        self.sub.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.sub)
        self.graph = HistoryGraph(series, fixed_max=fixed_max)
        lay.addWidget(self.graph, 1)
        self.setMinimumHeight(160)


class ProcessModel(QAbstractTableModel):
    @staticmethod
    def headers():
        return [tr("PID"), tr("İşlem Adı"), tr("Kullanıcı"), tr("CPU %"), tr("Bellek %"), tr("Bellek"), tr("Durum")]

    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(self.headers())

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers()[section]
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        r, c = self.rows[index.row()], index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return [str(r[0]), r[1], r[2], f"{r[3]:.1f}", f"{r[4]:.1f}", si.human_bytes(r[5]), r[6]][c]
        if role == Qt.ItemDataRole.UserRole:
            return [r[0], r[1].lower(), r[2], r[3], r[4], r[5], r[6]][c]
        if role == Qt.ItemDataRole.TextAlignmentRole and c in (0, 3, 4, 5):
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return None

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()


class ProcessFilter(QSortFilterProxyModel):
    def __init__(self):
        super().__init__()
        self.text = ""
        self.setSortRole(Qt.ItemDataRole.UserRole)
        self.setDynamicSortFilter(True)

    def set_text(self, t):
        self.text = t.lower().strip()
        self.invalidateFilter()

    def filterAcceptsRow(self, row, parent):
        if not self.text:
            return True
        r = self.sourceModel().rows[row]
        return self.text in r[1].lower() or self.text in r[2].lower() or self.text == str(r[0])


class ProcessesPanel(QWidget):
    status = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.search = QLineEdit(placeholderText=tr("🔍 İşlem adı, kullanıcı veya PID ara..."))
        self.count = label("", "muted")
        self.btn_term = make_button(tr("⏹ İşlemi Sonlandır"), "danger")
        self.btn_kill = make_button(tr("💀 Zorla Kapat"), "danger")
        for w in (self.search, self.count):
            bar.addWidget(w)
        bar.addStretch()
        bar.addWidget(self.btn_term)
        bar.addWidget(self.btn_kill)
        lay.addLayout(bar)
        self.model, self.proxy = ProcessModel(), ProcessFilter()
        self.proxy.setSourceModel(self.model)
        self.view = QTableView()
        self.view.setModel(self.proxy)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(3, Qt.SortOrder.DescendingOrder)
        self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.view.setAlternatingRowColors(True)
        self.view.verticalHeader().hide()
        self.view.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.view)
        self.search.textChanged.connect(self.proxy.set_text)
        self.btn_term.clicked.connect(lambda: self._signal(False))
        self.btn_kill.clicked.connect(lambda: self._signal(True))

    def selected_pid(self):
        idx = self.view.selectionModel().selectedRows()
        if not idx:
            return None, None
        r = self.model.rows[self.proxy.mapToSource(idx[0]).row()]
        return r[0], r[1]

    def update_rows(self, rows):
        pid, _ = self.selected_pid()
        scroll = self.view.verticalScrollBar().value()
        self.model.set_rows(rows)
        if pid is not None:
            for i, r in enumerate(rows):
                if r[0] == pid:
                    self.view.selectRow(self.proxy.mapFromSource(self.model.index(i, 0)).row())
                    break
        self.view.verticalScrollBar().setValue(scroll)
        self.count.setText(tr("{n} işlem").format(n=len(rows)))

    def _signal(self, force):
        pid, name = self.selected_pid()
        if pid is None:
            QMessageBox.information(self, tr("Seçim Yok"), tr("Lütfen önce listeden bir işlem seçin."))
            return
        if pid in (0, 1) or pid == os.getpid():
            QMessageBox.warning(self, tr("Korumalı İşlem"), tr("Bu işlem sonlandırılamaz."))
            return
        verb = tr("zorla kapatılsın") if force else tr("sonlandırılsın")
        if QMessageBox.question(self, tr("Onay"), tr("'{name}' (PID {pid}) {verb} mı?").format(
                name=name, pid=pid, verb=verb)) != QMessageBox.StandardButton.Yes:
            return
        try:
            p = psutil.Process(pid)
            p.kill() if force else p.terminate()
            self.status.emit(f"'{name}' " + tr("işlemine sinyal gönderildi."))
        except psutil.NoSuchProcess:
            QMessageBox.information(self, tr("Bilgi"), tr("İşlem zaten sonlanmış."))
        except psutil.AccessDenied:
            run_commands(self, [Cmd(f"kill -{'KILL' if force else 'TERM'} {pid}", True, f"{name} sonlandırılıyor")],
                         reason=f"'{name}' " + tr("başka bir kullanıcıya ait."),
                         on_done=lambda ok, _f: self.status.emit(tr("İşlem sonlandırıldı.") if ok
                                                                 else tr("İşlem sonlandırılamadı.")))


class ServicesPanel(QWidget):
    status = pyqtSignal(str)
    @staticmethod
    def cols():
        return [tr("Servis"), tr("Açıklama"), tr("Durum"), tr("Alt Durum"), tr("Açılışta")]

    @staticmethod
    def active_label(state):
        return {"active": tr("Etkin"), "inactive": tr("Pasif"), "failed": tr("Başarısız"),
                "activating": tr("Başlıyor"), "deactivating": tr("Duruyor")}.get(state, state)

    def __init__(self):
        super().__init__()
        self.services, self.loaded = [], False
        lay = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.search = QLineEdit(placeholderText=tr("🔍 Servis ara..."))
        self.filter = QComboBox()
        self.filter.addItems([tr("Tümü"), tr("Çalışanlar"), tr("Durdurulanlar"), tr("Başarısız"), tr("Açılışta Etkin")])
        self.btn_refresh = make_button(tr("🔄 Yenile"))
        bar.addWidget(self.search, 2)
        bar.addWidget(self.filter)
        bar.addWidget(self.btn_refresh)
        bar.addStretch()
        self.buttons = {}
        for key, text, var in (("start", tr("▶ Başlat"), "success"), ("stop", tr("⏹ Durdur"), "danger"),
                               ("restart", tr("🔁 Yeniden Başlat"), None), ("enable", tr("✅ Etkinleştir"), None),
                               ("disable", tr("🚫 Devre Dışı Bırak"), None)):
            b = make_button(text, var)
            b.clicked.connect(lambda _=False, k=key: self._action(k))
            bar.addWidget(b)
            self.buttons[key] = b
        lay.addLayout(bar)
        self.table = QTableWidget(0, len(self.cols()))
        self.table.setHorizontalHeaderLabels(self.cols())
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table)
        self.btn_refresh.clicked.connect(self.load)
        self.search.textChanged.connect(self.populate)
        self.filter.currentIndexChanged.connect(self.populate)

    def load(self):
        self.loaded = True
        self.btn_refresh.setEnabled(False)
        self.status.emit(tr("Servisler yükleniyor..."))
        run_async(si.list_services, on_result=self._loaded, on_error=self._error)

    def _loaded(self, services):
        self.services = services
        self.btn_refresh.setEnabled(True)
        self.populate()
        self.status.emit(tr("{n} servis yüklendi.").format(n=len(services)))

    def _error(self, msg):
        self.btn_refresh.setEnabled(True)
        QMessageBox.warning(self, tr("Hata"), tr("Servisler okunamadı:") + f"\n{msg}")

    def populate(self):
        q, f = self.search.text().lower(), self.filter.currentIndex()
        rows = []
        for s in self.services:
            if q and q not in s["name"].lower() and q not in s["desc"].lower():
                continue
            if (f == 1 and s["sub"] != "running") or (f == 2 and s["active"] != "inactive") or \
                    (f == 3 and s["active"] != "failed") or (f == 4 and s["enabled"] != "enabled"):
                continue
            rows.append(s)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for i, s in enumerate(rows):
            vals = [s["name"], s["desc"], self.active_label(s["active"]), s["sub"],
                    {"enabled": tr("Evet"), "disabled": tr("Hayır"), "static": tr("Statik"),
                     "masked": tr("Maskeli")}.get(s["enabled"], s["enabled"])]
            for c, v in enumerate(vals):
                self.table.setItem(i, c, SortItem(v))
        self.table.setSortingEnabled(True)
        self.table.resizeColumnToContents(0)

    def _action(self, action):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, tr("Seçim Yok"), tr("Lütfen bir servis seçin."))
            return
        name = self.table.item(row, 0).text()
        run_commands(self, [Cmd(f"systemctl {action} {shlex.quote(name)}", True, f"{name}: {action}")],
                     reason=f"'{name}'", on_done=lambda ok, _f: self._done(ok, name))

    def _done(self, ok, name):
        self.status.emit(f"'{name}' " + (tr("servisi güncellendi.") if ok else tr("servisi için işlem başarısız oldu.")))
        if not ok:
            QMessageBox.warning(self, tr("Hata"), f"'{name}' " + tr("servisi için işlem başarısız oldu."))
        self.load()


class StartupPanel(QWidget):
    status = pyqtSignal(str)

    @staticmethod
    def cols():
        return [tr("Uygulama"), tr("Komut"), tr("Durum"), tr("Kaynak")]

    def __init__(self):
        super().__init__()
        self.entries = []
        lay = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.show_hidden = QCheckBox(tr("Gizli sistem girdilerini göster"))
        bar.addWidget(self.show_hidden)
        bar.addStretch()
        acts = ((tr("✅ Etkinleştir"), "success", lambda: self._toggle(True)),
                (tr("🚫 Devre Dışı Bırak"), None, lambda: self._toggle(False)),
                (tr("➕ Yeni Ekle"), "primary", self._add), (tr("🗑 Kaldır"), "danger", self._remove),
                (tr("🔄 Yenile"), None, self.load))
        for text, var, fn in acts:
            b = make_button(text, var)
            b.clicked.connect(fn)
            bar.addWidget(b)
        lay.addLayout(bar)
        self.table = QTableWidget(0, len(self.cols()))
        self.table.setHorizontalHeaderLabels(self.cols())
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        lay.addWidget(self.table)
        self.show_hidden.toggled.connect(self.load)
        self.load()

    def load(self):
        self.entries = si.list_startup_apps(self.show_hidden.isChecked())
        self.table.setRowCount(len(self.entries))
        for i, e in enumerate(self.entries):
            state = tr("🟢 Etkin") if e["enabled"] else tr("⚪ Devre dışı")
            for c, v in enumerate([e["name"], e["exec"], state, tr(e["source"])]):
                self.table.setItem(i, c, SortItem(v))
        self.table.resizeColumnToContents(0)

    def _current(self):
        r = self.table.currentRow()
        if r < 0:
            QMessageBox.information(self, tr("Seçim Yok"), tr("Lütfen bir başlangıç uygulaması seçin."))
            return None
        return self.entries[r]

    def _toggle(self, enabled):
        e = self._current()
        if e:
            try:
                si.set_startup_enabled(e, enabled)
                self.status.emit(f"'{e['name']}' " + tr("etkinleştirildi" if enabled else "devre dışı bırakıldı") + ".")
            except OSError as exc:
                QMessageBox.warning(self, tr("Hata"), str(exc))
            self.load()

    def _add(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(tr("Başlangıç Uygulaması Ekle"))
        form = QFormLayout(dlg)
        name, cmd, comment = QLineEdit(), QLineEdit(), QLineEdit()
        form.addRow(tr("Ad:"), name)
        form.addRow(tr("Komut:"), cmd)
        form.addRow(tr("Açıklama:"), comment)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(tr("Ekle"))
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("İptal"))
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() and name.text().strip() and cmd.text().strip():
            si.add_startup_app(name.text().strip(), cmd.text().strip(), comment.text().strip())
            self.load()

    def _remove(self):
        e = self._current()
        if e and QMessageBox.question(self, tr("Onay"), f"'{e['name']}' " + tr("başlangıçtan kaldırılsın mı?")) == QMessageBox.StandardButton.Yes:
            if not si.remove_startup_app(e):
                QMessageBox.information(self, tr("Bilgi"), tr("Bu bir sistem girdisi olduğu için silinemez; devre dışı bırakıldı."))
            self.load()


class TaskManagerTab(QWidget):
    status_message = pyqtSignal(str)

    def __init__(self, interval=2):
        super().__init__()
        self.pal = None
        self.core_bars, self.part_rows = [], {}
        self._boosting = False
        self._boost_before = 0
        self._boost_tmp_before = 0
        self._boost_freed = 0
        self._boost_note = False
        root = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Vertical)
        root.addWidget(split)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        boost_row = QHBoxLayout()
        boost_row.addWidget(label(tr("Sistem Durumu"), "sectionTitle"))
        self.boost_info = label("", "boostHint")
        boost_row.addWidget(self.boost_info)
        boost_row.addStretch()
        self.boost_btn = make_button("⚡ " + tr("HIZLANDIR"), "boost")
        self.boost_btn.setToolTip(tr("Sistemi Hızlandır"))
        self.boost_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boost_btn.clicked.connect(self.run_boost)
        boost_row.addWidget(self.boost_btn)
        tl.addLayout(boost_row)
        self.boost_bar = QProgressBar()
        self.boost_bar.setFixedHeight(6)
        self.boost_bar.setTextVisible(False)
        self.boost_bar.hide()
        tl.addWidget(self.boost_bar)
        row = QHBoxLayout()
        self.cpu_card = StatCard(tr("🧠 İşlemci"))
        self.mem_card = StatCard(tr("💾 Bellek (RAM)"))
        self.disk_card = StatCard(tr("💽 Disk G/Ç"), 2, None)
        self.net_card = StatCard(tr("🌐 Ağ"), 2, None)
        self.gpu_card = StatCard(tr("🎮 Ekran Kartı"))
        self.gpu_card.hide()
        for c in (self.cpu_card, self.mem_card, self.disk_card, self.net_card, self.gpu_card):
            row.addWidget(c)
        tl.addLayout(row)
        mid = QHBoxLayout()
        self.cores_card = Card()
        cl = QVBoxLayout(self.cores_card)
        cl.addWidget(label(tr("Çekirdek Başına CPU Kullanımı"), "cardTitle"))
        self.cores_grid = QGridLayout()
        cl.addLayout(self.cores_grid)
        self.store_card = Card()
        self.store_lay = QVBoxLayout(self.store_card)
        self.store_lay.addWidget(label(tr("Takas ve Depolama"), "cardTitle"))
        self.swap_bar = self._bar_row(self.store_lay, tr("Takas (Swap)"))
        self.parts_lay = QVBoxLayout()
        self.store_lay.addLayout(self.parts_lay)
        self.uptime = label("", "muted")
        self.store_lay.addWidget(self.uptime)
        self.store_lay.addStretch()
        mid.addWidget(self.cores_card, 3)
        mid.addWidget(self.store_card, 2)
        tl.addLayout(mid)
        split.addWidget(top)
        self.sub = QTabWidget()
        self.sub.setObjectName("subTabs")
        self.procs, self.services, self.startup = ProcessesPanel(), ServicesPanel(), StartupPanel()
        self.sub.addTab(self.procs, tr("⚙️ İşlemler"))
        self.sub.addTab(self.services, tr("🧩 Servisler"))
        self.sub.addTab(self.startup, tr("🚀 Başlangıç Uygulamaları"))
        for p in (self.procs, self.services, self.startup):
            p.status.connect(self.status_message)
        self.sub.currentChanged.connect(lambda i: i == 1 and not self.services.loaded and self.services.load())
        split.addWidget(self.sub)
        split.setStretchFactor(1, 1)
        self.monitor = MonitorWorker(interval * 1000)
        connect_main(self.monitor, self.monitor.snapshot, self._on_snapshot)
        self.monitor.start()

    def _bar_row(self, layout, text):
        h = QHBoxLayout()
        name, val = label(text), label("", "muted")
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setFixedHeight(10)
        h.addWidget(name)
        h.addWidget(bar, 1)
        h.addWidget(val)
        layout.addLayout(h)
        return bar, val

    def set_interval(self, sec):
        self.monitor.interval_ms = sec * 1000

    def run_boost(self):
        if self._boosting:
            return
        self._boosting = True
        self._boost_before = psutil.virtual_memory().available
        self._boost_tmp_before = si.dir_size("/tmp", 86400)
        thumbs = Path.home() / ".cache" / "thumbnails"
        cmds = [
            Cmd("sync; echo 3 > /proc/sys/vm/drop_caches", True, tr("Bellek önbelleği boşaltılıyor")),
            Cmd("find /tmp -mindepth 1 -maxdepth 1 -mtime +0 ! -name '.X11-unix' ! -name '.ICE-unix' "
                "! -name '.XIM-unix' ! -name '.font-unix' ! -name 'systemd-private-*' ! -name '.X*-lock' "
                "-exec rm -rf -- {} + 2>/dev/null; true", True, tr("Geçici dosyalar siliniyor")),
            Cmd(f"rm -rf {shlex.quote(str(thumbs))}/* 2>/dev/null; true", False, tr("Küçük resim önbelleği temizleniyor")),
            Cmd("sync", False, tr("Kullanılmayan bellek serbest bırakılıyor")),
        ]
        self.boost_btn.setEnabled(False)
        self.boost_btn.setText("⏳ " + tr("Hızlandırma sürüyor..."))
        self.boost_info.setText(tr("Sistem kaynakları serbest bırakılıyor, lütfen bekleyin."))
        self.status_message.emit(tr("Hızlandırma sürüyor..."))
        self.boost_bar.setRange(0, len(cmds))
        self.boost_bar.setValue(0)
        self.boost_bar.show()
        run_commands(self, cmds, reason=tr("Sistem kaynakları serbest bırakılıyor, lütfen bekleyin."),
                     on_step_started=lambda i, _t, _d, _g: self.boost_bar.setValue(i),
                     on_done=self._boost_done)

    def _boost_done(self, ok, _failed):
        self._boosting = False
        self.boost_bar.setValue(self.boost_bar.maximum())
        self.boost_bar.hide()
        self.boost_btn.setEnabled(True)
        self.boost_btn.setText("⚡ " + tr("HIZLANDIR"))
        freed = max(0, psutil.virtual_memory().available - self._boost_before)
        tmp_freed = max(0, self._boost_tmp_before - si.dir_size("/tmp", 86400))
        self._boost_freed = freed
        self._boost_note = True
        self.mem_card.graph.add_marker()
        self.monitor.request_now()
        QTimer.singleShot(15000, self._clear_boost_note)
        msg = (f"{tr('Serbest bırakılan bellek:')} {si.human_bytes(freed)}  •  "
               f"{tr('Silinen geçici dosya:')} {si.human_bytes(tmp_freed)}")
        self.boost_info.setText(("✅ " if ok else "⚠️ ") + msg)
        self.status_message.emit(("✅ " + tr("Hızlandırma tamamlandı.")) if ok else ("⚠️ " + tr("Hızlandırma tamamlanamadı.")))

    def _clear_boost_note(self):
        self._boost_freed = 0
        self._boost_note = False

    def shutdown(self):
        self.monitor.stop()

    def apply_theme(self, p):
        self.pal = p
        self.cpu_card.graph.set_colors([p["accent"]], p["border"])
        self.mem_card.graph.set_colors([p["mauve"]], p["border"], p["accent"])
        self.disk_card.graph.set_colors([p["peach"], p["teal"]], p["border"])
        self.net_card.graph.set_colors([p["green"], p["accent"]], p["border"])
        self.gpu_card.graph.set_colors([p["green"]], p["border"])

    def _dot(self, key):
        return f"<span style='color:{self.pal[key]}'>●</span>" if self.pal else "●"

    @staticmethod
    def _set_bar(bar, percent):
        bar.setValue(int(percent))
        set_prop(bar, "level", level_for(percent))

    def _on_snapshot(self, d):
        if "error" in d:
            self.status_message.emit(f"İzleme hatası: {d['error']}")
            return
        r = d["rates"]
        self.cpu_card.value.setText(f"%{d['cpu_total']:.0f}")
        extra = [f"{si.NCPU} " + tr("iş parçacığı")]
        if d["cpu_freq"]:
            extra.append(f"{d['cpu_freq'] / 1000:.2f} GHz".replace(".", ","))
        if d["cpu_temp"]:
            extra.append(f"{d['cpu_temp']:.0f}°C")
        self.cpu_card.sub.setText(" • ".join(extra))
        self.cpu_card.graph.add(d["cpu_total"])
        self.mem_card.value.setText(f"%{d['mem_percent']:.0f}")
        mem_sub = f"{si.human_bytes(d['mem_used'])} / {si.human_bytes(d['mem_total'])}"
        if self._boost_note and self.pal:
            mem_sub += (f"  <span style='color:{self.pal['green']};font-weight:700'>"
                        f"{tr('↓ {x} boşaltıldı').format(x=si.human_bytes(self._boost_freed))}</span>")
        self.mem_card.sub.setText(mem_sub)
        self.mem_card.graph.add(d["mem_percent"])
        self.disk_card.value.setText(si.human_bytes(r["disk_read"] + r["disk_write"], "/s"))
        self.disk_card.sub.setText(f"{self._dot('peach')} Okuma {si.human_bytes(r['disk_read'], '/s')}  "
                                   f"{self._dot('teal')} Yazma {si.human_bytes(r['disk_write'], '/s')}")
        self.disk_card.graph.add(r["disk_read"], r["disk_write"])
        self.net_card.value.setText(si.human_bytes(r["net_down"], "/s"))
        self.net_card.sub.setText(f"{self._dot('green')} İndirme {si.human_bytes(r['net_down'], '/s')}  "
                                  f"{self._dot('accent')} Yükleme {si.human_bytes(r['net_up'], '/s')}")
        self.net_card.graph.add(r["net_down"], r["net_up"])
        g = d.get("gpu")
        if g:
            self.gpu_card.show()
            self.gpu_card.value.setText(f"%{g['util']:.0f}")
            self.gpu_card.sub.setText(f"VRAM {si.human_bytes(g['mem_used'])} / {si.human_bytes(g['mem_total'])} • {g['temp']:.0f}°C")
            self.gpu_card.graph.add(g["util"])
        per = d["cpu_per"]
        if len(self.core_bars) != len(per):
            cols = 4 if len(per) > 8 else 2
            for i in range(len(per)):
                h = QHBoxLayout()
                bar = QProgressBar()
                bar.setTextVisible(False)
                bar.setFixedHeight(8)
                val = label("", "muted")
                val.setMinimumWidth(36)
                h.addWidget(label(f"Ç{i}"))
                h.addWidget(bar, 1)
                h.addWidget(val)
                self.cores_grid.addLayout(h, i // cols, i % cols)
                self.core_bars.append((bar, val))
        for (bar, val), v in zip(self.core_bars, per):
            self._set_bar(bar, v)
            val.setText(f"%{v:.0f}")
        self._set_bar(self.swap_bar[0], d["swap_percent"])
        self.swap_bar[1].setText(f"{si.human_bytes(d['swap_used'])} / {si.human_bytes(d['swap_total'])}")
        for p in d["partitions"]:
            if p["mount"] not in self.part_rows:
                self.part_rows[p["mount"]] = self._bar_row(self.parts_lay, f"Disk {p['mount']}")
            bar, val = self.part_rows[p["mount"]]
            self._set_bar(bar, p["percent"])
            val.setText(f"{si.human_bytes(p['used'])} / {si.human_bytes(p['total'])}")
        up = int(d["uptime"])
        self.uptime.setText(tr("Çalışma süresi: {d} {du} {h} {hu} {m} {mu} • Yük: {l0:.2f} {l1:.2f} {l2:.2f}").format(
            d=up // 86400, du=tr("gün"), h=up % 86400 // 3600, hu=tr("sa"), m=up % 3600 // 60, mu=tr("dk"),
            l0=d["load"][0], l1=d["load"][1], l2=d["load"][2]))
        self.procs.update_rows(d["procs"])
