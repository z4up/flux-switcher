"""flux - account switcher for game launchers (Windows).

Install once:  pip install PySide6
Run:           python flux.py
Quick switch:  python flux.py --switch "Steam" "account_name"
"""
import logging
import os
import shutil
import sys
import zlib
from pathlib import Path

from PySide6.QtCore import (Property, QEasingCurve, QObject, QPoint, QPointF, QPropertyAnimation, QRectF, QRunnable,
                            QSize, Qt, QThreadPool, QTimer, Signal)
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import engine
import updater
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QSystemTrayIcon

# Soft dark palette, tuned to be easy on the eyes. Change a color here and the whole window follows.
C = dict(bg="#14171F", side="#10131A", card="#1B202B", hover="#232A38", line="#2A3140", text="#DDE2EE",
         muted="#8E97AC", accent="#7C93FF", accent_hover="#94A6FF", sel="#262E45", good="#5FCB93", ink="#0F1320")

QSS = """
* { font-family: "Segoe UI"; font-size: 14px; color: %(text)s; outline: none; }
QMainWindow { background: %(bg)s; }
#side, #footer { background: %(side)s; }
QLabel { background: transparent; }
#muted { color: %(muted)s; }
#title { font-size: 26px; font-weight: 600; }
#logo { font-size: 24px; font-weight: 700; }
#cardTitle { font-size: 17px; font-weight: 600; }
#rowTitle { font-size: 15px; font-weight: 600; }
QPushButton { background: %(line)s; border: none; border-radius: 10px; padding: 9px 16px; }
QPushButton:hover { background: %(hover)s; }
QPushButton#primary { background: %(accent)s; color: %(ink)s; font-weight: 600; }
QPushButton#primary:hover { background: %(accent_hover)s; }
QPushButton#ghost { background: transparent; color: %(muted)s; padding: 6px 12px; }
QPushButton#ghost:hover { background: %(hover)s; color: %(text)s; }
QPushButton#nav { background: transparent; color: %(muted)s; text-align: left; padding: 12px 16px; font-size: 15px; border-radius: 12px; }
QPushButton#nav:hover { background: %(card)s; }
QPushButton#nav:checked { background: %(sel)s; color: %(text)s; }
QFrame#card, QFrame#row { background: %(card)s; border: 2px solid transparent; border-radius: 16px; }
QFrame#card:hover { background: %(hover)s; }
QFrame#card[selected="true"] { background: %(sel)s; border: 2px solid %(accent)s; }
QFrame#row[current="true"] { border: 2px solid %(accent)s; }
QFrame#panel { background: %(side)s; border: 1px solid %(line)s; border-radius: 18px; }
QLineEdit { background: %(card)s; border: 1px solid %(line)s; border-radius: 20px; padding: 10px 18px; selection-background-color: %(accent)s; }
QLineEdit:focus { border: 1px solid %(accent)s; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: %(line)s; border-radius: 3px; min-height: 36px; }
QScrollBar::handle:vertical:hover { background: %(muted)s; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; height: 0; }
QMenu { background: %(card)s; border: 1px solid %(line)s; border-radius: 10px; padding: 6px; }
QMenu::item { padding: 8px 24px 8px 14px; border-radius: 6px; }
QMenu::item:selected { background: %(sel)s; }
QProgressBar { background: %(line)s; border: none; border-radius: 2px; min-height: 4px; max-height: 4px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 2px; }
QDialog, QMessageBox, QInputDialog { background: %(side)s; }
""" % C


def mix(a, b, t):
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def shorten(s, n):
    return s if len(s) <= n else s[:n - 1] + "\u2026"


