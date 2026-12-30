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
import urllib.parse
import urllib.request
import wave
from datetime import datetime, timedelta
from pathlib import Path

# Wayland does not let apps move their own windows, so use XWayland on Linux.
if sys.platform.startswith("linux") and os.environ.get("WAYLAND_DISPLAY"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtCore import QByteArray, QLocale, QLockFile, QPointF, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QCursor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QApplication, QDialog, QFrame,
                               QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLayout, QLineEdit,
                               QMenu, QProgressBar, QPushButton, QScrollArea, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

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
TALK_EVERY = (120, 300)    # seconds between sweet messages (min, max)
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
THOUGHTS = [   # cat nonsense
    "I saw a dot. I will find it.",
    "Is it snack time? It feels like snack time.",
    "I was not sleeping. I was thinking with my eyes closed.",
    "Your keyboard looks very warm...",
    "If I fits, I sits.",
    "I knocked nothing over today. You're welcome.",
    "The butterfly started it.",
    "Do fish dream about me?",
    "I have decided this side of the screen is mine.",
    "Meow. That's all. Just meow.",
]
JOKES = [
    "What do cats eat for breakfast? Mice Krispies!",
    "Why did the cat sit on the computer? To watch the mouse.",
    "What's a cat's favourite colour? Purr-ple.",
    "I'm not lazy. I'm on energy-saving mode.",
    "How do cats end a fight? They hiss and make up.",
]
FACTS = [
    "Cat fact: we sleep about 12 to 16 hours a day.",
    "Cat fact: we can't taste sweetness.",
    "Cat fact: a group of cats is called a clowder.",
    "Cat fact: every cat's nose print is different.",
    "Cat fact: our whiskers help us judge tight spaces.",
]


LOVE = [   # said once Mochi knows your name
    "I love you, {name}!",
    "{name}, you're my favourite human.",
    "I missed you, {name}. Even though you're right here.",
    "{name}, come give me a head pat?",
    "Psst, {name}... I'm proud of you.",
    "You work so hard, {name}. I'll keep you company.",
    "{name}, have some water. I care about you!",
    "Slow blink for you, {name}. That means love.",
    "I saved you the warm spot in my heart, {name}.",
    "{name}, did you know you're wonderful?",
    "Purr... {name}... purr...",
    "Whatever today brings, I'm on your side, {name}.",
    "{name}! Look at me! ...Okay, I just wanted to see you.",
    "If I had one fish left, I'd share it with you, {name}.",
]


def clean_name(text):
    """A short name that is safe to show in the speech bubble."""
    return " ".join(text.replace("<", "").replace(">", "").replace("&", "and").split())[:20]


def time_lines(hour):
    if 5 <= hour < 11:
        return ["Morning! Have you eaten breakfast?", "A new day. Let's start small."]
    if 11 <= hour < 15:
        return ["Don't forget your lunch!", "My tummy says it's midday."]
    if 17 <= hour < 21:
        return ["How was your day?", "Evening stretch with me?"]
    if hour >= 22 or hour < 5:
        return ["It's late. Sleep soon, okay?", "Your eyes need rest too."]
    return ["Afternoon nap? Just me? Okay."]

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


INK, COAT, SHADE, CREAM, PINK = "#6b3f2a", "#ffb561", "#e8893a", "#fff4e3", "#ff9fb0"


def shape_path(start, *curves, close=True):
    """A path from a start point, then curves (6 numbers) or straight lines (2)."""
    q = QPainterPath(QPointF(*start))
    for c in curves:
        if len(c) == 6:
            q.cubicTo(QPointF(*c[:2]), QPointF(*c[2:4]), QPointF(*c[4:]))
        else:
            q.lineTo(QPointF(*c))
    if close:
        q.closeSubpath()
    return q


def oval_path(cx, cy, rx, ry):
    q = QPainterPath()
    q.addEllipse(QPointF(cx, cy), rx, ry)
    return q


def blob(p, q, fill=COAT, ink=2.6):
    """A cartoon shape: flat colour, a soft shadow on the coat, and a round outline."""
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(SHADE if fill == COAT else fill))
    p.drawPath(q)
    if fill == COAT:
        p.setBrush(QColor(COAT))
        p.drawPath(q.intersected(q.translated(-3, -6)))
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(INK), ink, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(q)


def line(p, q, width=2.2, color=INK):
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(q)


def stroke(p, a, b, width=2.2, color=INK):
    line(p, shape_path(a, b, close=False), width, color)


def dot(p, x, y, rx, ry, color):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QPointF(x, y), rx, ry)


def shadow(p, x, rx):
    color = QColor("#3b2a20")
    color.setAlpha(38)
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawEllipse(QPointF(x, 168), rx, 6)


def tail(p, root, c1, c2, tip):
    """A thick striped tail with a cream end, bending through two control points."""
    q = QPainterPath(QPointF(*root))
    q.cubicTo(QPointF(*c1), QPointF(*c2), QPointF(*tip))
    line(p, q, 21)
    line(p, q, 16, COAT)
    end = QPainterPath(q.pointAtPercent(0.82))
    for i in range(83, 101):
        end.lineTo(q.pointAtPercent(i / 100))
    line(p, end, 16, CREAM)
    for t in (0.42, 0.6):
        at, angle = q.pointAtPercent(t), math.radians(q.angleAtPercent(t))
        nx, ny = math.sin(angle) * 6, math.cos(angle) * 6
        stroke(p, (at.x() - nx, at.y() - ny), (at.x() + nx, at.y() + ny), 3.6, SHADE)


def paw(p, x, y, rx=13, ry=9):
    blob(p, oval_path(x, y, rx, ry), CREAM)
    for dx in (-4, 4):
        stroke(p, (x + dx, y + 2), (x + dx, y + ry - 2), 1.6)


def leg(p, hip, foot, far):
    """A short chubby leg with a cream sock. Drawn before the body, which hides its top."""
    q = shape_path(hip, foot, close=False)
    line(p, q, 23)
    line(p, q, 18, SHADE if far else COAT)
    sock = shape_path((q.pointAtPercent(0.9).x(), q.pointAtPercent(0.9).y()), foot, close=False)
    line(p, sock, 18, "#f2dcc0" if far else CREAM)


def eye(p, x, y, mode, look):
    if mode in ("closed", "happy"):
        bend = 8 if mode == "closed" else -10
        base = y if mode == "closed" else y + 3
        line(p, shape_path((x - 10, base), (x - 5, base + bend, x + 5, base + bend, x + 10, base), close=False), 2.9)
        return
    lx, ly = look[0] * 3.5, look[1] * 2.5
    dot(p, x, y, 11.5, 13.5, "#3a2116")
    glow = QRadialGradient(x + lx, y + 8 + ly, 13)
    glow.setColorAt(0, QColor("#c98b4a"))
    glow.setColorAt(0.8, QColor("#3a2116"))
    p.setBrush(glow)
    p.drawEllipse(QPointF(x, y), 10, 12)
    dot(p, x + lx - 3.5, y - 5 + ly, 4.4, 4.8, "#ffffff")
    dot(p, x + lx + 4, y + 5 + ly, 2.1, 2.1, "#ffffff")


def head(p, x, y, face="open", look=(0, 0), tilt=0.0, twitch=0.0, wear=(), asleep=False, turn=0.0):
    """face is open, closed, happy, sad, alert or yawn. turn looks sideways."""
    p.save()
    p.translate(x, y)
    p.rotate(tilt)
    for s in (-1, 1):   # ears, which droop when sad
        p.save()
        p.translate(s * 30, -22)
        p.rotate(s * (28 if face == "sad" else 0) + (twitch if s > 0 or twitch < 0 else 0))
        blob(p, shape_path((-s * 18, -2), (-s * 4, -22, s * 10, -34, s * 16, -30),
                           (s * 22, -24, s * 20, -2, s * 16, 12)))
        blob(p, shape_path((-s * 8, -2), (0, -16, s * 8, -23, s * 11, -20), (s * 14, -14, s * 13, -2, s * 10, 4)),
             PINK, 0.1)
        p.restore()
    skull = shape_path((0, -38), (32, -38, 50, -16, 49, 6), (49, 30, 28, 40, 0, 40),
                       (-28, 40, -49, 30, -49, 6), (-50, -16, -32, -38, 0, -38))
    blob(p, skull)
    p.save()
    p.setClipPath(skull, Qt.IntersectClip)
    dot(p, turn, 30, 30, 19, CREAM)
    p.translate(turn * 0.6, 0)
    for dx, length in ((-11, 10), (0, 15), (11, 10)):
        stroke(p, (dx, -40), (dx * 0.85, -38 + length), 5, SHADE)
    for s in (-1, 1):
        for dy in (-2, 9):
            stroke(p, (s * 52, dy), (s * 39, dy + 2), 4.5, SHADE)
    p.restore()
    line(p, skull, 2.6)

    eyes = {"closed": "closed", "yawn": "closed", "happy": "happy"}.get(face, "open")
    blush = QColor(PINK)
    blush.setAlpha(150)
    p.save()
    p.translate(turn, 0)   # the features slide towards where the cat is heading
    for s in (-1, 1):
        eye(p, s * (20 - (turn * 0.15 if s > 0 else 0)), 4, eyes, look)
        if face == "sad":
            stroke(p, (s * 9, -18), (s * 29, -11), 2.4)
        p.setPen(Qt.NoPen)
        p.setBrush(blush)
        p.drawEllipse(QPointF(s * 34, 20), 8, 4.8)
        for dy in (0, 7):
            stroke(p, (s * 43, 15 + dy), (s * 59, 12 + dy * 1.6), 1.4)

    blob(p, shape_path((-4, 15), (-2, 13, 2, 13, 4, 15), (2, 18.5, -2, 18.5, -4, 15)), "#e96f86", 1.2)
    if face == "happy":
        blob(p, shape_path((-8, 21), (-6, 34, 6, 34, 8, 21)), "#a8404f", 2)
        dot(p, 0, 28, 4, 2.6, PINK)
    elif face in ("yawn", "alert"):
        ry = 9 if face == "yawn" else 5.5
        blob(p, oval_path(0, 22 + ry * 0.7, ry * 0.85, ry), "#a8404f", 2)
    elif face == "sad":
        line(p, shape_path((-7, 28), (-3, 21, 3, 21, 7, 28), close=False), 1.9)
    else:
        line(p, shape_path((-8, 21), (-6, 27, -1, 26, 0, 20), (1, 26, 6, 27, 8, 21), close=False), 1.9)
    p.restore()
    paint_clothes(p, wear, asleep, turn)
    p.restore()


def shirt(p, body, wear):
    """A plain white match shirt with gold and purple trim (no club crest or sponsors)."""
    if "madrid" not in wear:
        return
    r = body.boundingRect()
    p.save()
    p.setClipPath(body, Qt.IntersectClip)
    p.fillRect(QRectF(r.left(), r.top(), r.width(), r.height() * 0.8), QColor("#ffffff"))
    for x in (r.left(), r.right() - 9):
        p.fillRect(QRectF(x, r.top(), 9, r.height() * 0.8), QColor("#5b3f8f"))
    p.fillRect(QRectF(r.left(), r.top() + r.height() * 0.8 - 5, r.width(), 5), QColor("#e8b923"))
    font = QFont()
    font.setPixelSize(int(r.height() * 0.3))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#2b2b5e"))
    p.drawText(QRectF(r.left(), r.top() + r.height() * 0.3, r.width(), r.height() * 0.45), Qt.AlignCenter, "7")
    p.restore()
    line(p, body, 2.6)


