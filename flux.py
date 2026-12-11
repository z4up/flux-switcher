"""flux - account switcher for game launchers (Windows).

Run:           python flux.py
Quick switch:  python flux.py --switch "Steam" "account"
Tray only:     python flux.py --tray
"""
import logging
import os
import shutil
import sys
import zlib
from pathlib import Path

from PySide6.QtCore import (Property, QEasingCurve, QObject, QPoint, QPropertyAnimation, QRectF,
                            QRunnable, QSize, Qt, QThreadPool, QTimer, Signal)
from PySide6.QtGui import (QColor, QFont, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QProgressBar,
                               QPushButton, QScrollArea, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

import engine
import updater

# Colors. Change them here and the whole window follows.
C = dict(bg="#14171F", side="#10131A", card="#1B202B", hover="#232A38", line="#2A3140", text="#DDE2EE",
         muted="#8E97AC", accent="#7C93FF", accent_hover="#94A6FF", sel="#262E45", good="#5FCB93", ink="#0F1320")

QSS = """
* { font-family: "Segoe UI"; font-size: 14px; color: %(text)s; outline: none; }
QWidget#root { background: %(bg)s; }
QFrame#side { background: %(side)s; }
QLabel { background: transparent; }
QLabel#muted { color: %(muted)s; }
QLabel#title { font-size: 26px; font-weight: 600; }
QLabel#logo { font-size: 24px; font-weight: 700; }
QLabel#cardTitle { font-size: 17px; font-weight: 600; }
QLabel#panelTitle { font-size: 21px; font-weight: 600; }
QLabel#rowTitle { font-size: 15px; font-weight: 600; }
QLabel#section { color: %(accent_hover)s; font-size: 12px; font-weight: 700; padding-top: 14px; }
QPushButton { background: %(line)s; border: none; border-radius: 10px; padding: 9px 16px; }
QPushButton:hover { background: %(hover)s; }
QPushButton#primary { background: %(accent)s; color: %(ink)s; font-weight: 600; }
QPushButton#primary:hover { background: %(accent_hover)s; }
QPushButton#ghost { background: transparent; color: %(muted)s; padding: 4px 10px; font-size: 18px; }
QPushButton#ghost:hover { background: %(hover)s; color: %(text)s; }
QPushButton#nav { background: transparent; color: %(muted)s; text-align: left; padding: 12px 16px; font-size: 15px; border-radius: 12px; }
QPushButton#nav:hover { background: %(card)s; }
QPushButton#nav:checked { background: %(sel)s; color: %(text)s; }
QFrame#card { background: %(card)s; border: 2px solid transparent; border-radius: 16px; }
QFrame#card:hover { background: %(hover)s; }
QFrame#card[selected="true"] { background: %(sel)s; border: 2px solid %(accent)s; }
QFrame#row { background: %(card)s; border: 1px solid %(line)s; border-radius: 14px; }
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
QProgressBar { background: %(line)s; border: none; border-radius: 2px; max-height: 4px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 2px; }
QMessageBox, QInputDialog, QFileDialog { background: %(side)s; }
""" % C

STREAM_CHECK_SECONDS = 6
WATCH_SECONDS = 3
WATCH_TRIES = 200  # 3 seconds x 200 = 10 minutes


# ---------------------------------------------------------------- helpers
def asset(name):
    """A file from the assets folder, both from source and inside a built exe."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def label(text, name=""):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    if name:
        w.setObjectName(name)
    return w


def button(text, primary=False):
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def ghost_button(text):
    b = button(text)
    b.setObjectName("ghost")
    return b


def shorten(text, n):
    return text if len(text) <= n else text[: n - 1] + "\u2026"


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def restyle(w):
    w.style().unpolish(w)
    w.style().polish(w)


def mix(a, b, t):
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


_pix_cache = {}


def load_pix(path):
    """Each profile picture is decoded once and reused."""
    if not path:
        return None
    if path not in _pix_cache:
        pm = QPixmap(str(path)) if Path(path).is_file() else QPixmap()
        _pix_cache[path] = None if pm.isNull() else pm
    return _pix_cache[path]


# ---------------------------------------------------------------- widgets
class Avatar(QWidget):
    """A round picture, or a colored circle with the first letter."""

    def __init__(self, text, size, color=None, image=None, ring=False):
        super().__init__()
        self.setFixedSize(size, size)
        self.text, self.ring = text, ring
        self.pix = load_pix(image)
        hue = zlib.crc32(text.encode()) % 360 / 360
        self.color = QColor(color) if color else QColor.fromHsvF(hue, 0.45, 0.92)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        if self.pix is not None:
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
            font.setPixelSize(int(self.height() * 0.4))
            p.setFont(font)
            p.setPen(QColor(C["ink"]))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, (self.text[:1] or "?").upper())
        if self.ring:
            p.setPen(QPen(QColor(C["accent"]), 2.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(r)


class Switch(QAbstractButton):
    """An on/off switch with a sliding knob."""

    def __init__(self, text=""):
        super().__init__()
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._knob = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self.slide)

    def get_knob(self):
        return self._knob

    def set_knob(self, value):
        self._knob = value
        self.update()

    knob = Property(float, get_knob, set_knob)

    def set_value(self, on):
        """Sets the state without animating or emitting toggled."""
        self.blockSignals(True)
        self.setChecked(on)
        self.blockSignals(False)
        self._knob = 1.0 if on else 0.0
        self.update()

    def slide(self, on):
        self._anim.stop()
        self._anim.setStartValue(self._knob)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def sizeHint(self):
        text_w = self.fontMetrics().horizontalAdvance(self.text()) + 12 if self.text() else 0
        return QSize(44 + text_w, 26)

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


class LogoMark(QWidget):
    """The flux logo, drawn from assets/icon-256.png."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(40, 40)
        self.pix = QPixmap(str(asset("icon-256.png")))

    def paintEvent(self, _):
        if self.pix.isNull():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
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
        self.detail = label("", "muted")
        self.state = QLabel()
        col.addWidget(label(name, "cardTitle"))
        col.addWidget(self.detail)
        col.addWidget(self.state)
        row.addLayout(col, 1)

    def set_info(self, detail, running):
        self.detail.setText(detail)
        dot = C["good"] if running else C["muted"]
        word = "Running" if running else "Closed"
        self.state.setText(f'<span style="color:{dot}">\u25CF</span> <span style="color:{C["muted"]}">{word}</span>')

    def set_selected(self, on):
        value = "true" if on else "false"
        if self.property("selected") != value:
            self.setProperty("selected", value)
            restyle(self)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.name)