def label(text, name=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        w.setObjectName(name)
    return w


def refresh_style(w):
    w.style().unpolish(w)
    w.style().polish(w)


# ───────────────────────── small custom widgets ─────────────────────────
_pix_cache = {}


def load_pix(path):
    """Decodes each profile picture once; later refreshes reuse the same pixmap."""
    if not path:
        return None
    if path not in _pix_cache:
        pm = QPixmap(str(path)) if Path(path).is_file() else QPixmap()
        _pix_cache[path] = None if pm.isNull() else pm
    return _pix_cache[path]


class Avatar(QWidget):
    """A round picture, or a colored circle with a letter. Painted by Qt, so the edges are smooth."""

    def __init__(self, label, size, color=None, image=None, ring=False):
        super().__init__()
        self.setFixedSize(size, size)
        self.label, self.ring = label, ring
        hue = zlib.crc32(label.encode()) % 360 / 360
        self.color = QColor(color) if color else QColor.fromHsvF(hue, .45, .92)
        self.pix = load_pix(image)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.pix:
            clip = QPainterPath()
            clip.addEllipse(r)
            p.setClipPath(clip)
            p.drawPixmap(r, self.pix, QRectF(self.pix.rect()))
            p.setClipping(False)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.color)
            p.drawEllipse(r)
            font = QFont("Segoe UI")
            font.setBold(True)
            font.setPixelSize(int(self.height() * .4))
            p.setFont(font)
            p.setPen(QColor(C["ink"]))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, (self.label[:1] or "?").upper())
        if self.ring:
            p.setPen(QPen(QColor(C["accent"]), 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r)


class Switch(QAbstractButton):
    """An on/off switch whose knob slides."""

    def __init__(self, text=""):
        super().__init__()
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._knob = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._slide)

    def _get_knob(self):
        return self._knob

    def _set_knob(self, v):
        self._knob = v
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def set_value(self, on):  # set the state without animating
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._knob = 1.0 if on else 0.0
        self.update()

    def _slide(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._knob)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def sizeHint(self):
        extra = 12 + self.fontMetrics().horizontalAdvance(self.text()) if self.text() else 0
        return QSize(44 + extra, 26)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mix(QColor(C["line"]), QColor(C["accent"]), self._knob))
        p.drawRoundedRect(QRectF(0, 3, 42, 20), 10, 10)
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(3 + self._knob * 22, 6, 14, 14))
        if self.text():
            p.setPen(QColor(C["text"]))
            p.drawText(QRectF(54, 0, self.width() - 54, self.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


def asset(name):
    """A file from the assets folder, both from source and inside flux.exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


class LogoMark(QWidget):
    """The flux logo, drawn from assets/icon-256.png."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(40, 40)
        self.pix = QPixmap(str(asset("icon-256.png")))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if self.pix.isNull():
            return
        p.drawPixmap(QRectF(0, 0, 40, 40), self.pix, QRectF(self.pix.rect()))


class LauncherCard(QFrame):
    clicked = Signal(str)

    def __init__(self, name, color):
        super().__init__()
        self.setObjectName("card")
        self.name = name
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(104)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 12, 18, 12)
        row.setSpacing(14)
        row.addWidget(Avatar(name, 58, color))
        col = QVBoxLayout()
        col.setSpacing(1)
        title = label(name, "cardTitle")
        self.who, self.state = label("", "muted"), QLabel()
        for w in (title, self.who, self.state):
            col.addWidget(w)
        row.addLayout(col, 1)

    def set_info(self, who, running):
        self.who.setText(who)
        dot = C["good"] if running else C["muted"]
        self.state.setText(f'<span style="color:{dot}">\u25CF</span> '
                           f'<span style="color:{C["muted"]}">{"Running" if running else "Closed"}</span>')

    def set_selected(self, on):
        value = "true" if on else "false"
        if self.property("selected") == value:
            return
        self.setProperty("selected", value)
        refresh_style(self)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.name)


class TaskSignals(QObject):
    done = Signal(bool, str)


class Task(QRunnable):
    """Runs slow work on a background thread so the window never freezes."""

    def __init__(self, fn):
        super().__init__()
        self.fn, self.sig = fn, TaskSignals()
        self.setAutoDelete(False)

    def run(self):
        try:
            self.sig.done.emit(True, self.fn() or "")
        except Exception as e:
            logging.exception("Background task failed")
            self.sig.done.emit(False, str(e))


# ───────────────────────── the window ─────────────────────────
class UpdateSignals(QObject):
    done = Signal(object)


class UpdateCheck(QRunnable):
    """Asks GitHub for the newest release in the background. Emits (manual, found, error)."""

    def __init__(self, manual):
        super().__init__()
        self.manual = manual
        self.sig = UpdateSignals()
        self.setAutoDelete(False)

    def run(self):
        try:
            self.sig.done.emit((self.manual, updater.latest_release(), None))
        except Exception as e:
            self.sig.done.emit((self.manual, None, str(e) or type(e).__name__))