def collar(p, x, y, wear):
    """A bell collar, swapped for a warm scarf in cold weather."""
    band = shape_path((x - 24, y), (x - 10, y + 9, x + 10, y + 9, x + 24, y), close=False)
    if "scarf" in wear:
        stroke(p, (x + 12, y + 8), (x + 17, y + 31), 14)
        stroke(p, (x + 12, y + 8), (x + 17, y + 31), 10, "#e4572e")
        line(p, band, 16)
        line(p, band, 12, "#e4572e")
        stroke(p, (x + 13, y + 23), (x + 20, y + 22), 3, "#ffd166")
        return
    if "tihar" in wear:   # a marigold garland
        for i in range(17):
            t = i / 16
            sag = math.sin(t * math.pi)
            blob(p, oval_path(x - 27 + 54 * t, y + 22 * sag, 5.5, 5.5), "#ffb000" if i % 2 else "#ff7b00", 1.3)
        return
    if "holi" in wear:
        for dx, dy, r, color in ((-13, 22, 8, "#4aa8ff"), (11, 34, 7, "#ff4d9d"), (3, 16, 5, "#35c46a")):
            dot(p, x + dx, y + dy, r, r * 0.8, color)
    line(p, band, 9)
    line(p, band, 5.5, "#d7263d" if "teej" in wear else "#ff6f7d")
    if "teej" in wear:
        for i in range(1, 8):
            dot(p, x - 24 + 6 * i, y + 8 * math.sin(i / 8 * math.pi), 2.2, 2.2, "#ffd23f")
    blob(p, oval_path(x, y + 11, 6, 6), "#ffd23f", 2)
    dot(p, x, y + 13, 1.4, 1.4, INK)


def umbrella(p, x):
    """A big umbrella behind the cat, its handle reaching the ground."""
    stroke(p, (x, 20), (x + 50, 165), 6)
    canopy = shape_path((x - 68, 62), (x - 68, -22, x + 68, -22, x + 68, 62),
                        (x + 46, 50, x + 34, 50, x + 23, 62), (x + 11, 50, x - 11, 50, x - 23, 62),
                        (x - 34, 50, x - 46, 50, x - 68, 62))
    blob(p, canopy, "#ff6f91", 3)
    for dx in (-23, 23):
        line(p, shape_path((x, -1), (x + dx * 0.8, 8, x + dx, 34, x + dx, 61), close=False), 1.8, "#d9486b")


def sit_cat(p, mood, frame, look, wear):
    breath = math.sin(frame / 11)
    sway = math.sin(frame / (6 if mood == "happy" else 22))
    lag = math.sin(frame / (6 if mood == "happy" else 22) - 0.9)
    hop = math.sin(frame / 7) ** 2 * 6 if mood == "happy" else 0
    lifted = mood == "alert"   # picked up with the mouse
    face = {"happy": "happy", "sad": "sad", "alert": "alert", "yawn": "yawn", "groom": "closed"}.get(
        mood, "closed" if frame % 140 < 5 else "open")

    shadow(p, 100, 58 - hop * 2)
    p.save()
    p.translate(0, -hop)
    tail(p, (128, 152), (170 + lag * 4, 166), (184 + lag * 7, 132), (164 + sway * 13, 108))
    body = shape_path((100, 92 - breath), (136, 92 - breath, 148 + breath, 166, 122, 166), (108, 168, 92, 168, 78, 166),
                      (52 - breath, 166, 64, 92 - breath, 100, 92 - breath))
    blob(p, body)
    dot(p, 100, 138, 21, 25, CREAM)
    shirt(p, body, wear)
    for k in (-1, 1):
        if lifted:
            paw(p, 100 + k * 21, 165 + math.sin(frame / 4 + k) * 3, 11, 10)
        elif not (mood == "groom" and k > 0):
            paw(p, 100 + k * 17, 161)
    collar(p, 100, 108 - breath, wear)
    twitch = 12 * math.sin(frame % 190 / 16 * math.pi) ** 2 if frame % 190 < 16 else 0
    tilt = math.sin(frame / 34) * 5
    if mood == "groom":
        tilt = 8 + math.sin(frame / 5) * 3
    elif mood == "yawn":
        tilt = -6
    head(p, 100, 70 - breath * 1.6, face, look, tilt, twitch, wear)
    if mood == "groom":   # licking a paw
        lick = math.sin(frame / 5) * 4
        stroke(p, (128, 140), (122, 112 + lick), 21)
        stroke(p, (128, 140), (122, 112 + lick), 16, COAT)
        dot(p, 111, 100 + lick, 4.5, 6, "#f07f93")
        paw(p, 121, 107 + lick, 11, 11)
    p.restore()


def walk_cat(p, frame, wear):
    """A little trot: diagonal legs move together and the body bobs."""
    step = frame / 22   # one full stride per unit

    def wave(delay=0.0):
        return math.sin((step - delay) * math.tau)

    def bob(delay=0.0):
        return wave(delay) ** 2 * 3.5

    def stepping(x, phase, far):
        angle = (step + phase) * math.tau
        leg(p, (x, 138 - bob()), (x + math.sin(angle) * 9, 159 - max(0, math.cos(angle)) ** 2 * 8), far)

    up = bob()
    shadow(p, 98, 60 - up)
    # the tail stands up happily and sways, the tip last
    tail(p, (56, 128 - up), (24 + wave(0.1) * 3, 126 - bob(0.07)), (20 + wave(0.2) * 6, 96 - bob(0.1)),
         (38 + wave(0.32) * 10, 74 - bob(0.14)))
    stepping(80, 0.5, True)
    stepping(132, 0.0, True)
    stepping(62, 0.0, False)
    stepping(114, 0.5, False)
    body = shape_path((44, 130), (42, 98, 74, 96, 100, 99), (136, 100, 152, 114, 146, 134),
                      (140, 154, 56, 156, 44, 130))
    body.translate(0, -up)
    blob(p, body)
    for x in (66, 82, 98):
        stroke(p, (x, 106 - up), (x + 2, 116 - up), 5, SHADE)
    shirt(p, body, wear)
    collar(p, 130, 118 - bob(0.05), wear)
    p.save()
    p.translate(134, 86 - bob(0.08) * 1.1)
    p.scale(0.92, 0.92)
    head(p, 0, 0, "closed" if frame % 140 < 5 else "open", (0.6, 0), wave(0.12) * 2.5, 0, wear, turn=9)
    p.restore()


def run_cat(p, frame, wear):
    """A bounding run: stretch out in the air, then bunch up to push off again."""
    step = frame / 15
    stretch = math.sin(step * math.tau)            # 1 stretched out, -1 bunched up
    air = ((stretch + 1) / 2) ** 2 * 13
    lag = math.sin((step - 0.18) * math.tau)
    shadow(p, 98, 62 - air * 1.5)
    for i, y in enumerate((100, 122, 144)):        # speed lines
        x = 30 - (frame * 5 + i * 17) % 30
        stroke(p, (x, y), (x + 14 + i % 2 * 8, y), 2.6, "#9db7d6")
    p.save()
    p.translate(0, -air)
    back, front = 62 - stretch * 7, 124 + stretch * 7
    tail(p, (back - 6, 124), (back - 30, 124 + lag * 5), (back - 34, 100 + lag * 10), (back - 52, 98 + lag * 16))
    # back legs kick out behind while the front ones reach ahead
    for far, shift in ((True, 10), (False, -4)):
        leg(p, (back + 8 + shift, 134), (back + shift - stretch * 22, 155 - ((stretch + 1) / 2) ** 2 * 6), far)
        leg(p, (front - 6 + shift, 134), (front + shift + stretch * 24, 155 - ((stretch + 1) / 2) ** 2 * 4), far)
    body = shape_path((back - 18, 128), (back - 17, 99, back + 16, 97, 96, 103),
                      (front - 4, 97, front + 25, 108, front + 20, 132),
                      (front + 12, 150 - stretch * 4, back - 10, 154 - stretch * 4, back - 18, 128))
    blob(p, body)
    for x in (back + 6, back + 22, back + 38):
        stroke(p, (x, 107), (x + 3, 117), 5, SHADE)
    shirt(p, body, wear)
    collar(p, front + 6, 122 - lag * 2, wear)
    p.save()
    p.translate(front + 14, 92 - lag * 3)
    p.scale(0.9, 0.9)
    head(p, 0, 0, "happy" if frame % 90 > 70 else "open", (0.8, 0), 4 + lag * 4, -15, wear, turn=10)
    p.restore()
    p.restore()


def sleep_cat(p, frame, wear):
    breath = math.sin(frame / 20) * 2.5
    shadow(p, 102, 76)
    body = shape_path((30, 146), (28, 96 - breath, 66, 84 - breath, 104, 86 - breath),
                      (154, 88 - breath, 176, 120, 172, 146), (166, 172, 36, 172, 30, 146))
    blob(p, body)
    for x in (58, 76, 94):
        stroke(p, (x, 91 - breath), (x - 4, 108 - breath), 5, SHADE)
    shirt(p, body, wear)
    head(p, 126, 120 - breath * 0.5, "closed", (0, 0), 9, 0, wear, True)
    paw(p, 108, 160)
    paw(p, 146, 160)
    flick = math.sin(frame / 25) ** 8 * 8   # an occasional dreamy twitch
    tail(p, (38, 146), (30, 176), (72, 178), (110, 163 - flick))


def ease(start, end, t):
    """0 before start, 1 after end, with a soft start and stop in between."""
    x = max(0.0, min(1.0, (t - start) / (end - start)))
    return x * x * (3 - 2 * x)


def osc(t, times=1, delay=0.0):
    return math.sin((t * times - delay) * math.tau)


def swell(t, times=1, delay=0.0):
    """A smooth 0 to 1 and back again."""
    return 0.5 - 0.5 * math.cos((t * times - delay) * math.tau)


def swish(p, t, root, c1, c2, tip, amount, times=1):
    """A tail that sways as one curve, each part a little after the one before."""
    tail(p, root, (c1[0] + osc(t, times) * amount * 0.15, c1[1]),
         (c2[0] + osc(t, times, 0.08) * amount * 0.5, c2[1]),
         (tip[0] + osc(t, times, 0.17) * amount, tip[1] + swell(t, times * 2, 0.34) * amount * 0.25))


def arm(p, shoulder, hand, rx=11, ry=10):
    stroke(p, shoulder, hand, 21)
    stroke(p, shoulder, hand, 16, COAT)
    paw(p, hand[0], hand[1], rx, ry)


def body_sit(p, wear=(), breath=0.0):
    q = shape_path((100, 92 - breath), (136, 92 - breath, 148, 166, 122, 166), (108, 168, 92, 168, 78, 166),
                   (52, 166, 64, 92 - breath, 100, 92 - breath))
    blob(p, q)
    dot(p, 100, 138, 21, 25, CREAM)
    shirt(p, q, wear)


def word(p, s, x, y, size, color, alpha=255):
    f = QFont()
    f.setPixelSize(int(size))
    f.setBold(True)
    p.setFont(f)
    c = QColor(color)
    c.setAlpha(int(max(0, min(255, alpha))))
    p.setPen(c)
    p.drawText(QPointF(x, y), s)


