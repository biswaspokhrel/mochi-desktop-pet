"""Mochi, a desktop pet that roams your screen, naps, meows and reminds you of things.

    python desktop_pet.py              run it
    python desktop_pet.py --install    start automatically when you log in
    python desktop_pet.py --uninstall  stop starting automatically

Needs: pip install PySide6
"""
import json
import math
import os
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import hashlib
import faulthandler
import urllib.request
import wave
from datetime import datetime, timedelta
from pathlib import Path

# Wayland does not let apps move their own windows, so use XWayland on Linux.
if sys.platform.startswith("linux") and os.environ.get("WAYLAND_DISPLAY"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtCore import QLockFile, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QCursor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QInputDialog, QLabel, QMenu, QMessageBox,
                               QPushButton, QSystemTrayIcon, QVBoxLayout, QWidget)

NAME = "Mochi"
VERSION = "dev"   # the GitHub build replaces this with the release number
REPO = "biswaspokhrel/mochi-desktop-pet"
DATA_FILE = Path.home() / ".desktop_pet.json"
BW, BH = 140, 130          # size the pet is drawn at
SIZES = {"Tiny": 0.45, "Small": 0.6, "Medium": 0.8}
W, H = 84, 78              # size on screen, changed by the Size menu
NOISE_EVERY = (180, 480)   # seconds between random noises (min, max)
CHASE_EVERY = 60           # seconds between chases (never in Focus mode)
TOYS = ["butterfly", "flower", "fish", "cookie"]
TALK_EVERY = (240, 600)    # seconds between sweet messages (min, max)
SWEET = [
    "You're doing great. I'm proud of you!",
    "I like sitting here while you work.",
    "Small steps still count.",
    "You make my whiskers happy.",
    "Psst... relax your shoulders.",
    "One thing at a time. You've got this!",
    "Thank you for keeping me company.",
    "Blink slowly with me. That's a cat hug.",
    "Stuck? Take a breath and try again.",
    "You are my favourite human.",
]

# "every" = repeat every N minutes, "at" = once a day at HH:MM (24-hour).
DEFAULTS = {
    "fullness": 80.0,
    "happiness": 80.0,
    "sound": True,
    "size": "Small",
    "focus": False,
    "reminders": [
        {"text": "Drink some water!", "every": 45},
        {"text": "Stand up and stretch. Rest your eyes too.", "every": 60},
        {"text": "Study time. Start with just 10 minutes.", "at": "18:00"},
    ],
}


def load():
    data = json.loads(json.dumps(DEFAULTS))
    try:
        data.update(json.loads(DATA_FILE.read_text(encoding="utf-8")))
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        # Keep a damaged file so your reminders are not silently lost.
        DATA_FILE.replace(DATA_FILE.with_suffix(".broken.json"))
    return data


def make_sounds():
    """Create small cat noises as WAV files, so no downloads are needed."""
    rate = 22050
    folder = Path(tempfile.gettempdir()) / f"mochi_sounds_{os.getuid() if hasattr(os, 'getuid') else 0}"
    folder.mkdir(exist_ok=True)

    def tone(seconds, pitch, volume=0.35, tremble=0.0):
        out, phase = [], 0.0
        n = int(rate * seconds)
        for i in range(n):
            x = i / n
            phase += 2 * math.pi * pitch(x) / rate
            env = math.sin(math.pi * x) ** 0.7
            if tremble:
                env *= 0.55 + 0.45 * math.sin(2 * math.pi * tremble * i / rate)
            wav = math.sin(phase) + 0.4 * math.sin(2 * phase) + 0.2 * math.sin(3 * phase)
            out.append(int(32767 * volume * env * wav / 1.6))
        return out

    meow = lambda x: 520 + 380 * math.sin(math.pi * min(1, x * 1.3)) - 150 * x
    sounds = {
        "meow": tone(0.6, meow),
        "mew": tone(0.3, lambda x: 800 + 300 * math.sin(math.pi * x)),
        "chirp": tone(0.12, lambda x: 600 + 700 * x) + [0] * 1200 + tone(0.14, lambda x: 800 + 800 * x),
        "purr": tone(1.6, lambda x: 75, 0.5, tremble=26),
        "snore": tone(0.9, lambda x: 110 + 40 * x, 0.2, tremble=18),
    }
    paths = {}
    for name, samples in sounds.items():
        path = folder / f"{name}.wav"
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(struct.pack(f"<{len(samples)}h", *samples))
        paths[name] = str(path)
    return paths