class Flux(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("flux")
        self.resize(1180, 720)
        self.setMinimumSize(1000, 620)
        self.plats, self.cfg = engine.load_platforms(), engine.load_settings()
        self.sel = next(iter(self.plats), None)
        self.data, self.procs, self.cards = {}, set(), {}
        self.busy = self.live = False
        self.task = self._then = None
        self._fail = ""
        self.release = None
        self._update_script = None
        self.pool = QThreadPool.globalInstance()
        self.watch = QTimer(self)
        self.watch.timeout.connect(self._poll_new)
        self.watch_info = None

        self._build()
        self.reload()
        self.setup_tray()
        tick = QTimer(self)
        tick.timeout.connect(self.tick)
        tick.start(6000)
        if self.cfg["auto_update"]:
            self.check_updates(manual=False)

    # ---- tray ----
    def setup_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(QIcon(str(asset("icon-256.png"))), self)
        self.tray.setToolTip("flux")
        self.tray_menu = QMenu()
        self.tray_menu.aboutToShow.connect(self.fill_tray)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.tray_clicked)
        self.tray.show()

    def fill_tray(self):
        """Rebuilt each time the menu opens, so it always shows the latest accounts."""
        self.tray_menu.clear()
        any_saved = False
        for name in self.plats:
            items = self.data.get(name, [])
            if not items:
                continue
            any_saved = True
            sub = self.tray_menu.addMenu(name)
            for it in items:
                act = sub.addAction(("\u2713  " if it["current"] else "    ") + it["title"])
                act.triggered.connect(lambda _=False, i=it: self.switch(i))
        if not any_saved:
            self.tray_menu.addAction("No saved accounts yet").setEnabled(False)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Open flux").triggered.connect(self.show_window)
        self.tray_menu.addAction("Quit flux").triggered.connect(QApplication.quit)

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_window()

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---- layout ----
    def _build(self):
        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        outer.addLayout(body, 1)
        body.addWidget(self._build_side())
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_accounts())
        self.stack.addWidget(self._build_settings())
        body.addWidget(self.stack, 1)

        foot = QFrame()
        foot.setObjectName("footer")
        foot.setFixedHeight(40)
        row = QHBoxLayout(foot)
        row.setContentsMargins(24, 0, 24, 0)
        self.status = QLabel("Ready.")
        self.update_btn = QPushButton()
        self.update_btn.setObjectName("primary")
        self.update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_btn.clicked.connect(self.install_update)
        self.update_btn.hide()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(150)
        self.progress.hide()
        row.addWidget(self.status, 1)
        row.addWidget(self.update_btn)
        row.addWidget(self.progress)
        outer.addWidget(foot)

    def _build_side(self):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(232)
        v = QVBoxLayout(side)
        v.setContentsMargins(18, 26, 18, 20)
        v.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(LogoMark())
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("flux", "logo"))
        names.addWidget(label("Account Switcher", "muted"))
        top.addLayout(names)
        top.addStretch(1)
        v.addLayout(top)
        v.addSpacing(26)
        for i, text in enumerate(("Accounts", "Settings")):
            b = QPushButton(text)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setChecked(i == 0)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            v.addWidget(b)
        v.addStretch(1)
        self.streamer = Switch("Streamer mode")
        self.streamer.set_value(self.cfg["streamer"])
        self.streamer.toggled.connect(self.on_streamer)
        hint = QLabel("Hides logins and IDs. Turns on by itself while OBS or XSplit is open.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        v.addWidget(self.streamer)
        v.addWidget(hint)
        return side

    def _build_accounts(self):
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(28, 24, 24, 16)
        h.setSpacing(22)
        center = QVBoxLayout()
        center.setSpacing(12)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search launchers and accounts...")
        self.search.textChanged.connect(lambda _text: self.layout_cards())
        refresh = QPushButton("Refresh")
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.clicked.connect(lambda: self.reload(True))
        bar.addWidget(self.search, 1)
        bar.addWidget(refresh)
        center.addLayout(bar)
        center.addSpacing(10)
        title = QLabel("Your launchers")
        title.setObjectName("title")
        self.count = QLabel()
        self.count.setObjectName("muted")
        center.addWidget(title)
        center.addWidget(self.count)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setContentsMargins(0, 6, 8, 0)
        self.grid.setSpacing(14)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        scroll.setWidget(holder)
        center.addWidget(scroll, 1)
        h.addLayout(center, 1)

        self.panel = QFrame()
        self.panel.setObjectName("panel")
        self.panel.setFixedWidth(380)
        self.panel_layout = QVBoxLayout(self.panel)
        self.panel_layout.setContentsMargins(20, 20, 20, 16)
        self.panel_body = QWidget()
        self.panel_layout.addWidget(self.panel_body)
        h.addWidget(self.panel)
        return page

    def _build_settings(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 16)
        v.setSpacing(10)
        title = QLabel("Settings")
        title.setObjectName("title")
        sub = QLabel("Steam is found automatically, wherever it is installed. Only set a program path if a launcher can't be found.")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        v.addWidget(title)
        v.addWidget(sub)
        v.addSpacing(8)
        self.settings_body = QWidget()
        v.addWidget(self.settings_body)
        v.addStretch(1)
        row = QHBoxLayout()
        for text, path in (("Open data folder", engine.DATA), ("Edit launchers file", engine.PLATFORMS_FILE)):
            b = QPushButton(text)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, p=path: self.open_path(p))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        upd = QHBoxLayout()
        upd.addWidget(label(f"flux v{updater.VERSION}", "muted"))
        upd.addStretch(1)
        auto = Switch("Check for updates when flux starts")
        auto.set_value(self.cfg["auto_update"])
        auto.toggled.connect(self.on_auto_update)
        now = QPushButton("Check for updates now")
        now.setCursor(Qt.CursorShape.PointingHandCursor)
        now.clicked.connect(lambda: self.check_updates(manual=True))
        upd.addWidget(auto)
        upd.addSpacing(16)
        upd.addWidget(now)
        v.addLayout(upd)
        return page

    # ---- showing data ----
    def mask(self, s):
        return "\u2022" * 8 if self.cfg["streamer"] or self.live else s

    def say(self, text):
        self.status.setText(text)

    def go(self, index):
        self.stack.setCurrentIndex(index)
        if index == 1:
            self.render_settings()

    def reload(self, announce=False):
        self.plats = engine.load_platforms()
        if self.sel not in self.plats:
            self.sel = next(iter(self.plats), None)
        self.procs = engine.process_names()
        self.data = {n: engine.accounts_for(p, self.cfg) for n, p in self.plats.items()}
        if set(self.cards) != set(self.plats):
            self.rebuild_cards()
        self.refresh_cards()
        self.layout_cards()
        self.render_panel()
        if self.stack.currentIndex() == 1:
            self.render_settings()
        if announce:
            self.say("Refreshed.")

    def rebuild_cards(self):
        for card in self.cards.values():
            card.setParent(None)
            card.deleteLater()
        self.cards = {}
        for name, plat in self.plats.items():
            card = LauncherCard(name, plat.get("color"))
            card.clicked.connect(self.select)
            self.cards[name] = card

    def refresh_cards(self):
        for name, card in self.cards.items():
            current = next((a for a in self.data.get(name, []) if a["current"]), None)
            card.set_info(self.mask(current["who"]) if current else "No account yet",
                          engine.is_running(self.plats[name]["kill"], self.procs))
            card.set_selected(name == self.sel)

    def layout_cards(self):
        q = self.search.text().strip().lower()
        while self.grid.count():
            self.grid.takeAt(0)
        shown = [n for n in self.cards if not q or q in n.lower() or any(
            q in a["title"].lower() or q in a["login"].lower() for a in self.data.get(n, []))]
        for i, name in enumerate(shown):
            self.grid.addWidget(self.cards[name], i // 2, i % 2)  # add first (gives it a parent), then show
            self.cards[name].show()
        for name, card in self.cards.items():
            if name not in shown:
                card.hide()
        total = sum(len(self.data.get(n, [])) for n in shown)
        self.count.setText(f"{total} account{'s' if total != 1 else ''}")

    def select(self, name):
        self.sel = name
        for n, card in self.cards.items():
            card.set_selected(n == name)
        self.render_panel()

    def tick(self):
        """Every few seconds: update Running/Closed and notice OBS."""
        self.procs = engine.process_names()
        live = any(a in self.procs for a in engine.STREAM_APPS)
        if live != self.live:
            self.live = live
            self.render_panel()
        self.refresh_cards()

    def on_streamer(self, on):
        self.cfg["streamer"] = on
        engine.save_settings(self.cfg)
        self.refresh_cards()
        self.render_panel()

    # ---- right panel ----
    def render_panel(self):
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        name = self.sel
        plat = self.plats.get(name) if name else None
        if not plat:
            hint = QLabel("Pick a launcher on the left to see its accounts.")
            hint.setObjectName("muted")
            hint.setWordWrap(True)
            v.addWidget(hint)
            v.addStretch(1)
        else:
            self._fill_panel(v, name, plat)
        self.panel_layout.replaceWidget(self.panel_body, body)
        self.panel_body.deleteLater()
        self.panel_body = body

    def _fill_panel(self, v, name, plat):
        steam = plat.get("mode") == "steam"
        items = self.data.get(name, [])
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(Avatar(name, 46, plat.get("color")))
        col = QVBoxLayout()
        col.setSpacing(0)
        title = label(name, "title")
        title.setStyleSheet("font-size: 21px;")
        count = label(f"{len(items)} account{'s' if len(items) != 1 else ''}", "muted")
        col.addWidget(title)
        col.addWidget(count)
        head.addLayout(col, 1)
        more = QPushButton("\u22EE")
        more.setObjectName("ghost")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.clicked.connect(lambda: self.menu(more, [(f"Open {name}", lambda: self.launch_app(name)),
                                                      (f"Close {name}", lambda: self.close_app(name)),
                                                      ("Set program path...", lambda: self.pick_path(name))]))
        head.addWidget(more)
        v.addLayout(head)

        add = QPushButton("Add new account" if steam else "Save current account")
        add.setObjectName("primary")
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.clicked.connect(lambda: self.add_steam(name) if steam else self.save_current(name))
        v.addWidget(add)
        if steam:
            off = Switch("Start in offline mode")
            off.set_value(self.cfg["offline"])
            off.toggled.connect(self.on_offline)
            v.addWidget(off)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        rows = QVBoxLayout(holder)
        rows.setContentsMargins(0, 4, 6, 0)
        rows.setSpacing(8)
        if not items:
            empty = QLabel("No accounts found. Sign in to Steam once, then press Refresh." if steam else
                           f"No saved accounts yet. Sign in to {name} the usual way, then press Save current account.")
            empty.setObjectName("muted")
            empty.setWordWrap(True)
            rows.addWidget(empty)
        for it in items:
            rows.addWidget(self.make_row(it))
        rows.addStretch(1)
        scroll.setWidget(holder)
        v.addWidget(scroll, 1)

    def make_row(self, it):
        row = QFrame()
        row.setObjectName("row")
        row.setProperty("current", "true" if it["current"] else "false")
        h = QHBoxLayout(row)
        h.setContentsMargins(12, 10, 8, 10)
        h.setSpacing(12)
        h.addWidget(Avatar(it["title"], 44, None, it["img"], it["current"]))
        col = QVBoxLayout()
        col.setSpacing(0)
        title = label(shorten(it["title"], 18), "rowTitle")
        sub = label(shorten(self.mask(it["sub"]), 26), "muted")
        col.addWidget(title)
        col.addWidget(sub)
        h.addLayout(col, 1)
        go = QPushButton("Relaunch" if it["current"] else "Switch")
        go.setObjectName("primary")
        go.setCursor(Qt.CursorShape.PointingHandCursor)
        go.clicked.connect(lambda: self.switch(it))
        more = QPushButton("\u22EE")
        more.setObjectName("ghost")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        last = ("Copy SteamID", lambda: self.copy_id(it)) if it["steam"] else ("Remove account", lambda: self.remove(it))
        more.clicked.connect(lambda: self.menu(more, [("Create desktop shortcut", lambda: self.shortcut(it)), last]))
        h.addWidget(go)
        h.addWidget(more)
        return row

    def render_settings(self):
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        for name, plat in self.plats.items():
            row = QFrame()
            row.setObjectName("row")
            h = QHBoxLayout(row)
            h.setContentsMargins(18, 12, 12, 12)
            h.setSpacing(12)
            col = QVBoxLayout()
            col.setSpacing(0)
            title = label(name, "rowTitle")
            exe = engine.find_exe(plat, self.cfg)
            where = label(shorten(exe, 70) if exe else "Not found", "muted")
            col.addWidget(title)
            col.addWidget(where)
            h.addLayout(col, 1)
            browse = QPushButton("Browse...")
            browse.setCursor(Qt.CursorShape.PointingHandCursor)
            browse.clicked.connect(lambda _=False, n=name: self.pick_path(n))
            h.addWidget(browse)
            if name in self.cfg["paths"]:
                auto = QPushButton("Auto")
                auto.setObjectName("ghost")
                auto.setCursor(Qt.CursorShape.PointingHandCursor)
                auto.clicked.connect(lambda _=False, n=name: self.reset_path(n))
                h.addWidget(auto)
            v.addWidget(row)
        self.settings_body.parentWidget().layout().replaceWidget(self.settings_body, body)
        self.settings_body.deleteLater()
        self.settings_body = body

    # ---- small helpers ----
    def menu(self, anchor, entries):
        m = QMenu(self)
        for text, fn in entries:
            m.addAction(text).triggered.connect(lambda *_, f=fn: f())
        m.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def open_path(self, path):
        try:
            os.startfile(str(path))
        except (AttributeError, OSError):
            self.say(f"Open this yourself: {path}")

    def on_offline(self, on):
        self.cfg["offline"] = on
        engine.save_settings(self.cfg)

    def ensure_exe(self, name):
        """Makes sure we know where the program is. If not, asks the user to pick it."""
        if engine.find_exe(self.plats[name], self.cfg):
            return True
        QMessageBox.information(self, f"Find {name}", f"flux couldn't find {name} on this PC.\n\n"
                                "Pick its program file (for example steam.exe) and flux will remember it.")
        return self.pick_path(name)

    def pick_path(self, name):
        path, _ = QFileDialog.getOpenFileName(self, f"Select the {name} program", "", "Programs (*.exe)")
        if not path:
            return False
        self.cfg["paths"][name] = os.path.normpath(path)
        engine.save_settings(self.cfg)
        self.reload()
        self.say(f"{name} path saved.")
        return True

    def reset_path(self, name):
        self.cfg["paths"].pop(name, None)
        engine.save_settings(self.cfg)
        self.reload()

    # ---- background work ----
    def run(self, start, work, fail, then=None):
        if self.busy:
            self.say("Please wait, the last action is still running.")
            return
        self.busy = True
        self._then, self._fail = then, fail
        self.progress.show()
        self.say(start)
        self.task = Task(work)
        self.task.sig.done.connect(self._task_done)
        self.pool.start(self.task)

    def _task_done(self, ok, msg):
        self.busy = False
        self.progress.hide()
        if ok and self._then:
            self._then()
        self.reload()
        logging.info(msg if ok else f"{self._fail}: {msg}")
        self.say(msg if ok else f"{self._fail}: {msg}")

    # ---- updates ----
    def check_updates(self, manual=False):
        job = UpdateCheck(manual)
        self._update_job = job  # keep a reference so Qt doesn't drop it
        job.sig.done.connect(self._update_done)
        if manual:
            self.say("Checking for updates...")
        self.pool.start(job)

    def _update_done(self, result):
        manual, found, error = result
        if error:
            if manual:
                self.say(f"Couldn't check for updates: {error}")
            return
        if not found:
            if manual:
                self.say(f"You have the latest version (v{updater.VERSION}).")
            return
        self.release = found
        self.update_btn.setText(f"Update to v{found['version']}")
        self.update_btn.show()
        self.say(f"Version {found['version']} is out. Click Update to install it.")

    def install_update(self):
        rel = self.release
        if not rel or self.busy:
            return
        note = ("flux will download the update, close, replace itself and open again."
                if updater.is_frozen() else
                "flux will download the update, close, copy the new files over this folder and open again. "
                "Changes you made to flux's own files will be replaced.")
        ask = QMessageBox.question(self, f"Update to v{rel['version']}", note,
                                   QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if ask != QMessageBox.StandardButton.Ok:
            return

        def work():
            self._update_script = updater.prepare(rel)
            return f"Update to v{rel['version']} is ready. Restarting..."

        def then():
            updater.start_update(self._update_script)
            QApplication.quit()

        self.run(f"Downloading v{rel['version']}...", work, "Couldn't update", then)

    def on_auto_update(self, on):
        self.cfg["auto_update"] = on
        engine.save_settings(self.cfg)

    # ---- actions ----
    def switch(self, it):
        name = it["plat"]
        if self.busy or not self.ensure_exe(name):
            return

        def work():
            engine.run_switch(self.plats[name], self.cfg, it["key"])
            return f"Now using {it['title']} on {name}."

        def then():
            self.cfg["current"][name] = it["key"]
            engine.save_settings(self.cfg)

        self.run(f"Switching {name} to {it['title']}...", work, "Couldn't switch", then)

    def launch_app(self, name):
        if self.ensure_exe(name):
            def work():
                engine.launch(self.plats[name], self.cfg)
                return f"{name} is starting."
            self.run(f"Opening {name}...", work, "Couldn't open")

    def close_app(self, name):
        def work():
            engine.close_apps(self.plats[name]["kill"])
            return f"{name} is closed."
        self.run(f"Closing {name}...", work, "Couldn't close")

    def add_steam(self, name):
        plat = self.plats[name]
        if self.busy or not self.ensure_exe(name):
            return
        ask = QMessageBox.question(self, "Add new Steam account",
                                   "flux will close Steam and reopen it on the sign-in screen.\n\n"
                                   "Sign in to the new account and tick Remember me. flux picks it up by itself.",
                                   QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel)
        if ask != QMessageBox.StandardButton.Ok:
            return
        known = {a["id"] for a in engine.steam_accounts(plat, self.cfg)}

        def work():
            if engine.winreg is None:
                raise RuntimeError("Switching only works on Windows.")
            engine.steam_add_new(plat, self.cfg)
            return "Steam is waiting. Sign in to the new account and tick Remember me."

        self.run("Opening Steam on the sign-in screen...", work, "Couldn't open Steam",
                 lambda: self.start_watching(plat, known))

    def start_watching(self, plat, known):
        """Check every 3 seconds (for 10 minutes) until the new account shows up in Steam's list."""
        self.watch_info = [plat, known, 0]
        self.watch.start(3000)

    def _poll_new(self):
        plat, known, tries = self.watch_info
        self.watch_info[2] += 1
        fresh = next((a for a in engine.steam_accounts(plat, self.cfg) if a["id"] not in known), None)
        if fresh:
            self.watch.stop()
            self.reload()
            self.say(f"Saved {fresh['persona']}. You can switch to it any time." if fresh["remember"] else
                     f"Found {fresh['persona']}, but Remember me wasn't ticked, so Steam will ask for a password. "
                     "Sign in again with it ticked.")
        elif tries >= 200:
            self.watch.stop()

    def save_current(self, name):
        text, ok = QInputDialog.getText(self, "Save current account", "Name this account (for example Main or Alt):")
        label = engine.safe(text) if ok else ""
        if not label:
            return
        try:
            skipped = engine.save_profile(self.plats[name], label)
        except Exception as e:
            self.say(f"Couldn't save: {e}")
            return
        self.cfg["current"][name] = label
        engine.save_settings(self.cfg)
        self.reload()
        self.say(f"Saved {label}." + (f" {skipped} file(s) were in use and skipped. Close the launcher and save again."
                                      if skipped else ""))

    def remove(self, it):
        ask = QMessageBox.question(self, "Remove account", f"Remove \u201c{it['title']}\u201d from flux?\n"
                                   f"Your real {it['plat']} account is not touched.")
        if ask == QMessageBox.StandardButton.Yes:
            shutil.rmtree(engine.PROFILES / engine.safe(it["plat"]) / it["key"], ignore_errors=True)
            self.reload()
            self.say(f"Removed {it['title']}.")

    def shortcut(self, it):
        try:
            f = engine.make_shortcut(it["plat"], it["key"], it["title"])
            self.say(f"Shortcut created on your desktop: {f.name}")
        except OSError as e:
            self.say(f"Couldn't create the shortcut: {e}")

    def copy_id(self, it):
        QApplication.clipboard().setText(it["key"])
        self.say("SteamID copied.")


def crash_report(exc_type, exc, tb):
    logging.error("Unhandled error", exc_info=(exc_type, exc, tb))
    engine.message_box("flux", f"Something went wrong:\n{exc}\n\nDetails were saved to:\n{engine.LOG_FILE}")


def main():
    engine.setup_logging()
    updater.cleanup_old()
    sys.excepthook = crash_report
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "--switch":  # desktop shortcuts
        error = engine.cli_switch(args[1], args[2])
        if error:
            logging.error("Shortcut switch failed: %s", error)
            engine.message_box("flux - couldn't switch", error)
        return
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(asset("icon-256.png"))))
    app.setStyleSheet(QSS)
    window = Flux()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