def act_yarn(p, t, wear):
    roll = osc(t)
    x = 150 + roll * 20
    reach = swell(t, 1, 0.25) ** 2   # the paw meets the ball as it comes close
    shadow(p, 90, 58)
    swish(p, t, (108, 150), (160, 172), (178, 128), (166, 100), 9)
    p.save()
    p.translate(-16, 0)
    body_sit(p, wear)
    paw(p, 83, 161)
    collar(p, 100, 108, wear)
    head(p, 100 + roll * 4, 72, "open", (roll, 0.8), osc(t, 1, 0.08) * 6, wear=wear)
    arm(p, (122, 138), (140 + reach * 8, 142 + reach * 14), 11, 9)
    p.restore()
    line(p, shape_path((x, 166), (x - 30, 172, x - 40, 160, 100, 168), close=False), 2.4, "#e0527a")
    blob(p, oval_path(x, 154, 15, 15), "#ff6f91")
    spin = x / 15
    for k in range(3):
        u = spin + k * 1.05
        mid = (x - math.sin(u) * 9, 154 + math.cos(u) * 9)
        line(p, shape_path((x - math.cos(u) * 13, 154 - math.sin(u) * 13),
                           (*mid, *mid, x + math.cos(u) * 13, 154 + math.sin(u) * 13), close=False), 1.8, "#c23c63")


def act_stretch(p, t, wear):
    k = ease(0.1, 0.42, t) * (1 - ease(0.66, 0.94, t))
    shadow(p, 100, 66 + k * 8)
    swish(p, t, (58, 104), (34, 92), (22, 62 - k * 8), (46, 44 - k * 6), 7)
    for x, far in ((70, True), (52, False)):
        leg(p, (x + 6, 130 - k * 8), (x, 161), far)
    for y, far in ((150, True), (160, False)):
        leg(p, (122, 140 + k * 8), (146 + k * 30 + (0 if far else -12), y), far)
    body = shape_path((40, 118 - k * 12), (44, 90 - k * 22, 84, 96, 104, 112 + k * 12),
                      (130, 108 + k * 20, 154, 132 + k * 10, 138, 152), (104, 158, 48, 148, 40, 118 - k * 12))
    blob(p, body)
    shirt(p, body, wear)
    head(p, 134, 96 + k * 20, "closed" if k > 0.6 else "open", (0.5, 0), k * -6, 0, turn=6, wear=wear)
    word(p, "mmm~", 150, 56 - ease(0.35, 0.8, t) * 12, 15, "#b07a50", 255 * ease(0.35, 0.5, t) * (1 - ease(0.66, 0.8, t)))


def act_belly(p, t, wear):
    roll = osc(t)
    shadow(p, 100, 74)
    swish(p, t, (46, 150), (18, 156), (12, 134), (30, 118), 10)
    for x, delay in ((62, 0.0), (90, 0.25)):
        leg(p, (x, 130), (x - 8 + osc(t, 2, delay) * 4, 98 + swell(t, 2, delay) * 4), delay > 0)
    body = shape_path((36, 140), (38, 110, 76, 108, 108, 114), (150, 116, 154, 160, 122, 166),
                      (86, 172, 34, 170, 36, 140))
    blob(p, body)
    dot(p, 84, 132, 34, 17, CREAM)
    shirt(p, body, wear)
    for x, delay in ((100, 0.5), (118, 0.75)):
        foot = (x + osc(t, 2, delay) * 5, 104 + swell(t, 2, delay) * 5)
        leg(p, (x, 138), foot, False)
        dot(p, foot[0], foot[1], 3.6, 3, PINK)
    head(p, 142, 128, "happy", (0, 0), 24 + roll * 6, wear=wear)
    word(p, "♥", 160, 66 - t * 30, 20, "#ff5c7c", 255 * math.sin(t * math.pi))


def act_loaf(p, t, wear):
    breath = osc(t, 2)
    shadow(p, 100, 66)
    swish(p, t, (146, 148), (182, 168), (150, 176), (108, 164), 5)
    body = shape_path((46, 148), (40, 96 - breath * 2, 76, 94 - breath * 2, 100, 94 - breath * 2),
                      (130, 94 - breath * 2, 166, 100, 154, 148), (150, 170, 50, 170, 46, 148))
    blob(p, body)
    shirt(p, body, wear)
    head(p, 100, 88 - breath * 1.5, "open" if 0.45 < t < 0.62 else "closed", (0, 0.3), osc(t) * 2.5, wear=wear)
    for x in (82, 118):
        paw(p, x, 162, 13, 7)
    collar(p, 100, 123 - breath * 1.5, wear)
    for i in range(2):
        u = (t + i / 2) % 1
        word(p, "purr", 148 + u * 8, 72 - u * 30, 13, "#b07a50", 255 * math.sin(u * math.pi))


def act_box(p, t, wear):
    up = ease(0.08, 0.36, t) * (1 - ease(0.72, 0.96, t))
    look = osc(t, 2) * ease(0.36, 0.46, t) * (1 - ease(0.62, 0.72, t))
    shadow(p, 100, 70)
    blob(p, shape_path((48, 112), (152, 112), (144, 96), (56, 96)), "#b9824c")
    p.save()
    p.setClipRect(QRectF(0, -20, 200, 134))
    head(p, 100, 148 - up * 70, "open", (look, -0.3), look * 6, wear=wear)
    p.restore()
    blob(p, shape_path((48, 112), (152, 112), (146, 168), (54, 168)), "#d9a066")
    blob(p, shape_path((48, 112), (26, 126), (50, 132), (76, 114)), "#e6b47c")
    blob(p, shape_path((152, 112), (174, 126), (150, 132), (124, 114)), "#e6b47c")
    word(p, "♥", 93, 148, 20, "#c9732d")
    grip = ease(0.6, 0.9, up)
    if grip > 0:   # paws come up over the rim
        for x in (72, 128):
            paw(p, x, 120 - grip * 7, 11 * grip, 8 * grip)


def act_dance(p, t, wear):
    side = osc(t, 2)
    hop = osc(t, 2) ** 2 * 6
    shadow(p, 100, 56 - hop)
    p.save()
    p.translate(side * 7, -hop)
    swish(p, t, (126, 150), (170, 160), (182, 118), (166, 96), -18, 2)
    body_sit(p, wear)
    for k in (-1, 1):
        paw(p, 100 + k * 17, 161 - ((1 + k * side) / 2) ** 2 * 5)
    collar(p, 100, 108, wear)
    for k in (-1, 1):
        lift = ((1 + k * side) / 2) * 34
        arm(p, (100 + k * 26, 126), (100 + k * 53, 110 - lift))
    head(p, 100, 68, "happy", (0, 0), osc(t, 2, 0.08) * 9, wear=wear)
    p.restore()
    for i, (x, color) in enumerate(((22, "#7c6ad6"), (170, "#ff5c7c"), (38, "#35b6a6"))):
        u = (t + i / 3) % 1
        word(p, "♪", x + osc(u) * 5, 100 - u * 75, 22, color, 255 * math.sin(u * math.pi))


def act_study(p, t, wear):
    read = osc(t)   # eyes move across the page and back
    nod = swell(t, 2) * 1.5
    shadow(p, 100, 66)
    swish(p, t, (130, 152), (176, 166), (184, 130), (168, 112), 8)
    body_sit(p, wear)
    head(p, 100, 70 + nod, "closed" if 0.48 < t < 0.51 else "open", (read * 0.9, 1), osc(t, 1, 0.1) * 2.5, wear=wear)
    for k in (-1, 1):   # round glasses
        line(p, oval_path(100 + k * 20, 75 + nod, 15.5, 16), 2.6, "#3d4a63")
    stroke(p, (95, 73 + nod), (105, 73 + nod), 2.6, "#3d4a63")
    blob(p, shape_path((46, 128), (70, 120, 92, 128, 100, 138), (108, 128, 130, 120, 154, 128), (150, 164),
                       (128, 158, 108, 164, 100, 172), (92, 164, 72, 158, 50, 164)), "#5b8def")
    for k in (-1, 1):
        blob(p, shape_path((100, 139), (100 + k * 14, 126, 100 + k * 34, 123, 100 + k * 50, 130), (100 + k * 47, 159),
                           (100 + k * 30, 154, 100 + k * 12, 158, 100, 167)), "#fffaf0", 1.8)
        for y in (138, 145, 152):
            stroke(p, (100 + k * 12, y), (100 + k * 38, y - 4), 1.6, "#b9b2a6")
        paw(p, 100 + k * 50, 154, 10, 9)


def act_milk(p, t, wear):
    lap = swell(t, 4)
    shadow(p, 100, 66)
    swish(p, t, (54, 140), (20, 140), (20, 98), (40, 78), 9)
    body = shape_path((48, 144), (44, 104, 84, 94, 112, 108), (140, 122, 140, 164, 112, 168),
                      (84, 170, 52, 170, 48, 144))
    blob(p, body)
    shirt(p, body, wear)
    for x in (100, 126):
        paw(p, x, 162, 12, 8)
    head(p, 128, 108 + lap * 5, "closed", (0, 1), 8 + lap * 2, 0, turn=6, wear=wear)
    tongue = ease(0.35, 0.9, lap)
    if tongue > 0:
        blob(p, oval_path(146, 137 + lap * 9, 4.5 * tongue, 7 * tongue), "#f07f93", 1.6)
    blob(p, shape_path((126, 150), (178, 150), (172, 170, 132, 170, 126, 150)), "#6fc7d8")
    blob(p, oval_path(152, 150, 26, 5), "#ffffff", 2.2)


def act_eat(p, t, wear):
    """Dinner: the bowl slides in, he bends to munch until it is empty, then licks his lips."""
    arrive = ease(0.0, 0.14, t)
    down = ease(0.14, 0.28, t) * (1 - ease(0.68, 0.80, t))
    chew = swell(t - 0.28, 10) * down
    left = 1 - ease(0.28, 0.68, t)   # food still in the bowl
    shadow(p, 100, 66)
    swish(p, t, (128, 152), (178, 168), (186, 122), (166, 100), 11, 2)
    body_sit(p, wear)
    collar(p, 100, 108, wear)
    face = "closed" if down > 0.6 else "happy" if t > 0.74 else "alert" if t < 0.14 else "open"
    head(p, 100, 71 + down * 25 + chew * 5, face, (0, ease(0.03, 0.14, t) * (1 - ease(0.74, 0.8, t))),
         osc(t - 0.28, 5) * 2.5 * down + osc(t, 3) * 3 * ease(0.78, 0.86, t), wear=wear)
    tongue = ease(0.80, 0.85, t) * (1 - ease(0.93, 0.98, t))
    if tongue > 0:
        blob(p, oval_path(100 + osc(t - 0.8, 6) * 6, 97, 5 * tongue, 4 * tongue), "#f07f93", 1.4)
    p.save()
    p.translate((1 - arrive) * 58, 0)
    if left > 0.02:   # a fish that gets smaller bite by bite
        p.save()
        p.translate(100, 148)
        p.scale(0.3 + 0.7 * left, 0.3 + 0.7 * left)
        blob(p, shape_path((14, -2), (30, -14), (28, 8)), "#6fc7d8", 2)
        blob(p, oval_path(-3, -2, 22, 11), "#8bd8e6", 2)
        dot(p, -14, -5, 2.6, 2.6, INK)
        p.restore()
    blob(p, shape_path((66, 148), (134, 148), (126, 174, 74, 174, 66, 148)), "#ff6f7d")
    stroke(p, (68, 150), (132, 150), 5, "#ffd9de")
    word(p, "♥", 93, 168, 17, "#ffffff")
    p.restore()
    for k in (-1, 1):   # happy kneading while he eats
        paw(p, 100 + k * 47, 162 - swell(t, 7, 0.25 + k * 0.25) * 4 * down)
    munching = ease(0.28, 0.34, t) * (1 - ease(0.64, 0.70, t))
    if munching > 0:
        for i in range(4):   # crumbs hop out and fade
            u = (t * 6 + i / 4) % 1
            side = -1 if i % 2 else 1
            color = QColor("#d99a55")
            color.setAlphaF(max(0.0, math.sin(u * math.pi)) * munching)
            dot(p, 100 + side * (22 + u * 30), 146 - math.sin(u * math.pi) * 20, 2.6, 2.6, color)
        u = (t * 5) % 1
        word(p, "nom", 148, 66 - u * 14, 17, "#b07a50", 255 * math.sin(u * math.pi) * munching)
    hearts = ease(0.76, 0.82, t) * (1 - ease(0.93, 1.0, t))
    word(p, "♥", 160, 70 - (t - 0.76) * 110, 22, "#ff5c7c", 255 * hearts)
    word(p, "♥", 26, 84 - (t - 0.76) * 90, 16, "#ff5c7c", 255 * hearts)