class TaskSignals(QObject):
    done = Signal(bool, str)


class UpdateSignals(QObject):
    done = Signal(object)


class Task(QRunnable):
    """Runs slow work on a background thread. The result is delivered to the window's thread."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = TaskSignals()
        self.setAutoDelete(False)

    def run(self):
        try:
            self.signals.done.emit(True, self.fn() or "")
        except Exception as e:
            logging.exception("Background task failed")
            self.signals.done.emit(False, str(e) or type(e).__name__)


class UpdateCheck(QRunnable):
    """Asks GitHub for the newest release. Emits (manual, release, error)."""

    def __init__(self, manual):
        super().__init__()
        self.manual = manual
        self.signals = UpdateSignals()
        self.setAutoDelete(False)

    def run(self):
        try:
            self.signals.done.emit((self.manual, updater.latest_release(), None))
        except Exception as e:
            self.signals.done.emit((self.manual, None, str(e) or type(e).__name__))


# ---------------------------------------------------------------- the window
class Flux(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("flux")
        self.resize(1180, 720)
        self.setMinimumSize(1000, 620)
        self.cfg = engine.load_settings()
        self.plats = engine.load_platforms()
        self.data = {}
        self.running = set()
        self.live = False
        self.sel = next(iter(self.plats), None)
        self.cards = {}
        self.busy = False
        self.task = None
        self.then = None
        self.fail_text = ""
        self.update_job = None
        self.release = None
        self.quitting = False
        self.tray = None
        self.pool = QThreadPool.globalInstance()
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.poll_new)
        self.watch_info = None

        self.build_ui()
        self.setup_tray()
        self.setup_shortcuts()
        self.reload()
        self.ticker = QTimer(self)
        self.ticker.timeout.connect(self.tick)
        self.ticker.start(STREAM_CHECK_SECONDS * 1000)
        if self.cfg["auto_update"]:
            self.check_updates()

    # ---- layout ----
    def build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.build_sidebar())
        self.stack = QStackedWidget()
        self.stack.addWidget(self.build_accounts())
        self.stack.addWidget(self.build_settings())
        body.addWidget(self.stack, 1)
        outer.addLayout(body, 1)
        outer.addWidget(self.build_footer())
        self.go(0)

    def build_sidebar(self):
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(232)
        v = QVBoxLayout(side)
        v.setContentsMargins(18, 24, 18, 20)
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
        self.nav_buttons = []
        for i, text in enumerate(("Accounts", "Settings")):
            b = button(text)
            b.setObjectName("nav")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, i=i: self.go(i))
            v.addWidget(b)
            self.nav_buttons.append(b)
        v.addStretch(1)
        streamer = Switch("Streamer mode")
        streamer.set_value(self.cfg["streamer"])
        streamer.toggled.connect(self.set_flag("streamer", refresh=True))
        hint = label("Hides logins and IDs. Turns on by itself while OBS or XSplit is open.", "muted")
        hint.setWordWrap(True)
        v.addWidget(streamer)
        v.addWidget(hint)
        return side

    def build_footer(self):
        foot = QFrame()
        foot.setObjectName("side")
        foot.setFixedHeight(40)
        row = QHBoxLayout(foot)
        row.setContentsMargins(24, 0, 24, 0)
        self.status = label("Ready.")
        self.update_btn = button("", primary=True)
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
        return foot

    def build_accounts(self):
        page = QWidget()
        h = QHBoxLayout(page)
        h.setContentsMargins(28, 24, 24, 16)
        h.setSpacing(22)

        center = QVBoxLayout()
        center.setSpacing(12)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search launchers and accounts...   (Ctrl+F)")
        self.search.textChanged.connect(self.apply_filter)
        refresh = button("Refresh")
        refresh.clicked.connect(lambda: self.reload(announce=True))
        bar.addWidget(self.search, 1)
        bar.addWidget(refresh)
        center.addLayout(bar)
        center.addWidget(label("Your launchers", "title"))
        self.summary_line = label("", "muted")
        center.addWidget(self.summary_line)
        center.addSpacing(6)

        self.empty_cards = label("", "muted")
        self.empty_cards.hide()
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setContentsMargins(0, 4, 8, 0)
        self.grid.setSpacing(14)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)
        center.addWidget(self.scroll(holder), 1)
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

    def build_settings(self):
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(28, 24, 28, 16)
        v.setSpacing(10)
        v.addWidget(label("Settings", "title"))
        v.addWidget(label("Changes are saved as soon as you make them.", "muted"))
        self.settings_scroll = self.scroll()
        v.addWidget(self.settings_scroll, 1)
        return page

    def scroll(self, widget=None):
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setFrameShape(QFrame.Shape.NoFrame)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        if widget is not None:
            s.setWidget(widget)
        return s

    def set_scroll_content(self, scroll, widget):
        old = scroll.takeWidget()
        if old is not None:
            old.deleteLater()
        scroll.setWidget(widget)

    def go(self, index):
        self.stack.setCurrentIndex(index)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == index)
        if index == 1:
            self.render_settings()

    # ---- data and cards ----
    def reload(self, announce=False):
        self.plats = engine.load_platforms()
        procs = engine.process_names()
        self.running = {n for n, p in self.plats.items() if engine.is_running(p["kill"], procs)}
        self.data = {n: engine.accounts_for(p, self.cfg) for n, p in self.plats.items()}
        if self.sel not in self.plats:
            self.sel = next(iter(self.plats), None)
        if set(self.cards) != set(self.plats):
            self.rebuild_cards()
        self.refresh_cards()
        self.layout_cards()
        self.render_panel()
        if self.stack.currentIndex() == 1:
            self.render_settings()
        if announce:
            self.say("Refreshed.")

    def tick(self):
        """Runs every few seconds: updates Running/Closed and notices OBS or XSplit."""
        procs = engine.process_names()
        self.running = {n for n, p in self.plats.items() if engine.is_running(p["kill"], procs)}
        live = any(app in procs for app in engine.STREAM_APPS)
        changed, self.live = live != self.live, live
        self.refresh_cards()
        if changed:
            self.render_panel()

    def mask(self, text):
        return "\u2022" * 8 if self.cfg["streamer"] or self.live else text

    def summary(self, name):
        items = self.data.get(name, [])
        if not items:
            return "No accounts yet"
        current = next((i for i in items if i["current"]), None)
        count = plural(len(items), "account")
        return f"{count} \u00b7 {self.mask(current['title'])} in use" if current else count

    def rebuild_cards(self):
        self.clear_grid()
        for card in self.cards.values():
            card.deleteLater()
        self.cards = {}
        for name, plat in self.plats.items():
            card = LauncherCard(name, plat.get("color"))
            card.clicked.connect(self.select)
            self.cards[name] = card

    def refresh_cards(self):
        for name, card in self.cards.items():
            card.set_info(self.summary(name), name in self.running)
            card.set_selected(name == self.sel)

    def clear_grid(self):
        self.empty_cards.hide()
        while self.grid.count():
            self.grid.takeAt(0)

    def matches(self, name, q):
        if not q or q in name.lower():
            return True
        return any(q in a["title"].lower() or q in a["login"].lower() for a in self.data.get(name, []))

    def layout_cards(self):
        q = self.search.text().strip().lower()
        self.clear_grid()
        shown = [n for n in self.cards if self.matches(n, q)]
        for i, name in enumerate(shown):
            self.grid.addWidget(self.cards[name], i // 2, i % 2)
            self.cards[name].show()
        for name, card in self.cards.items():
            if name not in shown:
                card.hide()
        if not shown:
            self.empty_cards.setText(f"Nothing matches \u201c{q}\u201d." if q else "No launchers.")
            self.grid.addWidget(self.empty_cards, 0, 0, 1, 2)
            self.empty_cards.show()
        total = sum(len(self.data.get(n, [])) for n in shown)
        self.summary_line.setText(f"{plural(len(shown), 'launcher')} \u00b7 {plural(total, 'account')}")

    def apply_filter(self):
        self.layout_cards()
        self.render_panel()

    def select(self, name):
        self.sel = name
        self.refresh_cards()
        self.render_panel()

    # ---- right panel ----
    def render_panel(self):
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(12)
        plat = self.plats.get(self.sel)
        if plat:
            self.fill_panel(v, plat)
        else:
            hint = label("Pick a launcher on the left to see its accounts.", "muted")
            hint.setWordWrap(True)
            v.addWidget(hint)
            v.addStretch(1)
        old = self.panel_body
        self.panel_layout.replaceWidget(old, body)
        old.deleteLater()
        self.panel_body = body

    def fill_panel(self, v, plat):
        name, steam = plat["name"], plat.get("mode") == "steam"
        items = self.data.get(name, [])
        q = self.search.text().strip().lower()
        shown = [it for it in items if not q or q in it["title"].lower() or q in it["login"].lower()]

        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(Avatar(name, 46, plat.get("color")))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(name, "panelTitle"))
        count = f"{len(shown)} of {len(items)} match" if q else plural(len(items), "account")
        col.addWidget(label(count, "muted"))
        head.addLayout(col, 1)
        more = ghost_button("\u22EF")
        more.clicked.connect(lambda: self.menu(more, [
            (f"Open {name}", lambda: self.launch_app(name)),
            (f"Close {name}", lambda: self.close_app(name)),
            ("Set program path...", lambda: self.pick_path(name)),
        ]))
        head.addWidget(more)
        v.addLayout(head)

        add = button("Add new account" if steam else "Save current account", primary=True)
        add.clicked.connect(lambda: self.add_account(name))
        v.addWidget(add)
        if steam:
            offline = Switch("Start Steam in offline mode")
            offline.set_value(self.cfg["offline"])
            offline.toggled.connect(self.set_flag("offline"))
            v.addWidget(offline)

        rows = QVBoxLayout()
        rows.setContentsMargins(0, 4, 6, 0)
        rows.setSpacing(8)
        if not items:
            text = ("No accounts found. Sign in to Steam once, then press Refresh." if steam else
                    f"No saved accounts yet. Sign in to {name} the usual way, then press Save current account.")
            rows.addWidget(self.note(text))
        elif not shown:
            rows.addWidget(self.note("No account matches your search."))
        for it in shown:
            rows.addWidget(self.account_row(it))
        rows.addStretch(1)
        holder = QWidget()
        holder.setLayout(rows)
        v.addWidget(self.scroll(holder), 1)

    def note(self, text):
        w = label(text, "muted")
        w.setWordWrap(True)
        return w

    def account_row(self, it):
        row = QFrame()
        row.setObjectName("row")
        row.setProperty("current", "true" if it["current"] else "false")
        h = QHBoxLayout(row)
        h.setContentsMargins(12, 10, 8, 10)
        h.setSpacing(12)
        h.addWidget(Avatar(it["title"], 44, None, it["img"], it["current"]))
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(shorten(it["title"], 20), "rowTitle"))
        col.addWidget(label(shorten(self.mask(it["sub"]), 30), "muted"))
        h.addLayout(col, 1)

        go = button("Relaunch" if it["current"] else "Switch", primary=True)
        go.clicked.connect(lambda: self.switch(it))
        more = ghost_button("\u22EF")
        second = ("Copy SteamID", lambda: self.copy_id(it)) if it["steam"] else ("Remove account", lambda: self.remove(it))
        more.clicked.connect(lambda: self.menu(more, [
            ("Create desktop shortcut", lambda: self.shortcut(it)), second]))
        h.addWidget(go)
        h.addWidget(more)
        return row

    # ---- settings ----
    def render_settings(self):
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 14, 20)
        v.setSpacing(8)

        v.addWidget(self.header("Start-up"))
        v.addWidget(self.toggle_row("Start flux with Windows",
                                    "flux opens in the tray when you sign in, so your accounts are one click away.",
                                    engine.startup_enabled(), self.on_startup))
        v.addWidget(self.toggle_row("Keep running in the tray when closed",
                                    "Closing the window hides flux. Quit from the tray icon.",
                                    self.cfg["close_to_tray"], self.set_flag("close_to_tray")))

        v.addWidget(self.header("Switching"))
        v.addWidget(self.toggle_row("Ask before closing a running launcher",
                                    "Switching closes the launcher. Turn this off if you don't want to be asked.",
                                    self.cfg["confirm_close"], self.set_flag("confirm_close")))
        v.addWidget(self.toggle_row("Notify me when a switch finishes",
                                    "Shown only while the window is hidden, from the tray.",
                                    self.cfg["notify"], self.set_flag("notify")))
        v.addWidget(self.toggle_row("Start Steam in offline mode",
                                    "Steam opens without connecting to the internet.",
                                    self.cfg["offline"], self.set_flag("offline")))

        v.addWidget(self.header("Updates"))
        v.addWidget(self.toggle_row("Check for updates when flux starts",
                                    f"You're on v{updater.VERSION}. flux only contacts GitHub, to check for and download updates.",
                                    self.cfg["auto_update"], self.set_flag("auto_update")))
        check = button("Check for updates now")
        check.clicked.connect(lambda: self.check_updates(manual=True))
        v.addWidget(check, 0, Qt.AlignmentFlag.AlignLeft)

        v.addWidget(self.header("Launcher program paths"))
        v.addWidget(self.note("Only set a path if flux can't find a launcher. Steam is found automatically."))
        for name, plat in self.plats.items():
            v.addWidget(self.path_row(name, plat))

        v.addWidget(self.header("Your data"))
        row = QHBoxLayout()
        for text, path in (("Open data folder", engine.DATA), ("Edit launchers file", engine.PLATFORMS_FILE)):
            b = button(text)
            b.clicked.connect(lambda _=False, p=path: self.open_path(p))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        v.addStretch(1)
        self.set_scroll_content(self.settings_scroll, body)

    def header(self, text):
        return label(text.upper(), "section")

    def toggle_row(self, title, desc, on, handler):
        row = QFrame()
        row.setObjectName("row")
        h = QHBoxLayout(row)
        h.setContentsMargins(18, 14, 18, 14)
        h.setSpacing(16)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(label(title, "rowTitle"))
        col.addWidget(self.note(desc))
        h.addLayout(col, 1)
        switch = Switch()
        switch.set_value(on)
        switch.toggled.connect(handler)
        h.addWidget(switch)
        return row

    def path_row(self, name, plat):
        row = QFrame()
        row.setObjectName("row")
        h = QHBoxLayout(row)
        h.setContentsMargins(18, 12, 12, 12)
        h.setSpacing(12)
        exe = engine.find_exe(plat, self.cfg)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(label(name, "rowTitle"))
        col.addWidget(label(shorten(exe, 70) if exe else "Not found", "muted"))
        h.addLayout(col, 1)
        browse = button("Browse...")
        browse.clicked.connect(lambda _=False, n=name: self.pick_path(n))
        h.addWidget(browse)
        if name in self.cfg["paths"]:
            auto = ghost_button("Auto")
            auto.clicked.connect(lambda _=False, n=name: self.reset_path(n))
            h.addWidget(auto)
        return row

    def set_flag(self, key, refresh=False):
        """A handler that saves one setting. refresh=True also redraws the cards and the panel.
        Only use refresh for switches outside the panel and the settings page: those get rebuilt."""
        def handler(on):
            self.cfg[key] = on
            engine.save_settings(self.cfg)
            if refresh:
                self.refresh_cards()
                self.render_panel()
        return handler

    def on_startup(self, on):
        try:
            engine.set_startup(on)
            self.say("flux will start with Windows." if on else "flux won't start with Windows.")
        except OSError as e:
            self.say(f"Couldn't change the start-up setting: {e}")

    # ---- keyboard and window ----
    def setup_shortcuts(self):
        for keys, fn in (("Ctrl+F", self.focus_search), ("F5", lambda: self.reload(announce=True)),
                         ("Escape", self.clear_search)):
            QShortcut(QKeySequence(keys), self).activated.connect(fn)

    def focus_search(self):
        self.go(0)
        self.search.setFocus()
        self.search.selectAll()

    def clear_search(self):
        if self.stack.currentIndex() == 0 and self.search.text():
            self.search.clear()

    def closeEvent(self, event):
        tray = self.tray
        if not self.quitting and self.cfg["close_to_tray"] and tray is not None and tray.isVisible():
            event.ignore()
            self.hide()
            tray.showMessage("flux", "Still running in the tray. Right-click the icon to quit.",
                             QSystemTrayIcon.MessageIcon.Information, 3000)
            return
        event.accept()
        QApplication.quit()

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
        """Rebuilt each time the menu opens, so it always shows the current accounts."""
        self.tray_menu.clear()
        any_saved = False
        for name in self.plats:
            items = self.data.get(name, [])
            if not items:
                continue
            any_saved = True
            sub = self.tray_menu.addMenu(name)
            for it in items:
                mark = "\u2713  " if it["current"] else "     "
                act = sub.addAction(mark + it["title"])
                act.triggered.connect(lambda _=False, i=it: self.switch(i))
        if not any_saved:
            self.tray_menu.addAction("No saved accounts yet").setEnabled(False)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Open flux").triggered.connect(self.show_window)
        self.tray_menu.addAction("Quit flux").triggered.connect(self.quit_app)

    def tray_clicked(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_window()

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        self.quitting = True
        QApplication.quit()

    # ---- updates ----
    def check_updates(self, manual=False):
        job = UpdateCheck(manual)
        self.update_job = job
        job.signals.done.connect(self.update_done)
        if manual:
            self.say("Checking for updates...")
        self.pool.start(job)

    def update_done(self, result):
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
        note = ("flux will download the update, close, replace itself and open again." if updater.is_frozen() else
                "flux will download the update, close, copy the new files over this folder and open again. "
                "Changes you made to flux's own files will be replaced.")
        if not self.confirm(f"Update to v{rel['version']}", note):
            return
        script = {}

        def work():
            script["path"] = updater.prepare(rel)
            return f"Update to v{rel['version']} is ready. Restarting..."

        def then():
            self.quitting = True
            updater.start_update(script["path"])
            QApplication.quit()

        self.run(f"Downloading v{rel['version']}...", work, "Couldn't update", then)

    # ---- background work ----
    def run(self, start, work, fail, then=None):
        """Runs work() in the background. then() runs on the window's thread if it succeeds."""
        if self.busy:
            self.say("Please wait, the last action is still running.")
            return
        self.busy = True
        self.then, self.fail_text = then, fail
        self.progress.show()
        self.say(start)
        self.task = Task(work)
        self.task.signals.done.connect(self.task_done)
        self.pool.start(self.task)

    def task_done(self, ok, msg):
        self.busy = False
        self.progress.hide()
        if ok and self.then:
            self.then()
        if ok and self.cfg["notify"] and not self.isVisible() and self.tray is not None:
            self.tray.showMessage("flux", msg, QSystemTrayIcon.MessageIcon.Information, 3000)
        self.reload()
        text = msg if ok else f"{self.fail_text}: {msg}"
        logging.info(text)
        self.say(text)

    # ---- actions ----
    def say(self, text):
        self.status.setText(text)

    def confirm(self, title, text):
        return QMessageBox.question(self, title, text, QMessageBox.StandardButton.Ok |
                                    QMessageBox.StandardButton.Cancel) == QMessageBox.StandardButton.Ok

    def menu(self, anchor, entries):
        m = QMenu(self)
        for text, fn in entries:
            m.addAction(text).triggered.connect(lambda _=False, f=fn: f())
        m.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def open_path(self, path):
        try:
            os.startfile(str(path))
        except (AttributeError, OSError):
            self.say(f"Open this yourself: {path}")

    def ensure_exe(self, name):
        """Makes sure flux knows where the program is. If not, asks the user to pick it."""
        if engine.find_exe(self.plats[name], self.cfg):
            return True
        QMessageBox.information(self, f"Find {name}",
                                f"flux couldn't find {name} on this PC.\n\n"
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

    def switch(self, it):
        name = it["plat"]
        plat = self.plats[name]
        if self.busy or not self.ensure_exe(name):
            return
        if self.cfg["confirm_close"] and engine.is_running(plat["kill"]):
            if not self.confirm(f"Close {name}?", f"{name} is open. Switching will close it. Continue?"):
                return

        def work():
            engine.run_switch(plat, self.cfg, it["key"])
            return f"Now using {it['title']} on {name}."

        def then():
            self.cfg["current"][name] = it["key"]
            engine.save_settings(self.cfg)

        self.run(f"Switching {name} to {it['title']}...", work, "Couldn't switch", then)

    def launch_app(self, name):
        if not self.ensure_exe(name):
            return
        plat = self.plats[name]

        def work():
            engine.launch(plat, self.cfg)
            return f"{name} is starting."

        self.run(f"Opening {name}...", work, "Couldn't open")

    def close_app(self, name):
        plat = self.plats[name]

        def work():
            engine.close_apps(plat["kill"])
            return f"{name} is closed."

        self.run(f"Closing {name}...", work, "Couldn't close")

    def add_account(self, name):
        if self.plats[name].get("mode") == "steam":
            self.add_steam(name)
        else:
            self.save_current(name)

    def add_steam(self, name):
        plat = self.plats[name]
        if self.busy or not self.ensure_exe(name):
            return
        if not self.confirm("Add new Steam account",
                            "flux will close Steam and reopen it on the sign-in screen.\n\n"
                            "Sign in to the new account and tick Remember me. flux picks it up by itself."):
            return
        known = {a["id"] for a in engine.steam_accounts(plat, self.cfg)}

        def work():
            engine.steam_add_new(plat, self.cfg)
            return "Steam is waiting. Sign in to the new account and tick Remember me."

        self.run("Opening Steam on the sign-in screen...", work, "Couldn't open Steam",
                 lambda: self.start_watching(plat, known))

    def start_watching(self, plat, known):
        """Checks Steam's account list every few seconds until the new account appears."""
        self.watch_info = (plat, known, 0)
        self.watch.start(WATCH_SECONDS * 1000)

    def poll_new(self):
        plat, known, tries = self.watch_info
        tries += 1
        self.watch_info = (plat, known, tries)
        fresh = next((a for a in engine.steam_accounts(plat, self.cfg) if a["id"] not in known), None)
        if fresh:
            self.watch.stop()
            self.reload()
            self.say(f"Saved {fresh['persona']}. You can switch to it any time." if fresh["remember"] else
                     f"Found {fresh['persona']}, but Remember me wasn't ticked, so Steam will ask for a password. "
                     "Sign in again with it ticked.")
        elif tries >= WATCH_TRIES:
            self.watch.stop()

    def save_current(self, name):
        text, ok = QInputDialog.getText(self, "Save current account",
                                        "Name this account (for example Main or Alt):")
        tag = engine.safe(text) if ok else ""
        if not tag:
            return
        try:
            skipped = engine.save_profile(self.plats[name], tag)
        except Exception as e:
            self.say(f"Couldn't save: {e}")
            return
        self.cfg["current"][name] = tag
        engine.save_settings(self.cfg)
        self.sel = name
        self.reload()
        self.say(f"Saved {tag}." + (f" {skipped} file(s) were in use and skipped. Close the launcher and save again."
                                    if skipped else ""))

    def remove(self, it):
        if not self.confirm("Remove account",
                            f"Remove \u201c{it['title']}\u201d from flux?\nYour real {it['plat']} account is not touched."):
            return
        shutil.rmtree(engine.PROFILES / engine.safe(it["plat"]) / it["key"], ignore_errors=True)
        self.reload()
        self.say(f"Removed {it['title']}.")

    def shortcut(self, it):
        try:
            path = engine.make_shortcut(it["plat"], it["key"], it["title"])
        except OSError as e:
            self.say(f"Couldn't create the shortcut: {e}")
            return
        self.say(f"Shortcut created: {path.name}")

    def copy_id(self, it):
        QApplication.clipboard().setText(it["key"])
        self.say("SteamID copied.")


def crash_report(exc_type, exc, tb):
    logging.error("Unhandled error", exc_info=(exc_type, exc, tb))
    engine.message_box("flux", f"Something went wrong:\n{exc}\n\nDetails were saved to:\n{engine.LOG_FILE}")


def main():
    engine.setup_logging()
    sys.excepthook = crash_report
    updater.cleanup_old()
    args = sys.argv[1:]
    if len(args) == 3 and args[0] == "--switch":  # desktop shortcuts
        error = engine.cli_switch(args[1], args[2])
        if error:
            logging.error("Shortcut switch failed: %s", error)
            engine.message_box("flux - couldn't switch", error)
        return
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS)
    app.setWindowIcon(QIcon(str(asset("icon-256.png"))))
    app.setQuitOnLastWindowClosed(False)  # closing the window quits explicitly, see closeEvent
    window = Flux()
    if "--tray" not in args or not QSystemTrayIcon.isSystemTrayAvailable():
        window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