def play_sound(path):
    try:
        if sys.platform == "win32":
            import winsound
            winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
            return
        player = shutil.which("afplay") or shutil.which("paplay") or shutil.which("aplay")
        if player:
            subprocess.Popen([player, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as e:
        print("Could not play sound:", e, file=sys.stderr)


def fur_brush(cx, cy, radius):
    g = QRadialGradient(cx - radius * 0.3, cy - radius * 0.4, radius * 1.5)
    g.setColorAt(0, QColor("#fff0db"))
    g.setColorAt(0.55, QColor("#ffc983"))
    g.setColorAt(1, QColor("#f09a55"))
    return g


def paint_pet(p, mood, facing, frame, look=(0.0, 0.0)):
    """Draw the pet inside a W x H box. look is where the eyes point, -1 to 1."""
    p.setRenderHint(QPainter.Antialiasing)
    line = QColor("#8a5436")
    dark = QColor("#2e1c16")
    pink = QColor("#ff9fb0")
    cream = QColor("#fff6ea")
    pen = QPen(line, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    asleep = mood == "sleep"
    moving = mood in ("walk", "chase")
    breath = math.sin(frame / (20 if asleep else 11)) * (2.5 if asleep else 1.2)
    stride = math.sin(frame / (2.0 if mood == "chase" else 3.5)) * 4 if moving else 0

    def oval(x, y, w, h, brush, outline=True):
        p.setPen(pen if outline else Qt.NoPen)
        p.setBrush(brush)
        p.drawEllipse(QRectF(x, y, w, h))

    def stroke(path, color, width):
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(path)

    def curve(a, b, c, color=dark, width=2.2):
        path = QPainterPath(QPointF(*a))
        path.quadTo(QPointF(*b), QPointF(*c))
        stroke(path, color, width)

    p.save()
    if facing < 0:
        p.translate(BW, 0)
        p.scale(-1, 1)
        look = (-look[0], look[1])

    oval(32, 116, 80, 9, QColor(0, 0, 0, 30), False)   # soft shadow

    # fluffy tail
    wag = math.sin(frame / 9) * (2 if asleep else 8)
    tail = QPainterPath(QPointF(38, 104))
    if asleep:
        tail.cubicTo(10, 118, 45, 126, 78, 115 + wag)
    else:
        tail.cubicTo(4, 108, 10, 74, 20 + wag, 62)
    stroke(tail, line, 17)
    stroke(tail, QColor("#ffc07a"), 13)

    # body and feet
    oval(40, 76 - breath, 62, 42 + breath, fur_brush(71, 95, 36))
    oval(55, 87 - breath / 2, 32, 28, cream, False)
    if not asleep:
        oval(44 + stride, 108 - max(0, stride), 21, 13, cream)
        oval(78 - stride, 108 - max(0, -stride), 21, 13, cream)

    # head (drops down when asleep)
    p.save()
    p.translate(0, 16 - breath if asleep else -breath)
    twitch = 4 if frame % 190 < 8 else 0
    for base_a, tip, base_b in (((30, 46), (31 - twitch, 8), (60, 27)),
                                ((82, 27), (111 + twitch, 8), (112, 46))):
        ear = QPainterPath(QPointF(*base_a))
        ear.quadTo(QPointF(base_a[0] - 3, 20), QPointF(*tip))
        ear.quadTo(QPointF(base_b[0] + 3, 18), QPointF(*base_b))
        p.setPen(pen)
        p.setBrush(QColor("#f6a862"))
        p.drawPath(ear)
        cx = (base_a[0] + tip[0] + base_b[0]) / 3
        cy = (base_a[1] + tip[1] + base_b[1]) / 3
        inner = QPainterPath(QPointF(cx - 7, cy + 7))
        inner.lineTo(cx + (tip[0] - cx) * 0.6, cy + (tip[1] - cy) * 0.6)
        inner.lineTo(cx + 7, cy + 7)
        p.setPen(Qt.NoPen)
        p.setBrush(pink)
        p.drawPath(inner)
    oval(23, 21, 96, 72, fur_brush(71, 57, 50))

    for x, h in ((62, 10), (71, 14), (80, 10)):   # forehead stripes
        curve((x, 24), (x + 1, 28), (x, 24 + h), QColor("#e0843f"), 3)
    oval(52, 62, 38, 25, cream, False)             # muzzle
    oval(29, 66, 17, 10, QColor(255, 120, 140, 90), False)
    oval(96, 66, 17, 10, QColor(255, 120, 140, 90), False)

    # eyes
    blink = frame % 140 < 5
    for x in (52, 90):
        if asleep or blink or mood in ("yawn", "groom"):
            curve((x - 8, 57), (x, 64), (x + 8, 57))
        elif mood == "happy":
            curve((x - 8, 61), (x, 49), (x + 8, 61), width=3)
        else:
            oval(x - 10, 45, 20, 24, dark, False)
            ex, ey = x + look[0] * 3, 57 + look[1] * 3
            oval(ex - 6, ey - 9, 9, 10, QColor("white"), False)
            oval(ex + 1, ey + 3, 4, 4, QColor("white"), False)
            if mood == "sad":
                inward = 1 if x < 71 else -1
                curve((x - 9 * inward, 44), (x, 41), (x + 8 * inward, 36), line, 2)

    # nose, mouth, whiskers
    oval(67, 67, 9, 6, pink, False)
    if mood == "yawn" or mood == "alert":
        oval(65, 74, 13, 14 if mood == "yawn" else 10, QColor("#b8505f"))
    elif mood == "sad":
        curve((65, 80), (71.5, 74), (78, 80))
    else:
        curve((71.5, 73), (68, 81), (62, 76))
        curve((71.5, 73), (75, 81), (81, 76))
    for dy, lift in ((68, -4), (75, 3)):
        curve((36, dy), (24, dy - 1), (13, dy + lift), QColor(138, 84, 54, 150), 1.4)
        curve((106, dy), (118, dy - 1), (129, dy + lift), QColor(138, 84, 54, 150), 1.4)
    p.restore()

    if mood == "groom":   # licking a paw
        lick = math.sin(frame / 3) * 4
        oval(76, 76 + lick, 20, 26, cream)
        oval(74, 78 + lick, 7, 9, pink, False)
    p.restore()

    # effects are drawn unmirrored
    if asleep:
        p.setPen(line)
        rise = (frame // 12) % 3
        p.drawText(QPointF(112, 36 - rise * 6), "z")
        p.drawText(QPointF(122, 24 - rise * 5), "Z")
    if mood == "happy":
        p.setPen(QColor("#ff5c7c"))
        rise = frame % 30
        p.drawText(QPointF(10, 40 - rise / 2), "♥")
        p.drawText(QPointF(120, 34 - rise / 2), "♥")


def paint_toy(p, kind, frame):
    """Draw a toy inside a 40 x 40 box."""
    p.setRenderHint(QPainter.Antialiasing)
    ink = QColor("#5a3a4a")
    if kind == "butterfly":
        flap = 5 + abs(math.sin(frame / 2.5)) * 11
        for side in (-1, 1):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#6fb8ff"))
            p.drawEllipse(QRectF(20 + (side - 1) * flap / 2, 7, flap, 16))
            p.setBrush(QColor("#ff9fd0"))
            p.drawEllipse(QRectF(20 + (side - 1) * flap * 0.4, 21, flap * 0.8, 11))
        p.setPen(QPen(ink, 3, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(20, 11), QPointF(20, 30))
    elif kind == "flower":
        p.translate(20, 20)
        p.rotate(math.sin(frame / 8) * 20)
        p.setPen(QPen(QColor("#d9578a"), 1.5))
        p.setBrush(QColor("#ff9fc4"))
        for _ in range(5):
            p.drawEllipse(QRectF(-6, -17, 12, 15))
            p.rotate(72)
        p.setBrush(QColor("#ffd84d"))
        p.drawEllipse(QPointF(0, 0), 6, 6)
    elif kind == "cookie":
        p.setPen(QPen(QColor("#8a5a2b"), 2))
        p.setBrush(QColor("#e8b86d"))
        p.drawEllipse(QRectF(6, 6, 28, 28))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#5c3317"))
        for x, y in ((14, 15), (25, 13), (20, 23), (28, 24), (13, 26)):
            p.drawEllipse(QPointF(x, y), 2.5, 2.5)
    else:   # fish
        p.setPen(QPen(ink, 2))
        p.setBrush(QColor("#7fd1c7"))
        wag = math.sin(frame / 3) * 4
        tail = QPainterPath(QPointF(27, 20))
        tail.lineTo(37, 11 + wag)
        tail.lineTo(37, 29 + wag)
        tail.closeSubpath()
        p.drawPath(tail)
        p.drawEllipse(QRectF(5, 11, 25, 18))
        p.setBrush(ink)
        p.drawEllipse(QPointF(12, 18), 2, 2)


class Toy(QWidget):
    """Something to chase. Mouse clicks pass straight through it."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(30, 30)
        self.kind, self.frame = "butterfly", 0

    def paintEvent(self, _):
        p = QPainter(self)
        p.scale(0.75, 0.75)
        paint_toy(p, self.kind, self.frame)


class Bubble(QWidget):
    """Speech bubble that follows the pet."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        box = QWidget(self)
        box.setObjectName("box")
        box.setStyleSheet(
            "#box{background:#fffdf8;border:2px solid #3b2f2f;border-radius:12px;}"
            "QLabel{color:#3b2f2f;font-size:13px;}"
            "QPushButton{background:#ffb86b;color:#3b2f2f;border:none;border-radius:6px;padding:4px 10px;}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)
        inner = QVBoxLayout(box)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setFixedWidth(200)
        inner.addWidget(self.label)
        row = QHBoxLayout()
        self.done = QPushButton("Done")
        self.snooze = QPushButton("Snooze 5 min")
        row.addWidget(self.done)
        row.addWidget(self.snooze)
        inner.addLayout(row)

    def show_text(self, text, buttons):
        self.label.setText(text)
        self.done.setVisible(buttons)
        self.snooze.setVisible(buttons)
        self.label.adjustSize()
        self.layout().activate()
        self.adjustSize()
        self.show()


class Pet(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.updater = None      # only the downloaded .exe updates itself
        self.data = load()
        self.apply_size()
        self.side = 1            # 1 = right edge, -1 = left edge
        self.path = []           # places still to walk to
        self.toy = Toy()
        self.toy_pos = [0.0, 0.0]
        self.next_talk = time.time() + random.uniform(*TALK_EVERY)
        self.next_chase = time.time() + CHASE_EVERY
        self.mood, self.facing, self.frame = "idle", 1, 0
        self.state_until = time.time() + 3
        self.look = (0.0, 0.0)
        self.sounds = make_sounds()
        self.next_noise = time.time() + random.uniform(*NOISE_EVERY)
        self.drag = None
        self.moved = False
        self.queue = []          # reminders waiting to be shown
        self.current = None      # reminder on screen now
        self.say_until = 0
        self.last_tick = time.time()
        self.next_due = {}       # interval reminders: text -> time

        self.bubble = Bubble()
        self.bubble.done.clicked.connect(self.finish)
        self.bubble.snooze.clicked.connect(self.snooze)
        self.snoozed = []        # (time, text)

        area = QApplication.primaryScreen().availableGeometry()
        self.x_pos = float(area.right() - W)
        self.y_pos = float(area.bottom() - H)
        self.move(int(self.x_pos), int(self.y_pos))

        for timer_ms, fn in ((33, self.tick), (1000, self.check_reminders), (60000, self.live)):
            t = QTimer(self)
            t.timeout.connect(fn)
            t.start(timer_ms)

        QTimer.singleShot(1500, lambda: self.say(self.greeting()))

    # ---------- behaviour ----------
    def greeting(self):
        hour = datetime.now().hour
        part = "morning" if 5 <= hour < 12 else "afternoon" if 12 <= hour < 17 else "evening"
        self.noise("meow")
        return f"Good {part}! {NAME} is here."

    def area(self):
        screen = QApplication.screenAt(self.geometry().center()) or QApplication.primaryScreen()
        return screen.availableGeometry()

    def noise(self, name=None):
        if not self.data["sound"]:
            return
        if name is None:
            name = "snore" if self.mood == "sleep" else random.choice(["meow", "mew", "chirp", "purr"])
        play_sound(self.sounds[name])

    def apply_size(self):
        global W, H
        scale = SIZES.get(self.data["size"], SIZES["Small"])
        W, H = round(BW * scale), round(BH * scale)
        self.setFixedSize(W, H)

    def set_size(self, name):
        self.data["size"] = name
        self.apply_size()
        self.save()

    def set_focus(self, on):
        self.data["focus"] = on
        self.save()
        self.toy.hide()
        self.path = []
        self.state_until = 0
        if on:
            self.go_home()

    def go_home(self):
        a = self.area()
        self.path = [(self.edge_x(self.side), a.bottom() - H)]
        self.mood, self.state_until = "walk", time.time() + 30

    def edge_x(self, side, inward=0):
        a = self.area()
        return a.right() - W - inward if side > 0 else a.left() + inward

    def side_spot(self):
        """A random place in the narrow strip along the current side."""
        a = self.area()
        return (self.edge_x(self.side, random.uniform(0, 40)),
                random.uniform(a.top() + a.height() * 0.3, a.bottom() - H))

    def tick(self):
        now = time.time()
        if now - self.last_tick > 120:   # laptop woke up from sleep
            self.say("Welcome back! I missed you.")
            self.noise("meow")
        self.last_tick = now
        self.frame += 1
        quiet = self.data["focus"]

        cursor = QCursor.pos()
        dx = cursor.x() - (self.x() + W / 2)
        dy = cursor.y() - (self.y() + H / 2)
        dist = math.hypot(dx, dy) or 1
        self.look = (dx / dist, dy / dist)

        if self.drag is None:
            area = self.area()
            if self.current:
                self.mood = "alert"
            elif now > self.state_until:
                self.next_state(now)
            if self.mood == "chase" and self.toy.isVisible():
                self.move_toy()
                self.step_toward((self.toy_pos[0] - W / 2 + 15, self.toy_pos[1] - H / 2 + 15), 3.6)
                if math.hypot(self.x_pos + W / 2 - self.toy_pos[0] - 15,
                              self.y_pos + H / 2 - self.toy_pos[1] - 15) < W * 0.3:
                    self.catch_toy()
            elif self.mood in ("walk", "run") and self.path:
                if self.step_toward(self.path[0], 4.5 if self.mood == "run" else 1.8):
                    self.path.pop(0)
                    if not self.path:
                        self.state_until = 0
            self.x_pos = max(area.left(), min(self.x_pos, area.right() - W))
            self.y_pos = max(area.top(), min(self.y_pos, area.bottom() - H))
            hop = abs((self.frame % 20) - 10) if self.current else 0
            self.move(int(self.x_pos), int(self.y_pos - hop))

        if now >= self.next_chase:
            # if it is busy or away from the sides, try again on a later tick
            near = min(abs(self.x_pos - self.edge_x(1)), abs(self.x_pos - self.edge_x(-1)))
            if quiet:
                self.next_chase = now + CHASE_EVERY
            elif not self.current and self.drag is None and near <= 75:
                self.next_chase = now + CHASE_EVERY
                self.side = 1 if self.x_pos > self.area().center().x() - W / 2 else -1
                self.start_chase()   # wakes it up if it was napping
        if self.mood != "chase":
            self.toy.hide()
        if now > self.next_noise:
            if not quiet:
                self.noise()
            self.next_noise = now + random.uniform(*NOISE_EVERY)
        if now > self.next_talk:
            if not quiet and self.mood != "sleep" and not self.current:
                self.say(random.choice(SWEET), 6)
            self.next_talk = now + random.uniform(*TALK_EVERY)
        if self.say_until and now > self.say_until and not self.current:
            self.bubble.hide()
            self.say_until = 0
        if self.bubble.isVisible():
            self.place_bubble()
        self.update()

    def step_toward(self, target, speed):
        """Move towards target. Returns True once there."""
        dx, dy = target[0] - self.x_pos, target[1] - self.y_pos
        dist = math.hypot(dx, dy)
        if dist <= speed:
            self.x_pos, self.y_pos = target
            return True
        self.x_pos += speed * dx / dist
        self.y_pos += speed * dy / dist
        if abs(dx) > 4:
            self.facing = 1 if dx > 0 else -1
        return False

    def start_chase(self, kind=None):
        self.path = []
        self.toy.kind = kind or random.choice([t for t in TOYS if t != self.toy.kind])
        self.toy_pos = list(self.side_spot())
        self.move_toy()
        self.toy.show()
        self.mood, self.state_until = "chase", time.time() + 20

    def move_toy(self):
        a, t = self.area(), self.frame
        self.toy.frame = t
        # it wanders, but never leaves the side strip
        self.toy_pos[0] += math.sin(t / 9) * 2.5
        self.toy_pos[1] += math.sin(t / 23) * 3.5 + math.cos(t / 7)
        lo, hi = sorted((self.edge_x(self.side), self.edge_x(self.side, 70)))
        self.toy_pos[0] = max(lo, min(self.toy_pos[0], hi + W - 30))
        self.toy_pos[1] = max(a.top() + 20, min(self.toy_pos[1], a.bottom() - 30))
        self.toy.move(int(self.toy_pos[0]), int(self.toy_pos[1]))
        self.toy.update()

    def catch_toy(self):
        words = {"butterfly": "Boop! Hello, butterfly.", "flower": "A flower! It's for you.",
                 "fish": "Fishy! Nom nom.", "cookie": "Cookie! Crunch crunch."}
        self.toy.hide()
        self.mood, self.state_until = "happy", time.time() + 3
        if not self.data["focus"]:
            self.say(words[self.toy.kind], 3)

    def next_state(self, now):
        previous = self.mood
        self.path = []
        self.toy.hide()
        if self.data["focus"]:   # stay in the corner, mostly asleep
            a = self.area()
            home = (self.edge_x(self.side), a.bottom() - H)
            if math.hypot(home[0] - self.x_pos, home[1] - self.y_pos) > 2:
                self.go_home()
            else:
                self.mood = random.choices(["sleep", "idle"], [4, 1])[0]
                self.state_until = now + random.uniform(60, 180)
            return
        # drifted away from the sides? go back first
        near = min(abs(self.x_pos - self.edge_x(1)), abs(self.x_pos - self.edge_x(-1)))
        if near > 75:
            self.side = 1 if self.x_pos > self.area().center().x() - W / 2 else -1
            self.mood, self.path, self.state_until = "walk", [self.side_spot()], now + 40
            return
        moods = ["walk", "idle", "sleep", "groom", "yawn", "run"]
        mood = random.choices(moods, [18, 24, 18, 12, 8, 4])[0]
        if previous == "yawn":
            mood = "sleep"
        if min(self.data["fullness"], self.data["happiness"]) < 25 and mood != "walk":
            mood = "sad"
        lasts = random.uniform(5, 12)
        if mood == "walk":
            self.path, lasts = [self.side_spot()], 40
        elif mood == "run":   # zoomies: dash along the bottom to the other side
            y = self.area().bottom() - H
            start = self.edge_x(self.side)
            self.side = -self.side
            self.path, lasts = [(start, y), (self.edge_x(self.side), y)], 40
        elif mood == "sleep":
            lasts = random.uniform(40, 150)
        elif mood == "yawn":
            lasts = 2
        self.mood = mood
        self.state_until = now + lasts

    def live(self):
        """Once a minute: get a little hungrier and lonelier."""
        d = self.data
        d["fullness"] = max(0, d["fullness"] - 0.3)
        d["happiness"] = max(0, d["happiness"] - 0.2)
        self.save()
        if random.random() < 0.1 and not self.current:
            if d["fullness"] < 25:
                self.say("I'm hungry... right-click me to feed.")
                self.noise("meow")
            elif d["happiness"] < 25:
                self.say("Play with me?")

    def save(self):
        try:
            tmp = DATA_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            tmp.replace(DATA_FILE)
        except OSError as e:
            print("Could not save:", e, file=sys.stderr)

    # ---------- reminders ----------
    def check_reminders(self):
        now = datetime.now()
        for r in self.data["reminders"]:
            text = r["text"]
            if "every" in r:
                due = self.next_due.setdefault(text, now + timedelta(minutes=r["every"]))
                if now >= due:
                    self.next_due[text] = now + timedelta(minutes=r["every"])
                    self.remind(text)
            else:
                hh, mm = map(int, r["at"].split(":"))
                due = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
                today = now.date().isoformat()
                # Still fires if the laptop was opened up to 2 hours late.
                if due <= now < due + timedelta(hours=2) and r.get("last") != today:
                    r["last"] = today
                    self.save()
                    self.remind(text)
        for item in [s for s in self.snoozed if now >= s[0]]:
            self.snoozed.remove(item)
            self.remind(item[1])

    def remind(self, text):
        if text != self.current and text not in self.queue:
            self.queue.append(text)
        if not self.current:
            self.show_next()

    def show_next(self):
        if not self.queue:
            self.current = None
            self.bubble.hide()
            self.state_until = 0
            return
        self.current = self.queue.pop(0)
        self.say_until = 0
        self.bubble.show_text(self.current, buttons=True)
        self.place_bubble()
        self.noise("meow")

    def finish(self):
        self.data["happiness"] = min(100, self.data["happiness"] + 5)
        self.save()
        self.show_next()

    def snooze(self):
        self.snoozed.append((datetime.now() + timedelta(minutes=5), self.current))
        self.show_next()

    def say(self, text, seconds=5):
        if self.current:
            return
        self.bubble.show_text(text, buttons=False)
        self.say_until = time.time() + seconds
        self.place_bubble()

    def place_bubble(self):
        area = self.area()
        x = self.x() + W // 2 - self.bubble.width() // 2
        x = max(area.left(), min(x, area.right() - self.bubble.width()))
        y = self.y() - self.bubble.height()
        if y < area.top():
            y = self.y() + H
        self.bubble.move(x, y)

    # ---------- menu ----------
    def build_menu(self, menu):
        d = self.data
        menu.clear()
        status = menu.addAction(f"{NAME}: food {d['fullness']:.0f}%, mood {d['happiness']:.0f}%")
        status.setEnabled(False)
        menu.addSeparator()
        focus = menu.addAction("Focus mode (stay quiet in the corner)")
        focus.setCheckable(True)
        focus.setChecked(d["focus"])
        focus.toggled.connect(self.set_focus)
        sizes = menu.addMenu("Size")
        for name in SIZES:
            action = sizes.addAction(name)
            action.setCheckable(True)
            action.setChecked(d["size"] == name)
            action.triggered.connect(lambda _=False, n=name: self.set_size(n))
        for label, fn in (("Feed", self.feed), ("Play", self.play), ("Sleep", self.nap),
                          ("Add reminder...", self.add_reminder)):
            menu.addAction(label).triggered.connect(fn)
        sound = menu.addAction("Sounds")
        sound.setCheckable(True)
        sound.setChecked(d["sound"])
        sound.toggled.connect(self.set_sound)
        remove = menu.addMenu("Remove reminder")
        for r in d["reminders"]:
            when = f"every {r['every']} min" if "every" in r else f"daily {r['at']}"
            action = remove.addAction(f"{r['text']}  ({when})")
            action.triggered.connect(lambda _=False, item=r: self.remove_reminder(item))
        auto = menu.addAction("Start when I log in")
        auto.setCheckable(True)
        auto.setChecked(autostart_enabled())
        auto.toggled.connect(set_autostart)
        if self.updater:
            menu.addAction(f"Check for updates ({VERSION})").triggered.connect(
                lambda _=False: self.updater.check(asked=True))
        menu.addSeparator()
        menu.addAction("Quit").triggered.connect(QApplication.quit)

    def contextMenuEvent(self, event):
        menu = QMenu()
        self.build_menu(menu)
        menu.exec(event.globalPos())

    def set_sound(self, on):
        self.data["sound"] = on
        self.save()

    def feed(self):
        self.data["fullness"] = min(100, self.data["fullness"] + 25)
        self.react("Yum!")
        self.noise("chirp")

    def play(self):
        self.data["happiness"] = min(100, self.data["happiness"] + 20)
        self.react("Wheee!")
        self.noise("chirp")
        self.start_chase()

    def react(self, text):
        self.mood, self.state_until = "happy", time.time() + 2.5
        self.say(text, 2.5)
        self.save()

    def nap(self):
        self.mood, self.state_until = "sleep", time.time() + 600

    def add_reminder(self):
        text, ok = QInputDialog.getText(None, "New reminder", "Remind me to:")
        text = text.strip()
        if not ok or not text:
            return
        when, ok = QInputDialog.getText(
            None, "When?", "A time like 21:30 (daily), or a number of minutes like 30 (repeats):")
        if not ok:
            return
        when = when.strip()
        try:
            if ":" in when:
                t = datetime.strptime(when, "%H:%M")
                item = {"text": text, "at": t.strftime("%H:%M")}
                if t.time() <= datetime.now().time():
                    item["last"] = datetime.now().date().isoformat()   # start tomorrow
            else:
                minutes = int(when)
                if minutes < 1:
                    raise ValueError
                item = {"text": text, "every": minutes}
        except ValueError:
            self.say("I didn't understand that time. Try 21:30 or 30.")
            return
        self.data["reminders"].append(item)
        self.next_due.pop(text, None)
        self.save()
        self.say("Got it, I'll remind you.")

    def remove_reminder(self, item):
        self.data["reminders"].remove(item)
        self.next_due.pop(item["text"], None)
        self.save()
        self.say("Reminder removed.")

    # ---------- drawing and mouse ----------
    def paintEvent(self, _):
        p = QPainter(self)
        p.scale(W / BW, H / BH)
        mood = "alert" if self.drag is not None else self.mood
        paint_pet(p, mood, self.facing, self.frame, self.look)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.drag = event.globalPosition().toPoint() - self.pos()
            self.moved = False

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            new = event.globalPosition().toPoint() - self.drag
            if (new - self.pos()).manhattanLength() > 2:
                self.moved = True
            self.x_pos, self.y_pos = float(new.x()), float(new.y())
            self.move(new)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.drag is not None:
            self.drag = None
            if self.moved:
                self.side = 1 if self.x_pos + W / 2 > self.area().center().x() else -1
                self.path = [(self.edge_x(self.side), self.y_pos)]
                self.mood, self.state_until = "walk", time.time() + 30
            else:   # a click is a head pat
                self.data["happiness"] = min(100, self.data["happiness"] + 3)
                self.react("Purr~")
                self.noise("purr")


LOG_FILE = Path.home() / "mochi.log"


def log(message):
    """Keep a short diary, so startup problems can be traced."""
    try:
        old = LOG_FILE.exists() and LOG_FILE.stat().st_size > 100_000
        with LOG_FILE.open("w" if old else "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {message}\n")
    except OSError:
        pass


def log_crash(kind, value, trace):
    log("ERROR " + "".join(traceback.format_exception(kind, value, trace)))


_instance_lock = None


def already_running():
    global _instance_lock
    if sys.platform == "win32":
        # Windows frees this by itself after a shutdown or crash, unlike a lock file.
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        _instance_lock = kernel32.CreateMutexW(None, False, "MochiDesktopPet")
        if ctypes.get_last_error() != 183:   # 183 = ERROR_ALREADY_EXISTS
            return False
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle(_instance_lock)
        return True
    _instance_lock = QLockFile(str(Path.home() / ".desktop_pet.lock"))
    return not _instance_lock.tryLock(100)


def allow_in_startup_apps():
    """Undo a 'Disabled' choice saved by Task Manager, when the user turns auto-start on."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run",
                            0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "DesktopPet")
    except FileNotFoundError:
        pass


def set_autostart(enable):
    exe = Path(sys.executable)
    frozen = getattr(sys, "frozen", False)   # True inside Mochi.exe
    script = None if frozen else Path(__file__).resolve()
    if sys.platform == "win32":
        import winreg
        pythonw = exe.with_name("pythonw.exe")   # runs without a black console window
        if not frozen and pythonw.exists():
            exe = pythonw
        # CreateKeyEx also works on accounts that have no startup list yet
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run",
                                0, winreg.KEY_SET_VALUE) as key:
            if enable:
                allow_in_startup_apps()
                winreg.SetValueEx(key, "DesktopPet", 0, winreg.REG_SZ, f'"{exe}"' if frozen else f'"{exe}" "{script}"')
            else:
                try:
                    winreg.DeleteValue(key, "DesktopPet")
                except FileNotFoundError:
                    pass
    else:
        if sys.platform == "darwin":
            import plistlib
            path = Path.home() / "Library/LaunchAgents/local.desktoppet.plist"
            content = plistlib.dumps({"Label": "local.desktoppet", "RunAtLoad": True,
                                      "ProgramArguments": [str(exe)] if frozen else [str(exe), str(script)]}).decode()
        else:
            path = Path.home() / ".config/autostart/desktop-pet.desktop"
            content = ("[Desktop Entry]\nType=Application\nName=Desktop Pet\n"
                       f'Exec="{exe}"' + ("" if frozen else f' "{script}"') + "\n")
        if enable:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        elif path.exists():
            path.unlink()
    log("Autostart is ON." if enable else "Autostart is OFF.")
    print("Autostart is ON." if enable else "Autostart is OFF.")


def autostart_command(enable):
    """Handle --install and --uninstall, writing any error or hang to the log."""
    log(f"Auto-start command: {'install' if enable else 'uninstall'}")
    with LOG_FILE.open("a", encoding="utf-8") as f:
        # if still running after 30 seconds, record where it is stuck and stop
        faulthandler.dump_traceback_later(30, exit=True, file=f)
        try:
            set_autostart(enable)
            return 0
        except Exception:
            log_crash(*sys.exc_info())
            return 1
        finally:
            faulthandler.cancel_dump_traceback_later()


def autostart_enabled():
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
                winreg.QueryValueEx(key, "DesktopPet")
            return True
        except FileNotFoundError:
            return False
    if sys.platform == "darwin":
        return (Path.home() / "Library/LaunchAgents/local.desktoppet.plist").exists()
    return (Path.home() / ".config/autostart/desktop-pet.desktop").exists()


def version_tuple(text):
    return tuple(int(part) for part in text.lstrip("v").split("."))


def latest_release():
    """Return (version, download url, sha256) of the newest release."""
    request = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                     headers={"User-Agent": "Mochi"})
    with urllib.request.urlopen(request, timeout=15) as response:
        release = json.load(response)
    for asset in release["assets"]:
        if asset["name"] == "Mochi.exe":
            digest = asset.get("digest") or ""
            return release["tag_name"], asset["browser_download_url"], digest.removeprefix("sha256:")
    raise ValueError("The latest release has no Mochi.exe")


def download(url, digest, target):
    """Save the new app, and refuse it if it does not match GitHub's fingerprint."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mochi"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
    if not digest or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("The download is incomplete or does not match")
    target.write_bytes(data)


def swap_in(new, current):
    """Windows lets a running .exe be renamed, so move it aside and put the new one there."""
    old = current.with_name(current.stem + ".old.exe")
    old.unlink(missing_ok=True)
    current.rename(old)
    try:
        new.rename(current)
    except OSError:
        old.rename(current)   # put everything back
        raise


def start_copy(exe, argument):
    # tells the packaged app to unpack afresh instead of reusing this copy's files
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    return subprocess.Popen([str(exe), argument], env=env)


def remove_old_version():
    current = Path(sys.executable)
    try:
        current.with_name(current.stem + ".old.exe").unlink(missing_ok=True)
    except OSError:
        pass   # still closing; it is removed next time


class Updater:
    """Looks for new releases without freezing the pet."""

    def __init__(self, pet):
        self.pet = pet
        self.result = None
        self.busy = False
        self.asked = False
        self.timer = QTimer(pet)
        self.timer.timeout.connect(self.collect)
        self.timer.start(500)

    def run(self, kind, job):
        def work():
            try:
                self.result = (kind, job(), None)
            except Exception as e:
                self.result = (kind, None, e)
        self.busy = True
        threading.Thread(target=work, daemon=True).start()

    def check(self, asked=False):
        if not self.busy:
            self.asked = asked
            self.run("check", latest_release)

    def collect(self):
        if not self.result:
            return
        (kind, value, error), self.result = self.result, None
        self.busy = False
        if error:
            log(f"Update {kind} failed: {error}")
            if kind == "install" or self.asked:
                QMessageBox.warning(None, NAME, "Could not update. You can download it from\n"
                                    f"https://github.com/{REPO}/releases/latest")
        elif kind == "check":
            tag, url, digest = value
            if version_tuple(tag) <= version_tuple(VERSION):
                if self.asked:
                    self.pet.say("I'm up to date!")
                return
            answer = QMessageBox.question(None, NAME, f"{NAME} {tag} is available. Update now?")
            if answer == QMessageBox.Yes:
                self.pet.say("Downloading my new version...", 60)
                current = Path(sys.executable)
                new = current.with_name(current.stem + ".new.exe")

                def install():
                    download(url, digest, new)
                    swap_in(new, current)

                self.run("install", install)
        else:
            self.pet.save()
            log("Updated. Restarting.")
            start_copy(sys.executable, "--after-update")
            QApplication.quit()


def test_update():
    """Used by the Windows build: replace the running app with a copy and start that."""
    try:
        current = Path(sys.executable)
        new = current.with_name(current.stem + ".new.exe")
        shutil.copy(current, new)
        swap_in(new, current)
        return start_copy(current, "--self-test").wait(timeout=120)
    except Exception as e:
        log(f"Update test failed: {e}")
        return 1


def self_test():
    """Used by the build to check that the finished app can start."""
    try:
        app = QApplication(sys.argv)
        pet = Pet()
        pet.show()
        for _ in range(100):
            pet.tick()
        pet.start_chase()
        pet.tick()
        app.processEvents()
        autostart_enabled()
        return 0
    except Exception as e:
        print("Self-test failed:", e, file=sys.stderr)
        return 1


def main():
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    if "--test-update" in sys.argv:
        sys.exit(test_update())
    if "--install" in sys.argv or "--uninstall" in sys.argv:
        sys.exit(autostart_command("--install" in sys.argv))
    sys.excepthook = log_crash
    log(f"Starting from {sys.executable}")
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    if "--after-update" in sys.argv:   # give the old version time to close
        for _ in range(60):
            if not already_running():
                break
            time.sleep(0.5)
        else:
            log("The old version did not close.")
            return
    elif already_running():
        log("Already running, so this copy closed.")
        print(f"{NAME} is already running.")
        return

    pet = Pet()
    pet.show()

    # first run of the downloaded app: ask once about starting at login
    if getattr(sys, "frozen", False) and not pet.data.get("asked_autostart"):
        answer = QMessageBox.question(None, NAME, f"Start {NAME} automatically when you log in?")
        set_autostart(answer == QMessageBox.Yes)
        pet.data["asked_autostart"] = True
        pet.save()

    if getattr(sys, "frozen", False) and VERSION != "dev":
        remove_old_version()
        pet.updater = Updater(pet)
        QTimer.singleShot(10_000, pet.updater.check)
        daily = QTimer(pet)
        daily.timeout.connect(lambda: pet.updater.check())
        daily.start(24 * 60 * 60 * 1000)

    icon = QPixmap(BW, BH)
    icon.fill(Qt.transparent)
    painter = QPainter(icon)
    paint_pet(painter, "idle", 1, 50)
    painter.end()
    tray = QSystemTrayIcon(QIcon(icon))
    tray.setToolTip(NAME)
    menu = QMenu()
    menu.aboutToShow.connect(lambda: pet.build_menu(menu))
    pet.build_menu(menu)
    tray.setContextMenu(menu)
    tray.show()
    log("Mochi is on screen.")

    app.exec()
    pet.save()


if __name__ == "__main__":
    main()