CLUB_COLOURS = ("#ffffff", "#e8b923", "#5b3f8f")


def football(p, x, y, spin, r=14):
    blob(p, oval_path(x, y, r, r), "#ffffff", 2.2)
    p.save()
    p.translate(x, y)
    p.rotate(spin)
    pentagon = [(math.cos(i * math.tau / 5) * r * 0.38, math.sin(i * math.tau / 5) * r * 0.38) for i in range(5)]
    blob(p, shape_path(pentagon[0], *pentagon[1:]), "#2b2b36", 1)
    for px, py in pentagon:
        stroke(p, (px, py), (px * 2.3, py * 2.3), 1.6)
    p.restore()


def confetti(p, t, count=14):
    for i in range(count):
        u = (t * 2 + i * 0.37) % 1
        color = QColor(("#e8b923", "#5b3f8f", "#ff6f7d")[i % 3])
        color.setAlphaF(max(0.0, math.sin(u * math.pi)))
        p.save()
        p.translate(12 + (i * 53) % 178 + osc(u, 2) * 5, u * 150)
        p.rotate(u * 360 + i * 40)
        p.fillRect(QRectF(-4, -2, 8, 4), color)
        p.restore()


def act_juggle(p, t, wear):
    """Keeping the ball up with his head."""
    hop = (t * 4) % 1   # one bounce
    nod = max(0.0, math.cos(hop * math.tau)) ** 4 * 6
    shadow(p, 100, 60)
    swish(p, t, (128, 152), (178, 168), (186, 124), (168, 100), 9, 2)
    body_sit(p, wear)
    for k in (-1, 1):
        paw(p, 100 + k * 17, 161)
    collar(p, 100, 108, wear)
    head(p, 100, 82 + nod, "happy" if nod > 3 else "open", (0, -1), osc(t, 2) * 3, wear=wear)
    football(p, 100 + osc(t, 2) * 5, 30 + nod - math.sin(hop * math.pi) * 24, t * 720)


def act_dribble(p, t, wear):
    """Tapping the ball away and waiting for it to roll back."""
    away = swell(t, 2)
    kick = max(0.0, math.cos(t * 2 * math.tau)) ** 6
    x = 132 + away * 48
    shadow(p, 90, 58)
    swish(p, t, (58, 150), (20, 166), (14, 122), (32, 98), 9, 2)
    p.save()
    p.translate(-12, 0)
    body_sit(p, wear)
    paw(p, 83, 161)
    collar(p, 100, 108, wear)
    head(p, 100 + away * 5, 72, "open", (away * 0.6 + 0.4, 0.8), away * 6, wear=wear)
    arm(p, (122, 138), (134 + kick * 14, 158 - kick * 8), 11, 9)
    p.restore()
    football(p, x, 154 - swell(t, 8) * 4 * away, x * 6)


def act_chant(p, t, wear):
    """Holding a scarf high and singing."""
    bounce = osc(t, 4) ** 2 * 5
    tilt = osc(t, 2) * 6
    shadow(p, 100, 58)
    swish(p, t, (128, 152), (178, 168), (188, 128), (176, 108), 9, 2)
    body_sit(p, wear)
    for k in (-1, 1):
        paw(p, 100 + k * 17, 161)
    left, right = (18, 58 - bounce - tilt * 0.8), (182, 58 - bounce + tilt * 0.8)
    for k, hand in ((-1, left), (1, right)):   # arms go behind his head, so his face stays clear
        arm(p, (100 + k * 26, 134), (hand[0], hand[1] + 6), 11, 10)
    head(p, 100, 90 - bounce, "happy", (0, 0), tilt, wear=wear)
    scarf = shape_path(left, (50, left[1] - 44 + osc(t, 4) * 5, 150, right[1] - 44 - osc(t, 4) * 5, *right), close=False)
    for width, color in ((21, INK), (17, CLUB_COLOURS[0]), (7, CLUB_COLOURS[1]), (2.5, CLUB_COLOURS[2])):
        line(p, scarf, width, color)
    for hand in (left, right):
        paw(p, hand[0], hand[1] + 3)
    word(p, "HALA MADRID!", 36, 8 + osc(t, 4) * 2, 19, "#5b3f8f")


def act_goal(p, t, wear):
    """Jumping for joy under confetti."""
    jump = math.sin(((t * 3) % 1) * math.pi) ** 2 * 20
    shadow(p, 100, 58 - jump)
    p.save()
    p.translate(0, -jump)
    swish(p, t, (128, 152), (178, 160), (190, 116), (172, 92), 14, 3)
    body_sit(p, wear)
    for k in (-1, 1):
        paw(p, 100 + k * 20, 161 + jump * 0.25)
        arm(p, (100 + k * 26, 132), (100 + k * 76, 90 - jump * 0.6), 11, 10)
    collar(p, 100, 108, wear)
    head(p, 100, 70, "happy", (0, 0), osc(t, 3) * 7, wear=wear)
    p.restore()
    confetti(p, t)
    word(p, "GOOOL!", 68, 16, 21, "#c9971a", 255 * swell(t, 6, 0.5) * 0.5 + 127)


MATCH_ACTS = {"juggle": act_juggle, "dribble": act_dribble, "chant": act_chant, "goal": act_goal}


ACTIVITIES = {"yarn": act_yarn, "stretch": act_stretch, "belly": act_belly, "loaf": act_loaf,
              "box": act_box, "dance": act_dance, "study": act_study, "milk": act_milk}
ALL_ACTS = {**ACTIVITIES, **MATCH_ACTS}
ACT_FRAMES = 150   # one round of an activity, about five seconds
EAT_FRAMES = 180


def paint_pet(p, mood, facing, frame, look=(0.0, 0.0), wear=()):
    """Draw the pet inside a BW x BH box. look is where the eyes point, -1 to 1."""
    p.setRenderHint(QPainter.Antialiasing)
    asleep = mood == "sleep"
    acting = mood == "eat" or mood in ALL_ACTS   # for these, frame counts from the start
    if acting:
        facing = 1   # never mirror the little words
    p.save()
    if "shiver" in wear and frame % 90 < 45:
        p.translate(1.5 if frame % 2 else -1.5, 0)
    if facing < 0:
        p.translate(BW, 0)
        p.scale(-1, 1)
        look = (-look[0], look[1])
    p.translate(0, 4)
    p.scale(0.7, 0.7)   # the cat is designed on a 200 x 180 sheet
    if "umbrella" in wear and mood != "box":
        umbrella(p, 126 if asleep or mood in ("walk", "run", "chase") else 100)
    if mood == "eat":
        act_eat(p, min(0.999, frame / EAT_FRAMES), wear)
    elif acting:
        worn = set(wear) - {"shades"} if mood == "study" else wear   # he has reading glasses
        if mood in MATCH_ACTS:
            worn = set(worn) | {"madrid"}
        ALL_ACTS[mood](p, frame % ACT_FRAMES / ACT_FRAMES, worn)
    elif asleep:
        sleep_cat(p, frame, wear)
    elif mood == "walk":
        walk_cat(p, frame, wear)
    elif mood in ("run", "chase"):
        run_cat(p, frame, wear)
    else:
        sit_cat(p, mood, frame, look, wear)
    p.restore()
    paint_weather(p, wear, frame)

    # effects are drawn unmirrored
    font = p.font()
    font.setBold(True)
    if asleep:
        for i in range(3):
            k = (frame / 60 + i / 3) % 1
            color = QColor("#7c6ad6")
            color.setAlpha(int(255 * (1 - k)))
            font.setPixelSize(int(8 + k * 8))
            p.setFont(font)
            p.setPen(color)
            x = 113 + k * 11
            p.drawText(QPointF(x if facing > 0 else BW - x - 8, 54 - k * 36), "z")
    if mood == "happy":
        font.setPixelSize(15)
        p.setFont(font)
        p.setPen(QColor("#ff5c7c"))
        rise = frame % 30
        p.drawText(QPointF(8, 44 - rise / 2), "♥")
        p.drawText(QPointF(122, 38 - rise / 2), "♥")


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
    elif kind == "ball":
        football(p, 20, 20, frame * 9, 15)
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


RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}
SNOW_CODES = {71, 73, 75, 77, 85, 86}


# Festivals on the lunar or Nepali calendar move every year: (year, first day, last day).
# Later years need new rows. Days are (month, day).
MOVING_FESTIVALS = {
    "holi": [(2027, (3, 21), (3, 22)), (2028, (3, 10), (3, 11))],
    "nepalinewyear": [(2027, (4, 14), (4, 14)), (2028, (4, 13), (4, 13))],
    "teej": [(2027, (9, 3), (9, 4)), (2028, (8, 22), (8, 22))],
    "dashain": [(2027, (9, 30), (10, 14)), (2028, (9, 19), (10, 3))],
    "tihar": [(2027, (10, 27), (10, 31)), (2028, (10, 15), (10, 19))],
}


def season(today):
    return ("winter", "spring", "summer", "autumn")[today.month % 12 // 3]


def holiday(today):
    """The celebration on this day, or None."""
    m, d = today.month, today.day
    for name, dates in MOVING_FESTIVALS.items():
        if any(today.year == year and first <= (m, d) <= last for year, first, last in dates):
            return name
    if m == 12 and 18 <= d <= 26:
        return "christmas"
    if (m == 12 and d == 31) or (m == 1 and d <= 2):
        return "newyear"
    if m == 2 and d == 14:
        return "valentine"
    if m == 10 and d == 31:
        return "halloween"
    return None


def outfit(today, weather):
    """What to wear. weather is None when offline or no city is set."""
    wear = set()
    if weather:
        temp, code = weather["temp"], weather["code"]
        if code in SNOW_CODES or temp <= 14:
            wear |= {"beanie", "scarf"}
        if temp <= 8 or code in SNOW_CODES:
            wear.add("shiver")
        if code in SNOW_CODES:
            wear.add("snow")
        if code in RAIN_CODES:
            wear.add("umbrella")
        elif temp >= 28:
            wear |= {"sweat"} | ({"shades", "sunhat"} if weather["day"] else set())
    day = holiday(today)
    if day:   # a festival look replaces the weather hat
        wear -= {"beanie", "sunhat"}
        wear.add(day)
    elif not wear & {"beanie", "sunhat", "umbrella"}:
        now = season(today)
        if now == "spring":
            wear.add("flowers")
        elif now == "summer":
            wear.add("sunhat")
        elif now == "autumn":
            wear.add("leaf")
        elif weather is None:   # in winter a real report decides how warm to dress
            wear |= {"beanie", "scarf"}
    return wear


def paint_clothes(p, wear, asleep, turn=0.0):
    """Hats and glasses, drawn in the head's own space (its middle is 0, 0)."""
    def piece(color, q, width=2.4):
        blob(p, q, color, width)

    def poly(color, *points):
        piece(color, shape_path(points[0], *points[1:]))

    def band(color, x, y, w, h, radius):
        q = QPainterPath()
        q.addRoundedRect(QRectF(x, y, w, h), radius, radius)
        piece(color, q)

    if "shades" in wear and not asleep:
        p.save()
        p.translate(turn, 0)
        band("#2b2b36", -36, -7, 31, 22, 9)
        band("#2b2b36", 5, -7, 31, 22, 9)
        stroke(p, (-5, 0), (5, 0), 2.6)
        for x in (-28, 13):
            dot(p, x, -1, 5, 3, "#ffffff")
        p.restore()
    if "beanie" in wear:
        piece("#4a7bd0", shape_path((-31, -22), (-31, -62, 31, -62, 31, -22)))
        band("#dce8ff", -36, -27, 72, 12, 6)
        piece("#ffffff", oval_path(0, -55, 10, 9))
    if "sunhat" in wear:
        piece("#f3d27a", oval_path(0, -28, 56, 10))
        piece("#f3d27a", shape_path((-28, -30), (-25, -58, 25, -58, 28, -30)))
        band("#e4572e", -28, -38, 56, 9, 2)
    if "christmas" in wear:
        piece("#d7263d", shape_path((-30, -28), (-20, -56, 8, -68, 24, -56), (38, -46, 44, -34, 42, -24),
                                    (34, -34, 30, -34, 30, -28)))
        band("#ffffff", -35, -33, 70, 12, 6)
        piece("#ffffff", oval_path(43, -21, 8, 8))
    if "newyear" in wear:
        poly("#8e5bd9", (-20, -32), (2, -70), (22, -32))
        piece("#ffd166", oval_path(2, -70, 6, 6))
        for x, y in ((-6, -40), (5, -50), (10, -39)):
            dot(p, x, y, 3, 3, "#ffd166")
    if "halloween" in wear:
        piece("#2f2440", oval_path(0, -30, 46, 9))
        poly("#2f2440", (-25, -32), (-4, -66), (22, -60), (10, -52), (24, -32))
        band("#ff8c2b", -22, -40, 44, 8, 2)
    if "valentine" in wear:
        for x in (-24, 24):
            stroke(p, (x * 0.6, -36), (x, -52), 2)
            piece("#ff4d79", shape_path((x, -46), (x - 16, -56, x - 9, -68, x, -59),
                                        (x + 9, -68, x + 16, -56, x, -46)), 2)
    def flower(x, y, color, size=7.0):
        for i in range(5):
            angle = i * math.tau / 5 - math.pi / 2
            piece(color, oval_path(x + math.cos(angle) * size * 0.7, y + math.sin(angle) * size * 0.7,
                                   size * 0.6, size * 0.6), 1.4)
        dot(p, x, y, size * 0.45, size * 0.45, "#ffd23f")

    def tika():
        dot(p, turn, -15, 5.5, 7, "#d7263d")
        for dx, dy in ((-2, -18), (2, -14), (-1, -11)):
            dot(p, turn + dx, dy, 1.2, 1.5, "#fff4e3")   # rice grains

    if "flowers" in wear:
        for x, y, color in ((-28, -31, "#ff9fc4"), (-10, -38, "#ffffff"), (10, -38, "#c3a6ff"), (28, -31, "#ff9fc4")):
            flower(x, y, color)
    if "leaf" in wear:
        piece("#e8702a", shape_path((-2, -36), (-20, -44, -14, -62, 4, -66), (6, -56, 26, -58, 24, -42),
                                    (16, -44, 12, -34, -2, -36)), 2)
        stroke(p, (-5, -33), (14, -54), 2)
    if "nepalinewyear" in wear:   # a Dhaka topi
        cap = shape_path((-31, -27), (-27, -52, -8, -64, 14, -62), (26, -54, 31, -40, 31, -27))
        piece("#f7f1e8", cap)
        p.save()
        p.setClipPath(cap, Qt.IntersectClip)
        for i, x in enumerate(range(-30, 34, 9)):
            for j, y in enumerate(range(-60, -26, 9)):
                color = ("#d7263d", "#2f2440", "#e8893a")[(i + j) % 3]
                dot(p, x + j % 2 * 4, y, 3.2, 3.2, color)
        p.restore()
        line(p, cap, 2.4)
    if "dashain" in wear:
        for dx, bend, length in ((-6, -12, 30), (-2, -4, 36), (2, 3, 38), (6, 10, 32), (9, 17, 24)):
            blade = shape_path((28 + dx * 0.5, -24), (28 + dx, -40, 28 + bend, -24 - length, 30 + bend, -26 - length),
                               close=False)
            line(p, blade, 5.5)
            line(p, blade, 3, "#c9d94a")   # jamara
        tika()
    if "tihar" in wear:
        tika()
        flower(-29, -27, "#ff9f1c", 9)
    if "teej" in wear:
        tika()
        flower(29, -28, "#e01e4f", 11)
    if "holi" in wear:
        for x, y, rx, color in ((-30, -16, 10, "#ff4d9d"), (32, 24, 9, "#35c46a"), (18, -28, 8, "#4aa8ff"),
                                (-34, 26, 7, "#ffd23f")):
            for dx, dy, size in ((0, 0, 1), (rx * 0.9, 3, 0.4), (-rx * 0.6, rx * 0.7, 0.3)):
                dot(p, x + dx, y + dy, rx * size, rx * size * 0.75, color)


def paint_weather(p, wear, frame):
    """Umbrella, rain, snow and sweat, drawn in front of the pet."""
    if "umbrella" in wear:   # raindrops; the umbrella itself is behind the cat
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#7ab8ff"))
        for i, x in enumerate((6, 18, 128, 136)):
            p.drawEllipse(QRectF(x, (frame * 4 + i * 37) % 110, 3, 9))
    if "snow" in wear or "christmas" in wear:
        p.setPen(QPen(QColor("#8fc3ff"), 1.5, Qt.SolidLine, Qt.RoundCap))
        for i, x in enumerate((8, 22, 118, 132, 70)):
            y = (frame + i * 29) % 120
            for dx, dy in ((4, 0), (2, 3.5), (-2, 3.5)):
                p.drawLine(QPointF(x - dx, y - dy), QPointF(x + dx, y + dy))
    if "tihar" in wear:   # oil lamps with flickering flames
        for i, x in enumerate((13, 127)):
            flame = 7 + math.sin(frame / 3 + i * 2) * 1.8
            dot(p, x, 112 - flame * 0.5, 7, flame + 1, "#40ffb000")
            dot(p, x, 112 - flame * 0.4, 3, flame * 0.7, "#ffb000")
            dot(p, x, 113 - flame * 0.2, 1.5, flame * 0.35, "#fff2a8")
            blob(p, shape_path((x - 9, 114), (x + 9, 114), (x + 7, 123, x - 7, 123, x - 9, 114)), "#b4532a", 1.6)
    if "holi" in wear:
        for i, color in enumerate(("#ff4d9d", "#35c46a", "#4aa8ff", "#ffd23f", "#a46bff", "#ff7b39")):
            x = (10, 24, 40, 100, 118, 130)[i]
            y = 70 - (frame * 0.8 + i * 23) % 62
            dot(p, x + math.sin(frame / 9 + i) * 4, y, 3.5, 3.5, color)
    if "leaf" in wear:
        for i, x in enumerate((10, 126)):
            y = (frame * 0.7 + i * 55) % 115
            p.save()
            p.translate(x + math.sin(frame / 11 + i) * 6, y)
            p.rotate(frame * 3 + i * 90)
            dot(p, 0, 0, 4.5, 2.5, "#e8702a" if i else "#c94f2a")
            p.restore()
    if "sweat" in wear:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#6fc3ff"))
        y = 30 + (frame % 40) / 3
        drop = QPainterPath(QPointF(21, y))
        drop.cubicTo(31, y + 14, 11, y + 14, 21, y)
        p.drawPath(drop)


def fetch_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mochi"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def find_city(name):
    query = urllib.parse.urlencode({"name": name, "count": 1})
    results = fetch_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}").get("results")
    if not results:
        return None
    r = results[0]
    return {"name": r["name"], "country": r.get("country", ""), "lat": r["latitude"], "lon": r["longitude"]}


def current_weather(place):
    query = urllib.parse.urlencode({"latitude": place["lat"], "longitude": place["lon"],
                                    "current": "temperature_2m,weather_code,is_day"})
    now = fetch_json(f"https://api.open-meteo.com/v1/forecast?{query}")["current"]
    return {"temp": now["temperature_2m"], "code": now["weather_code"], "day": bool(now["is_day"])}


MADRID_ID = "86"
MADRID_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/teams/86/schedule?fixture=true"
MADRID_CUPS = ("esp.1", "uefa.champions", "esp.copa_del_rey", "esp.super_cup")
# Used when the live list can't be reached: (kick-off in UTC, opponent, time confirmed)
BACKUP_MATCHES = [
    ("2027-01-03T15:15Z", "Getafe", True), ("2027-01-06T20:00Z", "Europa", True),
    ("2027-01-09T20:00Z", "Levante", False), ("2027-01-16T20:00Z", "Malaga", False),
    ("2027-01-19T20:00Z", "LASK", True), ("2027-01-24T19:00Z", "Real Betis", False),
    ("2027-01-27T20:00Z", "Shakhtar Donetsk", True), ("2027-01-31T19:00Z", "Rayo Vallecano", False),
    ("2027-02-14T19:00Z", "Athletic Club", False), ("2027-02-21T19:00Z", "Sevilla", False),
    ("2027-02-28T19:00Z", "Valencia", False), ("2027-03-07T19:00Z", "Villarreal", False),
    ("2027-03-14T19:00Z", "Espanyol", False),
]


def parse_matches(reply):
    """Pull (kick-off, opponent, time confirmed) out of ESPN's reply, skipping anything odd."""
    found = []
    for event in reply.get("events", []):
        try:
            game = event["competitions"][0]
            other = next(c["team"] for c in game["competitors"] if str(c["team"]["id"]) != MADRID_ID)
            when = event["date"]
            kickoff(when)   # must be a readable date
            found.append((when, other["displayName"], bool(game.get("timeValid", True))))
        except (KeyError, IndexError, StopIteration, TypeError, ValueError):
            continue
    return found


def kickoff(text):
    """A UTC time such as 2027-01-03T15:15Z, in this computer's time zone."""
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone()


def fetch_matches():
    found, errors = [], []
    for cup in MADRID_CUPS:
        try:
            found += parse_matches(fetch_json(MADRID_URL.format(cup)))
        except Exception as e:
            errors.append(e)
    if not found:
        raise errors[0] if errors else ValueError("No matches were listed")
    return found


def next_match(matches, now):
    """The match being played or coming next, as (local time, opponent, confirmed)."""
    later = [(kickoff(when), who, sure) for when, who, sure in matches]
    later = [m for m in later if now <= m[0] + timedelta(hours=3)]
    return min(later, default=None)


def is_match_day(match, now):
    """From 24 hours before kick-off until the final whistle."""
    return bool(match) and match[0] - timedelta(hours=24) <= now <= match[0] + timedelta(hours=3)


def match_text(match):
    when, who, sure = match
    time_text = when.strftime("%I:%M %p").lstrip("0") if sure else "time not set"
    return f"{who}, {when:%a} {when.day} {when:%b}, {time_text}"


def match_reminder(match, now):
    """The reminder due for a match right now, as (stage, text), or None."""
    when, who, sure = match
    left = when - now
    days = (when.date() - now.date()).days
    day = "today" if days == 0 else "tomorrow" if days == 1 else f"on {when:%A}"
    at = when.strftime("%I:%M %p").lstrip("0")
    if sure and left <= timedelta():
        return ("now", f"Kick-off! Real Madrid vs {who}. Hala Madrid!") if -left <= timedelta(minutes=15) else None
    if sure and timedelta() < left <= timedelta(hours=1):
        minutes = max(1, round(left.total_seconds() / 60))
        return "soon", f"Real Madrid vs {who} starts in {minutes} min, at {at}!"
    if timedelta() < left <= timedelta(hours=24):
        return "day", f"Real Madrid play {who} {day}" + (f" at {at}." if sure else ", time not set yet.")
    return None


class Matches:
    """Keeps the Real Madrid fixture list fresh without freezing the pet."""

    def __init__(self, pet):
        self.pet = pet
        self.list = []
        self.result = None
        self.next_check = 0
        self.timer = QTimer(pet)
        self.timer.timeout.connect(self.poll)
        self.timer.start(5000)

    def upcoming(self, now=None):
        now = now or datetime.now().astimezone()
        return next_match(self.list or BACKUP_MATCHES, now)

    def today(self, now=None):
        now = now or datetime.now().astimezone()
        match = self.upcoming(now)
        return match if self.pet.data.get("madrid") and is_match_day(match, now) else None

    def poll(self):
        if not self.pet.data.get("madrid"):
            return
        if self.result is not None:
            found, self.result = self.result, None
            if found:
                self.list = found
        if time.time() >= self.next_check:
            self.next_check = time.time() + 6 * 60 * 60

            def work():
                try:
                    self.result = fetch_matches()
                except Exception as e:
                    log(f"Could not get the fixtures: {e!r}")
                    self.result = []
            threading.Thread(target=work, daemon=True).start()
        self.check_reminder()

    def check_reminder(self, now=None):
        """A day before, an hour before and at kick-off; each only once, even after a restart."""
        now = now or datetime.now().astimezone()
        match = self.today(now)
        due = match and match_reminder(match, now)
        if not due:
            return
        key = f"{match[1]}|{match[0].date().isoformat()}|{due[0]}"
        if self.pet.data.get("match_told") == key:
            return
        self.pet.data["match_told"] = key
        self.pet.save()
        self.pet.remind(due[1])   # stays until Done or Snooze, like any reminder
        self.pet.chant()


class Weather:
    """Checks the sky every 30 minutes, in the background. Silent when offline."""

    def __init__(self, pet):
        self.pet = pet
        self.now = None
        self.seen = 0
        self.result = None
        self.busy = False
        self.next_check = 0
        self.timer = QTimer(pet)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)

    def run(self, kind, job):
        def work():
            try:
                self.result = (kind, job(), None)
            except Exception as e:
                self.result = (kind, None, e)
        self.busy = True
        threading.Thread(target=work, daemon=True).start()

    def set_city(self, name):
        if name:
            self.run("city", lambda: find_city(name))
        else:
            self.pet.data["place"] = self.now = None
            self.pet.save()

    def poll(self):
        if self.result:
            (kind, value, error), self.result = self.result, None
            self.busy = False
            if error:
                log(f"Weather failed: {error}")
                if kind == "city":
                    self.pet.say("I couldn't go online. Try again later.")
            elif kind == "city":
                if value:
                    self.pet.data["place"] = value
                    self.pet.save()
                    self.next_check = 0
                    self.pet.say(f"Watching the sky in {value['name']}, {value['country']}!")
                else:
                    self.pet.say("I couldn't find that city.")
            else:
                first = self.now is None
                self.now, self.seen = value, time.time()
                if first and not self.pet.data["focus"]:
                    self.pet.say(f"It's {value['temp']:.0f}°C outside.", 6)
        if self.now and time.time() - self.seen > 3 * 3600:
            self.now = None   # too old to trust
        place = self.pet.data.get("place")
        if place and not self.busy and time.time() >= self.next_check:
            self.next_check = time.time() + 1800
            self.run("weather", lambda: current_weather(place))


def weather_lines(wear):
    lines = []
    for item, text in (("shiver", "Brrr... my paws are freezing!"), ("scarf", "Scarf weather. Keep warm!"),
                       ("sweat", "So hot... drink some water with me."), ("umbrella", "It's raining! Take an umbrella."),
                       ("snow", "Snow! Snow! Look!"), ("christmas", "Merry Christmas!"),
                       ("newyear", "Happy New Year!"), ("halloween", "Boo! Did I scare you?"),
                       ("valentine", "Be my human forever?"),
                       ("dashain", "Happy Dashain! Bless me with tika?"), ("tihar", "Happy Tihar! So many lights!"),
                       ("holi", "Happy Holi! Colours everywhere!"), ("teej", "Happy Teej! Do I look nice in red?"),
                       ("nepalinewyear", "Happy Nepali New Year!"), ("flowers", "Spring! I found flowers."),
                       ("leaf", "A leaf landed on me!"), ("madrid", "Hala Madrid! Watch it with me?")):
        if item in wear:
            lines.append(text)
    return lines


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


ICONS = {
    "fish": '<path d="M3 12c3-6 10-6 14 0-4 6-11 6-14 0z"/><path d="M17 12l4-4v8z"/>',
    "yarn": '<circle cx="11" cy="11" r="8"/><path d="M5 7c5 1 9 5 10 11M10 3c5 2 8 5 9 9M17 17c1 3 3 4 5 3"/>',
    "paw": '<ellipse cx="12" cy="16" rx="5" ry="4"/><circle cx="5" cy="11" r="1.8"/><circle cx="9" cy="6" r="1.8"/>'
           '<circle cx="15" cy="6" r="1.8"/><circle cx="19" cy="11" r="1.8"/>',
    "moon": '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
    "sliders": '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    "refresh": '<path d="M20 12a8 8 0 1 1-2.5-5.8M20 4v5h-5"/>',
    "power": '<path d="M12 3v9M7 6.5a8 8 0 1 0 10 0"/>',
    "target": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3"/>',
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "cross": '<path d="M6 6l12 12M18 6L6 18"/>',
}


def line_icon(name, color, size):
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')
    pixmap = QPixmap(size * 3, size * 3)   # drawn large so it stays sharp on any screen
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pixmap)


def button(tip, bg, fg, width, height, radius, icon=None, text="", size=18, action=None):
    b = QPushButton(text)
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(height)
    if width:
        b.setFixedWidth(width)
    b.setStyleSheet(f"QPushButton{{background:{bg};color:{fg};border:none;border-radius:{radius}px;"
                    "font-size:11px;font-weight:600;padding:0;}"
                    "QPushButton:hover{border:1px solid rgba(90,52,36,0.35);}")
    if icon:
        b.setIcon(line_icon(icon, fg, size))
        b.setIconSize(QSize(size, size))
    if action:
        b.clicked.connect(lambda _=False: action())
    return b


class Switch(QAbstractButton):
    def __init__(self, checked, action):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(30, 18)
        self.toggled.connect(action)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ff9a4d" if self.isChecked() else "#cfc9c4"))
        p.drawRoundedRect(QRectF(0, 0, 30, 18), 9, 9)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(14 if self.isChecked() else 2, 2, 14, 14))


def label(text, size=12, color="#33302e", bold=False):
    widget = QLabel(text)
    widget.setStyleSheet(f"color:{color};font-size:{size}px;font-weight:{600 if bold else 500};")
    return widget


def row(*widgets, spacing=6):
    box = QWidget()
    layout = QHBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    for widget in widgets:
        if widget is None:
            layout.addStretch(1)
        else:
            layout.addWidget(widget)
    return box


def divider():
    line = QWidget()
    line.setFixedHeight(1)
    line.setStyleSheet("background:#f4e4d4;")
    return line


class MenuCard(QWidget):
    """The right-click menu. It closes when you click anywhere else."""

    def __init__(self, pet):
        super().__init__(None, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.pet = pet
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSizeConstraint(QLayout.SetFixedSize)
        card = QWidget()
        card.setObjectName("card")
        card.setFixedWidth(208)
        card.setStyleSheet("#card{background:#fffaf5;border:1px solid #f1d9c4;border-radius:14px;}")
        shadow = QGraphicsDropShadowEffect(card)
        shadow.setBlurRadius(18)
        shadow.setOffset(0, 4)
        shadow.setColor(QColor(20, 20, 20, 60))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        self.body = QVBoxLayout(card)
        self.body.setContentsMargins(11, 11, 11, 11)
        self.body.setSpacing(8)
        self.page = "main"
        self.show_main()

    def clear(self):
        while self.body.count():
            widget = self.body.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()

    def then_close(self, action):
        def run():
            self.close()
            action()
        return run

    # ---------- first page ----------
    def show_main(self):
        self.clear()
        self.page = "main"
        d = self.pet.data
        face = QLabel()
        face.setPixmap(pet_icon().scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        face.setScaledContents(True)
        face.setFixedSize(34, 32)
        bars = QWidget()
        stack = QVBoxLayout(bars)
        stack.setContentsMargins(0, 8, 0, 8)
        stack.setSpacing(5)
        for name, value, color, track in (("Food", d["fullness"], "#ff9a4d", "#ffe8d2"),
                                          ("Mood", d["happiness"], "#ff7fa3", "#ffe0ea")):
            bar = QProgressBar()
            bar.setRange(0, 100)
            bar.setValue(round(value))
            bar.setTextVisible(False)
            bar.setFixedHeight(5)
            bar.setToolTip(f"{name} {value:.0f}%")
            bar.setStyleSheet(f"QProgressBar{{background:{track};border:none;border-radius:2px;}}"
                              f"QProgressBar::chunk{{background:{color};border-radius:2px;}}")
            stack.addWidget(bar)
        on = d["focus"]
        focus = button("Focus mode", "#5646b8" if on else "#e7e3ff", "#ffffff" if on else "#4334a3",
                       68, 28, 8, "target", " Focus", 13, self.toggle_focus)
        head = row(face, bars, focus, spacing=8)
        head.layout().setStretch(1, 1)
        self.body.addWidget(head)

        pet = self.pet
        self.body.addWidget(row(*(
            button(tip, bg, fg, 0, 38, 11, icon, size=19, action=self.then_close(action))
            for tip, icon, bg, fg, action in (
                ("Feed", "fish", "#ffe8d2", "#b4540f", pet.feed),
                ("Play", "yarn", "#ffe0ea", "#b32d5e", pet.play),
                ("Pat", "paw", "#fff2c4", "#8a6100", pet.pat),
                ("Nap", "moon", "#e7e3ff", "#5646b8", pet.nap)))))
        self.body.addWidget(divider())
        tip = "Check for updates" + (f" ({VERSION})" if pet.updater else "")
        self.body.addWidget(row(
            button("Settings", "#f8ecdf", "#33302e", 32, 30, 8, "sliders", size=17, action=self.show_settings),
            None,
            button(tip, "#dcf2e6", "#1f6b48", 90, 30, 15, "refresh", " Update", 14, self.then_close(self.update_app)),
            None,
            button("Quit", "#ffe5e1", "#a8362a", 32, 30, 8, "power", size=17, action=QApplication.quit)))
        self.adjustSize()

    def toggle_focus(self):
        self.pet.set_focus(not self.pet.data["focus"])
        self.show_main()

    def update_app(self):
        if self.pet.updater:
            self.pet.updater.check(asked=True)
        else:
            self.pet.say("Updates work in the downloaded app.")

    # ---------- settings page ----------
    def show_settings(self):
        self.clear()
        self.page = "settings"
        pet, d = self.pet, self.pet.data
        back = button("Back", "transparent", "#33302e", 28, 28, 8, "back", size=16, action=self.show_main)
        self.body.addWidget(row(back, label("Settings", 13, bold=True), None))
        for text, checked, action in (("Sounds", d["sound"], pet.set_sound),
                                      ("Start at login", autostart_enabled(), set_autostart)):
            self.body.addWidget(row(label(text), None, Switch(checked, action)))

        sizes = []
        for letter, name in (("S", "Tiny"), ("M", "Small"), ("L", "Medium")):
            chosen = d["size"] == name
            sizes.append(button(name, "#ffffff" if chosen else "#f8ecdf", "#33302e", 28, 24, 7,
                                text=letter, action=lambda n=name: self.choose_size(n)))
        self.body.addWidget(row(label("Size"), None, *sizes, spacing=2))
        who = button("Change your name", "#f8ecdf", "#33302e", 96, 24, 7,
                     text=d.get("name") or "Set name", action=self.then_close(pet.ask_name))
        self.body.addWidget(row(label("Your name"), None, who))
        place = d.get("place")
        city = button("Weather city", "#f8ecdf", "#33302e", 96, 24, 7,
                      text=place["name"] if place else "Set city", action=self.then_close(pet.ask_city))
        self.body.addWidget(row(label("Weather"), None, city))
        self.body.addWidget(row(label("Madrid match day"), None, Switch(bool(d.get("madrid")), pet.set_madrid)))
        if d.get("madrid") and pet.matches and pet.matches.upcoming():
            text = label("", 11, "#6b6560")
            text.setText("Next: " + match_text(pet.matches.upcoming()))
            text.setWordWrap(True)
            self.body.addWidget(text)
        test = button("Preview match day", "#f8ecdf", "#33302e", 96, 24, 7, text="Preview",
                      action=self.then_close(pet.preview_match))
        self.body.addWidget(row(label("Match day look"), None, test))
        self.body.addWidget(divider())
        add = button("Add reminder", "#f8ecdf", "#33302e", 28, 28, 8, "plus", size=14,
                     action=self.then_close(pet.add_reminder))
        self.body.addWidget(row(label("Reminders", bold=True), None, add))

        items = QWidget()
        stack = QVBoxLayout(items)
        stack.setContentsMargins(0, 0, 0, 0)
        stack.setSpacing(4)
        for r in d["reminders"]:
            name = label("")
            name.setText(name.fontMetrics().elidedText(r["text"], Qt.ElideRight, 92))
            name.setToolTip(r["text"])
            when = f"{r['every']} min" if "every" in r else r["at"]
            remove = button("Remove reminder", "transparent", "#6b6560", 26, 26, 8, "cross", size=11,
                            action=lambda item=r: self.remove(item))
            stack.addWidget(row(name, None, label(when, 11, "#6b6560"), remove))
        if len(d["reminders"]) > 5:   # long lists scroll
            area = QScrollArea()
            area.setWidgetResizable(True)
            area.setFrameShape(QFrame.NoFrame)
            area.setFixedHeight(5 * 30)
            area.setStyleSheet("background:transparent;")
            area.setWidget(items)
            items = area
        self.body.addWidget(items)
        self.adjustSize()

    def choose_size(self, name):
        self.pet.set_size(name)
        self.show_settings()

    def remove(self, item):
        self.pet.remove_reminder(item)
        self.show_settings()


def pet_icon():
    picture = QPixmap(BW, BH)
    picture.fill(Qt.transparent)
    painter = QPainter(picture)
    paint_pet(painter, "idle", 1, 50)
    painter.end()
    return picture


class MochiDialog(QDialog):
    """A popup in Mochi's own colours, with Mochi on it."""

    def __init__(self, title, message, yes="OK", no=None, field=None, face="idle"):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle(NAME)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(310)
        outer.addWidget(card)
        card.setStyleSheet("""
            #card { background: #fffaf4; border: 2px solid #f3cfa6; border-radius: 18px; }
            QLabel { color: #33302e; font-size: 13px; }
            QLabel#title { font-size: 16px; font-weight: bold; }
            QLineEdit { background: white; color: #33302e; border: 2px solid #f3cfa6; border-radius: 10px;
                        padding: 6px 9px; font-size: 13px; }
            QLineEdit:focus { border-color: #ff9a4d; }
            QPushButton { border: none; border-radius: 15px; min-height: 30px; padding: 0 18px;
                          font-size: 13px; font-weight: bold; background: #f4e9de; color: #5c5049; }
            QPushButton:hover { background: #ecdccb; }
            QPushButton#yes { background: #ff6f7d; color: white; }
            QPushButton#yes:hover { background: #f0566a; }
        """)
        body = QVBoxLayout(card)
        body.setContentsMargins(20, 14, 20, 18)
        body.setSpacing(9)

        picture = QPixmap(BW, BH)
        picture.fill(Qt.transparent)
        painter = QPainter(picture)
        paint_pet(painter, face, 1, 30)
        painter.end()
        for text, name in ((None, ""), (title, "title"), (message, "")):
            item = QLabel(text or "")
            item.setObjectName(name)
            item.setAlignment(Qt.AlignCenter)
            item.setWordWrap(True)
            if text is None:
                item.setPixmap(picture)
            body.addWidget(item)

        self.field = None
        if field is not None:
            self.field = QLineEdit()
            self.field.setPlaceholderText(field)
            body.addWidget(self.field)

        buttons = QHBoxLayout()
        buttons.addStretch()
        for text, name, action in ((no, "", self.reject), (yes, "yes", self.accept)):
            if text:
                b = QPushButton(text)
                b.setObjectName(name)
                b.setCursor(Qt.PointingHandCursor)
                b.setDefault(name == "yes")
                b.setAutoDefault(name == "yes")
                b.clicked.connect(action)
                buttons.addWidget(b)
        buttons.addStretch()
        body.addLayout(buttons)


def ask(title, message, yes="Yes", no="No", face="happy"):
    return MochiDialog(title, message, yes, no, face=face).exec() == QDialog.Accepted


def ask_text(title, message, hint=""):
    """Return (text, True), or ("", False) if cancelled."""
    box = MochiDialog(title, message, "OK", "Cancel", field=hint)
    box.field.setFocus()
    ok = box.exec() == QDialog.Accepted
    return (box.field.text() if ok else ""), ok


class Pet(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.updater = None      # only the downloaded .exe updates itself
        self.menu_card = None
        self.lines = []          # things not yet said this round
        self.love_lines = []
        self.weather = None      # started by main()
        self.matches = None      # started by main()
        self.voice, self.last_chant, self.preview_until = None, 0, 0
        self.data = load()
        self.apply_size()
        self.side = 1            # 1 = right edge, -1 = left edge
        self.path = []           # places still to walk to
        self.toy = Toy()
        self.toy_pos = [0.0, 0.0]
        self.next_talk = time.time() + random.uniform(*TALK_EVERY)
        self.next_chase = time.time() + CHASE_EVERY
        self.mood, self.facing, self.frame = "idle", 1, 0
        self.drawn_mood, self.mood_frame = None, 0
        self.last_activity = None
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
            t.setTimerType(Qt.PreciseTimer)
            t.timeout.connect(fn)
            t.start(timer_ms)

        QTimer.singleShot(1500, lambda: self.say(self.greeting()))

    # ---------- behaviour ----------
    def greeting(self):
        hour = datetime.now().hour
        part = "morning" if 5 <= hour < 12 else "afternoon" if 12 <= hour < 17 else "evening"
        self.noise("meow")
        name = self.data.get("name")
        return f"Good {part}, {name}! I love you." if name else f"Good {part}! {NAME} is here."

    def love_line(self):
        """A sweet line with your name in it, or None if Mochi doesn't know it."""
        name = self.data.get("name")
        if not name:
            return None
        if not self.love_lines:
            self.love_lines = random.sample(LOVE, len(LOVE))
        return self.love_lines.pop().format(name=name)

    def set_name(self, text):
        self.data["name"] = clean_name(text)
        self.data["asked_name"] = True
        self.love_lines = []
        self.save()
        if self.data["name"]:
            self.react(f"Nice to meet you, {self.data['name']}! I love you.")

    def ask_name(self):
        text, ok = ask_text("Hi, I'm Mochi!", "What should I call you?", "Your name")
        if ok:
            self.set_name(text)
        else:   # don't ask again; it can be set later in Settings
            self.data["asked_name"] = True
            self.save()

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

    def wearing(self):
        wear = outfit(datetime.now(), self.weather.now if self.weather else None)
        if time.time() < self.preview_until or (self.matches and self.matches.today()):
            wear.add("madrid")
        return wear

    def ask_city(self):
        name, ok = ask_text("Weather", "Which city are you in? Leave it empty to turn weather off.", "Kathmandu")
        if ok and self.weather:
            self.weather.set_city(name.strip())

    def next_line(self):
        """Something random to say, without repeating until all have been used."""
        if self.data.get("name") and random.random() < 0.35:
            return self.love_line()
        if random.random() < 0.15:
            return random.choice(time_lines(datetime.now().hour))
        topical = weather_lines(self.wearing())
        if topical and random.random() < 0.25:
            return random.choice(topical)
        if not self.lines:
            self.lines = SWEET + THOUGHTS + JOKES + FACTS
            random.shuffle(self.lines)
        return self.lines.pop()

    def tick(self):
        now = time.time()
        if now - self.last_tick > 120:   # laptop woke up from sleep
            name = self.data.get("name")
            self.say(f"Welcome back, {name}! I missed you." if name else "Welcome back! I missed you.")
            self.noise("meow")
        self.last_tick = now
        self.frame += 1
        quiet = self.data["focus"]

        cursor = QCursor.pos()
        dx = cursor.x() - (self.x() + W / 2)
        dy = cursor.y() - (self.y() + H / 2)
        dist = math.hypot(dx, dy) or 1
        self.look = (dx / dist, dy / dist)

        menu_open = self.menu_card is not None and self.menu_card.isVisible()
        if self.drag is None and not menu_open:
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
            elif not self.current and self.drag is None and near <= 75 and self.mood != "eat":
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
                self.say(self.next_line(), 7)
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
        if not kind and "madrid" in self.wearing():
            kind = "ball"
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
                 "fish": "Fishy! Nom nom.", "ball": "Goal! Hala Madrid!", "cookie": "Cookie! Crunch crunch."}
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
                self.mood = random.choices(["sleep", "study", "idle"], [3, 3, 1])[0]
                self.state_until = now + random.uniform(60, 180)
            return
        # drifted away from the sides? go back first
        near = min(abs(self.x_pos - self.edge_x(1)), abs(self.x_pos - self.edge_x(-1)))
        if near > 75:
            self.side = 1 if self.x_pos > self.area().center().x() - W / 2 else -1
            self.mood, self.path, self.state_until = "walk", [self.side_spot()], now + 40
            return
        moods = ["walk", "idle", "sleep", "groom", "yawn", "run", "activity"]
        mood = random.choices(moods, [18, 14, 12, 9, 6, 4, 37])[0]
        if previous == "yawn":
            mood = "sleep"
        if min(self.data["fullness"], self.data["happiness"]) < 25 and mood != "walk":
            mood = "sad"
        lasts = random.uniform(5, 12)
        if mood == "activity":   # never the same one twice in a row
            match_day = "madrid" in self.wearing()
            pool = MATCH_ACTS if match_day and random.random() < 0.75 else ACTIVITIES
            mood = random.choice([a for a in pool if a != self.last_activity])
            self.last_activity, lasts = mood, 2 * ACT_FRAMES * 0.033
            if mood in ("chant", "goal"):
                self.chant()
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
    def open_menu(self):
        if self.menu_card:
            self.menu_card.close()
            self.menu_card.deleteLater()
        self.menu_card = card = MenuCard(self)
        card.adjustSize()
        area = self.area()
        # open beside the pet, on the side that has room
        x = self.x() - card.width() if self.x() + W / 2 > area.center().x() else self.x() + W
        y = self.y() + H - card.height()
        card.move(max(area.left(), min(x, area.right() - card.width())),
                  max(area.top(), min(y, area.bottom() - card.height())))
        card.show()

    def contextMenuEvent(self, event):
        self.open_menu()

    def pat(self):
        self.data["happiness"] = min(100, self.data["happiness"] + 3)
        line = self.love_line() if random.random() < 0.4 else None
        self.react(line or "Purr~")
        self.noise("purr")

    def chant(self, force=False):
        """Sing out in a high little voice, using the computer's own text-to-speech."""
        if not self.data["sound"] or (self.data["focus"] and not force):
            return
        if not force and time.time() - self.last_chant < 150:
            return
        self.last_chant = time.time()
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            if self.voice is None:
                self.voice = QTextToSpeech(self)
                spanish = [l for l in self.voice.availableLocales() if l.language() == QLocale.Spanish]
                if spanish:
                    self.voice.setLocale(spanish[0])
                self.voice.setPitch(0.8)
                self.voice.setRate(0.1)
            english = self.voice.locale().language() != QLocale.Spanish
            self.voice.say("Ah la Madrid!" if english else "\u00a1Hala Madrid!")
        except Exception as e:
            log(f"Could not speak: {e!r}")
            self.noise("chirp")

    def preview_match(self):
        """Dress up and celebrate for two minutes, whatever the date."""
        self.preview_until = time.time() + 120
        self.path = []
        self.toy.hide()
        self.mood, self.state_until = "chant", time.time() + 2 * ACT_FRAMES * 0.033
        self.drawn_mood = None
        self.say("Hala Madrid!", 6)
        self.chant(force=True)

    def set_madrid(self, on):
        self.data["madrid"] = on
        self.save()
        if on and self.matches:
            self.matches.next_check = 0
            self.data.pop("match_told", None)
            match = self.matches.upcoming()
            if match:   # tell him straight away which game is next
                self.say(f"Next game: {match_text(match)}. I'll remind you!", 10)
            self.matches.poll()

    def set_sound(self, on):
        self.data["sound"] = on
        self.save()

    def feed(self):
        self.data["fullness"] = min(100, self.data["fullness"] + 25)
        self.mood, self.state_until = "eat", time.time() + 6
        self.drawn_mood = None   # feeding again starts a fresh bowl
        self.path = []
        self.toy.hide()
        name = self.data.get("name")
        self.say(f"Yum! Thank you, {name}!" if name else "Yum! Thank you!", 4)
        self.noise("chirp")
        self.save()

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
        text, ok = ask_text("New reminder", "What should I remind you about?", "Drink water")
        text = text.strip()
        if not ok or not text:
            return
        when, ok = ask_text("When?", "A time like 21:30 for daily, or minutes like 30 to repeat.", "21:30 or 30")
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
        if mood != self.drawn_mood:
            self.drawn_mood, self.mood_frame = mood, self.frame
        settle = math.sin(min(1.0, (self.frame - self.mood_frame) / 9) * math.pi) * 0.06
        p.translate(BW / 2, 122)   # squash around the feet
        p.scale(1 + settle * 0.6, 1 - settle)
        p.translate(-BW / 2, -122)
        acting = mood == "eat" or mood in ALL_ACTS
        frame = self.frame - self.mood_frame if acting else self.frame
        paint_pet(p, mood, self.facing, frame, self.look, self.wearing())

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
                self.pat()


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


def download(url, digest, target, progress=None, attempts=3):
    """Save the new app in pieces, trying again if the connection drops.
    It is refused unless it matches GitHub's fingerprint."""
    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mochi"})
            check, got = hashlib.sha256(), 0
            with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as file:
                total = int(getattr(response, "headers", {}).get("Content-Length") or 0)
                while True:
                    piece = response.read(256 * 1024)
                    if not piece:
                        break
                    file.write(piece)
                    check.update(piece)
                    got += len(piece)
                    if progress and total:
                        progress(got * 100 // total)
            if not digest or check.hexdigest() != digest:
                raise ValueError("The download is incomplete or does not match")
            return
        except Exception as e:
            log(f"Download attempt {attempt} failed: {e!r}")
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            if attempt == attempts:
                raise
            time.sleep(2)


def why(error):
    """A short, plain reason for a failed update."""
    text = str(getattr(error, "reason", error))
    if "CERTIFICATE" in text.upper():
        return "Windows could not verify the secure connection."
    if isinstance(error, PermissionError):
        return "Windows would not let me change the file. Antivirus or folder protection may be blocking it."
    if isinstance(error, FileNotFoundError):
        return "The new file disappeared. Antivirus may have removed it."
    if "does not match" in text:
        return "The download kept arriving incomplete."
    if isinstance(error, OSError):
        return "I could not reach GitHub. Check your internet."
    return text[:120]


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
        self.percent = self.shown = 0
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
            if self.busy and self.percent >= self.shown + 10:
                self.shown = self.percent
                self.pet.say(f"Downloading my new version... {self.percent}%", 60)
            return
        (kind, value, error), self.result = self.result, None
        self.busy = False
        if error:
            log(f"Update {kind} failed: {error}")
            if kind == "install" or self.asked:
                self.pet.say("The update didn't work.", 4)
                if ask("Update didn't work", why(error), "Download it", "Close", face="sad"):
                    QDesktopServices.openUrl(QUrl(f"https://github.com/{REPO}/releases/latest/download/Mochi.exe"))
        elif kind == "check":
            tag, url, digest = value
            if version_tuple(tag) <= version_tuple(VERSION):
                if self.asked:
                    self.pet.say("I'm up to date!")
                return
            if ask("A new Mochi is here!", f"Version {tag} is ready. Update now?", "Update", "Later"):
                self.pet.say("Downloading my new version...", 60)
                self.percent = self.shown = 0
                current = Path(sys.executable)
                new = current.with_name(current.stem + ".new.exe")

                def install():
                    download(url, digest, new, lambda n: setattr(self, "percent", n))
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
        picture = QPixmap(BW, BH)
        for code, temp in ((0, 35), (61, 20), (73, -2)):   # draw every outfit once
            pet.weather = type("Sky", (), {"now": {"temp": temp, "code": code, "day": True}})()
            pet.grab()
        pet.weather = None
        for name in (*MOVING_FESTIVALS, "flowers", "leaf"):   # and every festival and season
            painter = QPainter(picture)
            paint_pet(painter, "idle", 1, 30, wear={name})
            painter.end()
        from PySide6.QtTextToSpeech import QTextToSpeech   # must be packed into the app
        if not QTextToSpeech.availableEngines():
            print("No speech engine found")
        for name in ("idle", "walk", "run", "sleep", *ALL_ACTS, "eat"):   # the match shirt
            painter = QPainter(picture)
            paint_pet(painter, name, 1, 40, wear={"madrid"})
            painter.end()
        for name in (*ACTIVITIES, "eat"):   # and every activity
            for frame in (0, 40, 90, 140):
                painter = QPainter(picture)
                paint_pet(painter, name, -1, frame, wear={"christmas"})
                painter.end()
        box = MochiDialog("Title", "Message", "Yes", "No", field="hint", face="sad")
        box.show()
        app.processEvents()
        box.close()
        pet.open_menu()
        app.processEvents()
        pet.menu_card.show_settings()
        app.processEvents()
        if line_icon("fish", "#000000", 16).isNull():
            raise RuntimeError("menu icons are missing")
        pet.menu_card.close()
        return 0
    except Exception as e:
        print("Self-test failed:", e, file=sys.stderr)
        return 1


def main():
    if "--self-test" in sys.argv:
        sys.exit(self_test())
    if "--next-match" in sys.argv:   # check what the fixtures source returns
        try:
            matches, source = fetch_matches(), "live from ESPN"
        except Exception as e:
            matches, source = BACKUP_MATCHES, f"built-in backup, live list failed: {e!r}"
        found = next_match(matches, datetime.now().astimezone())
        print(f"{match_text(found) if found else 'No match found'}  ({source})")
        sys.exit(0)
    if "--test-update" in sys.argv:
        sys.exit(test_update())
    if "--install" in sys.argv or "--uninstall" in sys.argv:
        sys.exit(autostart_command("--install" in sys.argv))
    sys.excepthook = log_crash
    log(f"Starting from {sys.executable}")
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(QIcon(pet_icon()))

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
        set_autostart(ask("Hello!", f"Should {NAME} start when you log in?", "Yes, please", "Not now"))
        pet.data["asked_autostart"] = True
        pet.save()

    if getattr(sys, "frozen", False) and VERSION != "dev":
        remove_old_version()
        pet.updater = Updater(pet)
        QTimer.singleShot(10_000, pet.updater.check)
        daily = QTimer(pet)
        daily.timeout.connect(lambda: pet.updater.check())
        daily.start(24 * 60 * 60 * 1000)

    pet.weather = Weather(pet)
    pet.matches = Matches(pet)
    if not pet.data.get("asked_name"):
        QTimer.singleShot(3000, pet.ask_name)
    tray = QSystemTrayIcon(QIcon(pet_icon()))
    tray.setToolTip(NAME)
    # Ubuntu's tray can only show a plain list, so it just opens the card
    menu = QMenu()
    menu.addAction("Open menu").triggered.connect(lambda _=False: pet.open_menu())
    menu.addAction("Quit").triggered.connect(QApplication.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: pet.open_menu() if reason == QSystemTrayIcon.Trigger else None)
    tray.show()
    log("Mochi is on screen.")

    app.exec()
    pet.save()


if __name__ == "__main__":
    main()
