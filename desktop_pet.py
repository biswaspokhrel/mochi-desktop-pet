"""Mochi, a desktop pet that roams your screen, naps, meows and reminds you of things.

    python desktop_pet.py              run it
    python desktop_pet.py --install    start automatically when you log in
    python desktop_pet.py --uninstall  stop starting automatically

Needs: pip install PySide6
"""
import array
import base64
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Wayland does not let apps move their own windows, so use XWayland on Linux.
if sys.platform.startswith("linux") and os.environ.get("WAYLAND_DISPLAY"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from PySide6.QtCore import QByteArray, QLockFile, QPointF, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFontMetrics, QLinearGradient, QCursor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QSlider, QAbstractButton, QApplication, QDialog, QFrame,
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
    "volume": 50,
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


# Real cat recordings (CC0, from freesound.org) and a spoken cheer, 22050 Hz mono; see README.
RECORDINGS = {
    "meow": (
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAEA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA////////AAAAAAAAAQABAAEAAQABAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAEAAgADAAIAAQAAAP////////7//f/9////AAABAAIAAwADAAIAAQAAAAAAAAD///7//f/+////AAAAAAIAAwADAAIAAgAAAP7/"
        "/P/9//7//v///wAAAQABAAEAAAAAAAAAAAAAAAAA//////7//v/9//7///8AAAIABAAGAAcABgAFAAMAAAD+//3//f/9//z//P/8//7/////////"
        "AAACAAQABAACAAAA///9//z//P///wEAAwAFAAcACAAIAAcABQABAP3/+P/1//X/9f/1//b/+v8AAAMABgAIAAoACwAKAAgABQADAAIAAAD/////"
        "AAACAAQABAAEAAIAAAD9//f/8//w/+//8f/z//f/+/8AAAUACgAOABEAFAAWABUAEgAPAAsABQD///b/8P/t/+v/5//i/9//3v/h/+f/7f/z//f/"
        "+//9/wAACAAcADYATABaAF8AXgBUADwAGQDw/8f/of+A/2r/Zv93/5f/t//S//H/IQBfAJMAqACdAIcAdwBnAEoAHQDy/9j/0P/O/8r/xv/F/8P/"
        "uP+k/5H/i/+Q/5v/rv/a/yQAdgCvAMIAvgC3AKkAggA+APf/yP+2/7D/p/+c/5v/of+d/4n/cf9s/37/mP+v/9H/FgB5AM4A8QDnANIAxACsAG8A"
        "FADB/5f/k/+b/6D/q//D/9z/3P+6/4v/bP9m/2v/cf+O/+T/aQDmACYBKAEWAQUB4wCRABwAtf+A/3f/ef92/3j/kP+0/8T/rv+H/3T/fv+M/47/"
        "mv/h/2QA5wAqASEB+wDfAMAAdgADAJ7/ef+S/73/1v/f/+n/8//h/6T/T/8M//b+Av8b/0b/pf9JAAYBigGvAY8BVQEIAZAA7P9N//f+/v4+/4v/"
        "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"
        "Vf86/1X/gv/D/zEAzABXAZcBhwFUAR0BzQBQAL7/S/8K/+b+0f7d/hv/cf+q/6D/WP/+/sT+xf4Q/6j/YQD1ADkBOQEhAQsB8wDDAG8A//+C/xD/"
        "wv6o/s/+SP8JANYAZwGxAc8BzAGjAVgB8gB2AOL/Nv+Q/iD+A/43/qP+Hf+B/7n/w/+3/7n/2f8PAGAAvwD8AO0AmwBBAB0ALQA4ABcAzv9w/yD/"
        "CP8y/4X/8f92AAYBfwG+Aa4BXAH4AJ8ASADr/5b/Uf8P/8r+pP7D/in/sv8kAEkAEwCu/1j/MP85/3H/w/8PAEUAXgBhAGgAfwCTAIsAXgARALT/"
        "Xf8u/zv/e//e/18A6gBXAY0BigFgASYB7ACxAGwAGAC//3H/MP/s/q3+qP7v/lH/k/+b/3j/R/8i/yj/c//y/2wAtADJAL4AoQBzADsA///H/5T/"
        "Y/85/yn/Rf+M/+//aQD5AIEB0gHPAY4BPgH9AMQAgQA2AOb/if8q/+L+vv7C/uz+NP+J/8r/1v+w/3r/U/9I/2D/mf/t/0YAhACZAJUAgwBjADwA"
        "HAADANz/mP9S/zb/WP+o/xEAiwAJAWsBkwF/AUQB/wC/AIAAPAD4/7v/hP9J/xr/EP8s/1X/cv9+/4f/nv+u/6T/kv+P/6H/wv/s/w8AKAA+AEwA"
        "RAA1ADUAQgA/ABgA0/+I/07/PP9s/+T/eQD2AD8BYAFlAU8BFwG+AFcA+P+p/2z/Qf8y/0j/fP+0/+T/AAD9/+P/yf+2/6b/l/+W/6D/o/+V/4z/"
        "nP/D/+//EAAoAD4AVABcAEgAIAD2/9j/0f/l/w0APgBnAI0AtwDcAOkA1gCtAHYAOgD8/77/i/9y/3v/nv/D/93/7f/x/+P/zv/D/77/s/+i/5L/"
        "kf+g/7X/yP/m/w0AKQAnAAsA7P/f/+r//P8JABAAEwAcADQAUwBuAIEAjACKAHoAXQAzAAkA5f/C/6v/rf/K//T/GQAuADIAJQAGAOb/3f/l/+n/"
        "4//a/8//xf+9/7z/zv/t/wIA///r/97/5P/t/+v/6P/4/xgANQA7ADUAOQBJAEcAIwD7/+v/8v/9/wUAAwD2/+3/9P8JACYAPAA1ABEA6//c/+H/"
        "5P/f/97/4f/g/9j/zv/M/93//f8YAB8ABwDe/8n/3P8FACoANQApACYANABFAEoAQwA7ADYAIAD7/9n/xf/G/93/+/8RAA8A9f/W/8//4f/w//X/"
        "/v8RACkANAAjAPr/0f/A/8r/6f8JAA4A9//i/+3/EAAsAC4AHwANAAAA+v/5//z/BgALAPr/5//u/wIABQD7////FQAkABUA9P/V/8//3f/p/+v/"
        "9P8BAP3/5P/c//r/JAA3ADEAKAAjAB0AEQAGAAIAAwAAAO3/zv+9/9L/AgArADcANQAyACYADQD//wkAIAAiAAcA6f/e/+b/5//Y/8j/yv/X/93/"
        "3f/m//n/CwAbAC4APQA0ABMA9f/r//P//P/8//j/8P/l/9z/4v///ygAPgAwABkAEAAOAAoACwAZACEACwDm/9X/2v/d/9v/3//v/woAIQAgAAsA"
        "9f/o/+L/4//t/wMAGwAiABIA+//v//L/+/8FAAwABADv/+L/7/8KACEALQAsACYAIQAVAPv/3v/W/+j/AgATABIABAD1/+r/6f/z/wAABgAEAAUA"
        "EwAiABsAAADq/+n/8v/z/+b/2f/g//X/CQALAPr/6v/r//n/BwARABoAIgAkABgABQDz/+P/3f/n////GQAvADYAIQD4/9n/2//0/xAAJgApABYA"
        "/P/p/9//2//f/+z/AgAVABkADgD8/+f/1P/N/9j/8f8GABIAGgAkACoAIwASAAUABAANAA4AAwD6//3/BwAUABkAEgAHAP3/+P/8/wgADgAAAOj/"
        "3f/j/+X/2f/P/97//v8PAAMA7v/m//D///8HAAYAAQABAAkAFgAfAB0AEAABAAAADwAeAB4ADgD///z/AAADAAoAEgAWABQADQADAPT/4v/W/9X/"
        "3v/n/+v/7v/1/wAACAAKAAgACQAKAAQA+f/z//f/AAAKAAkA/f/z//r/CgAVABIACwALABAAEwASAA0ACQAJAAgAAAD1//L/9//6//f/8P/u//D/"
        "9P/4//n/9v/w//H/+v8DAAgACAAFAAAA9//x/+7/7v/z/wAAEwAhACEAGQASABIAEwAOAAAA9//6/wYADAADAPj/+P8GABYAHgAbAA8A///u/+T/"
        "4f/h/9//4P/p//n/BAABAPf/8P/1//7/AAD8//z/AQAIAAsACgAGAAUACQANABAAFAAaAB0AFgAHAP3//v8CAP7/7//p//X/CQASAA0ABgAAAPn/"
        "7//k/9//4//v//z/AwAEAP//8//o/+v/9/8AAAAA+v/0//b//v8GAA0AEQATABkAIgAlACEAGQAVABQAEgANAAcAAgD7//H/6//u//r/AgACAPv/"
        "9//7/wAAAQD7//H/6v/s//L/9P/v/+v/7//6/wAA+f/w//D/+v8FAAwADAAIAAUABgAJAAsACwAJAAsAEgAUAA0AAwABAAgADgAJAP7/+P/9/wcA"
        "DQAIAP//+P/2//b/+P///wYABAD6/+//7//6/wQABgD///f/9P/2//r//v/+//7/AAAAAPz/9//1//v/CQAZACAAGQAKAP3/+P/5//3/AAAGAAcA"
        "AQD6//f/+v///wAAAAABAAAA/f/7//n/+f/8//7//P/6//z/AgAJAAsABQD5//H/8v/6/wEABwAMABAADwAIAAMAAQAAAAAA/f/7//z/AAACAAAA"
        "AAACAAkADAALAAYAAgD///z/9//x//D/9P/5//3///8BAAMABgAIAAcAAQD9//7////8//f/9P/1//v/AQAGAAcACQAKAAoACQAHAAQAAQAAAAAA"
        "/P/5//v/AAACAAIAAgACAAEAAAAAAP//AAACAAQAAQD5//L/8//5//z///8AAAEABQAIAAcAAwAAAP7/AAAAAP7/+//8////AwAFAAMAAAAAAAMA"
        "BAAAAP//AgAIAAsABgD///r/+v/5//n//P8AAAIAAQD///z/+v/5//r//P/+////AAAAAAAAAAAAAAEABgAKAAcAAQAAAAQABQACAP//AAADAAYA"
        "BQABAP////////3/+P/2//z/AwAIAAgACQALAAkABAD///3//f/7//f/8v/v//D/8v/1//r/AAAFAAYAAwACAAYACgAIAAEA//8AAAAAAAD//wIA"
        "BgAGAAMAAwAHAAkACAAHAAUAAgAAAP3///8AAP///P/8/wAAAQAAAP3//P/8//v/+//9//7//v8AAAUABgABAPv/9//2//j/+//+/wAAAAACAAYA"
        "BgADAAEACAARABEACQACAAIAAAD5//L/8v/5//7//P/5//3/BAAFAAEA/v/8//z//P/8//3//v///wAAAgAAAP///v///wEAAQACAAMABQADAAAA"
        "AAADAAcACAADAAAA/v8AAAMAAwACAAAAAAAAAAAAAAAAAAIAAQAAAP7//v////7//P/7////AQACAAIAAgABAAAA//8AAAAA/v/7//z/AAAEAAYA"
        "BAACAAMAAwACAAIAAQD///3///8CAAQABAADAAAA/P/6//v//f/9//z/+v/7//7/AAACAAMABAACAAAA/P/6//v//f/9//3//v///wAAAAAAAAAA"
        "AAD+////AQAEAAMAAQAAAAAABAAGAAQAAAD+////AQACAAIAAwAEAAQAAgACAAIAAQD///3//f/+//3//P/8/wAABAAFAAEA/P/3//j//f8CAAUA"
        "BgAEAAMAAgADAAIAAAD+//n/9f/2//7/CAAOAAwACAACAP3/+v/8/wAABAADAAAA/v/7//v//f8AAAIAAgAAAP3//f///wIAAwACAAEAAQACAAIA"
        "AQAAAAAA/v/+/wAAAAABAAIAAgABAP//+//6//3/AQAEAAQAAQD///7///8AAAAA/v/7//v//P/9//v/+v/9/wQABAD9//n//v8EAAUABAAEAAUA"
        "AgD+//3///8AAAEAAgADAAQAAwADAAMABQAFAAMAAAD9//7/AgAFAAMA///9//7/AAABAAEAAAAAAP7///8AAAAAAAAAAAAAAAD//////v/+////"
        "AAD///3//P/8////AgAEAAQAAwACAAEA///8//r//f8AAAMAAgAAAP//AAAAAAAAAAABAAIAAQAAAP7//v8AAAIABAAEAAEAAAD+//7/AAACAAQA"
        "AgD///3//v8AAAIAAwACAAEAAAD+//7/AAABAAMAAwACAAEAAAD+//3//v8AAAAAAAD+//z//f8AAAEAAwADAAIAAAD///7/AAAAAAAA///9//7/"
        "//8AAAAAAgACAAIAAAAAAP//AAAAAAEAAQAAAAAAAAABAAIAAgABAAAA//////////8AAAEAAAAAAAAAAAAAAAAA///+//7/////////////////"
        "AAAAAAEAAQABAAEAAQAAAAAA//8AAAAAAQACAAEAAAAAAAAAAAABAAIAAgABAAAA///+////AAAAAAEAAQABAAAAAAD//wAAAAABAAAAAAD/////"
        "/////wAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAEAAQAAAAAAAAD///////8AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD/////AAAAAAAAAAAAAAAA"
        "AAAAAAAAAAABAAEAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA//////////8AAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAD//wAAAAAAAAAAAAABAAEAAAAAAAAAAAAAAAAAAAAAAAAAAQABAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
    ),
    "mew": (
        "AAABAAEAAgAIABEAEwAQAAsA+v/c/8b/w//R/+z/BgALAAEAAAD5/+H/zf/R/9n/2v/j/+z/7P8JAF0ApwCdAFcAIwAYABoAKgBeAI4AjgBxAEAA"
        "zv8v/9j++v5U/63/AABCAFwAQQDp/2b/Dv8i/4H/1f/3//b/9/8mAJkADQEZAbMATAA6AF8AlADtAEwBVQH9AG0Alf+M/vj9N/7f/pD/TQDhANQA"
        "JwBB/2P+7f1H/jn///9UAH8AhABUAEoAlADJAKkAhQCfANcAHQF+AcsBtgEhAS8AEv8E/nj9yv3C/tf/xABdATUBKADB/qL9KP2c/ev+RwDzAP0A"
        "uAA7ANH/8P+LABEBOgFLAZAB4wH6AesBywE4ARkA/v4t/o39cf07/oj/pAA3AQAB7P90/kv94fxr/cv+VgA+ATcBnwDz/3H/Yv8fAF8BKgIpAgYC"
        "FgLeAWgBNwHyAA4ALv/j/n7+uf2p/b7+8/97AHIA3v+m/nD9K/3v/ST/eACmAf4BRwFIAIn/Bf9o/yoB3AL7AmECQwLzAQQBmwDeAIUAo/9D/9n+"
        "r/0U/fr9GP96/6j/lv+n/o79ZP3k/Yj+tf8/AdkBFQH2/xH/Wv6j/p4A4gKhA1MDKgOzAoUB7ACGAeABJAFIAIT/Lf4S/XH9ev7l/iX/qf95/1H+"
        "cf14/fr9Dv/BAMMB+QBl/37+U/7T/pUA2gLGA14DIQP2AgQCNwGQAe0BQwFQAGz/2v0j/M/7yvzi/dj+uf/b/wb/+/1X/Xb9uv69AAICkAEgAPj+"
        "dv6x/kYA6gKgBIUECgTgAwsD+wElAqcCvwEcAP7+sP0C/ID7bPxd/Qf+/f6y/0z/CP7E/Hn8z/0NAGkBAwGQ/yn+iP0Y/goAvAJ5BJMEfgTkBG8E"
        "OgMDA1gDfwIJAfD/IP6Z+3/6U/uh/Az+tf96AKD/5v1C/K/7H/2u/wgBlgCb/93+if4l/woBXwORBGcEgAQwBZ0E9AKWAikDlQJUARoAef0A+sn4"
        "PPpR/IL+iADWAF//s/09/EX7NvzI/nsAbgD+/67/Pf+d/6EBvQMYBMYDvgTaBQ0F4QNxBOcEdQOoAdD/RPzH+Kb4xfqg/Lz+5ADHALb+5fw6+875"
        "8/pc/okAkABpAGgAwv/Q/+YBxgMnA3kCcQRdBoQFsASuBUcFuwIqAaT/LPv59pj3yvr4/Bj/PgHHAFz+xPx++/z5/foG/xICFgJcAUcBuQB1AIQC"
        "pgRSA6cBGATVBoUFYQQ1BvYFWwI5AI3+LfmO9JL2Uvum/X//wgHrAFn9zfpZ+Ub4OvpT/7kCMQLdAMUArgAlAfMDMQZDBHgCsAWeCIcGUgWzB80G"
        "FwI+ABr/Gvn/82j2Qfs5/fX+9QCR/8j7Yvlc+F/4dvu/AL0DxQK1AP3/JQAVAawDnAXyA20CkQWXCMEGewXMBwUH+AFI/379WPep8hT20vv1/X3/"
        "VwHD/8j7V/l6+N74JPz3AGgDqQJJAcoA2wAGApwEwAXWA2kDDAciCf0GVwYyCFIGLwFK/nn7mfW48sL2sfvG/ar/3wDH/kz78/ik96D4/PykATID"
        "KQLTADAAdABfAnoFhAamBNcEmQjeCWQHIQd3CHoFNwBq/Sb6wPQj82f3AfxT/hcAagDL/VH6/vcr9zT5IP48ArICBwH8/zUAbwEUBPgGxAZVBFQF"
        "Pwl2CdoGKwevB8cDXv/6/HH4+fIv8zT4Q/zs/lcBKgEI/tH6Tfjm9nP5W//4As0Bdv8I/+j/5gHoBdIIgQYiA0UF9gg8CHQH0QkiCeED5/97/Nv1"
        "J/Gz8w75k/yc/7kBEgAx/EP5M/fC9n76XADNAtsAuf77/skA+wNhCNQJHAZjA+EF9wfoBvkHigpuCD0Dav8/+rry2++79ED7Kv/uARkDRQBM+7P3"
        "5vVv9vf6rwANAmv/Ef5n/3EBAwV3CRQJQwTiAzYIqgiPBoUIGQpjBrMCHQD8+NXwbPBf9u37u/9gAiQCo/4p+q32N/UE9x/8VwGMAgAAlf7FAFkE"
        "BQjWCu8IjgPXAvAGLAiVBxAKzwpABuUBVP7X9pzvHfAv9uj7IQDOAjMC+f03+L7zwfIt9tv81wLaA6YArf5oANEDwQd1CgkIKQPOA08IIAmsCDAL"
        "JQsDBpUBvv1m9mfw7/Gw96H8mADsAi0B2ftM9ifzdPPf91//LwXHBFoAHv6k/8EC+QYCCqoHcwN/BLgHgAdICFQMSQy/BqUBH/yX80fuGfF196n8"
        "9ABmAysBEfsb9Q3yEPMg+ekB3Aa9BB8AV/5c/zsC7gZ+CawGPAQ4B9UJaAj3CEIMjQtSB48DLP2p8/LuDPJY99/7pgBgA38Amvkv89zvfvE/+fAC"
        "7walA7f+i/x6/ZEBLgfdCH4FbgS7CFsLwQklCoEMlwoqBosDff5H9RzwkvLw9g77qgBCBIQB4vrn9GrxUvL5+HUBZQWbA8T/3fyp/EUA3wU4CbUI"
        "dwduCKIJvAiFCHIK+wn4BYYCiv7u9gzxB/Ke9c/4Uv6bAyEC8/ou9FvwtfAr94YA8wXaBfUCGf8D/aP/PQWgCdQKuQkiCQkKqQlVCHoJYwoVB1MD"
        "2ACh+rnyH/F99Hz3A/zkAQMCQPsW9OTvqu9+9ZT+lQT6Bd8DE///+0L+2wIZBwYL9AvmCeAJuwqaCPoHoApsCUEEAAGh/LH0/vC582z2sPnU/9AB"
        "AfwF9VDxHvEh9oD+pgT6BqIFWgD4+1L9bgGdBQQL7A1nC3IJEArnB5oFJghSCRcFlQHO/tn38fGU8g/1nvdH/TwBk/1i9ovxsvA/9Wn9ngMEBiwF"
        "jQD8++H86wBWBAIJmQ0vDXcK3gk1CEMFmAbmCb4IPAXPARL7lPP28SD0JvY++sX+qf13+Av1V/Rs9u/7nQF9BKkEOQHU+/D6Qv8lA/gGyQyGDiQK"
        "XQchB60EdwRnCaMKoQX6AeL+hPdd8YvxJfRg95r8hv9L/Bv36vR/9g374v9TAkADqQIn/9P8sP8fA90E4gkSD3wMUgcTB74G1gQrCIMM8wjGAgQA"
        "3/qS8mzvIfKT9dr5BP4T/Sb4MfX49W/5Zv4LAgADKQI4/zT85/1SAm0EcgcjDakNSAhRBo8HIQauBpALbgsJBf8Am/2i9djvkPFq9Rf55f1q/4D7"
        "LPdT9Uj23fqX/yYBBwKZAVD9TPt7/+gC2AQ4C7MPAQt2Bh0I6AcZBq4J3AsCBtUA5/8B+2TzyvGK9LD28vko/aT7wPdB9tD2I/lD/QwAGwFHAu0A"
        "b/0P/n8BDAPRBzAQYBBJCfMHuglEBtkE+gghCJQC8QFtAXr5F/IT8g705vWJ+i3+XPz8+Mv3Vfeh96r5PfzT//EDagNL/vz7AP71ARIK6hEzD2IH"
        "PAddCqoIYge6B0gDNP/LArUFLwC4+Bn1zvPW9Gj45Ppf+kP5jfnU+ff32fWX9+v89AHYA0oBzfzo/MID+wsPECoOWgj6BI8H5ArHCXkGCQS3AtsD"
        "MQYlA+f5NfMp8470JfXr9hD4FvjL+iH9Bfle9AX38/zLAXEF6gJR+6r7fgXEDPAOsA5KCQEEqwfrDCQKRAX/A60DJgVLCIkFVfzx9Wv03PLW8eXy"
        "6/P09oj9pP9h+Xz0s/aw+vj+3gPdAbD5UfpuBU8MMA0FD0wMlQQiBVoLjghWAjgE+gYsBZcFOAZMAIX5aPcH9frwUPAk9GP68wAHA/P9Fffe9GT3"
        "IvzIAP0ATPxs+8oCAAopDJwNogw1BhADzQbwBv8CWwU7CisIewSOBF0Cxfym+YP3FvLu7dbwNvjI/pMCkwFr+hTzkvOm+YL9gf7k/r/91v6aBnkN"
        "pgzaCq4KIAbjAVQF1AgRB6gHcgo+B6EBPAHTAQz+SPmu9fPw2e0w8oT7vwFjAkn/0vjF8q7zX/l2/CX9a/60/04DPQrADT0MbgvZCKkBQ/8HBMcF"
        "GwarDF8QMAnzAWwA/PtH9bL1gvlr96z0ZPm1/rn9DP0G/vH3UPAF9H77uvvc/BQCnAEkAHkHxA1DC9AIWwdqASr/UwVSCSMJ2gvBDNcGOgIhAfv7"
        "tvV89jb6e/oI+vP6m/oV+mP8mP0u+GTxB/K69nL5r/6TBncHdwP/BEQI9QaxBlYHrwJRAGAHzwxqCvIIeQgVA4r//gF/AHD56Pc6/Pj8M/rp+JH3"
        "xPWS+HX+3/1T9qTymfUr+fH+IAhsCioEQAIpBhkHDgdACHwEGwDXBG8LJgrGBhQFGAHw/lUC7wKK/ZX6jPy5/Rf80vij9BfzB/j8/3gBh/m98bPx"
        "IPaj/U0IwAuyA8f+iQPhBm4GIgcFBB3+VwFUCpsLGghaB5YFCgPnBL0Fp/9i+ar5kf2I/wT9mvf483j1hfsHABb7vfAl7kb1xf+bCpQNXAKg9yj8"
        "RwYnCsAJOgVa/nwABQsUDkkHSwIAAvMD6Qi3CwwFtvmY9G34sv4+/035DPRG9CX5Nf+4/kb17e7V87z9AQf3Cl8DDvlW+1wFkAo+C1wIdAFaANcI"
        "Ng0yB5sB9QFMBEEI5QvDB1n8n/Ro96j+cf+6+FjzPfNx9gj9HAGZ+UXvyPCX+QABlAYCBev7h/oQBbkM6gtZCNgCYv8WBZEMuApABdQEkAZaCGkL"
        "DArv/1b1v/QS/Ov/sPsl9iv06fQT+mwA0fs57zDtqfby/rMEvgaZ/8n5ywGUDOcMxgfSAjH/nwILC4AMrwaGA+UEzAeOC9QLHwSF+Uf1Y/n8/ob+"
        "2Phc9ODziPdr/Sr9y/O77aryJ/uGAk0HfAML/Lb+RwhDDCgL9QelAfr/+wfGDcAJrQQdBAUFQAfdCasGxPzH9Pz1ffyu/uf6zfZI9FH0BPp+/qf3"
        "fu6o8Hj4bf6gBJkFdf6q/e8HnQ5aDSIKsgMw/rsDbw1WDfIGBQSuBF8HXgv0CjYCVfdq9HL6Bv+K+7D1HfOq85H4kP5O+37xNO+h9JT6jgHDBAT/"
        "pvyhBVYNQA0JCysFn/18AO4KrA1+CHQE/AJuBLwJeAxiBof7WfVK+CH+ff2s9xf0CfRQ98L9g/7C9Ebtv/Du97T+SAQEA5H/6QSGDUYPvQxRB0D/"
        "5f4ECMUMAwlvBHwBRwHhBlUNvgs8AvH4gfbb+R/8p/kg9Tryt/Pi+VL+bPlA7wXs3PLs/KEEugbeA+YDlgkxDbYL3whRBAMAAgMaCs8KiwX1AakB"
        "dANLCNwMkgkG/6r3Wvhr+1H8VPrb9KLwlPSm/EP++PYx7kftiva8Ab8F4gNZA3cGcQpDDEYKPQVEAED/QAPYBzMIewWsA/YDSgZ/CvULKgVw+734"
        "IPsQ/Ib8Dfte9Nfw7vai/MX5EPMk74vyEf0hBZcEgAIDBfYIAQuQCvkG9gFu/wABdgRVBtAF1gQ8BOMDwwUcCtEKmgRs/iL8Gvk+9776SPvS9Pry"
        "Yfjl+fn1sPK18c31MP8TBR8E8QO5B7gK8wnLBosDOgE6APoBfQWMBlAFnAVhBvoFFwjbC9wJ9gJe/sT6HvaX9hP7zPmD9Ej0/fYH98v1lvOe8YD2"
        "OACDBPwD4wUpCfsJAgnmBmYDBQD6/lcB1gQlBoUGmgfFBjkFpQdkCkAHHgJG/177DfgG+5X+Ufql8+jyhvWH9iH1mPHO8Fz4pwLxBsAGAgdMCIAJ"
        "zQgSBeYABP+k/4gCZAX1BcwGvAj9B1cGAAi5CNsEmgEmAGz7jfZk+Nr7UvgH8rLxRPU59lr0mvJp81b57AIUCSMIeQXUBqYJkAiIBPwBzgAIAFwC"
        "jgYHCBQIGQnFCGgHrge8BzUFVgEH/Zf4wfZm+S78ufiL8dDvgPSm9/H1dvPA9Lf73QSSCI0FQAMXBscJGgkLBc8BzABIAUAD4QWZB7kIvAk7Cf8G"
        "0gSTA+wCDAJp/8L6+PY697j53PhH9EHyh/S49Vv0K/TE9mD82ANHB6IEFASfCY8MmAfcAccADgF6AaAEzAesB3sIogtaCnMEwAEdA6gDqQIIAF36"
        "0fWs9zr7bvgg8vjwcfS+9U/06PMJ9ub7TARnCLIFbASyCUUNIQgWAZj/aAARAY8EQQggCAAJxwy3C1oFcALsA1IEWAN8AZD8fvfS90X6IfdT8DXu"
        "HfEF88DyVfM59wD/kQYECK8EAAQLCDUKUwZ8AXQAFgFXAtIFWggWCCgKzQ1VC/oEHgOBBBcEiQIAAPH6IPcW+ev7lveC74/trvGD9EH0LvRd953+"
        "IgY0CCQF0gN+BwAKUQZ+AWEAcgBkATsF4wewB0EK7A2wCpUDlQEPBJcF8AShAcX7v/c/+QH8yvjc8P3sI/Ds8xP0kPNn9iP90wSECN4GJQVGBxMJ"
        "XwYCA1wC7AHUAa0EawexB2IJhQvzB8oBWwEHBeIFOgN7/8P7S/rF/HP+qPjI7inriu9A9PP0VvRn9zr/iQaDCHEGWARgBWAIKgjGBPUCbgLOAdYD"
        "9wYCB+4GjAibBtwBrwGDBZ0GFgTHADX9svrQ+//8m/fQ7lrsCvFp9ev13fRm9qf8fAS9CAYIpwUiBooILAfrAoIBtAHAABMCTgUFBiQHuwr2CSwE"
        "WAKiBaoGPgStAU/+mfqn+jv82vdx77Ts8vAL9cH1GPXv9uz9hQYLCnAHtAPQA9YG3gaGAykCXwI7AcABoATKBfMGagqaCs4FRQPoBDYFOQNPAY/+"
        "Mfuw+iv8KvnS8HPr++0d8y31H/Wa97T+5wXMB3YF9AL/AlQGNwjgBOcB+wIwA18CpARBB1AIugpkC54GZAKMAxAGUAaiBFYBe/2S+1T7/vft76/p"
        "H+vs8NP0j/Xn9of8tAOXBucEiAJlAp4FKwiFBUYCIQPVA+gClgSXBz4JnAvQDKcI8QL/AaQENgbsBHgBe/0r++L6Rvhv8Cjpqunz74X14/cL+Yj8"
        "BwIsBa8ENwNcA+UGRAq/B74DhAQEBUYCawImBd4FmgfSCsMIbwKgAA4E9wVNBLwBAv+r/Hf8iPoB8gLpo+jv7vn0A/ju+ID7LQGpBZsGOga/BXoG"
        "SggXBxIEuwT9BRED0gCyAjUF4AfACtMIQwLc/4YEnAgpB1ADl//m+zj6I/ne8nnpcebe6zTz1/cs+gn9sAEQBjIIywdPBZgEYgeOB/MDqQN3BRUD"
        "VAC+AdUDMwbECjUMAwd6AvoD7AUvAxD/wv1z/rL+FPzl9NbriOfk68n0+fnW+Rz7OABVBFAGKwcLBC0ADgOVBzsGrQQpBj4EFwB7AKIDRwY3CXEJ"
        "kgQ5AZ0EGAlhCC8EBQBr/Iz6cPo490PvHOqt7eT0T/g8+J35H/53A34HMAgwBFkA2wKGBrwEOQNyBboEXQG9AQsE3AWyCT8MOQjiArUDggfuB2UF"
        "UwIp/rj5W/fN9MHuPun16hvynPdU+VD6Uv3/AX4FkgXtAhwB+wMnCKQGxAKYAz4FJQM8AnEEXwZVCTMNUws4BIIBdgSpBbwD6QEV/wz78vnX+SH0"
        "4+tX6nLv5PSg+Cz7qP12Ac4E9ASxAqgAJAKSBpIHrAQ2BDcFPwP4AQUE+QXtB84KKApABQEDugW4B94FQQIH/sP5OPhY+B30A+zH6Azt8/Kn92b7"
        "9/3YAGkE8AUMBaUDTQOeBE8FkAR2BQ4HQwVEAs0BmwMHCE0NKg1ZBwsEKga/B1gF/gBn/CT5RPoU/bP4We3o5oHqgPER95P6LPyM/iYDIQaNBPQA"
        "DwACAwgFLASxBGcG8wRyAogC4QPbBvsLzQ2oCR8GdwcOCTYHbgPf/nb6vPkl/Jv5iO9/5/jo0+8Y9sr59vrD/HUBVAXeBNoB4/93AaUEtAUlBtAH"
        "KweyAxwCpwP/BlQLAQ2rCe4FNAbjBw8HegN1/iD6s/k+/D/60vBx6OToPe9m9br4w/kE/OYAywQaBbECKQBsAUwFTga0BQAHdQbzAhsCaQQLB+QK"
        "4w2iC04H/gYECUcINwTD/gv6Xfl9/Ff7T/Fk54Lnku4G9T74lPh5+UX+3QNIBf8CMAEqA9YGXQckBpEG5QVOAwUDngQqBsAJQA1wC8kGkwWoB3EI"
        "xwWqAG/7JvkF+yP7EPO+6AHnRO0Z9OX3Z/jz+OD9tQRKB98EyQE4AmwF6gZ0BrQGJgbQA4QC0QJpBMQI/gwKDPsHngaaCJUJWgYFAC76e/ji+7j9"
        "J/aC6qfmLesw8ZT1t/eh+QT/dgU4B1UEPQFSAdMDWAWbBUsGXgZxBeIEAATXA28HpwsOC88HHgclCSMKEgdiAN75APiL+3f9ZvZp67bnvOyg80n3"
        "ZPdo+HL9JgMABswFawOdAk4FBAdeBs4GDQcMBYED/AIVAzMG7AnICEwFHAWnBw4J0QbZAHX6E/h/+jD8VvYT7Ffo+O0r9QL44/dW+SX+vQPzBjIG"
        "BQMXAz4HwggJBzoHZwfIBPsCVAKoAbYEEwpFCjkG3gTcBhIILwaEAfr7tvgY+lv8jPcJ7cDnkesD8oz1S/Yr+Jb9zAPBB9kIzwYyBWUHZwiCBTwE"
        "4wSXA7kCNAOfAhkEowiCCeoFxARcBwwJdAczA/n9vPqm+xb9APja7WfoSesx8Tj1kPZ8+NT9pAPVBgUIiQY0BA8GgghIBqoEVAZzBYsCxAGFAUoC"
        "JQaYCMQGRgXeBqoIewcBA+n9KfsN+776NPYt7kLpZ+t18RH2xPZg9+r8QATnB48IHwd6BKkFxAjpBi4E7gWSBvgD/QJeAzoExQfICr8I4wSDBOsG"
        "aAe6A8b+9PtB+7T6B/c377LoI+nL7jL03vUS9or6OgIEB1IIpQcDBRMFhggGCKkETAV5BgAEfQJdAz8EwgYFCvsIwQT9A0QHXAiHBMv/Jf3U+0v7"
        "tvgf8YjpW+lT73r1Fvjr91r6zQDsBZAHQQezBJYD5AYjCEUF/AQ1BrQDIwHlAaoDcwbPCZMJuwUPBIoGNQgrBfP/lfx5+1v7S/mA8o/qkuhJ7c3z"
        "Y/cS97r4JQATB9AIWgh3BmIETgZUCKUF0QNEBTkERgFaAdADYAdNC6gLoQf+BIoG9wdvBXgA1fwG/Oz8rPtx9EvqmOWM6dLxtPeU9x/37fxbBGIH"
        "2AckBsUCAgQtCEoH4gSPBqIG6ALyAaMEYgetCTIKRwfFBKwGiQnhB1YCxv1b/Mj8q/tD9VnrtOV36CjwCvej+AD31vn/AU0Isgm+B0wE/wMWB0EH"
        "MgXkBdoFEwKDAO4DLwjQCg8LDAi/BKEFmQiaB/4BA/0B/Pn9Bv+O+artiOQa5ZfsOfWa+V74RfkzAfsIjArnB3IDLgFeBKoH9gaNBr0GLwOu/+4B"
        "FweFCkELMwkgBkYGZwnICbMEFP7a+h38J/5A+nDv7eXT5BTrRfRs+mr5t/dg/f4FlAncB/UCpP7QAIEGEghmBw8IIgb2ARcCowZaCi0L2QlfB7gG"
        "fQlpC5MH9//k+gP7ef0r/KrzEenx5BPpd/Hi+O35hfdw++IEqAnzB0IEcQAwAI8EYwfPBskGpgUcARf/WAMQCZoLygqmB3cFzwd3C8UJqAJ8/Dn7"
        "rv2h/jH4Iuw65F7mUu95+DX7N/ik+ZkCYAnqCEgFNAHr/7cDPgfSBlsG/AVgAo//ZALHB70KRwqGBycFqwa1CucKkQTi/O75ZPzd/vj59O1p5Hzk"
        "MOz09fz6+vjh+AUBaQmjCn8HBwNTAEcDlQeCB2AGPQYuA37/OgH1BjoL0ws7CfoFQQbQCbcKYAXM/TP62vsu/mz6Su+k5A/jh+op9av7c/rT+AX/"
        "7Qf3CrMIAgTs/8oBUwftCJ8HNgeJBKL/a/8QBVMKQAuQCP0EbgSWB4QJOgY9AKP8Vv3t/xT+6vPf58PjaOgL8UH5iPtS+Zz8tgVeCnYIOAR+/wj/"
        "hgSCCGcIVwgnBi0A7P2+ApsIEQsECqIG0gSDB64KnAhIAk39tvwb/0P/kfeJ6p/i6+Rb7a32Y/vr+R775gP1CgUKPgUHAB7+0wJTCBQJaggCBwIC"
        "S/4gAa8GDQqbCkwITwVZBhAKiwmbAx/+yfyN/qf/VfoL7g/k7ePu6t7zQvqc+pH6nAEKClsLqAd4Akr+ZADmBgMKnQmOCFIEs/6b/vYDCwn/CsAJ"
        "6wbEBhcK8QphBbb9HvrK+wX/wvy88bLliuIt6G7xtPkT/FH7AwA7CEYL4QgpBAH/MP9yBaQJTgljCIUFAAAt/mICZgeNCQkJFgcsB80KIgxFBsD9"
        "dfnN+tj+uv4S9f/nfOJe5h/vyfcQ+y/7FQAbCKMLTwrIBUH/ff25AoEHsAi0CDsGVAE5/8wBIgZYCYYJbQeKBzgLmQw0B8D+g/kR+j/+7P6i9qLq"
        "buSS5lfuiPZb+W/5R/5BBjcLMwySCI4B/P6zAocFRAa2B+YG3gK7ADkCLgVbCL8JXwjUB8gKCQ0YCbQAl/pS+sv91/6h9znrrOMj5Rns8fPu9xb4"
        "rvt5BGkLCw3zCfsC3f7PAjQIUgkUCc0HYAPS/wMBfwRSB1QIDwfMBbgHzwoUCdYBX/t4+uf9XgAy+27uneTl5CjrjfJH+EP5c/q2AsALFw0MCfgC"
        "VP2m/u8FBQpXCeEHLQXOAegBDAVRB5kHzgYvBqgH2wqpCmAEK/0l+yf+WQGJ/kPzxOZl4mDmOO4f9lX5uPnS/7wJqA0UC60FlP59/DEDogkMCocI"
        "1gUmAdb/NwRlCG8IsQbPBYAGQAk0Cy4H7/7z+hz+ggKpAdH4Luv44cTiMOoX81n5+fqZ/fYFHQ2XDC4HXf9C+bL8dQajC1sLUAmeBF0AYQJ7ByEJ"
        "2QfKBiUH9gnMDL8JSQE7+9/7UgDJAq/91PCC5JTgbeQr7H/0bflk/FoDqgu0DcUJygIz+5L6wAJRCooM0QuSB5sB4AByBZQIJwjEBoYG6QiRDC4M"
        "cwUc/bL5EP0TApEAPfat6ZTiI+Ow6a7ydvj/+VP+YQd4DQwN5ge8/hz4Bfw7BbUKLwxDCp0ECAGyA8gHewjcBocFnAZbCnwMpQi8ADP7j/xXAkwE"
        "9fyV7+rjn9/a46btBvc+++P9BgUEDbgOHQoOAYr3KvfSAIIJegx6DPUIlwO8AmgGmgheB14FaAV9CCYM8gtYBvX+LvxoAEAFLQJ/9nDoFN+73p3m"
        "ivH4+F37Lv/aB4kOfw0eBvP7Yfa4++0Fnwt7DEcKUwXdAV0DGAffCJQHsQXeBrwKwQzmCeICDvyn+40BegSY/env+eIU3bXgiOsL98n8t/6OBAIN"
        "nQ+3CpMBqvgv+FgBxAlDDC0MmAlFBHkBwQPsBkkH0wWIBfMHcQtFDOEHSQD9+9j+wQNQAhX4num03vHcJ+T/7yz6Q/5rAMIGCQ1MDJsFPv1p+Gf8"
        "wQXaC0ENIwybB7gBkgDdBNEI/giOB8YHLQqSDHwL9QTn/Pr6NABFBEAAkvRf5mfd8d516Hzz0fpp/d8AqQgWDiALxAKZ+qT31vykBTQLtQyxCsAE"
        "2P/3AeIHPwqjCHsHlAgLCxANzgrrAkf8CP4DBOYEof1l8KLii9wo4cHrdvbO/Pn+KgOXCp4NqQggAAr5H/gy/wcIXgyUDDQJ8wI8AKMEogmiCXgH"
        "HgciCXUMpg2oCM3/b/vy/hIEIgN9+ULqFd5G3Ivjz+6N+d3+HwDZBL4LIAy2BaH9DPed9/QAZQrmDQEN6wdKATsBqQc2CwMJdAa7BoAJYA3uDUsH"
        "VP4A/HAA4gOuAFv1puW82/fd++eT8/P8owDOAQQHlwzxCooDGfvR9Vr5KgSSDEoOXAslBTEAnAJVCcALxAglBj4HIQupDs8MJQTz++D7SgHAA9/9"
        "l+9t4E7b+uF/7dD4CgA6AcUC7QiWDMMIvQBY+FP1r/zfB2oNSQ0iCdQBxf6JBAkLvwotB8IFgwe1CzwOPAkS/+D5yv1JBAkF3Psz63Pdgdtb48vu"
        "p/lb/6MACQUuDKQN6gcx/0n3DveAAAAK0Aw0C2MGxADHATkJCg26Ca4FegXfCJsNYg4xB439PfsDAXQGsQOh9i7lutrC3MrmA/Pf/IMAfQF2Bl0M"
        "AgxnBQn8D/Xv9z4D4AvZDGQJ1gNfAIsEEAxBDWYIBgVJBqQKhA6BDIYDbvsQ/PQC1wYgAfzxReHr2bTeT+l59A/9LgCZATAHnAyaCnACH/mJ9Jr6"
        "CwcGDs8MgAjbA5YC6AeSDb4LzwXoA3cHbgxhDgMK9gBU+5H+sgU8B1P+X+3s3bbZmuAd7PD38v+6AUwDewnjDUYK+AAU91jz7/oSB6EMLQuGB/YD"
        "PwSoCQMNRwkMBA8ErwinDcgOHQnL/4j70//zBYAFSvuV6ivdQdv84lfuwvmpAKgB5gNrCnkNWwh//kn1OvQe/vkIqgsZCcsFWQNOBcoKIQxHB/IC"
        "6QPVCLkN7w2iB8z/r/3WAcoF/wIv99fm2dsx3PjkB/Ek/GwB4gHxBCQLIA3cB/n9RfU09gUBqwoDDX8LdAjJBY4Hdwt6CkIFfQJnBLIIcQy9CzcF"
        "vf63/joDfQX+ALH05uSh207eBege8xX96QEYAu0E9wphDPkFhvvi8w/2dgD9CMcK4QiCBhAG3ghjC0cJxgRPAwsGUgr2DOYKmwTe/+EA+AQ5Bm4A"
        "svKl4sDa7N5w6Sz1cP+DA4kCswQzCpUKRQM4+f3yH/aRAEEJnAscCtQHIQc8CSkLZgmSBeoDNAbICn8N6graBLgAlQFNBQAGuf4u8KHhctuN33Pp"
        "GPXC/tAB+gAIBHoJTwkZAon4e/Nj+E8Duwo7DEoL+gnkCdYL9gzAChAHQQWrBgcKxAvOCLUCt/7a/6AD8AMO/Eftet+92uPfgOre9jgAxAEUAOgD"
        "ngrZCgIDB/lO9G/5FQQIC+MLYAoqCZsJtwulDIIKOQeCBZ8GpgnTCiwHPgFE/h4A1wPOAzL8n+7A4Y7c8OBo61/3MAAjAswAAASlCngLGwMY+J7z"
        "QvlnAxwKTQt2CcQHhQjEClgLcAmKBoYEdQXrCJEKeQdRArf/PAGPBAQFZP4K8YLjid094WvrFvjLAWoD9wDQA4MKnQpaATv24PGK9zYCgwnzCsQJ"
        "JAloCjUMwAvJCFAFawPLBEkIsgklBy4DNwFXAocEsgO+/FPwwuMC3prhoOvW9+QAPAIUAEkDZgo3CzoCxfY38qv3+QGzCScMRwt4CoILqwy0Cx8J"
        "XQaiBI4FlggCCncHCgM6AIMAxwIyAyv9lfDq41nekeHW6l72x/7a/0X+2wKIC/4MvgPt9/Dy1PcBAuoJWwyjCwQLwwuwDO8LTwnnBV0DoAN5BpEI"
        "Nwd+A9gAgAFTBBIFPP+i8jblJ97y36rof/SB/Vn/a/4MA3YL+gziA833yPFZ9YH/5QjCDLwMYgzzDLUNOA2eCq4GmgObA48GEAnQB64DqAAXAZID"
        "NAT0/iDz8uXw3uzgaOmI9IL9//8U/zQDywv6DfoEIfjj8HjzO/3HBmgLewzrDLgNQw5sDcAKtwbtAgMCfAQUB4gGTwOfAPMAAgRnBgAD3/cG6szg"
        "Xt9X5WzwqvpE/jL+SQNlDWYRLAkz+8bxvfJQ/FAGowrcCnYLpA0qDyUODQvqBusCvAEmBH0GbwU3Ag8AfQBBAwoGxAN++cjrC+JQ37Dj0u0X+FH8"
        "vfx9ATYLoBAuC6P+OvRR88f7sAV0CnULAA1pDzEQmw7CC/UHrwOVAfkCwAS7A2UBtADSAU8ENQe+BSb8cu6N49Dec+Go6jT1vPrT+1EAugrFEfcM"
        "zv9d9F7y7vlsAyAIJwnnCg8OBBB2D1oNwAmTBDYBWQKZBPUD+QGVAe0CxwUDCZwHAP5D8Arlg98O4UPpQvMl+Tz7MgDDCvISeQ/8Afj0aPH694oB"
        "DQfiCHkLaQ+mESsRCA+/CpIEtACpAYMDRgK2/yf/IQEaBVAJygjC/4HxIeWz3uDeW+Wr70H4dvyeAQIMghRZEQsEj/YL8V71Zf4QBWAI1Qv/D7sS"
        "XROuEbAMuQUyASkBVQJ8AfD/AQDvAaYFvgkcCQwA9fFI5b7dwNyn4intrPaW+2MApQqTFDkTiQZW+AvxhfNZ/DAE6QfeCncPphPwFMwSkw2mBnUB"
        "mAABAu4BjQCYANcCoQaNCnwKhQLM9Ifnx94V3Jng5epA9Uz7vQD9CvwUOBTbB/n4SfBi8Wb5RwG6BY0JMA/UFD8XMhVmD5wHIwEJ/+7/7v/S/nL/"
        "xAKtByoMeQw7BY33gehW3VXZWN1S50XyAPrTAGkL4xWcFokLC/wA8QvwuPdYAJkFGAq/D5UUCxdfFksR6wiwAYr+8v2q/QL+FADGA2cIlwwSDZcG"
        "iPlV6i/eotha2xrlu/A0+fr/5Am9FI8XWQ6Z/pnxgO7r9Er9qAJpB80N4xOQF8cXqhMwDJAEhv+H/Xn9Zv58AAwEgQiIDM8NJAlF/a3tPeAl2U7a"
        "DOOD7u722fzuBfAR6Bd4ETACdfOw7UfyvfpIAcMGVA3EE9sXXBipFI0NuAUiAMj9XP2Z/ev+/wEuBmAKGA3ICncAk/Au4Z7XMdeD34HrifUA/QoG"
        "5xG9GdMVmgch+DXwfvIs+vwANgYvDIcSGBe0GLAWfxCXB9T/+/tU+/b7xP0bASEFLgmzDHAMHQTC9ObkPdor11LcSOdJ8mf6LQM6D9EYxhd+C2H7"
        "3fDe8O/38v4yBH0KnxHHFg8ZGhi3EucJNwFo+wP5f/lu/AYBkwU+CWEMEw0rB/v5Ceog3WzXgdpX5LHviPi4ABAMEBfvGP8OIP8U8q/ugPQt/I4B"
        "MAdMDq0UyBhsGRgViQwrA2P8VPlO+dP7OQCxBIsIVAwUDoEJYP2y7QLgLNiB2MDgTewG9or+yAnhFe8ahRTPBen2hfBY9DP76P8UBcwMahSrGakb"
        "mBghEMoF2/2a+Vz4vvkb/RQBdAWnCicO+gqb/wnwluF82IHXD94p6Mzx7PrVBrYUhhw7GGsKt/pr8VLym/jT/YAClAnoEbcYTxynGogSAQeh/fn4"
        "w/fj+DX8VgBaBD4J6A1bDVIEVfUS5lLbkteG2yblm++/+DAElBIhHF8avA7H/nTyV/Cg9dD6Xf+RBnwPiRdDHbgd2BaZCx4BS/p79+b3avoq/vsC"
        "zAjmDZUOiQc1+c7oadzx1ibZEeIh7bj2rAE3EC0chh34EuEB2PNb8Ov00/l4/R8DlgshFT8dwh/AGU0OjAMs/Lz3kfbt+Bn95QHeBxEOcxDLCt/8"
        "dusH3bLV0tb03ozpS/NZ/iUNrBqmHkMWvQUK9onvPvLi9ub5j/5nB7wS9Ry9IeMdIxMYBx7+3/iU9kr34fpcAEEHtA6/EoMOMgFY75bfuNaA1rvd"
        "F+ie8U78xQuTGwUi1hobCvX4V/AW8Wb0Dff4+7sEsw+BGiwhbh/EFWcJ1/6I9xD0rvRD+LP9NgW3DRITnhCoBJnyeuHn1tfUtdrC5JruLPlSCCYZ"
        "FCKCHZMOm/0r88/xD/RU9ZT4ZwH8DXwaAyNfIwcblw6aAhH5jPPr8tj1zvr0AbkKdxErEXAH2vY75UPYt9MU2JvhsOs59pME8RUOIvkgihP7AWH1"
        "rvEc85T0ffea//QLthg7IrwkXh78Ec0EW/rW84HxZfOd+Pj/xQj0ELMT/wy//QXrNdt20y/VYd1h51HxOP4kEOgfFyOfGA4I0/ka897y5fNT9Wz7"
        "RQfLFH8fTiT2IEoW9ggf/Tj0xu/28On1pfxjBdAOLBTWECEE1PFO4MPV/NTe24nl7u4w+tgKmByNJPwdMw63/YzzXPHY8czxBvasATAQihx5JNkk"
        "RhzfDqYBy/Ys8Kfv3/Mw+okChgymE5oSLAgO93bk99Y009nY9+K67MT2kgXJF2Ij1iCwEmIBR/WX8crxgPEo9Jn9KwuoGCIjgSZZILwTwAWM+UTx"
        "z+6V8Q33kf5oCEwRixNIDAz9hupK2yjVB9kB4nXqsfI9AHoTiyLUI+YXagZJ+MHygPJ58bXxA/mMBi0VVyGHJw8kERhZCVr85PKX7mHv9/Ii+UAD"
        "iw4qFFcPDgGM7s/eXdfh2ILf3uaO7gv7dA6/IJEmjB2FDAb9IfXc8o7w7+6q8+j/wA+oHoQnGCa9G/INwQAa9pPvh+0C77L02v9RDboVpxNsB6X1"
        "tuRQ2lvYadyp4vfpzPUACTkdqSYeITISOQL991/00vEw7jfvJflbCXAasSY5KUUhchOKBXP6m/Jb7jvugPKc+wUIAhL5ElkJGflC6JvcEtka3HDh"
        "Kufq8MgCDBjLJM4i8RUnBsz6B/YC863uCu7W9VgEOxWhI9cp+CRUGBYKEP4D9UfvXO2K79P2FgN8D2UUQw6z/0LuPeBa2i3cjuAw5OnqmfqZEJ0h"
        "NiXQGxUM4v59+Lv0fu+s7LHxf/7VD5cgzymoJ9Mc7g4JAuL3/fCV7RPur/PP/rkLTxOiEDwEwfKQ48ncgd0r4GPiY+es9LUKhx/rJjoffRCgA3T8"
        "7fep8QXsb+3198sI4hptJyApuCB5E9YF8PkO8fDrtep47or4ZwbzEKoRmwc29/DnFeDA38zhjOK65JbvWgXeG+UlNyEGFfwIGAGk+3b0CO2P6yXz"
        "TQKxFFkjQCjmIn8Xqwo3/xj2cu/463btdvUvAngN2BAbCtX7aOwa44LhnOIr4lfiXuoC/lwV+CL/IbQXpAsGA3X9gvYj7lXqfO8R/WMP+x8EKHwl"
        "CxxhEBgFJfue8lfs7Or+8KH9ywrNEP4Lu/6T78nlk+OQ5NLjFeJ95kf3JQ/dH6whsxg4DRIFRwAV+trwBOqU67H2aAiKGr8lYya8HrMTtQjl/g32"
        "bO596tntF/kqBxMQdg4cAwb0qejB5CTlDuQN4W/jdPIoCuwcyCFTGyoRVQm9BMj+3fQC7PvqqfPXA0gWiCOxJg4haBcADbcCn/hi73vpjOr386UB"
        "owvuC5ICv/Sh6cfltOYz5rPiuuKV7vMELhlfIE4bxRGYCu0G8AFY+FDuxers8Kf/8BFjINsllCKbGmYRswcH/UTynOrD6Tbx1/1YCCUKlwKy9tDs"
        "yOgZ6U7oAeQA4j/r+v+PFJ8dyhoDE2QMnAg+BGT7gfDD6qrupvtNDa8cziPnISkbQRNUCsf/8vSc7Bjq2+/H+4AGGQmsAvP35e4c63Tryeok5ubi"
        "rOpw/tkSoRzJGlgT6QwiCtgGAv448sXqTOyI9/8IIBlTIeUgthv7FNUMeQK99rzs4Ojf7Vf5cQSRCL4DvPnj8A3t8uzy6yXniOKC52j5Sg7YGfIZ"
        "JRSODhQMcAkNATf0uOqX6r70wwW7FrIgyCGVHdMXqxCwBj36g+4y6J/q//RRAYQH0gMV+mTxmu2Y7QntaOi24nfle/VTCngXQxlGFKoOGQwnChQD"
        "OffH7YzsffQ2A1oTqh5bIlogcBsAFLkJv/2E8k/rSeuy8gj9VANOATH5SvGr7d7tGe4h6s3j1eQ880kHsBSaF8IT7w5fDdsM5QY6+/nw3O1b8yoA"
        "lQ8zG6YfhR66GncUxQrf/o/zwuty6qLwefrGACn/+Pcm8VbuVu/m8GbuSOiJ53vzMgaKE+gWphNID7QNLQ3tB+z87/Er7ULx9/y+C8kXRB3fHNoZ"
        "9hSQDPkANfX17C3ruvBB+uEA7/9q+fjyEfCz8Azyr+9R6QfnNvHsA4QStxbcE6EP1w29DfEJ1/8D9Dbtce91+oAJFRYjHEwc+xleFnYPsAS3+Bzv"
        "Fut27tL2uf0g/pn4GfIt73DwrfJL8SPrJeez7t//QQ7sEhERDw4oDegNgAulAun2Nu8+8Av6NwjFFJQbhRyyGuQXIxL8B/n7H/JB7fTu8PV+/Mn8"
        "9Paf8ITurfCq89fyzewi6FjusP5zDZ4SmxBPDSQMswwgCw4ETfnd8CbwMfhwBVASBBpwG+YZBxjME/wKf/8Q9ebuae+r9d/7Dvwj9pbvRO1o79Py"
        "/fLQ7fDoG+79/WINOxMiEUANpwt3DK0LJAVb+nXx3O/T9iMDmA/PF1YaZRlQF+gSdgqV/4f1Ee997sLzPPrP+yX35vAw7vTviPNZ9JTvBuqI7fT7"
        "GQvbEfIQtA1aDMMN8Q03CKD9+PPa8Gr23wECDugW7BoNG2MZdBVADbEBUvaI7t/shvEU+E76jfbz8EHu8e8A9G/1rPBB6hvsHPlDCN0Pjw/RDBwM"
        "Mg5xD8kK+P/l9C/wI/RI/hcKUhPUF9oYlRhUFr0PHQXa+Yvxne6t8YX3bPqh9/HxU+5m76fzN/b98qTsO+zX9swFrw4aD+wLPgqpC2sNogrYAYf3"
        "FfKG9EX9hQg/EpkXABnDGLcWuxAPB5L85vNX79HwW/bn+bj3HPLr7VzuDPMl9yv1iO5R7Pz0nAPCDVoPTgxpCh8Mog6sDEcEcPmO8l3zNfuCBscQ"
        "qhZHGB8YyBYrEp8JTP+t9XjvSe/c8833//YI8ivtkux28Lj0h/SI73XsJ/N3AawMVg8yDTULpAvRDRoN2wWN+9z0zPSx+msEgw4nFXkX7Bc3F9gS"
        "LQry/3T2zO8771j04Pix91ryuu0S7ebwMfYY97LxY+338qcAagwSEJANiApcC/QOXg/yCJX+D/ac84z4WgIYDEAS5xQbFnwWLhR6DS4DH/gO8DTu"
        "+fEk9tD1QPG87FbsqPAR9mP3RfNY73Lzs/8TC0QO/ArUBwQJHw3QDiwKmQCU93X07vhHAqgLZhF/E8gUURZJFREPyATn+SjyivBZ9Pb3NPYe8DPr"
        "S+sh8En2qfjY9B/wYfN8/zkLug4rC9gGswaPCgcNOgkuAF33L/TT+LwCnwy+EgMVzhWwFvsVqRCuBnf7+vIH8JLy5fV/9JXuienK6WTvi/bP+ZL2"
        "yfFj9Pn/zAucD+sLEQdbBqUJDAz8CG0ACvdC8zb4xwLCDFMS+hONFL8VoBW0EMIGcPsM86/w0POY9sbz7Ozd55fou+4I9sf4EfXX8Pv0lgEbDWMQ"
        "6QxRCF4HeQqsDCUJkQDF9zf0p/hxArwLCBH/EmYUpxYWF+oRoQej/B71L/NT9TP26vGn6irmHOhA76z2RfkC9nLyY/Y5Ai4Nhg+MCmkFVwVNCfEL"
        "LQlNAX74w/Q9+ZsC1wooD8QQdhJ/FcUW6xG4Byj9GvZC9Dj2cPb+8ArpBOXg52zv8PYE+pv37PSq+X4FBw+3Dx8KzQQrBH4HhQkMBjH+3PZa9WP7"
        "AwV0DNQPXxGpE5UW7BaWEWkH8fyj9tH1jvda9nHvheaB4lPmku649Sz4Dfb09IH7sAc0ECAQlAqPBV4F6AhECt8F3v0d92/2Gf1vBsMMHA8rEJAS"
        "DhatFroQugVI+yX2tvaf+Gb2ku5s5bDhT+Zm74P2V/g39tX1wfyFCFUQlw+ZCccEMgW0CE0JZwSJ/Dz2M/aj/VsHRQ3gDq4PZhJoFnMXYBHOBVz7"
        "5PbY97j5V/fv7h3lmuH+5ijwrvYF+MD10/XI/fcJqhBmDgsI6gP6BGwIcAgHAzD7wvVJ97X/ywhdDVwOTw9sEt8W0RfUEJkEnPpS90H58Prk9qXs"
        "T+KK3yXmWPD69qX3kPVs9wwBQA3DEvIOUAf6AoQEJgg4CAoDcvuJ9sH4NgGZCWYNsg3bDUYQRhT/FDkOvALe+cr3XPrM+0v3y+w54lLf9uUm8Lj2"
        "TvdW9dv3QQKwDi8UcRDOCF4EjgVACFkHDwL9+pb2UfkwAnIKwA3gDU0O3BBxFGMU7wxIAe/4lvdq+oL7U/Z+65LhsN+o5nLwG/bd9ZD0MPn8BN4Q"
        "phSLD/8H1QQPB54JkQcAAZz5IPbw+dwCPQqQDEgMVw0XEQgVCBSYC/r/Vvi29+P6ofu39afqJ+ET4BHoSPJS93n2SPUL+sgFihGjFIUO1gZ/BDsH"
        "cwnwBi0A0fit9d/5sAKXCZ0Lcgv7DD4RRBUDFKQLkwCI+Sn5HPwb/Ef16+n54I3gmuiD8lD3F/aX9AH6wAZcErcUqw5NB2AEEQbhB7YFg/+x+En2"
        "b/v9BPULQw0SDNcMkhAmFKoSHwrn/lL4JfnN/FP81PRe6bXg0eAk6Vvy8vVJ9NDzE/vICKcT0xRQDi8HGAWBB54IpwRC/bf2ofX6+8UFUQx6DcsM"
        "TQ5eEokVLBPzCbv+zvhP+vj9rvy487nmx90A3zroZPHY9KTzQvTE/O4KAxWqFBANNAYXBeQH5AjUBGb9RvcD94j9bAYBDDQNaA19DyATVxUnEpMI"
        "kP0Y+OH5Mf3/+tHxAOaW3sjgRuq98tT0v/Jp80X8nwqzFFgUPA1MB7AGGAn/CKQDdvub9YP2kf57CP4Naw7jDc0P0hMOFi8S8gew/Ej3Q/m4/KD6"
        "ZfEx5WzduN+A6fzxz/Oj8fLyJv2ZDN0WABb7DSUHIwZpCCUIFwOX+8/1j/b+/vEI0w0vDjUOQRAYFEEW/BFTB2/8f/cP+bv7Qfkl8LLkY94M4vzr"
        "cvMW9GXxF/P4/T0NRhZRFFIMagZcBusIQwh4Am/6LvUy9xIARQl+DfQNbQ4LESwV0hbbETwHC/3i+Ib6Qvx/+F7uouIr3enh1euO8g3zSPF49DkA"
        "CA/TFsETXQvNBQIGQQgjB/oA2fh09Pz3ewFaCoMO7g4TD7gRnhXRFVcP0gSn+/T3tvmq+6T3RO2I4qXeKuQv7rj0lfRF8sH1CAJsEPMWyRIVCg4F"
        "MgaLCEYG7/619jbzD/iXAj0L+w2dDX8OOBKcFr4Wig8TBDf7D/ly+xP8JPat6kTgBN705OfuqfQ79ITyj/cPBbgSgBebElkK7wVsB8QJ6gaw/hT2"
        "GfO6+FADRQtkDewMIw4YEskVXhTsC0UAAvjY9i/6HvsW9R3qE+Fa4DHo2PEr9q30qvMG+nMHjhNlFm8Q8AgvBkMIDQqMBpL9ePRH8gn5bAOSCo8M"
        "dwxSDgoTwxZ7FKYL1ADB+SH5Dvy5+0f0wuhF4KjgK+lE8lf1XPM588/6bQilE7sVsA9YCOIFEwgnCcAE+vvy86fyxfn9A6sKbAysDDMPbBQqGGAV"
        "4gv/ALT6qvq3/JX6A/KQ5hrf9+A66t3yRvVJ86fzuvs3CWgTMxS2DT4HAQaGCOwIcgMk+ujyN/NY+3EFcgvWDHMNjRCbFUUYWBR3CjAAEPtx+038"
        "gPiM70vlmt9f4uDqBPK38zPypPOO/CcK9RN7FFUOoQjyB0gK5gkJBE37BfXV9Yn9Wwb3CnwLEAzaD10VpBf0EqEIf/6z+RP60PoY9zDuTOSt34nj"
        "i+yj8+70GvPG9Cz+uwuTFJ0TagzBBr8GgQkyCTkDMPrN8//0YP3iBvcLuQxpDe8QzRWGF5ISMQj+/S351Pmr+lr24exL47nfmOTS7Uz04PRG81f2"
        "0gCpDYYUOxJTC/QG6QdKCn0IbAHm+Fn0NPdw//AGFQqgCnEMXBHyFtQXShF2BoP9cPpy+3r6nfPr6G3grd/n5kPwXPUY9T/0EPmaBHwQDhUcESIK"
        "hQb7BxkKeQfG/2b3v/O193sAowfrCfUJTwwwErgXcxfUD9AEvvzS+p379PjU8Jbm29/e4I7o6PC+9GH0APWs+3kHcxHKEzwPEwl3BkcI5wmOBrb+"
        "IPf19Pf5YgJcCBIKqQoDDjcUmRgtFgwNiQJb/In7e/sO9+jtF+T/3g3i8eq+8h/1cPR/9qf+MApaEsASeA2ACOYHKwoeCsQETPzd9df1afywBCwJ"
        "XAnJCV0OVRWoGFEUGArB/776SPtX+7X1lesP4nveSeOc7GPzuvQe9J33eQH2DA4TXxGECzUHZweYCZ4IhwJh+mz1Tvfq/r8GCAqwCQYLBxE1GA8a"
        "0BOxCO/++/pW+9P5a/JN55/e4d0q5YDuzfN19Nj0Ffr1BMsP7xPrEMoLHQmiCY8K+gffAPr4lvXL+AQARQZ6CHsI5ApaEdIXKhiJEHkFyP1U/FD9"
        "P/r78HLl4t3h3mXnWfD488TzefXz/I8I3xHCE1YP2wm6BzkJFQoEBtj9q/Yt9Tv6NgKvB5wIlghPDJ4T4hh1FswMJAJC/M/7RPzx9xbu0OMB3yPi"
        "gOqg8bDzjvPZ9vf/hwvgEnUSJg2UCPcHzwmECTAEzPvc9dP2sv31BDgIFAjNCLQNJxUZGeUUogouAWT9//0q/Vv2/urG4ETdeuL961Lyg/M69E/5"
        "ggN7DsETbBG0C/cHVQhICuYIMQKN+cz0Xfch/yoGxwjBCFIKjQ8ZFkoYsBJyCAwA//w2/TT7cfMT6PfeXN3o4wTtPfI988/0VvvCBl4RmxR/EL4K"
        "1AdfCJoJDweX/9f3qfVN+rsB2wYMCPwHiwq7EMoW/xbcD/UFE/8a/fv8ivmz8Mblk95n33rnY/By9Nr0CPeH/tYJvBKtEzkOzQhNB8QIYAmLBaX9"
        "q/bh9Zf78wIhB7kHEgh7C/QRORcnFjYOZwR2/pj9hP0C+WnvzuR23uDflOcq70fyVfN99xMBHA2VFJET4A1gCfIHUAh2B3wCpfpG9Tz2cfx7A3QH"
        "NwggCVMNGxR5GKwVvgywA2L/XP95/hv4PO314ijeHuEe6azvzvH38vL3DgKNDcYT5BEuDEEInwdLCOkGXAHO+ZT1Bfgz//8F3AjSCAwKKw/+Fe8Y"
        "axTzCqYCO//Y/lT8ofTn6QvhRN7c4uDqQ/Dd8bjz6vnZBOUPcRQxEYELcQhlCIsIoQXZ/nn3m/SI+FkAtgb9CFIJxgvJEecXohgtEiwIIwAA/YH8"
        "aPlA8a3mrN6M3dfjhey48TTzs/Vp/WsJdhO1FQIRUQv8CIEJHwmqBOb8XvaQ9b366gGiBtcHeQgYDLsSBBglF8APVAYDACP+VP3u+LDvAeUl3rje"
        "kuX47KPwPfJU9l7/MQuiExoUKQ//CgsKYAr4CMsD7/sU9nL2N/zrAvUGEggRCTINFRSnGC0Wpw2QBGP/Qv5G/ef32+2l42TedeCQ5/jtifAN8hb3"
        "/wCBDIkT/hJBDpwKpwmFCUYHRAF6+az0DvZL/CUDQwewCFoK6w58FSQZwRUDDYAE9f+y/tn8r/aN7PLivd6m4Xvo2+0X8EfySvgDA5oOyxRGEwkO"
        "QApvCVkJpAYhAJ746/R+9zf+ggSMB2UIZgqbDwQWkxhNFHoLNwM7/8b+ufwd9RfqKuFa3lniguml7qfw+/Ja+SEEAw/6E8MRFA1yCj0K6wmEBn7/"
        "XvjV9Q/5C/8UBKEG5we9CpIQvhZcGGQTsQoyA7f/fP6/+h/ym+dT4EDfyuNK6uju+fCz8xL7ygYGEUsUZxFCDRULpQpvCeMEU/279lj1bvmf/3YE"
        "1wZaCNULMRIbGKQYsRL0CSADEQBv/tT5z/Ct5gPgZd885Jnqg+478LnzE/y2BwkRlROoECENxwucCwkKPAXm/ZP3CPa0+Xv/2gMFBv4HGwx2EtIX"
        "2BexESwJ/AKDAKD+7/gQ7yDlfN8X4G7l/uq67U/v4vOl/fIJkxLWE2QQCw2qCzALFQlgA5T7LfYW9h76EP+rAv0EDAijDcUUiRmAGPgRpAnDA0gB"
        "bv4q94bsJeOg3g3gc+Wi6oztOfDv9QkA5gueE/cTNRBEDX4MHgxtCQADEfte9mD3+ftzACID9gQCCJ4NlhTEGAAXbRDfCLYDMQGR/W31lura4Sfe"
        "CuCo5SPrge668Q/4cQKBDa0TIBOHDxANngwkDKUIUQFa+Vj12fZZ+z//SAE5A4YHvQ5oFioaehc3EO8IuARhAq79KvSW6C7g3N0X4Y7mlerc7ETw"
        "mffrAlYOPhRNE/YPcw6hDtENkQmuAWX5evVe99n7Kf+zAKwCVAfMDmsW3xnMFm0PnQgmBRQD/v049P/o7+CT3tbhQ+eg6g7sWO8w99UCCg6JE4AS"
        "jw+eDisPUA67CbUB1PmN9pX4Ufyb/rv/6QELBw8Plxb8GBAVEA5dCL4FcgM1/ZjygOc94BDf8uLD54LqRewa8F/4gARvD7AT6RFvDxsPxQ++DoEJ"
        "lADE+G/2s/jV+9T98/7vACMGvA68FkMZmBUZD58JpwYgBAn+RPPv59Hgat9d4nrmJOk56+nvHPk+BYIPhxM+ElQQLhCiEBsPkgkvASr6o/f6+Gj7"
        "zPxp/Z7/TQWpDT0VHBgnFRsP9glRB8EEMP4J88jn/eDI37DihObD6Hjq8u4R+PoDyw27EfsQrg8cEFQRTBC1CicC8/oC+AP5Zvu7/Eb9rP+sBUcO"
        "7RWiGI8VvQ/qCmMIpgWO/uvyxueF4bbgd+OR5gPob+ku7p/3nwN0DW4RwhDbDxQR7hISEmcMjwMb/Fj5a/r0+9n7S/s7/U0Dawy6FPMXPBXDD4ML"
        "bQllBqL+gfLu5nDgy9+/4t/lQueI6Dbt1vYKAxENmxHGEVYRZxLTE2USLQxrA5H8y/kF+gj7WvtG+wH9kAIcC60SlxXLE+gPnQyvCqEH1f+6833o"
        "VOJD4f/i6uS+5SrnTexC9ogChAw3EewRWhJ6FKwWNhVlDi4FNf48+9/6Ffur+gb6gPs+ASwKDRJoFT4UmBDZDHEKhwdcAP30EOpv45Dh8OIe5VDm"
        "iue66430dQAPC20QGBEOEcMS0hTnExQOJQVW/Yn5QfnY+Ub5T/iw+Tj/8QdUEKgUQRRfEVQO4QuyCAgCS/ct7PvksOKz44blWeYx5w7rg/M+/x8K"
        "DBB0EVISpRTmFjsW/xDBCCsBqPwO+3f6Hvmu99j4DP4UBg8O6xJWE7kQ+w2CDD8KwgPk+NXtsuZR5BLlYOaW5unmT+p98t79LAjeDXQPSxCDEgkV"
        "2RQBEBAI6wA2/T38V/tS+Zj3Uviz/DEEKAwjEdER9g8PDsQMZgp4BIT6lu/j5+Pky+Qy5T/l5eUa6VfwyfoHBZ8LVA7qD6MSyRV/FosS+wqTAzz/"
        "v/23/Hf65veq9577HQNGC7kQGxIGEZYPXw5iDFgHA/4o80XruOfd5tHmU+a15XTnt+219w0CPglhDAsONhFjFQEXsxPjDAoGfAEq/3v9Jvu++EL4"
        "QvtbAWcI7Q19ECgQaQ4EDYIL2Aa8/S7zCevJ5uvliea35nbmquey7Cz28gBsCLILtA3SEH8UDxY5E8sMJAbjAdj/7/3z+h/4r/er+okAlgc2Db0P"
        "4w9GD3UOiQytB//+xfQL7XHpXOjH59rm9OXu5g7sOfUk/3QGlApfDegQFxVmF3cVwQ8xCUoEUgHu/ur7tvg69z756v5nBtcMThD9EEUQNg+JDTsJ"
        "pgDf9VntDOmI58LmqeWc5IXljerM8yP+kgUnCYoLcA90FG0XghVID0EIVQPfADH/YPzW+Bf33Pjq/ckE9gpXDhwPuw4tDhMNMAnRAHP2U+6x6Yfn"
        "suYF5nvl8uY67A31wv4YBjIKNQ1JEfIVZBgiFukPUgkCBZ8CPgCp/MH4BvcW+XD+KwWyCmIN+A0gDmEOVg1jCNP+C/RZ7MXoheeH5hbla+TO5pXt"
        "dPcDAZ0Hkgs5D/UTehjAGesVwg4kCBIEkQGt/rb6+vaq9SL4E/4wBVEKiAxuDRsOMg5BDCsGPPxH8pDrGug85orkJePo44Ho4vA0+3MEdQoaDt8R"
        "QxYxGYsYBBRODSoHUQO/AE/97fjd9R/24/nj/7wFPQmcCsoLWA1vDaIJmgHw99rvyepE6Kzm/OSj5PrnGe80+DsBNAjfDFoRsBbKGjIbbBeKEPMI"
        "iwPBAPL9gvle9Tb00/ZJ/IsCKwd5CT0Lkw2NDq4L2ATE+8zyQ+yW6Nfl3+KB4SvkEeuL9Gv+pwawDPURdBeuG0AcvBiXEoMLFQV0ACb9rvk19tr0"
        "7/Zi+0cAuQR2CDkL6Az1DCgKRQTT/Fz1fu6w6IjkeOIb4xHnF+609iv/4QY/DvoU0xn5Gx4b/hbOENEKYgXF//P6E/iN9gj2lvdh+6z/SwOZBhQJ"
        "VAmTB+kEGQED/Ij2r/B06vHlXOVK6BTt4/JY+UsALgixELgX+xopGuQWzBJUDoYJfwQ4/3z69vf69/b4w/kE+439tQAcAwgESwMrAdv++vxc+j72"
        "wvE97pvs8+368XP2Kfps/mYEOQtWEWYVCRZpE/IPdQ0vC7YHLwOz/lz7FPq2+rr71ftD+xP7w/u+/DP9AP0s/MP6XvlT+Gj3+faE95b4yvmj+2z+"
        "vgFpBTwJOQx5DWAN0AzwC64KTgm4B04FFAIp/4f98fyO/Kf7w/k791z1GvUj9kv3ofdj98/3nPkv/I/+OQAtAQICjwOXBRoH5wcsCNIHQwfxBosG"
        "JwZoBvAG8QZlBikFygLu/8n9B/yA+Uj2Q/M88e7wRfIo9N31w/df+q39SQF3BHwGowfcCEMKJAvJCsAIogU0A20ClgK4AqECywLQA28FdwbiBX4D"
        "zv+n+9b3tPQp8jnwGe8Y75DwafMU92X7LQCHBO8HqgqXDHQNmQ00DcQLBwmeBaUC0wAOAOT/NgAZAVICggNFBOUDuQFI/tb6zffR9MzxEO9u7QXu"
        "IvGd9R/6c/7gAmoH0gsfDyUQUQ8GDlkMmAkUBp0C2P+N/uP++v/xAHUBzAFxAt8C1AET/437Ivgw9abyJ/AB7nftO+/l8uD3Zv2bAmQHAgzaD+4R"
        "XBKsEakPTQx5COQEtgFW/zr+Iv6k/on/fwBlAccBnQDa/cD6FPh09Znyvu9Q7Vrs9O3R8bD2sPtvAEoF2QpHEMcTtRSxE2QRVw4aC+cHiATvAAn+"
        "BP2S/Vr+1v4l/xn/gP5x/cT7Nfkz9lfz2fAL72XuQe/p8SD2/frs/+cEkgkwDa4PURG3EYkQeA5iDDIKmAf2BMsCNgEcABL/w/1z/Fj7LvrB+Db3"
        "1vW09JnzYfJk8VTx3PJg9hf7cP8iA+MGagoEDbEO6g4nDdAKcAmiCJUHRQblBOYDxAMPBHYDYwGw/i78yfly9231k/Oh8SDwze+38MLy+vXo+bP9"
        "RQEVBeAIzwuODf4NvwxLCh0I+QYaBrAEIgNVAtkCXgR+BecEmwKt/yb9KfsD+Sv21vLS7yXuVu4U8L7yFfYk+vD+PAQ/CQINKQ/cDykPRA3kCpYI"
        "SgbjA68BHQBs/6L/UgDBAIwA2//y/u39nvy0+ij4cvVi81ryLfIB8yH1H/iG+5z/XQTJCDEMww4zEPgPeg5QDJkJnwbUA3MBnf+i/p3+vP7r/VD8"
        "2/rZ+fr4Kvhb9yL2uvQ79Az1k/Z4+MH6Lv3Z/1ID/gagCVkLsgwiDVUM+AqJCfkHVganBMoCBgEAAK3/Cf9o/Tr7IPlv91T2Y/Xy84DyO/JK80T1"
        "9/fc+q/9IgFzBZUJbgzPDUkONA5bDbgLvwnEB9AF5AMWAuoA3wAeAUAAM/7H+6j5Rfgx92T17/IA8WbwI/Hb8gr1f/eQ+nz+NQMsCDMMzg57EDQR"
        "ixDuDv4MxQpACHsFxQL2AGcAJwDu/n389/mP+Dn47vew9jH0YvEP8PHw7vLW9Hz2OPjq+nX/7QRYCR4M+w1RD/YP/w+EDxYOegtbCKIFkwPvAVYA"
        "QP6f+1D5BPh99zD3pfZu9fvzn/OZ9Oj1I/ea+F76jPx9/+kC8gUcCK4J8gqkC5YLLQvRCnUK4QnzCJoHKQb6BJADJQG1/cj5QfYo9ITzHfMf8lnx"
        "0/Fp87X1oviU+839w/9uAnQFrQfsCL8JEwrPCXcJCAk2CG0HBQezBnIGXQb0BZIEEALh/tf7hfmh9131aPKh74vuh++h8VX0q/cr+7L+2gJrBwcL"
        "3AxdDScNNAyaCtMI/gb4BDsDRwLLAZgBygGqAWwAqf5d/Yf8qfs/+uv3S/Wv827zyvNi9Hn1Zfdu+pn+NgMdB8QJqwtYDWoOIw5wDP4JkgdyBYAD"
        "xgGeACIAt/+S/rT88vrg+Uz5sPib9xf2+PQp9Ub2WPeE+CX6Kvz3/qIC/wUoCKoJAwvJC7MLxgoHCQkHjwWgBM4D8wJDApcBOADT/R77Cfm897X2"
        "evUm9ErzQ/MM9Lv1Svgl+wr+XgEeBYQIEwvADFoN0QybCzwKyggKBxIFUgMKAlABQgF+AQEBNv/K/MT6c/lx+Pv2x/St8rbxAPL08jz0Dva3+Gf8"
        "IQE9BpMKuQ0DEFARSxFLEH4OlwvvB3EEkgGP/6n+WP55/aj7kvkk+N33Sfg9+DD3vPXM9Nr0g/Ud9rr2DPiV+mv+4QKlBlUJ1Qt9DoIQUBH4EFQP"
        "gAyCCQsHkwSlAar+5vsZ+Zf2NvXa9ML0svSZ9J30ZPX/9pP4v/nj+i78vP3W/10CogQ2Bn8HJgniCucLOAwqDJQLlArLCTUJGgg9BscDlADU/Gf5"
        "v/aF9HDyi/A17yzv1/CD8xz2evg0+3f+5gFFBQgIfQnyCTcKXgoICkkJbgijBxMHuwZuBjEG3AWzBFMCY/+M/Ov5l/eV9XfzQvHq70Pw//Eh9EX2"
        "0Pgp/FYA1AS9CIELMQ0ZDosOkw6iDV8LYQijBYQD5AGkAIb//v3l++z54/iv+Jn4Qfif99P2evYy9434nfk4+uT6N/yD/lkB8QMhBiYIIgoWDKcN"
        "JQ5rDRUMhwqcCDsGhAOOAEf9wfmB9iv09fKJ8nPyofJN88L0I/cT+sX8u/41AO8BWAQEB+wIjglzCUQJNAktCfIITghQB0UGmQVfBckEAQMuAMv8"
        "Ivnk9bvzPvKz8GTvTu/y8PLzlvc1+2L+YQHpBMEIrQsODWcNWQ0+DRkNXQyfCjsIzgW6A2ACvgHLAJD+rPtQ+Xj31fXB9Bn0NPNr8qbyD/RS9vv4"
        "Y/tv/eb/MQOVBjMJAwtpDHcNGA4yDpQNGAwACuYHBwYZBLIBYf47+nH2AfRy8vfwze+b747wsvLM9RH5J/x//wUDCQZ2CE8K7QpqCt4Jowk4CYYI"
        "1QdNBykHTAfdBjAFkgKO/1j8Avmb9U3yYO8/7bLsYu7C8YD1Wfn1/VgDiAiCDOgO3g/XD1gPRg4YDPcIlgVuAvL/SP4D/dT71PoR+pv5pPno+cD5"
        "9fj894f3D/h2+Q/7a/yo/RT/GQGqA9cF6gZFB54HNwjKCMYICQgNBz0GqAUUBeQDmgGO/qz7Zvlh93X14/Oj8sfxEvL189H23Pn3/FcA9wNlB98J"
        "AAtYC6MLswv/CpgJ2QcDBnoEoQMuA1ECswDL/vv8Wfvr+VX4O/Yl9PLy0/Jj80n0pvXY97/68/19AWEF3ghEC+EMSQ5GDxcPeg0SC7UIhAYzBNMB"
        "kP8X/U/61fci9vL0EPSg86XzR/Tz9XL4uPpJ/Kf9PP8OASUDVwUzB20ICwl9CUwKVQu1C+gKiwk9CKkGSwQ7Acr9K/qO9jzzvPCH76jv6vAv81z2"
        "Gfr3/bwBSwVMCEUKEAsKC4UKcAm8B80FHwTSAr0B7wCIAD0Apv+k/nD9ZPy4+zz7m/rH+e/4cPik+JH5B/u5/D3+ff/8APUCzQT4BaUGMgetB/IH"
        "2gc/BzQG8gR/A8sB8P///QL8C/oo+Iz2jvVR9bn1x/aT+Nz6NP2V/y4C5QRTBxYJDwpBCo4JKwi1BpkFsQSZAzkCAQE+AJT/sf6Y/R/8RfpQ+GD2"
        "pPSR84XzifR69hj5CfwS/z0CkgXFCGgLKw3zDbwNrgwVCxEJqQYkBKUBGv/k/Gn7Tvo1+Tb4a/fw9tL25PYH91j3A/hV+XL78P1HAFsCWQRaBiEI"
        "VgneCfcJ+QngCWUJWAi7BsgEpgJTANr9WPv2+A/32vX89Ej0OPQU9Yn2aPiy+hj9YP/SAZMEKQcpCYcKPwtPC9gK2QkZCLYFbAOoAQgAQP59/Nj6"
        "ZfmA+C744vdj9xL3S/ce+HD5R/t3/Wn/HAEkA2UFOweKCIwJDgrRCRoJSwhpB00G9wReA2YBOP8C/ZH69fft9cz0AfRG8x7zIfSm9kb6uv1VAKUC"
        "MwXkBzgKmwvsC5YL2QqjCfAH3gWSA20BAABH/3X+9/wx+7n5e/g49xj2VvXY9Kz0OPWr9sv4YvtS/l4BiwQoCM4LTw4lD9wO/g3KDFQLQwlnBmED"
        "vABD/sj7gvlu9331KvTI88zzq/Oo80r04PVX+Eb7TP44AQ8E2AZoCWQLjwzYDEoMTAtiCoAJEQjWBUgDHgGJ///97Ptd+e72G/UK9JXzYPNa8wb0"
        "8PXP+Mf7d/40AU8EmQeiCtwM8A0XDsUN7AwkC5EIswW8Auz/sP3e+/P5Gviy9q71DvXv9Bz1ZfUo9qf3pfkN/M3+fQHwAzoGMQiQCUIKSAr8CdIJ"
        "kwmpCBYHWQXCAz4CXADY/RD7jvho9qf0n/Nk87TzevTz9VH4Z/uy/rABYgQSB5UJVQsMDNkL/grOCXwI9wYuBT4DPAFP/+L94/yO+8b5c/gM+P/3"
        "rPf99nH2vPYT+PD52Pvr/VAA2AJ6BUYIxQowDFsMxgvzCssJ5AdJBZ4CZgCC/pv8l/qc+P329fVu9Tj1V/XV9b/2WPin+jf9of/zAWoE8Ab3CAsK"
        "PgrtCZcJZwncCH0HbwUoA/wAJ//M/a78RPtu+bX3ivbM9Uf1MvXV9Tb3UvkM/O3+bgGWA8gFGwglClULbgvRCh8KbglECHcGTATuAYn/b/2d+9n5"
        "Y/h/9972X/Zg9uH2lvef+Fv6ufwl/y0B4QKgBIYGEAjQCPUI1QhrCMsHIgclBpQEsQLmAID/cP4P/dX6TviB9rj1ifWE9aL1U/b292L6Jf3a/2sC"
        "AAVkBxwJDApaCuEJwQicB5IGPwWEA4wBp/9N/pL96PzT+4P6dvnV+Ib4hvi0+NX4KPlZ+nP8tv6PABoCxQO6BaAH8Qh4CWcJCglrCDcHSwUEA8gA"
        "4f5w/TX87/rN+fT4Rvjg9+j3IfiS+Lr5m/uT/Tn/kwDpAZYDowV7B3EIbAjeB0IHrQYCBg0FlQPcAXwAov/x/gz+uPwO+7b5Hvn0+LL4N/jw95X4"
        "Mfob/AL+7v/MAaoDrgV7B3oIqgg9CGQHfwZ0BdUD1AEcAOH+3f3U/Mb7xfry+ZP5pPnH+eP5RPok+3n8H/7Q/zkBPgIcAzAEZwVTBqgGnwZ3BhUG"
        "egW6BJUD4AEMAJj+iP2s/Mj7qvqb+TX5cfnM+Qz6YPoM+zH84P33/wYCvgM5BXsGLAdAB/gGVAZOBUYEdgOUAn0BeACw//b+Ef73/K37PPoH+Zv4"
        "5/h3+Tr6Pftt/N/9j/8FAfMBwwLdA/0EtwUeBloGWgYlBsQFBgXtA78CjQFIAPv+jP3d+yr6+PiI+KP47vhN+fv5NvvR/FL+if+iAKgBjAJUA/8D"
        "eATMBAEF9ASuBFcE3wNZAw8D5AJuApEBiACP/7D+3f0D/R78QPuF+jH6fvpE+z78S/1D/iH/QAC2AdsCOAMhAwgDAQMWAy8D5QIqAn4BJAHoALwA"
        "mgBKALL/CP+Y/oP+l/53/h3+5P32/SP+Pf5Y/o7+xv7f/vH+F/8+/23/2f+ZAHYBIQJ2AokCngLDApUC5AEZAZEABAAz/3v+Kf4T/iH+Wv6W/tz+"
        "Tf+3//X/MAB3AKoArwCfAJ0AlgCEAJsAxACcAEEAMQB8ANwAEwHSAAEAK//e/gr/Tv94/33/U/8e/xD/Gv8R/w//Qv+q/yIAswBqAfYB9AGqAZwB"
        "nQFQAeoAmAAsAJ//J//R/of+S/4m/in+bP76/rP/TwCaAK8ArgCYAHEAKQDM/4n/X/8//zD/OP+I/y8A1wBJAaEBswFdAf8AzgCIABIAlf81/yH/"
        "Rv9L/xn/7P7m/hH/Zv+4//j/SQCZALUArwCcAEwAt/89/yD/Kv8x/1b/nP/w/1UApAC+AOsAUgGgAaUBigFdASoBCgHZAGYAwf8A/2H+Pv6X/g3/"
        "a/+v/77/n/+Z/8n//v8TABcAFAAWAAQAyv+s/8X/rv9e/0H/c//V/24AEwFxAZUBqwGPAUgBFQG8APH/Cf9n/vj9xv0H/of+3/4A/xj/PP99/+v/"
        "ZgDCAOkA8wD7AOsAowBOACsAJgAaABsARQCVAO8AJQEnARkBCgHoAL4AjgA5ANH/fv8x/8n+UP7m/ab9p/36/YL+Dv+V/x4AlgABAV8BhAF7AXYB"
        "XwELAaQAWgApAAsADwA1AHAAnwCmAKIApwCRAEMAvP8Z/6H+dv57/oT+cP5P/lb+gv60/hH/tf9sAAUBfgHTAf4B+AHHAYsBWAEfAdwAkgA5AOP/"
        "m/9T/xf/Cf8P/wf/Iv+D/93/2v+M/y7//P40/7X/6v+F//r+2P4o/7X/RgCaAJoAngAGAakBCQL2AaABSgETAdwAbwDZ/03/2v6J/mv+a/6M/gH/"
        "pv8DAPn/zP/I/wYAVwBwAEwAIQAGAO//4/8DADwAZgCdAO0AFQEXAT0BZgE7Ab4AFwBy/wz/5v62/lf++P3b/R7+k/78/lP/tf8WAFkAhADPAEUB"
        "jQFyAT8BKQEGAc4AnQBoADcARACBAKIAjgBDAMr/Uf8Y/xb//P6z/nX+cP6Z/tH+Cv9P/7X/LACZAN0A6ADhAPEABwETARgB8ACFADsAWgCYAKMA"
        "hQBIAP3/0f/A/4n/Iv+9/ob+jv7a/k7/rv/g/+7/9P8SAEYAZABVADQAKgA5AFMAhgDFAPUAEAEYAQYB1QCVAFsAMgAQANf/e/8P/6b+Uv4s/jr+"
        "X/6X/v/+jP8LAFsAkgDNAPsA/ADYAK4AjwBzAGUAcQB3AFYAHgABAA0AHwAZAAcAAgAZADgAIgDR/23/FP/t/h3/av9z/13/ef+9/xoAnAAEAQ8B"
        "6ADVAMkAmQBVACgACwDj/8n/3v/7/+3/w/+r/6//uP/E/97//f8MAA0ACAAAAAAADgAeADEARQA5AAwA7P/v//v///8KABkAGwAlACwABwDV/8r/"
        "0/+2/4r/hf+b/6b/lv9v/13/h//H/+j/8/8eAHUAvADCAJ4AeQBLAB4AEQAEAMv/j/+A/5P/wP8BACkAKwA+AHEAgQBGAPn/3P/k//b/DAAaAP7/"
        "xf+d/5P/s/8AAEoAdQC3ACMBbgFSAd0ATQDm/7v/mf9I/+v+0f7z/hT/Mf9X/3v/nv/I/+z/EABCAGIAWwA9AAsAzv+x/8f/6P/w/97/4/8qAI4A"
        "wwDRAOcA9wDrANsAzQCnAHEAOQDw/5b/UP8x/z7/Zf+K/6f/zv8GADUAQwA2ABkA7P+q/1j/Df/w/gn/RP+O/8n/3v/n//r//v/s/+//HwBkAJgA"
        "rgCrAJoAhQB6AG8AXwBZAFwAWwBDAAYAsP9v/33/1/8yAGIAdgBvADgA9v/T/7f/of/B//j/BAD3//z/CwASAC4AZwCBAFwAIgD4/8b/kP90/3D/"
        "c/9y/1X/If8U/0//mf/F/9X/4/8XAHsAygDMAKMAmACeAHwAQQAkACUAIwAgACgAJAAAAOT/8f8SABcA9//P/8f/5/8BAOP/nv9//57/0v/n/9L/"
        "xf/i/wsANwBzAJYAfABTAEYAPgAzADYAMAASAAsAHQARAOL/tv+T/3D/av+Q/7n/xv/C/7n/tP/H//T/DAD7//T/IgBnAI4AfwBmAH0AqwC6AJoA"
        "UAAAANP/wf+4/7//zP+3/4z/gv+s/9X/x/+X/4H/ef9i/2X/nP/s/0AAjgDIAOUA2ACjAHUAWwA9ACMAEADu/9L/0//J/6H/gf+C/57/xf/i//P/"
        "CgAiACQAFQAEAPr//f8RACAAEwAKAC0AXwB4AIEAbgA9AB8AJgAaAOz/yv+//7n/rP+J/2H/bf+v/+n/6P/D/8T/+v8nACwAHAAIAP//EwBFAGwA"
        "eQB6AHIAVgA0ABUA/P///xsAIAAJAAkAGwALANT/lv9a/yv/Ff8L/xP/Qf+G/8v/CAAtAEEAaQCbAL8AzQC9AKUApwClAGQACQDn//r/BwD4/+X/"
        "7v8BAAMA9P/Z/8D/uf/F/9L/y/+5/8T/5//3/9v/r/+e/8H/BgBBAFEARwA9AEoAfAClAJEAWwAmAPH/uf+F/1H/PP9p/7X/3//s/wAACQAGACIA"
        "XwB+AGgAVQBnAHYAZgA9APf/o/93/47/xv/q/+D/rv+I/6T/6/8SAAYA6v/U/87/5P8AAPb/1P/M/+L/+v8NACAAOwBbAHUAewBuAGAAcwCZAJwA"
        "bAArAPL/sP9m/zv/R/9q/4X/n//F/+r/CwA0AFQAVAA7ACkAPwBmAGwASQAeAA0AJQA+AC4AFAAJAPr/9f8RABkA9f/e/9X/l/88/xX/J/9B/07/"
        "Wv9z/5z/1f8UAFcAoQDcAPcABAETARQB9ACqAEgA+P/Q/9n/BQATANj/gP9b/3f/o/+r/3//SP8z/zz/WP93/4D/e/+e//H/PwBkAHIAegB5AIYA"
        "tgDpAPoA6gDRAL8ApQBlAAMApf9p/1j/Z/97/3j/Zv9e/3D/ov/e//7/CAAYADYAaQCtAMsAmgBMACgALgA1ACQA+f/U/8T/wP/O/+v/9//o/7v/"
        "gf9i/1z/Vf9O/0//Zf+k//v/QwB6AKcAvwDAAMEAwwClAF8AKwA7AFoAPAAAANz/zv/T/9z/xP+L/2r/if/G/+7/8//w/wcANwBVAEIABwDL/5r/"
        "Y/89/1T/m//u/zUAXgBeAEwAUwB2AIMAZABBAD4AVgBkADwA1P9t/1P/d/+j/9X/EAA1ADEAIQAiAC4AMgAvACMACgD9//r/1v+R/3f/pP/b//T/"
        "AAAHAAcAEAAxAF8AdABSABQA9/8EABEA/f/k/9z/1f/V/+b/+f8JABgAGwAWABsALABIAFUARAAkAP3/wv+P/4v/p/+4/7T/pf+c/6r/xP/P/93/"
        "GQB8ALoAwAC9AK4AgQBLABgA7v/f/+j/2/+u/4b/gP+Z/73/3v/y/+7/0//H/9///f8JAA0AAQDn/9z/6/8AAAkAEgAcACEALgBRAGcAUwA2ADkA"
        "RABDADoAGgDa/5v/cf9Y/2j/qf/1/yoAQwBNAFwAfQCeAI4ARgAGAPT/4/+z/5D/nf/C/97/8v/x/9X/uf+//9f/3f/V/9n/5f/0/wYABwAAAAcA"
        "HAAsADMAMwA5AFMAbABfAD8ANwA9AC0ACADq/8//tf+x/8P/0v/Z/97/3//Z/8v/sf+l/7z/5/8GAA4ABgAOADYAagCLAIoAcQBEAAkA3P/N/9X/"
        "4//u//T/9v8GACAAJwAhABcABQD4//L/5v/X/8v/u/+1/8D/yf/M/+H/BgAiADEAQQBNAEgANQAZAP7/6v/c/8r/u/+8/7r/sv/I//j/EAARACIA"
        "UQCGAJYAdwBLAC0AEADu/9P/vf+0/9T/DgA3ADEA+P+3/8r/QAC0ALoASQCy/1//gv/a//n/t/9O/xD/H/9h/6L/zP/r/wkAKwBMAGEAcQCFAIEA"
        "TQAbAB4ALAArAEUAcACAAH8AlACrAJkAWwARANT/o/97/2X/Zf97/5z/sv+z/6X/lv+T/5z/sv/Z////EQAxAG4AmACiAJ8AeQA3AAkA+v/2//r/"
        "9//Y/6r/h/98/4//vf/2/xYAFQAdADUAMQAHANz/zf/x/ysAQwAzABsA+v/j//3/KgA+AD4AMwAgAB0ALwA2AB4A+f/c/9P/1f/I/6f/ff9p/4z/"
        "0P/7/wUAFwA5AE8AUQBGADEAJAA3AFMATQAgAOr/w//I//P/CADz/+L/+f8SAA4A/P/y//j/DQAkACAA+P/L/7z/v/+8/7X/uP/I//D/KwBRAEgA"
        "NgA6AE0AUgBMAE8AUgA4APL/m/9u/3//nv+m/6H/ov+0/+X/IwBQAF0ASwAiAPL/xv+5/9T/9/8QACwASABTAFUAWgBSADYAHwAaAB4AGAACAPD/"
        "9v8SACMACADN/6H/pf/E/9z/4//o//f/BgAMAAkAAAD3//X/+v8AAPf/4f/I/7z/yv/p/wUAGgArADgANgAmABkAIAA5AE4ARQAoABwAJAAbAPX/"
        "zP+9/8X/0//P/7//uv/H/+H///8UABQAAgDn/9T/6f8VACwAKQAgABEA+//x//v/BAAEAAAAAwAUACMAIwAUAAAA9P/v/+//+f8UACsAKAAZAAgA"
        "8P/b/9z/5//w/wAAFwAhABwAFQAOAAEA9f/v/9//xf+9/8v/4/8DAB4AGAACAAcAIQAtAC0AMAApABUABQAAAP3/+/8AAAIA9P/n/+n/9f8JAB8A"
        "IQAMAPb/6P/i/+T/6//y//3/BgD9/9z/vf+1/8T/1//j/+3//P8MABkAJgAwACkAFgAPABoALAA3AC8AGAALAA4AGgAkABoA+f/b/9r/4P/c/9b/"
        "1//g/+3/9P/t/+n/8P/2//j/AgAXACEAHgAbACIAKwAtACgAIwAYAAcAAAAJABcAGAARAAgA+P/m/+D/4f/i/+b/6v/m/+L/5P/j/9z/3//w/wIA"
        "DgAPAAcABAALAA4ABQD2//D/+P8GAA0ABADw/+T/7/8BAAgABAAAAAMACgALAAwAFwAgABsADwD+//D/9/8JABMAFQAXABcADwAAAPD/6//z//r/"
        "9v/s/+P/5P/z/wQADwAXABoAGQAVAA4AAgD1/+7/8f/0/+3/5//t//j//v/9/wAADwAiACoAJwAkAB4AEQAJAAMA+v/0//H/7f/p/+L/2f/e//D/"
        "+P/w/+f/4//h/+X/7f/x//j/BAANAA0ABQADAAkACwAHAAoAFQAeAB0AGwAdACIAKgAsABwAAADu//j/CAAJAP3/7//i/9z/4P/p//b///8CAAIA"
        "AQD+//X/8P/z//r///8AAAQABQD4/+b/7P8MAC4AOAAoABQADQAWABoADAD5/+//8v/3//D/4//b/9z/5//0//T/5v/h/+7/AgAXACoALwAhAA8A"
        "CQAMABEAEQACAOj/0//T/+X/9f/6//r///8JABUAGQAVAAoAAQAAAP//+v/3//n///8KABQAEQAKAA4AFAAXABcAEwAIAAEA+v/p/9z/3f/j/+L/"
        "2//S/83/zv/Z//D/CgAdAB8AFwATABsAKAAxAC8AJAAaABsAGgATAAwABAD+//3/AAAAAAEAAAD1//D/9f/w/+H/2v/U/8j/xP/R/97/4//n//H/"
        "AAAWAC0AOAA2ADMANQA5ADUAKwAiABoADgAAAPj/8//n/9n/0v/S/9v/5v/o/+H/3v/e/+X/9/8IAAoA///3//j//P/+////AAAFAA8AGwAjACIA"
        "HgAdAB0AGwAWAA8ACAADAAQACQAHAAEAAAD+//z/AAAGAAMA+//y/+v/5//p//D/+v8AAP7/9P/t/+3/8//0/+//6v/r//P//f8GAAsADAAPABMA"
        "FgAVABEADAAFAP7/+//7////BAAIAAoADgAPAAcA/v/7//7/AQAEAAcAAgD0/+n/5P/l/+3/8//y/+3/7f/y//r/CAAaACIAHgAVAA0ACAAJAAoA"
        "BQAAAAIABgADAAAA/f/7//3/AAACAAYACAAGAAAA+//1/+//7P/t//D/9f8AAA4AFAAQAAoACQAKAAwADgAOAAwACAABAP3/+f/x/+j/5v/s//b/"
        "/f/7//T/8v/3////AwAEAAMAAAD8//r//v8BAAAA+//3//n/AAAIAA8AFAATAAwABgAEAAMAAQD///7///8DAAUAAAD8/wAACQALAAMA/P/7/wAA"
        "BwAMAAoABgAGAAYAAgD8//X/8f/w//L/8f/s/+r/8f/5//3//f/7//j/9f/6/wIACgASABkAGgAWABQAFQAWABQADgAFAP//+v/4//j/+P/1//b/"
        "+P/3//P/7v/o/+f/7f/y//L/8v/5/wMACQALAA0AEQASABEAEAAPABAAEgAPAAgAAQAAAAAAAQACAAAA+//4//v//v/9//r/+f/4//X/8//y//H/"
        "9v/9////+//5//7/BAAKAAoACAAIAAkACwAJAAYAAgAAAAEAAgABAAAAAgAEAAYABwAFAAAA/f/8//7//v/8//n/9//5//v//f/+////AQACAAAA"
        "/v/9//3//f/9//3//v8AAAAAAAD9//v/+v/6//r/+//8/wAABQAHAAgACQALAAwADAALAAcAAgD+//z/+//9/wAAAAAAAP///v/+/wAAAgAFAAUA"
        "BAABAAAA/f/8//7/AAAAAAAA//8AAAEAAwAEAAEAAAAAAAEAAwAEAAIA///9//v/+f/3//X/9f/3//v//v/+//7///8AAAIABAAFAAQAAgAAAAAA"
        "AQADAAMABAAEAAQABQAEAAQABAACAAEAAAAAAP/////+//7//f/9//z/+v/6//z//f///wAAAAABAAEAAwADAAMAAgACAAEAAgAEAAMAAgABAAEA"
        "AQABAAAAAAAAAAEAAQAAAAAA///9//v/+P/3//j/+//9//7///8AAAIAAwACAAAAAQABAAEAAQACAAMAAwACAAEAAAAAAAEAAQABAAAAAAABAAMA"
        "AgABAAAA///9//v/+//8//7/AAD///7//f/9//3///8AAAAAAAAAAAEAAgADAAQABAAEAAUABQAFAAQAAwABAAAAAAAAAP///v/+//7//v///wAA"
        "///9//z//P/8//3//v/+////AAAAAAAAAQABAAAAAAAAAAAAAQACAAIAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD//wAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=="
    ),
    "chirp": (
        "AAAAAAAAAAAAAAAAAAD///////8AAAAAAAACAAQABQAFAAMAAQAAAP///f/6//b/9f/2//j/+//+/wIABwAMAA4ADQALAAkABgADAAAA/f/6//n/"
        "+f/6//v/+//7//z//f///wQACwASABQAEAAIAAEA/f/5//P/7P/m/+T/5//s//T//f8IABQAHQAgAB0AFwAQAAoAAwD8//b/8//y//P/9v/5//n/"
        "9//2//f//P8GABQAHwAiABoADgAFAAAA+//w/+L/1v/Q/9L/2P/i//L/BgAcAC4ANgA1AC0AIQAVAAgA/P/y/+v/6v/s//D/8//z//P/8//0//n/"
        "BgAaACwAMQAoABYABgD8//P/5v/U/8b/vv/A/8f/1P/q/wYAJwBAAEkAQwA3ACoAGwAKAPr/7v/n/+b/6f/t//D/8P/v/+3/7v/3/woAJgA+AEYA"
        "OgAiAA8AAgD1/+D/xf+x/6r/r/+6/8v/5f8IADEAUABdAFkATAA7ACcAEAD6/+j/3v/b/9v/3P/d/9//4v/n/+3//P8YADwAVABSADkAGgADAPP/"
        "3//E/6v/nf+e/6j/tf/K/+3/HABKAGYAbQBlAFYAQgAqAA8A9v/h/9X/zv/M/9H/2v/i/+f/6v/z/wsAMwBaAGsAXAA8AB8ADgD+/97/s/+O/4D/"
        "g/+Q/6D/vf/t/yoAYwCEAIkAfABnAEoAIQD1/8//vP+6/8P/0P/f/+j/6v/n/+b/7/8LADkAZABzAGAAOwAdAAwA+P/V/6j/hP93/3v/hf+W/7v/"
        "9v84AHEAkQCYAJAAfgBjAD0AEgDr/8//vv+3/7b/vf/E/8j/y//R/+T/CwBCAHYAjwCBAFYAKQAKAO3/w/+O/2P/Uv9c/3P/kP+8//n/QQCEAK8A"
        "vACxAJUAagAwAO//wP/B/9f/vv+c/7j/5P/l/8j/sf/F/wcARwBuAIcAkQB9AFAAJAABANf/mv9b/zP/MP9F/2n/oP/v/0sAnQDPANwAzgCrAHYA"
        "MQDu/7//rf+p/6j/rv/C/9f/2f/M/7z/vf/i/ygAdQCmAK0AkABlADkACADL/4T/Q/8a/xH/Jv9U/5r/8/9QAKMA3gD7APgA1gCZAEsA/v/D/6L/"
        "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"
        "FgARAP3/7f/t//b/+P/z//H/9v8AAAcABwD8/+b/0P/M/93/9v8JABYAHgAfABoADAD4/+L/0f/M/97/BQAuAEEANwAYAPj/6P/r//j/AwAJAAoA"
        "DAAQABYAGgAcABUAAwDx/+v/9v8FAA0AAQDs/+D/6/8DABIADgD7/+j/5//5/wUA/v/v/+3//v8UACQAJQAYAAcA/f/2/+z/3//b/+r/AwAZACUA"
        "HQAAAN7/z//f/wMAIgAoABYAAAD6/wAABgD//+v/2v/W/+H/+P8PAB8AJQAdAA4ABAAAAPf/6v/j/+f/8P/8/w8AIwAnABgABwD7//T/9f8AAA0A"
        "EQAQAA4ABgD4/+3/7v/6/wUACgAGAP//+v/7////AgAEAAUABQAEAAEA/P/3//b/9f/y//H/9f/8/wIABwAGAP//+P/5////AwAFAAEA+v/1//z/"
        "CQAOAAgAAgADAAUAAwAAAP3/+P/5/wEACgAOAA4ACAD///T/7v/v//X//P8FAA8AEwAMAAQAAQAEAAYAAgD2/+b/3//p//7/FAAgAB4AEQAEAP7/"
        "/P/6//T/8P/1/wAABwAFAP3/9//4//7/AQAAAPr/+v8CABAAFgASAAsAAwD7//X/8//1//b/+P8AAAoACQABAPz/+v/+/wQADQAQAAwAAwD///7/"
        "/f/6//T/7P/p//D/AgAXACEAGgAHAPj/9P/2//P/6//o//L/BQAYABwAEQADAP7/AQADAP//9P/t//L/BAAXABsADQD9//X/9//3//X/+P/8////"
        "AAADAAYACAAEAPz/8f/r//D//v8JAA4AEAAPAAwACwANAAsAAADx/+b/5v/v//v/BwANAAkAAQAAAAcADwAQAAYA/f/9/wMACQALAAgA///y/+r/"
        "6f/s/+7/8v/5/wIADQAZACAAGQAFAPH/5v/o//H/+/8AAAIABAAHAAoACgAHAAQAAgD+//n/+v8AAAUABwAEAAAAAAACAAcACAADAAAAAQADAAAA"
        "/P/4//j/+f/9/wQACgAMAAgAAADz/+n/5//t//f/AAAHAAsADQANAAwACAABAPn/8//y//X/+/8AAAYACQAIAAYABQADAAAAAAABAAUABwAHAAQA"
        "AgD///n/9f/2//n/+//6//r//P8AAAcADQAOAAgAAgD+//z/+//5//f/9//7/wAABgAKAAkAAwD9//v//f///wAAAAAAAAEAAQABAAIABAAGAAgA"
        "CgAJAAMA/P/6//v/+//4//j/+v/+/wEAAwAAAPv/9//4//7/BQALAAwACQAFAAMAAgAAAPz/9//0//f//v8FAAcABQAAAPz//P/+/wAA///+//7/"
        "AAACAAYACQAIAAUABAAFAAYAAwD+//f/8v/y//X/+f/+/wUACwANAAoABAD///r/9//2//b/+f8AAAoAEQAPAAcAAAD9//z//P/6//j/+P/8/wQA"
        "DAAOAAkAAgD///7//f/6//f/9//5//3/AQAEAAYACAAKAAoABwAAAPr/9v/4//z/AAAAAP///P/7//7/AQADAAAA/v/8//3///8CAAUABgADAAEA"
        "AwAGAAcABAD///r/+f/6//7/AAAAAP7//P///wMABwAHAAIA/f/5//v/AAAEAAcABwAGAAUAAwAAAP3/+v/5//r/+//9/wAAAQACAAMAAwAAAP7/"
        "/P/9/wAAAAADAAYACAAHAAUAAgAAAPv/9//4//z/AAAAAAEAAQADAAQAAgD+//r/+P/6////AwAGAAcABQADAAIAAgAAAP7/+//6//v///8CAAMA"
        "AQD///7//f/9////AAACAAIAAgADAAQAAgD///z/+//8//7/AAAAAAAA/////wEABAAEAAEA///+/wAAAgADAAEA/v/8//z//v8AAAMABAADAAEA"
        "AQACAAQABAADAAAA///+////AAAAAAAAAAAAAAAAAQAAAP///P/8//3///8AAAIAAgACAAEAAAD+//z/+//6//v//P///wAAAwAEAAQABAAEAAQA"
        "AwAAAP///v/+////AAABAAAAAAAAAAAAAQABAAAAAAAAAAAAAAACAAIAAQD///z//P/9////AAAAAP///v///wAAAQABAAAA/////wAAAQACAAEA"
        "AQAAAAAAAAD///7//v/+/wAAAQACAAMAAwADAAIAAAAAAP//AAAAAAAA//////////8AAAAAAQABAAEAAQABAAEAAAD///3//f/9////AAABAAIA"
        "AgABAAEAAAAAAAAAAAAAAAAAAAABAAIAAgABAAAAAAD///////////////8AAAEAAgACAAEAAAD///7//v///////v/+//7/AAABAAEAAQAAAAAA"
        "AAAAAAEAAQAAAAAAAAAAAAAAAAABAAEAAQAAAAAAAAAAAP////8AAAAAAAAAAAAAAAAAAAAAAAD/////AAABAAIAAgABAAAAAAD//wAAAAAAAP//"
        "//8AAAAAAAAAAAEAAQACAAIAAQAAAAAAAAD/////AAAAAAAAAAAAAAAAAQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=="
    ),
    "hala": (
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAD/////AAAAAAAAAAAAAAAAAAD//////////////////////////wAA"
        "//////////8AAAAAAAD//wAAAAAAAAAAAAAAAAAA/////wAA/v8AAP///v/+/////////wAA///9//7//f/+//7/AAAAAP///v//////AAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAP7//v///////v/9//v//f/9//7//f/+//7//P/7//v//f/////////+//7//f////7//v/+//7/+//7//z//P/9////"
        "/v///wEAAgD///v/+f/6//r//P/5//n//P/8//z//P/8//z//P/9//3/+v/9////AAABAAAA/v8AAPz//v////z//f/9//j/+v/7//n/+f/7//j/"
        "+f/8//r/+v/7//7/+//8//f/8f/x//L/9v/2//X/9v/3//X/9f/1//z//f/9/wAAAgACAP7//v8BAAIACAAKAAEAAAADAAQA/P/6//7//P/7//r/"
        "+v/6//z////5//b/9//+/wIADQANAAkABwAGAAQAAAAFAAQAAwAAAAAAAgAHAAkACAANAAwADAAOABAAEQAXACAAJgAcABgADgAKAAwAEQAQAA0A"
        "CwATABQAFgAZACEALQA0ADAALwAyADsAQwBFADwAQABDADoAMgAuACgAFAD1/+3/7P/n/9f/yP/C/8X/xf/E/8f/0v/f/+b/5//u//3/CwASACMA"
        "LAA9AD8AQAA9ADYALAAZAAIA9//0//D/5v/b/9P/0f/T/87/x//B/8D/wf/H/8f/zv/T/9z/3f/b/93/6P/x//L/8P/2//3/+//8//3/CAAOAA0A"
        "EwAVABcAIAAtAEEAUABYAGkAfwCSAKwAxwDrAPcA2gCmAFgA9f9t/9b+a/53/gL/q/8vAKUAFwGIAbgBWgGcABUA9//d/3n/Fv8N/2H/ef9a/zX/"
        "QP9K///+Z/4E/gf+Uv7M/mr/JwD+AKMB7gHbAWwBuQD7/1H/0f6L/m7+fP7D/hj/ZP+s/+X/DQALANr/n/9//5D/rP/T/xQAZQCeAKEAdAAmAMj/"
        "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"
        "nfka+lX6e/rE+iD7cvug+6f7nPuN+3/7cvuI+6z7p/uV+4L7S/vg+lL60PlQ+Z34tve49rD1jfQ/88HxQvC77j3t3OuB6h3p2+fH5sHln+SE46ni"
        "S+KI4lrjU+QI5ZLlVeZN5wvokuhm6QTrH+0571PxtfPb9sz63f6IArsF+gh0DLIPMxIAFIEVAxdhGD8Zihm0GSsa3hqCG9Mb8xscHGYcshy8HGQc"
        "5huCGyMbeRpiGQ8YvxaLFS0UjxLOEDoPDQ4aDQoM1wq6CcQI4AfFBj8FrANBAjUBOAAE/6z9mPzn+2f73/pg+ib6Nvpc+nf6YPpG+mT6yvol+0v7"
        "TftR+3r7rvu3+2j7+/qv+mv6+PlD+Zn4K/jR92j3sPaz9Zr0n/Op8k3xhu++7Trs2upv6QDow+a05cTk6+Mz47XinuId4x/kQeUj5rXmUucL6NDo"
        "suna6nXsm+7v8Erzz/Xg+Ir8egA8BLIH+QomDjQRyBO9FSQXPBgcGcYZJhpVGoUa3hpkG+QbJBxLHHMcshzRHKQcSRzVGzgbXxpGGfwXgRbdFC8T"
        "dxG/DxoOoQxkC1oKawmCCIQHeAZoBW0ERgMcAu4Ayf+h/qj9vPy/+6H6pfn9+J/4lPjN+Dn50flz+vv6TfuA+8z7IvxK/DD8wvsl+3b6+PmT+QX5"
        "RPiA99v2SPaP9Yv0gvNi8jLxye8I7jvsp+pH6e/nhuZB5UXkduOp4uvhYuEx4X/hbuK54/7kKuZS52voXulR6pjrOu0Q7xDxcPMx9n75l/1vAlwH"
        "vAuKDwgTMxbWGL8a4xuJHPAcQB1eHVUdPB0oHUkdeh2sHaIddh1LHSkd3BxCHGQbYBo5GcwXMRZiFGESZxCIDsUM5goJCWMHMwZIBWAEhwPJAk4C"
        "AQLDAV4B1ABTALv/Fv9c/ov94/xW/B/89/vE+5H7bft6+5T74vtz/AH9nf0W/lT+OP7x/Xb9mfyB+1L6Jfn399L2+fVg9cj0N/SE88Xyo/FU8CHv"
        "5e1f7Jnqq+jL5jfl3uPN4szh2eAi4K3fgN+S3yXgGOE34nHjuuQj5q/nn+nV6wfuMPCK8k/1cfjY+3f/JAPgBn8K3A3hENQTvxZGGRsbRRwmHegd"
        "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"
        "3fjL9mj2qPeJ+qf+AQPqBjAKvgysDqAPXw9ZDooNTg3NDB4MfQsCC1IKcgm5CD8IJgiTCE0JgwobDOMNtA8vEfwR7BFaEVcQ0A4HDf0K/QiQB90G"
        "AQdJB50HWgg5CUEKSgsJDM8Mng1NDscO6Q43DycPhQ6mDVQM2wo0Cd0HwQaQBbQEsQM3AqoAUf+k/tv9B/3p+7X6Gfrm+dX5hfkk+YD4lfeS9q31"
        "kvRh82ryrPHO8LPvRu6f7JbqhOiT5qTk0+JG4Q7gQd8E36/fDOGu4mPkYebg6XrvjfaU/TQDqAdwCtoKEwmIBToBw/wj+Zr2RPUA9mH4vfvl/mYC"
        "hwZoCgcNEA5aDsUOgg/QD1wPCw5oDOEKMgksB1oFhgTXBKcFwQZICHsKSA2qD0ARnhFaEYkQFA9hDWgL2QnLCDMIIAjUBwIIKAiBCB0JJgqQC8AM"
        "1Q0xD5UQ0RE3EhISahEAEGkOqQzvClwJOwjDBzgHPwZ6BcUEsgMJAg0Ab/4X/Uj83vsB/Mj8xf1w/pL+JP47/cr7m/kd93D0QfKw8LTvFe957qft"
        "buyD6groyuUE5IviR+Fu4E/g6+AN4pvj+uQA5gPnGOnZ7Ub0oPoZAPkEVAgCCcoH1QR9AOb7jPhj9vb0nPVE+MP79v4SArgFdwhdCqwLSgxxDVEO"
        "rA6rDiMOTg2VC2oJaQenBWQEyQPaA8UEagbWCAoLvwwsDkkP3g+wDzcPkQ4BDsgNSw2jDOULKgsdCq0I2QfCB2gIXAmUChMMOw3MDlkQiBHuEc4R"
        "wBGbETsRqRCaDy8OgQzNCrMIKQbDA50Bpv8Q/jv9PP0D/ij/JAAhAfsBAQNnA9sCjgFc//j8bPoG+Kn1f/Pd8QvwRu537M7qHell5xnmB+U35OPj"
        "euNE49fit+Im4xHj7OKh4k/jjuYz7NXzXvtFAt0H/AmuCeUGfwLo/YH5Bfdn9Rb1CPc6+Yv7ZP3u//ICiQXTB+sJ6Qv1DW4POhCYEN0P+w39CqoH"
        "3QQGAy4CMgKZApEDJAXcBroIHQo2CwIMdQzjDDwNzA1TDlsOTw6ZDXYM9go0CYQHHwb5BdoGPAgMCrcLng16D/cQ5BFKEsMS0xJvEgMSuREREWMP"
        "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"
        "VwRDBSMGAQfPB5cIRAnrCXwK+QpqC8sLIgxgDJcMzAzvDPUM+wz6DPIM2wy5DJEMYgwzDP0LwAt6CzQL8gqlCkQK0wliCesIbAjkB1MHwwYtBo8F"
        "6gRHBJ8D9wJUArwBLwGiACQArP88/87+Y/7+/aX9S/3u/J78UvwM/Mf7jPtR+x/75fq2+ov6YPo3+iT6FfoM+v358fnr+eT52vnS+cv5w/m7+bP5"
        "qfmm+aj5pvmY+Zb5lPmN+Y/5lvmZ+ar5ufnF+c/55Pny+Qv6J/pJ+lv6gvqj+sT61fry+gf7BvsK+xL7HPse+xj7Hvsf+xz7EPsc+y77P/tY+5H7"
        "1PsW/GX81PxK/cb9Rf7m/or/JwDHAHsBMQLVAn0DFgSnBDEFqwUhBo0G8AZCB48H0wcNCDwIaAiJCK4IzAjpCAgJGgkjCS0JNQk6CS4JJwkVCQAJ"
        "3Qi1CIgIWAgiCN8HlAdKB+wGkwYyBs0FXAXsBHkEAwSJAxkDqgIyAsIBTQHjAIYAIQDC/2r/Hf/S/or+Tv4Y/uL9t/2U/XL9Sf0o/Qv99vzd/M38"
        "tvyv/KL8j/x5/GT8Ufw8/CP8Dvzy+9z7y/uv+5D7dfti+1n7R/s8+zX7Mvsz+zf7PftC+0j7Wfth+3H7e/uK+5X7nvuo+6v7sfuq+6T7nPuM+4b7"
        "fvtu+2b7Xvtg+3D7cft/+5P7s/vU+wX8RvyK/Mj8GP1v/dP9Ov6j/g//iP/3/20A6ABnAd0BRwK0Ah4DgwPlA0EEmgTgBCsFeQW9BfsFOgZzBqoG"
        "1wYIBy8HYAeJB7AH1Af0BwcIFwgqCDIIMAgnCBcI/gfgB7wHjgdcBx8H2QaTBkYG6wWSBTsF5QSGBCsE1wOAAyYDwgJtAiAC1AGDATgB7wCoAFwA"
        "DAC9/3T/K//i/pX+Tf4E/rj9d/06/fj8ufyC/FX8LvwE/N/7t/uT+3H7W/tJ+zP7HvsQ+wP7+fru+uv65frj+uX67fr3+v36Cfsc+yn7OPtB+1H7"
        "YPtp+3b7hPuJ+5P7mvup+7X7wfvR++H76Pv8+wn8FPwi/D38Vfxv/IT8ovzB/OP8A/0y/Wf9mv3P/RT+Vf6b/uX+N/+O/+v/NwCNAOEANAGUAe0B"
        "NQJ/AsMCFANdA5sD2gMTBEsEgwS2BOQEDAU4BWEFjAW6Bd0F+QUWBjMGSQZWBmUGcgZ0BmwGZQZVBkYGJgYPBugFxAWOBWUFMgX+BMYEhQRGBAcE"
        "uwN+AzsD/wK7AnMCLALzAasBZQEqAfAAowBjACYA8/+x/3r/PP8G/83+lv5r/kL+Dv7g/bT9nf14/Vb9Of0m/Qr99/zo/NX8v/yw/KL8nvyR/Ib8"
        "fvx+/Hf8dfxx/Gv8avxy/Hv8gfyQ/J38pvyx/L78zfzZ/Of88Pz5/Pn8Av0J/Rf9Hv0k/Sn9L/01/Tj9Qf1L/Vf9ZP1y/YD9iP2m/bz90/3q/f/9"
        "Hv5E/mT+iP6s/tT+Av80/2X/oP/Q/wEAPQB2AJ4A1AAKAT0BbAGbAcMB8QEcAj8CYAKIAqcCywLsAgoDHwNAA1sDdAOFA5gDqwOzA74DzQPXA9ED"
        "xgPBA8ADugOmA5UDgQNwA1MDQAMkAwgD4ALCAqUCgwJhAjsCEALoAbwBmwF1AUoBHAH1ANcArgCMAGUAOgAXAPT/z/+t/5D/cv9Q/zT/Fv/9/tv+"
        "t/6m/o7+d/5i/kv+Mv4Y/gP++/3t/d39zv3B/bT9p/2h/Zn9lP2O/Yj9jP2E/YP9f/2J/Yf9h/2B/YD9f/2H/Y79jP2U/ZD9kP2T/ZL9mP2f/aT9"
        "qf23/b/9x/3T/d/99v0A/gj+GP4p/jr+Q/5f/nL+hv6g/rr+yP7Y/uz+Cf8b/zH/R/9p/4f/nv+1/9L/4f8AABwANQBPAHAAjwCnAMIA3QD0ABcB"
        "MwFUAW0BiwGiAcAB1gHpAQkCGgIsAjwCQgJVAmYCcgJ/AocCkgKfAp4CoQKdApwCkgKPAogCfQJwAmcCVQJIAjsCLQITAv4B5AHJAbQBnQGEAV0B"
        "QQEoAQ8B8wDRALMAjwBuAFUAOAAYAPr/2v/A/5n/fP9W/zj/Hv8B/+D+yP6z/p3+i/56/mT+T/4//jT+KP4b/hD+B/7+/e794v3X/dL90P3J/cD9"
        "vP3A/bn9u/3C/cH9zv3Z/eb97/3x/QT+FP4j/i7+Of5K/ln+av55/oT+lf6e/rP+wf7M/tn+7/4B/w//Fv8w/zH/Qf9c/23/ev+Q/6D/r//B/9f/"
        "7v/+/woAGQAnADIARABNAFgAaQB0AIUAlgCjALUAwgDQAOIA7QACARIBJQE1AUMBVQFpAXgBjAGWAaMBsAHCAc8B2wHgAfAB9AH4AfwB/wH+AfUB"
        "7gHqAd4B0gHJAcIBtgGhAYsBfwFnAVUBOAEbAfUA0QCqAIgAZQA9ABkA///o/83/tP+a/4f/cP9c/1P/R/86/yL/DP/4/u7+4/7M/r7+s/6g/pf+"
        "hv50/mP+VP5G/kr+Qv5D/kT+Sf5F/j3+RP5K/k3+Vv5U/l3+Zv5l/nD+df51/nz+hv6U/pr+rP6//tf+7f4C/xT/KP8//1//d/+P/6H/qv+6/87/"
        "4f/6/wcAGAApADsAVQBjAHAAiACYAKoAvADRAN4A+AANARgBIgEuAT8BQgFJAVEBWwFeAV4BXgFiAWgBaQFuAXUBfAF6AXoBhQGJAY8BkgGUAZEB"
        "iQGHAXMBZwFSATsBIAH4ANsAugCRAGkAOgASAO7/yP+o/4z/cf9d/0L/L/8W/wX/9/7Y/rv+o/6K/m/+Vf49/iX+Df75/ef9zf2y/Zj9i/2A/W/9"
        "Wv1O/Un9Qv1B/UX9Qv1K/VD9Uf1b/Vr9Xf1o/V/9YP1s/X79h/2Q/aH9r/24/c794v3r/fr9Cv4V/i/+Tv5X/mb+eP58/or+l/6o/rH+y/7i/vT+"
        "Cf8R/yL/O/9Y/3T/lf+m/7D/3P8DABAAVgBhAJoAtADgACMBVAF0AZIBqAHjARACNgJpAp4CvwKlAscCEwN2AgID5QJfApoC/gKVAoUD0ANtAx0E"
        "SwSpAyAEDwStA/cDoQNqAwADZALdAboBkwHoAcEBigG8AaUBkAGjAagB3wHeAfQB3gHfAX0BbAFVASgB6wDDAGwAVwA5APr/4//p/83/2v/q/+z/"
        "6f/O/3r/Nf/l/nz+Av6Q/en8hPwX/Lb7aPsx+xP7CvsF+zr7W/tx+5v7+Pss/JL8Dv01/Wz9x/3T/fn99f3l/Rb+6f3Z/dD9t/2p/aL9sP3S/dr9"
        "y/0O/iL+OP5q/n3+lP7Q/vT+Af9A/1r/iP+9//D/NwBYAJMAtADxAB0BbAHHARICWwLKAgoDSAODA9MD6wMbBEcEagQkBC4EJwQlBBQEVgRUBIQE"
        "swQHBfsENAVZBVgFegVFBVAFawVOBT0FAwWuBNMErgSrBLkEpQSqBGYEeQTzA7kDkANYA4cDMQMHAwcDtAJYAjQCOgIQAg0CBAK/AYoBUAEqATcB"
        "HQE0AQoB1gCOAIQAuv+X/3//R//X/o3+OP6v/Wv95/xx/Pb7TvtX+8z6Mvom+nz5T/nP+Lr4xPho+DX43/fk96f3Yfdh92f3Hvd094H3v/d898/3"
        "NPgQ+HH44fgO+Zr5L/rf+ev6aPpB+4z8QPzK/AT92P6r/Pr7Mf/l/H79Rv0IAZIAD/+bAcn/6QDHAZH/mwCaAcMAxgA5AJwASgBpAZIB4wNkA5wC"
        "fQThAw4EMwOBAkoDfgIUAkIDfwPQAqQCsAN9AxkD8QJVA9kD4wQrBU8GagayBugGHwfNB6oI1weCCJcIGgjYBwAHVAZcBgYGJgYYBmkFoQWwBX8F"
        "NAZnBi8Hygc5CDQHRQe3BqIFPQa2BggF7gRIBJAEIgRCAtoCYAFYAfsBsQDXAFEAff+G/tj9B/4b/YT9rv3e/LP7C/uS+hr6A/mu+GD5xvhd+Xj5"
        "u/ri+uH60Psk/Db9ov09/p4A9v0fAOcB5/8hAE4CFQJNAFkCcQMRADf/Gf1F+kD7d/tX+7j6i/tb+nz7bv7J/rj/Xv0X/lkAVP91/lT/vPw0/BH9"
        "rPyM/i0Adf++/qn/nf/9/wIBkQBBAcsCEgP9A9wD+QKcA90CbQSxBTwEPwZVBXoENgTaBB8GqQeFB+EKkgnHBCEMVwhtAZYChgHD+6YA/Pkw+1H0"
        "CPQ29hn3pvg6+uT5r/wbA9T8b/ns/+cBngACA5QEcQJx/jAEZQWs/sX9QQJ7Al4CtACqAXf8xfy4/3n5zP9vA6T8Kf+F/LL/dP3Z+ur9AwNGAJEA"
        "NQPmBB8BIgGABBYFTAWQAvcDNgf1BBoEwgIsBi0DUgJDBBMFiAKc/ycBV/z3+o39RP3k/Ln7Qv5F/638nP8D/gn+hQBMAjUBlQREBF8EnQSTBk4I"
        "OwwuCh8JAgwzC+wJAAl6CcwH9gfuBzcHAwc3BoYFQQO5A9YFsALtARgDhwJLAxcBVf+5AUICHgMSAewAVwasBbz/UAMLB9IFnQXLBygJbAr5CNsH"
        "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"
        "7QcZCDgIJQgdCDMIUwg9CEYIgQjJCOIIygjLCPEIAgn+CAMJBwnzCNwI0QioCHgIfwh7CFAI7AeZB5sHuwdhB9kGkwZ1BjQGgAXaBGYE5wNIA5gC"
        "4wEmAY8AIACz//T+Gf6x/aj9Xv2X/Pv75fvA+zb7mfpZ+mz6JvqL+T75RfkG+az4a/hY+F34Kvj59y/4Yvgq+OT3IfiD+H/4Wvh9+OP4DfnZ+Lf4"
        "9fhH+VL5avmr+ef5DfpY+qz6yfrD+ur6RfuL+4T7gfvE+yT8J/wh/EH8XfyF/ND8Gv1D/WX9k/3k/R7+af6+/jL/w/8pAJ4AOgG0ASgCtQJIA+YD"
        "cQTXBFcFuwUJBkEGlgb3BiMHVgeIB50HlAetB9YH5gfgBxkIYwhgCC4IAQj3B+sHxAeTB3cHQQfmBsUGnQZ7BkEGDwbXBcEFjwVWBRIFzASuBIIE"
        "BASAA20DUgO5AkQCDALjAXIB7wB0AEcAJABl///+SP8K/17+GP5Q/gz+Xf37/Dr9Wf3J/C/8Svxv/AH8QvtL+7r7n/s9+wX7//rb+q36t/p9+lf6"
        "xvrU+kr6rPkA+gP7C/rN+Nb5/Ppg+i352fkO+wj7K/qM+v37W/z1++X7h/xe/WD9e/0B/lr+of6q/sv+Iv+L/8P/DABnALgADwFyAZ0BDwJVAlsC"
        "pwJEA4YDpQN7A8EDQwRkBDQE8wSqBZwFHQVXBRMGJAalBdQFIwdtB8YGUQZgBssGaAa/BWAG5AYfBl0FzgU5BmAFmAS8BXgGYQWwBH4EyQSOBCME"
        "UgTzA5ICFQMwBf4D/gCmAZUDtQOlAS8AUAG8Ac8A3ABuAID/h/9h/+z+uf6g/Vz9RP4K/hb9H/yE/D79Ofyo+1H7zvo++zP7zvk8+bL5/vk4+SP4"
        "ufg4+T346/a190v5zfhC94T3UvmQ+Y73M/f4+CT51/fY9xj5dPl5+FL4uPke+hv61vqW+zD8cPyb/KD9Of4x/pj+qv9hAKMAwwBFAb8BfAKnAkQC"
        "tALTA4EEjgRzBE8FywWNBaAFdQa/Bh4GFwZHBxEHCgYaBioHBwdaBpcGdQdUB3sGrgYHCGAImgf8BtAI/gi9BoIGxwcqCEMHaQe3B1MHuQacBn0G"
        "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"
        "iwtjCm4IsAZjBd4D1QJUAoEBXQB5/zX/D//B/gj/IP9F/0H/wf+YAHEBpgGdAkUDnQN4BIIFMAb0BssG9Ab5BkIHPwd7B/MGOQb1BREFbQR5AzQC"
        "XgHs/5r+TP12+5/55/f09cfzo/Gh77ntPezQ6qTpVuh95sjlPuby5tzl3eTN5EPmOOde6K7oJOmN6g3svu/e8XfzbfUE+PX6tv4oAp8E5QbDCE0L"
        "IA4kELsRGxPGE4oUuRWJFgUX8hZKFgIWYhXuFCgUVxP0EW8QBg/qDaYMQQsNCjUIxgYCBd0DIwPbARgBEQB5/+3+AP8r/5D/Lf9H/8T/igDHAacC"
        "ZQOLAxME2AQzBh8HwgfJB5cH1wdvCBIJTgmsCDgIpQeOB1QH+wbABacEJAPWAZ4A/f4V/Xv6J/iC9kH0D/KH787tEuxh6ovo/ua85anlo+W65Prj"
        "p+P941nl8uWD5oXnDOgT6bnrUe578F/yjvMw95r6ov2yAPYCtQUQCNsKGQ1sD48QNRJZEyoUBBWLFQgWFRa8FTQVtxQVFIgTsxIPEaYPOg4MDQ8M"
        "cQrnCFMH9wWZBIoDrQLsAccAjv9e/yz/Zf9R/5X/n/+f/w4ARwF8AtwCWgO2A3kEVAVzBisHpweVBxYIwAhYCXwJdwl5CUkJKAngCN4IJggUB24G"
        "bgVGBOACYwFZ/1b9KftS+TL3K/Td8Wnv4+0p7FfqNeiu5mbmIObZ5Vnk5OMh5LHkfOUG5pTmy+bC53rpuuuF7Q3vEPEs8yL2Qfmn/D3/sAEtBAAH"
        "pwkoDC8OkQ/IEPERHRPkE4kUtBR4FOsTzRO6E1MTaRIlESsQEw83DvAMmwsHCnQIlgc4BhkFCwT9AvEBHgGtAHQATAD2/xMATACrAPgAqQEzAmcC"
        "NAMDBDgF7wVWBusGhAcoCIsIKQmhCckJqAmjCbYJfwkzCaoInwjnBycH5QXSBNEDxwIrAYr/kP2H+4H5n/dY9RHz/fAY76nt+evw6ZDoLOdq53Pn"
        "IeYP5XzkPeVu5oPmyuaj5nPnUOj86uTsPO4h79Hw5vO99+76JP3n/p8BjgSyB0cKAwyIDe8OUxBUEVkS9BKBE28T5RK4EoMSSxK3EcwQaw8ZDhIN"
        "VwxGC84JVAj1BuIFGAUgBD8D+wEtAZgAeQBWAD4AOAAdACQAFQHkAckCNwO3A4EEkAW0BsEHUAi1CBoJtgl9CiULNgvWCqYK1woaC9IKOQqJCUIJ"
        "0Qj2B/oGkwVjBDcDQQKYAGD+PPxN+qn43fZU9PvxsO8a7iDtKetP6dzn3OfC5+Dmi+VI5aTlAOba5gnnROdT55zoxOrw7NPtRe/18KXzl/YM+lb8"
        "Uf6kAPID6gbfCAwLYAyIDSEPaxBvESYSPhKlEoYSPxLLEaYRKhGNEK4PPQ4jDbQM6AvVCj8JpgdRBpoF1QTWA2kCXgGuAFQAcAAmABwA9f8XANcA"
        "egEeAtYCywOWBNoEoAWxBjsIoAnKCYAJ1Am9Cu4LRgwpDIkLRQtVC2ELYgvTCgwKNQlvCPIHwQboBd4EFwOhAdL/C/5w/MH6l/is9ln0+vE58LDu"
        "RO3F6j/pDegk6OLnhuZu5d/kHuUG5nnmhuYa5p/mx+eQ6Rnrb+w67aruFfFt9NT32PmE+5b+8wDZA84GwAiGChoM7g0TD5UQSBFsEn0SVxJRErES"
        "VBI5ErMRvRAFEP8OGw6MDVkMogpSCRYICQftBQ4FoQOLAncB3QBYAAcArP9X/9T+P//e//wAnAHMASwCWgOEBKkFnQYKB/8HoAiECXsK7godC38L"
        "jwsDDMgLuQtLCxgLoQq9CiQKAQmaCNkHgAdtBhMF5gOEAiUB1f+v/S38Evrp91P1k/NN8XLvd+3J663p7+cu6LDnZebo5FjkxuQA5XPl2OUo5v3l"
        "A+fk6PHqPOyK7Yfu7vDX84L36Pn3+yX+rwAeBC8HnQk8C4sM0w15D/MQKxKNEloSMhKcEpkSPRLMEScRTxADD6wNQQ17DDkL2wlQCAkH6QUmBS0E"
        "TwMNATIAmP+W/xX/3P4n/u/9b/4z//f/4QAhAdMBbgIDBP4FIgfNB+wHuwgyChsM2AyjDDsMvAwCDWQNew2SDZcMrwvzCqMKOwqnCUsIjgZwBUIE"
        "rQOJAtIAqf4g/cP7b/oE+Qb30/TA8szwue/A7gbtLeuK6RToGejr56jngOaM5VXlXebh5kPnHedo5w/oeel+6yPtE+4J7w3xo/Oz9gb5Q/so/YT/"
        "YQItBQgIZgn8CmkMAA6DD6cQbRFyETYRURG/Ea4RzRDND0oP3g4FDgMN6AtxCpMJ+AgCCK4GSAVFBHIDxgLgAUEBYwC7/9H/s/+I/xz/sf6r/w4B"
        "zQEmAkACNwNYBK0F9QYXCLgIBAk+CikLSwy7DDANdg1nDWUNrw34DbUN1wwKDDALCwukCokJLwjtBucFIQXZA3MC3gCQ/w7+d/zJ+mf5jvfL9d3z"
        "3vE08HDuZu0y7Krq4eii54Lnwecw5/nlauVx5RXmxOY950LnVOdQ6Ebq1esb7U/uwu+98Rv01faz+df7iP0nACADiQWoB6QJTAstDG4NDw8aEE0Q"
        "qRCQEI4QXBBAENgPNA9xDrgN0gwBDB8LGgoMCQEILgfjBSMFowTgAy8DMgJxAf8A0wCHAHgAGAD6/xIAkwD7AOQBgAI/A88DhgSXBdcGigeZCDsJ"
        "gwl3CpgLoAyiDKgMCw16DXINlw0WDaUMVAzXC88K/Ql7CSMJ4Qd1BiQFTQTuAusBnAA1/+/9K/y4+kP5uPeG9m30YfLC8HTva+4q7a/ruelD6Bbo"
        "0+gl6OXmk+WQ5VDmYefI5zrnGef758nppesO7c/tHO/w8Kzz0/Yd+SL7Fv23/7gCSgUuB9MIbgpPDGMNrQ5gDyYQixCYEGcQ+g9oD0sPGQ/wDYUM"
        "qgsAC6sKvwlBCFQHGgZtBUUFdQRvA4YCvgGXAVMBVwHOAFYAPgDTAPIAPQHkAVYCpgJLA2wEkgVLBvIGnwe7CPsJKQuvCxoM9Ax7DR4OUQ7DDu0O"
        "kw51DlwO3Q04DY8M/wsZCy4KgghkBy0GOgV1BMkCtgBS/1/+DP3Z+0v6wPhv97r1YfT88p3xY/Bo7u7syOsf61DqAum659Pm1uax547nf+bd5ZDm"
        "hOem6E3psunn6cnqXu3v73rxnfJO9Iv2mvmk/C3/3ACRAugE6AfNCVYL2Qy+DYwOsQ9yED0R1BCoEFgQVhDOD80O5g0wDaMMPAsiCvoINwiWB70G"
        "twVyBNADTgMQA2wCpwE1ARoBEgFRAekAygANAbEBeQK9AoYCNANdBHwFcAa2BiMHIQhFCX0K3gojC2YLFAw/DesNmA1aDUgNnA35DcQNBQ0lDGcL"
        "DgulCrMJ0AimB5AGpQV1BJYDsgIeAVv/Rv4w/WT8OfvR+TH4lPaO9Qf13fM38orwQ++P7mjteOw+6yvqhumm6BXofudT58/nA+gf5wLnPOeK6O/p"
        "oeoV64Pr8+xg78DylvRs9Uz2xPjH/GQAPwJXA1IEyganCewL2QxODdwNQQ9GEKQQgBAfEOwPtQ9ZD6IOWg2kDAkMUwvuCXUIcwfnBkUGTwUgBP0C"
        "hAJ4At8BRQFnABwAFQA8AEwAQABQAGYACwHFAYYCYgPIA0kEFwUtBlcHLwjUCGUJ8wnCChkMrgzRDO4MQA33DRgO6A2XDWwNSA00DcAMrQvVCpsK"
        "SgoSCY0HWQarBboEgQMXAqAATP9M/lT9UPwZ+9z5ffhx9172fPWK9NnzZvIG8d7vHO+B7pftPexX64jqSurm6enoFehs6IPpten26GzoRumz6uTr"
        "ZO387TfuY+8S8mX1Oven98v49fp9/vIB9wOVBJsFhAdLCkIM8AyLDQUOhA7DDycQKxDgDy4PtA5TDocN6Qw8DDwLGQrDCJgHEAdzBpkFeQRwA7AC"
        "ZAL5Ab0B9AAqACsAcgDaAEIBVgFjAZgBFgIzA8gDRATKBHoFBAbQBrAHgggZCWUJ/wldCtcKzQs/DBgMIwzSC98LEQxEDIgMEwyPCsQJ/AlnCtwJ"
        "UgjdBroFCwXCBO8DtgF0AGv/qv6e/U782vrr+b/4S/g+9zD2BPUq9LnzAvNZ8m/xnfCq7/juUe7G7RPtGOxR6/vqj+om6kzp2ehJ6UPqS+q96cLp"
        "q+pn7Nbtcu4D7wvwDfJc9On2YPju+U77sv24AE4DtwTlBdYHtAlyC8UMyw3FDj0PKBCZELwQrBDkELUQyw/yDlsOxg0DDaEL3QqQCUsIyQe5BpMF"
        "/wQIBIkDsQJZAswBqgEtAWgBHwFDAZMBuwH3AZAC3gKAA/AD9ASFBc8FfwYSB3gH2QefCEwJVQmPCcIJdwriCgkLGgvgCsEKtwocC6gKFApZCfUI"
        "owjWB2EHXwZABRQESwPUAnABWgBi/1T+Nv1X/Ln72vr6+cj44PdU95v2U/bM9eH0cfTL85nzY/PE8gHymPEv8aXwDfCu7wjvPu597QjtrOyJ7Efs"
        "U+uu6kvr1+xr7YzsPuw57RDvP/H98mrzj/NN9eP3q/uH/ZL+iv8IAeYD2wbICDUJBwpUCw0Ntw5eD7kPvg/9D3oQmxB+EPUPhg/EDqMN6AwwDD8L"
        "+Qm3COgH1wbEBcQELARFA2cCpAFWAc4AegA0AMf/uv/S/2oA1wAOAVUBqwFtAlsDNATABEYFuwXABo0HLgi0CNEIQQmHCfUJHwrdCfIJrwmoCYUJ"
        "bwntCIUIPAjkB4oH4wY+BowFqQQiBJoDCQP3AdEADgA2/7z+Qf56/T38HPur+kT67vk++WD4evcg9yn3EfeE9tj1lfU29QL17PSN9HD0s/MX87jy"
        "hPLo8R7xfvAF8Fzvle5W7jruy+0b7VXs2+yq7Wvupu5Z7sTuLPDc8TzzLfQb9Rn22fdr+tb8kv5L/6kAEAPLBQIISAnkCewKtgyNDoMP2w8PEJYQ"
        "FxF3EWwR6xBWEA8Qmg+IDkgNnQyMC2wKZAlOCEUHCwZWBcwEzgO7Ai0CjwEZAfUAsgCAACIASQCUAMsAKwFcAegBWQK9ApQDUQSbBBgF8AWnBg8H"
        "kgfjB0MInQjpCAcJxQh7CIoIbQhdCOYHGweoBj4G9wWaBfcEMgSFAxYD1wJRAkQBbADf/2r/EP+M/qz9Bf1h/AL8WvvJ+m/63/lF+en4j/jd93z3"
        "Mvf49lj24vXd9aj1N/Xj9J/0aPQg9Ofzk/NB84zyT/IO8ozxAfGR8Nvvse/W76fvhO7z7VHvR/AP8ETvhu+48PrxofOh9Mb0U/Xy9qb5Dvx8/Sj+"
        "NP+EAVME0QbNB8EIRgrgC80NEA8kEGoQ/hCnEQYSeRKCElESwhEJEbQQyw/yDvoNMQ24Cw0KEQlDCFEHLwYmBc8D3QJJAgkCeAGKAAsAu//M/x4A"
        "aABUAA4AlAAjAfMBaAIkA4UDwAM2BDYFOgbWBosHOwcCBzkHuQdECBoIWQfZBiIGDgaNBgEG6QTKAzIDTwMaA3QCfAGGAPv/xf9p/7n+9f1b/eX8"
        "ovww/Pv7RfvM+kj6ZvpB+h/6lPks+RL54/j0+Nb4xPgl+Lz37vc++ED41Pdm9xT3Ifc59+72g/bR9Tn17fSo9MDz4vJI8rXxjPH68EnwLO/j7qXv"
        "ZvDq70Xvpe/l8PPx4fL885j0VvUf97f5yvsH/SL+x/8uAmwEYAazB0UJtgpzDOgNIA8PEOQQqBFKEqAStxLQEqQSWhLSESwRGBA+D6gOsw2xDDwL"
        "3AkHCeAHLQdCBi8F4AM0A74CWgKvAbYAgwA1AHYAowCWAH4AeADeAKkBMwIgAi8CegIXAwUEcwRZBFAEzQRqBQUG/gXSBZ8FjAWfBYUFRgUQBWEE"
        "mgNAAxIDCgNyArsB6QBZAEEAYAAGADn/yP51/qT+vP6u/kb+n/2G/cL9//3L/Tv9rvyS/I/8V/wa/Jr7J/ug+on6EPpk+aH4Mvgy+NH3Svdx9tz1"
        "YfU+9UX1vfT18yPzx/J68gzyWPGb8Dbw2u+s7xXvnO5Z7lbvW/D072/vYu/b8Kjy0PNy9Lr0YvXx9sH5hPzc/R/+O//NARUFaQeFCBsJYQpXDFIO"
        "3g+qEBQRkhFHEvoSUxM+E8gSdRIxEpURpxCtDw8PXA4pDX4LBQpCCZEIwweDBvkE2gNeAx0DsgLHAbcAKQAsAG8AnwAsAKf/ev/p/7MADwEXAQEB"
        "OgGDAeUBeQLaAhUDOgOBA9MD3gMOBEoEhQQyBOoDzQPZA9IDsAMxA8YCWwJJAjcCDAKjASABjwAuACgACACU/w3/rv54/in+yP13/Tv9BP3B/En8"
        "yfuO+z/79vqf+iD6gvnx+Mf4qfhZ+Kr3Hvfv9n32GPbW9aP1evUk9bD0VfQe9OrzyPMu87zyP/Iz8nDybPLg8fbwx/D88SvzL/OK8nPyXPNS9QD3"
        "j/ft91D4NfrC/Mz+TQAMAREC2AOuBsYIIgrPCvoLkA0tD3UQKxFZEbgRPhLKEs4SoxJOEqER6BAIEFUPVw5JDScM5wqeCWcIQAc0BjwF3wOUAosB"
        "/gCWAM3//P5X/t79Ev46/jD+Kv5O/pH+Qf+t/30AtAApAa4BnwI/A4YD8gNtBAoFowW/BagF0QVKBk4GYwbxBdoFTwUKBe0EugQKBB0DcgIUAqkB"
        "5QAAAEv/1P4i/sT9cv3y/LD8U/wI/O/70Pul+4v7y/uh+5X7XPti+2D7Yvss+8f6e/o2+uP5a/kl+af4Gvjo98T3sfdE98/2e/Y89kf2K/bz9Z31"
        "SfX39B71KPW19C70r/NR8yHzlPN/85ryt/H88afzP/T789zzk/Sv9bz2uPj3+VL6v/p1/Lz+EgF5Aj4DJAQIBkMI1wnbChYMOg1eDu8OMRBPEQ8S"
        "DBIQEukR6xEHEuURVhExEPwOrw29DDAMMQumCasHUgabBdUE2QPZAqoBmgAKAOH/r/9f/+n+rP6u/iH/k/+v/53/qP94AFEB4wFPAoICtAIXA+MD"
        "4QR9BVIFUQXbBQ8Goga7BrQGJAbiBb0FpAUPBXoEzQPkAj8C6wFIAV8AhP/h/kb++f2E/fb8ePxN/BT8kvuP+2b7bPtf+yr7zPq/+uf6GvsX+5z6"
        "bPp9+o36mvqE+kT66vmR+Yn5dflo+f74nfhT+DH4FvjN94j3UPdN99r2iPY39vn15fWE9R71ifQo9PnzAPS6893yt/IA86zz/vOu85vzY/ST9Xn2"
        "i/dX+C75Svq6+4L9Zf/BALMB7ALVBNQGcAhaCWoK4Qs7DTYOQw8dENIQTRGYEeQRCBLrEckRYxG1ENAP0Q7mDRENPgwfC6QJHwgaBz8GSQVABO8C"
        "6AEGAYUAEQB9//X+ef45/iP+Mf5P/oP+lP6W/tL+Q//f/1YAwwAQAXIB5QFOAgkDbAPMA/4D9wM7BHQEzQTmBKIEQgT4A7gDrwN/AyYDewLxAUwB"
        "IQHAAE8Ayf/4/pT+Xf4q/sD9Yf3Y/Gj8Evzz+8D7oPs6+8j6QPrp+dr51/mE+fz4dvg7+BX4M/hE+NL3CPfD9vH2Hff89mz2GfbE9cH1DPb99Wz1"
        "BvW49Mb03/SG9PzztPM683rztvMO82TynPIM9OT0ifT989z0TfbC9zj5N/q6+oH7UP0CAAcCJwPmAxsFaAeoCYkLgAxGDU4O/Q8UEQMSqhLxEkIT"
        "sRPsE7UTUhPPEnYS8BHDEI8Paw6NDaIMMwtNCZ0HlAaZBY8EJAOvATwAlv9j//L+QP4o/bH8zvwt/Yb9ev1m/ZT9PP74/qL/IACBAOMAPwEgAqEC"
        "DgNcA5gD0wPtAyYEEwRcBHwETgT0A2oDKAMrA/ICkQK+AcUAAgCk/13/5P4e/tv8vvs7++f6wvpw+mv5mvhD+CD4O/g6+BD49/fg99X3Rfi9+E/5"
        "YvmM+cb5PPrv+sb7Pvxq/IH85fyV/YP+6f7m/nr+dv7A/iH/I//B/kj+yv2U/YT9bP0s/W387vuS+zD7/Pq8+m367fmG+f/4xfic+G74T/jt9zz3"
        "mPat9gr3SPf69pT2jfa89mL3JfjP+O74Lfn0+Rn7QPxM/Sv+Qv9UALIBAwMkBH4F8gYrCOgIIgpSC5EMhg10DioPwQ8hELkQRRGXEXQRAhF1EGsQ"
        "PhCSD9AO/Q3zDLcLzgoMCgEJgwdDBgwF+QMQAyECKwF5ALb/N/97/kn+gP5b/i/+9f1D/s3+d//V/1cA2ACAATUCzwKdAxgERgSeBPgETgV+BVkF"
        "NwUmBR8F0QRqBBUEqQMjA8sCWAJvAbEACAB6//D+Xv65/Qj9Ivyo+2H74/pw+vP5X/kD+dn4YPgv+ML3LPcU9xz31Pay9i32Afbb9Qn2UfZZ9rr1"
        "PPVu9aP15fW+9Uv15PTH9Pz0R/Up9YT03POW89/zl/SZ9NDzw/IF89n0mfaT9rX1lPUl9yz5Ifuc/ED9Qf1n/hwBAgT1BdIGXge3CAsLDQ2UDp8P"
        "jBBFETcSCRO1ExoUJxTxE74TPBN6Es0ROhF6ECoPEg06C98JIAkoCHUGQgSFAksBwQB1ALr/c/5E/Zj8sfzm/OD8kvxP/JH8DP2x/SH+g/73/pv/"
        "VwD1AI4B9AFtAhEDxANJBGAEZwSfBCkFhgVjBfIEjwSUBHMETATbAyMDfwLlAXEBAwF2AJ3/ov7v/W/9Jv2S/Oj7rvus+4771vqP+kX7L/xJ/PX7"
        "+/tp/Dn9Jf6z/i7/KP8R/5T/pwCXAZsBVgEmAWMBjgGtAaUBegHpAPP/H//Y/q7+Lv4i/UD8gvvW+jX6sPmN+Uj5fvjQ94L3dvdT90L33/ZX9qD1"
        "MfUE9dr0lvQB9EbzmvJs8t/ycfNV84jyWPJa83r0HfWM9fv1WfYA90f4yflW+2r8Pv1Q/h8ABwKkAzEF1AZFCMgJUwuVDNkNGQ8zEOcQaBHZETYS"
        "YhJxEkoSxxHyECAQbQ+sDqkNGQy1CnYJewg1B6IFFwS3AsQBzwDP/6P+h/0A/cv8h/w//P375/sf/Lz8mP2R/iP/Z/8RAE8BpQKoA2ME1ASNBVgG"
        "7AaNBzsIXggcCBEIQAg8CLYHCQdwBtAF8AQRBDoDOwIZAaL/Yf6B/VL8CvvF+bf4jPeL9qv11PRm9MnzNfPM8qbyq/Lj8iHzd/PI8+vzefQg9R32"
        "Efev9yD4sPh4+V76Uvvh+xf8T/x9/Pr8Vv1n/Uf98PzT/OD8AP3D/F78CfzV+6/7c/tk+0X7Qvsk+yT7Mfsn+1/7mfvy+wv8yfub+z38fP1B/j/+"
        "6v0X/uj+IQBcAc0BhQGNAQwCRgN7BBsFZQVFBW4F+QWvBm0H5Af6BwMICggrCIUI8wg1CWwJPAneCFoITgiDCKkIEwjtBvUFYgUaBbMEJwRGAzAC"
        "OwGuAJEALgBs/8H+nP57/iD+4f2y/RT+gP7Q/tv+5/4W/4z/aQAmAcEBDgJsAvQCzQO/BEYFygVlBuIGTgeQB8oHPQh6CJYIcghVCCsI2AdcB+IG"
        "gAamBeUE5gPlAuYB8gDS/+X+Bv4X/Qj88Por+rD5Vvn8+K74IPhy93b3evcB+D74DPj59/73hvjd+Fn5Yvmc+a75zfki+mD6p/qb+pz64vrY+tf6"
        "1Pra+rX6mPpD+gT6xPl8+TL5+/jE+KX4Kvhg9+r2ffYE9pD14fQ29KLzxvId8i7xtfBd8QHz0/PA8sLxZvI29Qn4//no+mD7qfwd/2MDIwcFCbQJ"
        "5wqjDbcQsRLoEzQVphbZF38Y5RhHGa8Z5xnXGXYZPBh7FucUMxRtE3ERQQ7/CtAIFQc/BQIDqABI/lP8TPue+vb59/hE+FD4pPjg+Oz4PPke+lP7"
        "dfww/fn97v4fAGUBtgLRA1gE/AQcBjkHEgh+CKII/AhACVMJMAnjCF8I7AeKB9wG2AWfBIQDsAL6AdgAcf8p/hb9Ffwn+w36NvmZ+Nn39PZI9rz1"
        "mvWP9XP1PvX09Or0DfWK9SL2lvYC90v34/fR+L/5avr2+sn7qPyG/Qb+nf4o/5n/OQDdAFIBOgEoATsBqgH3AeEBsQFqASoBIwEvAeYAjQAuAO7/"
        "zv9N//T+ov59/j7+7/13/fn8avwZ/Ar8t/sA+x76uPkz+pf6dvrx+VH5Jvm2+WX6i/qS+mD6bfrv+rn7qPz5/EP95/0g/yMAlAArAUMC5gNZBQoG"
        "MQaWBnoH2whNCvgKxQpGChwKaQoACyYLzwodCk0JoAgRCJgHGAegBgMGOAUzBAQDEwKkAX8BUAHZAO7/3P5y/oX+9v6H/67/i/+Y/+L/iwBtATsC"
        "JQPIA0MExASBBSUG1gZ6BwUIdQhpCBYI/Qf+BxoI1gdSB6MG3gX+BEUEpQO5AoEBEwC1/pj9jvx3+1X6K/kd+In3Eve59oX2I/bc9e31EvZI9q/2"
        "Ffdy9+v3gPj3+Hf5+vlv+hP7afuu+9r79vv/+wL8/fvX+6v7dvsB+2z63PlX+dv4fvgj+LD3//Zg9vr1ovVE9dr0cfQd9Nfzn/N083bzSPM18yfz"
        "TfNh83PzpfP688D06vUg9/T3jPiu+WT7Yf1A/xkB1wIxBJkFZAeECXkL9AwoDnsPxhDDEboS1BPzFMkVRhaSFskWvxZjFvoV3RV3FYgUNBPeEW8Q"
        "0w5FDe0LnAr/COIGrATrAqMBbABZ/4P+j/1l/Ez7vfq++ub6sPqZ+t36NftV+6X7T/xN/Tb+Ff/o/7MAXQEEArMCmQOhBB8FNgVDBYEFtQWlBWkF"
        "NwX8BJkE8gMtA2YCgAGLALz/Hv8l/tb8dPtc+nb5m/i198r26fUf9YH0IPTK83XzOfM281HzcfN+86Xz3PMz9MP0cfX79Wz23vZo9yL48fi5+WD6"
        "9/qU+yL8mfz3/Fn9u/0F/mj+z/4I/wz/I/9Q/4//wP/u/xAAJwArAEAAZwCSAK8A0QDsAPEA1QC8AMIA3ADrAOEArwBtAGwAqwDyAO0AtACfALUA"
        "2QD8ADsBcAF2AWUBlgH1AToCXAKPAu8CXAOvA+cDDgQuBGoE2AQ+BYEFmgWJBW0FewW1Be4F7gWlBV8FKQXyBLIEhQRVBAsErwNbAyUD3AJ0Ah4C"
        "6gG6AYEBRAEPAdcAowCXAKMArgC3AMIAyADUAPwAOwFyAZkBzAH0ARYCPQJmAogCrgK6AswC2wLZAsgCvAK5AqsCjgJvAk0CJgL6AdYBsgGFAUsB"
        "GgHoALMAgQBgAEIAKAARAA4ACQD3/+///P8AAAkACgAVACYAHwAeACAAHgAPAPL/2v+7/5b/Z/9C/xL/4P6p/mr+K/7u/b39jf1E/fT8qfxe/Aj8"
        "vPtu+yL7zfp2+if64/ma+Vf5Ifn2+NP4t/iy+Lj4vfjV+AH5OPly+bf5DPpu+tf6UPvQ+1r83Pxy/RP+t/5a/wkAtgBiAQgCtwJeA/ADdQT7BHYF"
        "3gU3BpMG4gYhB1QHfQelB8QH2gfsB/oHCwgKCAwIBgj4B+QHzge0B5MHaQcyB+8GpAZUBgkGqwVKBd0EcgQHBJcDIgOwAj0CwgFSAegAfQALAKj/"
        "Sv/w/p7+Rf7u/aT9Xf0W/db8mfxg/Cf89fvJ+537bPtI+yv7DPvz+tX6u/qm+o76e/pq+l76UfpI+kD6SfpO+lf6X/p6+pj6tfrQ+vP6IvtK+3H7"
        "p/vi+x78VPya/Nj8Gv1d/ar98/02/n7+yv4Q/1D/lf/h/xgAVACKAMMA8gAdAUcBawGNAagBxAHpAQYCEQIhAjQCRAJJAlMCYAJiAl0CWgJXAk0C"
        "RgI4AiICFQIHAvgB7wHXAcABpwGQAYABbQFUAUABIgEHAe0A2ADDALEAnQCQAH0AcwBnAFsASABDAEEAOAA2ADAAKQAiACIAJwAnAB4AHwAhAC4A"
        "KgAvADEAOgBCAEcAWgBsAHcAfQCKAJ0AtADGAOAA8QAAARcBLQEyAUEBVQFhAWYBagFvAXUBegGCAYQBhgGBAX4BfgGBAXUBcQFpAV8BVAFKAUMB"
        "OAEjARIB/ADmANIAtwCOAHIAUgA0ABUA/v/b/77/nP+F/1z/Pv8m/xX///7m/tD+wP6v/qH+jf6C/nP+Yv5U/kH+Mv4r/iT+Gf4T/hH+DP4M/gX+"
        "A/4G/g3+EP4W/hv+Hv4r/jb+Pf4+/kP+Tv5Q/lH+WP5j/mP+bv5w/oL+iv6V/qD+sP62/sD+0P7h/u/++f4O/xv/JP80/0H/Tv9X/2P/ff+K/5X/"
        "qv/E/9X/5//7/w4AJQA6AFcAcgCQAKUAwADcAPkAFgEzAUwBcAGRAbUB2gH9ARoCOwJgAogCrALTAvYCGQMzA1IDbwOOA6oDtgPIA9YD2wPfA+MD"
        "6QPfA9MDvwOvA5sDjwNyA1gDNgMOA+cCuwKOAmUCLwL9Ac8BnQFnATQB/gDSAKMAZgAuAPz/yP+S/2j/Pf8Q/+7+w/6T/mX+Pf4V/vT90/21/aH9"
        "j/11/WD9Rv05/S79JP0d/R39IP0i/R39J/0o/TT9Pf1F/U39Wf1l/XP9hP2M/aH9uv3H/d397P0E/hv+LP4//lr+bv6K/pz+tf7J/t7+8/4M/yT/"
        "Ov9H/1z/av9//5P/pf+v/73/xv/S/9z/7P/0//f//f8GABUAGgAiAC4AMAA9AEsAUgBaAGIAawBwAHUAewCBAJMAmACmAK4AuQC6AMsA3ADlAPIA"
        "AgEQASIBMgFFAVUBZQF1AYIBkgGdAa8BwAHPAdgB6QH6AQQCEQIUAiACKQIuAi4CMAIyAjACMAIsAh8CEgIOAgYC8QHmAdUBwgGxAaABfwFmAVMB"
        "PgEfAQYB6QDHAKcAiQBwAFQALQASAAAA5P/H/7H/lf9+/2L/Tv8+/yn/Ev8E//f+6P7W/sv+xP63/qv+p/6X/pP+j/6O/o7+kf6W/p7+oP6i/qT+"
        "q/6s/rv+xP7L/s/+2/7d/uL+6P75/gL/Cv8O/xj/HP8m/y3/Ov9E/0v/TP9W/1T/Yv9t/23/bf9z/3r/i/+P/5f/l/+g/67/vP/C/8r/zv/X/97/"
        "7P/0//f/9//+/wAABgAGABAAEAAXABkAJAAiACMAKgAwADMANABAAEkAVABXAFQAYABgAGkAbgByAHsAfQB5AIQAigCLAIwAkgCJAIYAhwCFAIEA"
        "ggB6AHQAbQBnAGQAYwBVAEkAPQA8ADEAMQAvAC0AJgAjACEAGwAPAAsABQADAPj/8//u/+3/6f/p/93/1//U/9T/zP/J/8n/xf+//7z/vf+//73/"
        "u/+3/6//pf+j/6H/oP+d/5z/l/+X/5H/i/+I/4z/hP+D/33/dP91/3X/b/9r/2T/av9q/2r/af9p/2f/b/9w/23/b/9u/2n/bf9s/2T/Yf9g/2H/"
        "Y/9c/1n/YP9g/1n/W/9Z/1z/Wv9Z/1f/XP9h/2b/cf9z/3f/ef+A/4v/i/+Q/5D/kf+V/6P/nv+c/6D/qP+v/73/vf/M/8//0f/Z/+r/+v8EAAMA"
        "AwAFAA0ADgAcABgAIQAuADAAOAA7ADwARABGAEoATQBZAFIAWQBmAHMAdABnAGUAbQBqAG4AfAB/AHQAcQB2AIkAhACEAJQAmQCLAI4AlQCNAIEA"
        "fwCKAJYAjACOAKAAowCNAIMAhgCFAHkAdQBvAGkASABEAEcAQgAyAD0ARABOAEkAVAByAIIAfACXAKkAoQCLAIAAaABnAGAAVQBWAFsAUABMAE0A"
        "TAA9AD8ANQAtACYAHQAHAAIA7v/n/9X/vP+z/6D/gf9v/1H/Rf8+/zj/Lv81/yn/I/8j/yz/NP8x/y3/Jf8j/yD/G/8k/yf/O/85/y7/N/9E/0n/"
        "Rv9Q/2j/cP9z/3//n/+s/8v/6P8CACEAPwBOAGoAiACQAJQApACXAJQAgwB+AIAAbgBLADoAMAAiAAEADQAxAD0ATwBoAG0AkACrAL0AsQCgAHwA"
        "XgBhAFMAEgD4/wUAKgA0AF8AmwDlAEABigHPAQsCPAJmAmYCaQJGAicC9AGgAUgB2gB8AF4APAAGAMf/z//r/xkAJwBKAKEAwQCaAI4AkgCSAGAA"
        "LwAYAPb/af8T/wr/JP8u/0D/ZP/D/y4AnwD4ADABOgFwAXgBsQGlAXoBdQEeAcAA2QCyALQAcwBuAEgAOQApAFkAUwBZAEsAQQA2AGgAUQByAHYA"
        "UQARAPb/IABsAGIAdQCUAIkAhQDzAGIB5ADEADECjAN+A4MEYQb+BCYFTAg3Df0DgPr4/1UIbQmSBtcHfwpGC6cINgbYCtcNswtzCfYItAhkBOr9"
        "/fxnAfwCdgDEAGEBD/+k+hv4r/p5/0f+fv3mAHgALfzF+if8Uvy7/Lj+UQDhAP7/uv7i/e3+8v8vAQwEogQhBPsDhwF2/5r/av6W/sb/JAAh/y/9"
        "d/uO+tn5qvpR/OP9HP5b/YP8o/t8+tb6kfwB/l3+M/7k/fr8Kfz9+zz8V/1d/tz+6/6U/t/9/vyS/F/9gf3d/Wr+If6g/bX8e/tB+2j7dvsy/PH8"
        "u/yG/Mn7SvtK+8P7kfwV/UD9/vz9/FP8ifu6+2T8t/zm/Ib9g/0e/DL7G/v9+vP67PoC+wz7TPqA+VT5dvmg+TH69vp1++H7OPx1/GX8z/wu/YP9"
        "3f02/nL+rv7G/vv+vf5L/kj+Xv6g/tn+9P4d//r+rv5h/g/+6v0O/i/+Xf5c/iz+Jv7l/Yr9Uv2k/eH9Ov6h/sv+wv7u/mb/kf+H/6n/3v/q/zYA"
        "WAAaANP/tP/E/+3/9//I/6v/lv+b/57/xP/0/9L/dP9//wkAZAAuAMf/m/+F/8r/KgBUAEIA2P+k/67/GwCeAHcAZgCuACMBNAEjARUB3gBvAKQA"
        "IwE6AdsAgwBcAFYAVgA4AMn/Y/9+/5H/qf8jAFUADwDz/ykAWQBUAF8AXwAxACQAVQB/AHgATQAeAFEApADtACwBKwEpAR8BCAEwAYcBsgHSAbEB"
        "iwFpAQ0BngCjALoAhgAiABIAMQD7/6H/wP8LAAQA//89AL8A3gCAABEAGwCHAOMAOwGfAdEBlwH8AIUAngDgAOkAPQG0AeQByAFQAbUAsQAeAYgB"
        "FwKBApkC3AHuAHoAdgB2AHYAygACAYMAxP90/3z/pP8aAL8ARQFiATkBFwENAfoAIQGpARQC5AFJAaQADQCs/57/9f9KAHsAhwBPAOX/fv9Q/4D/"
        "1v8kAIQAuQByAAQA6//Q/9P/LwDAAEkBfQGPAYgBLQEcAXcB1wEJAjMCIAKLAfwAlQBXAAcAEABOAEIA8/+i/xX/kv6Z/kX/BwBrAKEAsgBUAOL/"
        "BQCNAOkAHwFeAcsBzgFrASQBFwEGAT8BhwHTAd0BmgHNAAEAq/+o/2P/Hv8k/zL/7f6T/kL+4f1G/Qr9nf2i/oH/0f/W//L/LgCCAP8AmAEWAncC"
        "wwIYA/UCNwIVAVMAcwD4AFABOQHgAHMA7f+a/9X/YQDPAAABMgGSAaYB7gANANX/LABuAIkAZwAiAK3/Sf+L/1wALAFxAWoBhAHIAeYB2gEDAkkC"
        "VAIFAtgBgQG7AMr/Pv+H//b/IgABAMr/jv+n/wAAxACeAe8BtgG9AckBnwFTASwBHgEbATcBNgH4AHQAw/9G/0b/o/8hAJoA7wDRAHYAgQAVAY8B"
        "1AEsAn0ClwJwAjQC3wF5ATIBWwHAAcEBGQEoAIf/OP8w/2L/jf+y/7L/vP/Q/7n/f/+L/93/fwBOAdcBwAEgAXkAVACkADcB2QEOArEBSQEVAR4B"
        "SgGQAd8BJAIvAvwBjwHiADEA3P/7/zkANACX/8D+Qv41/o7+Ef+X/9n/5v/g//T/QQC4ABEBXwGsAcYBlwE2AcIAawBaAJkA0QDfALAAUQD4/+z/"
        "BwAoAGsAoACBABcA0/+4/7X/w//R/+z/7f/b/8D/v//H//L/IgBqAMQA3ACXAGwAmwCdAHUAUwBSACMA0P+o/8P/sP9I/yD/WP+5/wIAMABUADoA"
        "6//Q//7/NQBSADoALwBOAEYA9f+1/6D/nf+C/5D/5P8FAMr/mf+4//v/GgALABgAUQBtAF4AVQA9APP/tP/A/xkAfQCCAFIAYACIAJkAoQC4AOwA"
        "CgEmAUIBGwGlAEcAGgApAF0AWAALAMX/hv9f/1//dP+V/83/DgBiAK0A0QCtAHkAhQDDAPQA8ADOALoAkwBvAGAAYgBsAFsASABgAHwAUgAUAPb/"
        "BAA6AHcApQC8AJ4AXQAoAAgACwApADwASQBNACEAv/9c/zb/aP+//w8AOgA8ACYAIAA4AFkAeACDAKQA3QDwALgAYQAtABkALgA2ADAAMAATAOb/"
        "vP+y/63/p//T/zgAngDGALgAhQBgAFoAcwCvAPAADgELAfYAvwB2AEUALQA/AJEABwEzAfsAtgCFAF0AYQCZANMA5QDbAJ0AUQAJAL7/lf+r/+P/"
        "GQAmABIACwAcAEUAdQClANQA+wD/APkA8QDMAKYAiQBsAFoAQQACAMH/qv+u/7z/yf+n/6X/yP8RAC4AQwBiAGIANAADAPv/BQAbAC0AFgD1/w4A"
        "UABiAFcAbQCIAGoAOAAhABcA+P/W/7//lP9E/+j+ov6D/pz+x/73/jH/cv/Z/wwAGABIAJUAugDUAOEAwgBrAAsA4f+8/6//wv+L/yj/8/4D/xn/"
        "D/8O/zD/Qf8b//7+D/8w/0z/U/9X/3X/mv/G//P/LwCqAP8AIQFvAdkBxwFRAREBDAEcAd0ARwBv/5/+Kv7n/ar9xv1i/qL+bf6M/tX+m/4B/hj+"
        "+/4EAAgBrgHEAR8BNgDd/40A1QH7AlQDvgL8AY4BrAAq/1L+0/50/xT/3f4Y/2f+n/yZ+1b89P3T/t7+rP54/mX+p/5A/y0AEgFuAWUBzwGOAtgC"
        "MAK3AfsBcQJbAu0BdwH0ADYAtf+u/8j/dP8A/+j+Zv8YAG8A4/8Y/+r+Nf+S/+T/KAAfAOb/CABgAO4ARgEmAdwAawFjAqECIgJzAfwAswB+AIsA"
        "uAABAHr+TP0E/RD95/zb/BP9hP1e/mr/3f/M/6v/2P9xAGIBbQLuAnkCtgGLAW0B6wBdAE4AdwBuAI8AwAA7ACj/oP6e/hj/gf9r/wf/tv5j/jr+"
        "//3p/R7+c/7X/nj/x/+g/0X/NP+y/4gATQHVAfYBzgGFAUcB/ADJAIoANgAJAP3/r/8L/1D+0f24/cP94/0v/n/+u/7c/uj+AP8i/z7/bP/Z/zYA"
        "TQAtABQA8P+o/4T/u//c/8L/sv+8/8P/mv9i/2v/kf+G/2P/WP9t/23/W/9N/1T/T/9W/3b/tv/m/+H/uf+1/woAUwAxANr/sP/w/wUAzv+5/97/"
        "sv9U/13/sP/d/+r/9//+/xcANAD9/6r/uf8TAD0AJAAhACcAAADg//7/PQBqAHMAagCEAH8AQgD//9D/yf/c/9v/0P/S/8v/xv/k/xAAIwAyAEQA"
        "SwBCAEYAQwAoABAA/f///xAAEgDW/2f/Ff8m/1L/NP8P/wj/AP/m/uH+7f7g/t3+6f4d/5L/FQBYAEIASACWAL8A6QBhAeIBDQLaAYoBbAEvAbgA"
        "WgBaAF4ALwDy/7v/dP8d/yD/av/I/0MAnACLAFMAQABOAFUAOABDAHsArgCoAKwA2ADRAKMA8QCuARQCQQJ5AlsC4gGVAVgB+ABzAP//df/7/ov+"
        "D/6q/aT93P0k/oX+9f54/wEAXwBaALAAQwFvAV4BcAF9AVUB1gBKAB8ARgB6ACoAxf+3/2v/+v4A/0v/ev+W/7n/3f/T/7j/rP9j/y3/cf+T/4v/"
        "0P8DALj/e//j/3sAuQDUAAoBAAGjAFEAGgDL/2v/Ef/L/qv+n/40/mH9BP05/bP9KP5n/qn+9f4H/xD/HP8O/yz/Tf83/1D/b/8f/2D+4f3j/QH+"
        "Kf6D/tz+3v7d/uz+C/9Q/5z/zv8uAEoAsP/r/qr+kv5z/n7+Dv+m//D/9//p/zsAsgDvAFIBGgLGArcC9wFFAaoAuf8F/5z+V/6D/sL+xP62/vX+"
        "hv/h/xMAmAAPAd8AmQCfALsAXwC7/4f/V/8F/+P+Ev8s/0X/mP8GADEApwBAAW0BewGnAXcBPgERAa8AdQBGAPP/Zf8o/0b/Q/9R/43/nf9+/4n/"
        "pP+b/6n/zv/o/yUA5gBzAScBvgCSAKUALQEhAr8CsQJEAuQBewESAc0AfQAOANb/5P/u/4X/zv4y/gH+Ov7R/jz/qf86AKwA/QCMASoCVQIKAtMB"
        "CgJeAoUCZwLzAZUBbAE5AfoA4ADKAI8AYgBWAEkA5/8Q/0D+DP5P/pD+Yv4a/iX+RP5c/qj+Uf/M/xMAcQAbAccBIQIaAswBowGCAXUBSAH/AJ8A"
        "PQDY/43/Xv8i/8/+lP61/vf+6f73/hj/D//f/g3/dv+6/93/2P/i/x4AfQCnAJUAXABEAFAAbwCvAL0AbwAEAND/rv9v/zH/Hv8i/wf/5f7v/gj/"
        "zv6d/u7+b/++/+D/9/8dADUAaQCiAKMAwADSAIoANwA2ADsA/f9z/xv/+v7Q/sz+zP7S/jn/xf/z/wMAHAAUANz/9/+IAAMBDgHtAJUAXACEAKUA"
        "TQAOADMAcgCdAOYAMgEGAaUAqwDQAN4AEwEuAdgAmQCxAKwATAD0/9r/xf/z/2YAigBUAEYAaABbAE4AlQDBAJMAcgCIAFkA9v+7/9T/5f8nAJQA"
        "rABuAG8AiABfAEcApwDhAPMAXAHWAd4BsQFgAeoAnACkAO4ADQHuAMoAgwDk/zf/5v7u/hD/Sf+k/yEAgQCBAFcASwB2ALQA3wAIAWcBUgHDAD0A"
        "GwAXAOj/s/+l/7f/2P/g/6j/eP98/1z/av/q/7cACQG5AKcA1gC/AEsA+f8GAFQAfQC6AA8B3ABMAMz/of8gAMwAAgHVAMMAyQCzAFQA+/+k/zj/"
        "Q/+k/9b/r/9X/xj/GP9k/6//rv/S/2AAFwGUAZwBUgGvACMAPwCuAMEAlwB8AGUAIgDN/4L/SP84/2v/v/9MAJYAIwCl/5n/sv9z/1//uf/0/wkA"
        "PQAiAL3/zP/7/+H/+f+uAGcBkgGBAakBeAGoAOP/i/+S/7n/pv9u/0z/zv5F/iT+Mf49/o/+Mf+i//v/VAB1AHMAiACtALoAzQD9AN8AFQCz/7//"
        "Pv/m/gD/5P6A/ln+i/7K/qr+iv67/pL+dP7d/kv/cf+T/4D/Pv8Z/x3/b/+p/7z/CgBYAE4AQwA+ANX/Qf/p/hr/oP+G/wj/0v7S/t3+8f4a/2T/"
        "ov+S/6L/y/+w/0b/6v4X/7D/dQAOATYBLAEtARQBFAGaAVcCyQLfAuQC4wJ8AkABuv/g/r7+of6t/jX/k//S/sP9cP3H/Sb+m/6X/5QAQQHUATAC"
        "0wEiAa4AbACNAAoBygH4AVcBmAD7/3n/B//g/gn/av+f/+r/YABtAML//v7l/p//rgBtAYcBXQEKAZkAXwBLAFAAQgBvAOcAZQGYATsBXACg/4r/"
        "5v9pAOkA/AC6AGcAHAATAOL/Kf9//mj+zf45/0f/I//n/sH+Hv/y/60ADwE9AYYB9gFtAr8CwgJbAgYC9wHDAW4B+wBvALL/Rf+C/9f/pv9l/1D/"
        "Hv8O/0j/gP+s/6n/0//m/67/mv+w/73/AgBmAJMAggB9AIsAeQBXAJIA/AA5AVEBOwHXAF8AHgDm/77/0f/b/5X/Iv/x/h//Af+q/qX+3v4J/23/"
        "BgBSAAUAqP+t/+v/FwBDAFIAOwAHANH/rP+R/z7/tP5d/ov+Ev87/9z+nv7P/tn+pP60/iX/Wf88/27/8f8PAK3/Tv9C/47/BgBPAD4AQwBrADYA"
        "ef/0/lD/lP8h/+P+hf/X/03/x/4A/47/6f8XABMABgBCAD8A3v/G/ygAHQCh/37/xP/f/5//i/+//w4AXACPALYA0wC7AHgAOgA2AD4A7f9w/3D/"
        "wv8RAFoAoAB2AA4A//83AEgAawDWAAUB4gDAAMwAvgBXAPP/yP+4/8X/AQASAN//pv9o/yD/FP9Z/3//Y/93/+z/cACvANMAFAFRAWMBQgFQAbYB"
        "JgJGAiMCCwLxAakB6QBPAGEAggBNACAAZwCBAOT/U/9y//7/mAAVAVoBlQGpAW8BGgHgAN4ADAEmAToBfQHRAYwBxwBNAIMAwwDlAEYBkgGIAVwB"
        "EgGrAFkAMAD4/9X/CgBLAE8AIQDw/97/5P/U/wcApABQAWwBNQEsASwB5wBsACIATACJAIkAMQDf/9X/ev/r/rz+6P5A/5H/nv+c/7n/7f/r/7z/"
        "u//X/+T/9/8hAEkAOgDj/4D/Qv9T/4L/if9a/yD//v7y/t3+zf7K/rH+jf6c/s/+6v7i/sH+d/5S/pT+L//G/9T/jf9Y/1v/av9F/wL/3P7S/tP+"
        "8/7y/qj+JP7G/bv99P1y/t/+/v7F/qj+2v7i/oD+V/6l/g7/Jf/3/un+x/5U/vv9Bv5Z/tj+bP/G/wAAXwCSAEUA0P/D/wgAQABQAFcAAAA2/2v+"
        "s/1g/cb9V/6b/sv+P//K/9X/kP+K/7f/3v8vAJkAxgB+AAYAl/8Y/7v+dv5T/k/+gf7h/kD/Xv9X/1n/d/+t/9T/8/84AGYAgwCwALgAbQDU/0//"
        "/P7C/qL+f/5J/iT+Jv4W/vb9zv2W/Yj9A/43/ygAQAAPAPr/3v++/9T/9v/Q/3f/U/9N/xT/qP4V/qf9jP3X/XH+5/4R/z3/lf/W/7z/Zf9a/2j/"
        "aP+b/wkANwDx/2b/B//Z/t7+NP+U/9j/UgDtAFoBZgEtAdwAegBIAF4AlgCPABEAaf/2/tT+rf5B/uf9+f13/i7/1/9SAG8APgAJAAkAPACIAI8A"
        "WABQAHkAnAB8AA4Aif8e/wX/U//U/x0ADADZ/8//z//H/8P/pf9t/1P/i//t/0AAMQDO/5P/x/8vAFQAPQAiACYAMQBYAJwAyACpAFkAJQAiADcA"
        "PgAuAAQA8f/4/wsACgD+//z/EAAxAFIAZgB4AIoAjgCjAK4AuwDNAMAAmACqAPQAJgH9AJwAbQBrAHoAjACdAOEAOQFaAVUBQQELAcQAjACgAAoB"
        "bAGBAVEBIgEtAUMBKAHjAKEAqAANAZQBAgIIArQBRgHdAK8A4gAdASYBGAEqAWcBkAEuAYQAIQAzAKoAMgG2AQ8C+wGnAWIBNQETAdoAnACCAKMA"
        "1wDpAL0AdQBQAEcAZgC2AEoB2QEZAjgCPwIlAusBtAF4AWMBdAGXAZ4BfAE1AcwAWgAgADUAiQDfACEBTQFyAYUBcAFDASQBPAFuAZEBmwGcAYMB"
        "TgEwAUUBXAFRATcBKAE8AVsBZQFgAVwBfAGfAYgBcQF+AXUBNAEYAWIBxAHIAZIBcQFjAUcBEgH6AA8BLAFQAZIB2gH+AeYBiAEeAQcBSQGVAccB"
        "6gH/AdMBXwHRAEMA3f/K//r/UQC3APQA2AB2AA4A8v8gAH4A3wAsAVcBcgFcARYBuABOAO3/0v8MAG0AqgCtAKUAmgB9AEwAGQAHACsAYgCgAMcA"
        "swBZAPn/sf+D/2//fv+s/+T/IwBSAF0ANAD8/+j//P8NAAkA7f/B/57/iv9r/zT/8f7F/rb+wf79/kb/Y/9H/0T/iP/X//j/+v8FADUAUgA8ABIA"
        "5f+l/2L/Lf8q/zn/E//u/vX+EP8o/yT/Ff8c/z//fP/K/+v/6//v/+P/v/+i/4L/YP9Q/1D/bf+J/5D/fP9R/yz/Pv9o/3D/Sf8r/z//Zf9f/zf/"
        "Kv83/0z/eP+w/9v/6v/X/7v/rf+s/63/rv/F//v/PwBiAE4AKwAhACEALQBSAI8AtQC1AKwAlABZAPT/i/9I/zb/Nv85/1D/W/8u//7++f4h/0j/"
        "b//F/ysAcACSAJ0AigBSABUA6P/V/8z/3P/g/7z/hP9I/x//Cf8J/yH/Uv+K/9L/IgBTAEEAFgAMABMAFgAbABkAEwD+/+D/xv+Z/3H/Xf93/7f/"
        "AAA0AEsAOgAXAP7/9f/w/+v/4//Y/8j/u/+x/4b/N//8/vj+Hf9R/4b/uP/l/xEARgB6AIoAhQCEAJUApQCpAJkAdgBDABMA6P/A/6D/gv9s/2v/"
        "lf/M//D/9v/z/+z/5f/o/+T/2//V/8v/uv+a/3f/W/9M/0r/WP9q/3r/kP+t/8D/xv/M/97/6//n/9j/wf+j/4n/eP9k/1X/UP9Z/2T/e/+d/7r/"
        "xv/J/8//1v/l/wEAEwADAOL/zv/G/7r/pv+d/6H/rf+7/8j/0f/Z/9f/2f/q/w4ALQA2ADAAOAA2ABcA6v/P/8//3v/4/xYAKwApABQAAADu/+T/"
        "4//y/woAMABOAEoAFADZ/9P/4P/e/+T/BgAtAD0APwBPAFgASgApABYAKABGAFEARwA1ACcAHQAQAP//8f/7/xcAQABqAIQAiAB9AHEAagBoAGMA"
        "TgAyABgACgAGAAIA/v/9/wIADQAhADwAUwBlAGwAcQBwAGoAYgBMAC8AFwAFAPL/1//C/7f/t//C/9v/9v8MABoAIQAmACUAHwAdACoAQwBOAEYA"
        "MAAcAA8A/v/5/woAKgBKAFUAVQBQAEQAMAAlACoAPwBVAGEAawBqAEkAHQAFAA8AKwA8AEoAXwBpAFoAOgAXAPX/3//o/xUARwBiAGQAUgA+ADsA"
        "QwBPAFUAXQBwAH4AbwA+AP7/w/+e/5j/qv/C/9L/4v/x//z/BAAPABgAKQBBAFwAdgB8AGAAKgD1/83/sf+g/6X/vP/X/+z/9f/7//3//f8CABEA"
        "JgA4AEUAQAAkAPr/1P+9/67/pf+p/7v/0//o//P/8v/v/+//8v/w/+3/8//x/+H/yv+0/6T/l/+K/4v/mv+y/8n/1v/k//T/AAD7/+3/6v/w/+z/"
        "3f/Q/83/x/+7/7b/uP+6/7j/uv/G/9v/5v/t/+//7f/u/+3/5P/T/8f/xf/B/7X/rf+r/6X/n/+o/7//1//q/wAAFgAmACoAKwApACQAGQAQAAkA"
        "AAD0/+b/1f/E/7//wf/L/9n/7P8BABcAJwAvADQAMgAsACQAGwATAAMA8f/h/9b/xv+6/7P/tP+3/8D/zf/d/+r/9/8BAAcACgAHAAAAAAAAAP3/"
        "+P/x/+3/6P/h/93/3P/c/9z/3v/j/+f/6f/q/+3/8P/2//7/CwAYAB4AHgAfAB8AGwAYABQADgAGAAAA+//y/+j/4f/j/+b/5v/r//X/AwARABoA"
        "IQAgABcAEAAJAAYAAAD7//b/7f/o/+b/5P/k/+v/+P8GABcAKAA0ADsAPAA5ADEAKAAdABEABQD4/+z/4v/a/9f/1f/W/93/6v/6/wgAFgAgACUA"
        "JwAmACEAGQAQAAcAAAD3//H/7P/m/+L/4//n/+///P8IABAAFQAbABwAGQAUAAwABgAAAP7/+v/3//L/7//v//H/9f/5/wAABgAMABEAFQAVABEA"
        "DAAGAP//+f/2//T/8f/t/+v/6v/r//D/9P/5////BAAIAAsACwALAAwADAALAAkACAAGAAIAAQADAAUAAwAAAAAAAAADAAUABgAIAAkACQAKAAkA"
        "AwAAAPz//P/+/wAAAQADAAcACQAKAAoACAAHAAgACgAMAAsACgAGAAIA/f/7//z//f///wEABAAGAAgACAAGAAcACQAKAAoACgAJAAYAAgD+//r/"
        "9//1//X/9v/3//n//f8AAAEABAAFAAcACwANAA4ADgANAAoABQACAP///f/9//3/AAAAAAIABAAGAAcACgALAA4ADwAQAA4ADQAKAAcAAwAAAP//"
        "/v/8//z//f///wAAAgAEAAUABwAHAAgACAAHAAgACAAGAAQAAwABAAAAAQACAAIAAgADAAQABAAFAAYABgAGAAUABQAEAAMAAwADAAQABAAEAAMA"
        "AgACAAIAAgACAAIAAgACAAAAAAAAAP7//v/+//7//v//////AAAAAAAAAAAAAAAA/////wAAAAD////////+//7//v///wAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAP//////////////////AAAAAAAAAAAAAAAAAAAAAAAA"
    ),
}


def make_sounds(volume=50):
    """Create soft little cat noises as WAV files, so no downloads are needed."""
    rate = 44100
    folder = Path(tempfile.gettempdir()) / f"mochi_sounds_{os.getuid() if hasattr(os, 'getuid') else 0}"
    folder.mkdir(exist_ok=True)
    level = 0.28 * (volume / 100) ** 1.6   # feels even to the ear along the slider

    def glide(points, x):
        """The value at x (0 to 1) on a line through (x, value) points."""
        for (x0, v0), (x1, v1) in zip(points, points[1:]):
            if x <= x1:
                return v0 + (v1 - v0) * (x - x0) / (x1 - x0)
        return points[-1][1]

    def finish(out, strength):
        top = max(map(abs, out)) or 1
        return [int(32767 * level * strength * v / top) for v in out]

    def purr(seconds, speed, strength):
        """Quick soft throbs, breathing in and out."""
        out, low = [], 0.0
        n = int(rate * seconds)
        for i in range(n):
            x, t = i / n, i / rate
            low += 0.09 * (random.uniform(-1, 1) - low)   # muffled breath
            throb = max(0.0, math.sin(2 * math.pi * speed * t)) ** 2
            hum = math.sin(2 * math.pi * 110 * t) + 0.6 * math.sin(2 * math.pi * 220 * t)
            breath = 0.65 + 0.35 * math.sin(2 * math.pi * x * 2 - math.pi / 2)
            edge = min(1, x / 0.1, (1 - x) / 0.2)
            out.append(edge * breath * throb * (low * 4 + 0.35 * hum))
        return finish(out, strength)

    sounds = {"purr": purr(1.8, 25, 1.0), "snore": purr(1.4, 15, 0.6)}
    paths = {}
    for name, samples in sounds.items():
        path = folder / f"{name}_{volume}.wav"
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(rate)
            f.writeframes(struct.pack(f"<{len(samples)}h", *samples))
        paths[name] = str(path)
    loudness = (volume / 50) ** 1.6 * 0.4
    for name, text in RECORDINGS.items():
        clip = array.array("h", base64.b64decode(text))   # little-endian, as on PCs
        path = folder / f"{name}_{volume}.wav"
        with wave.open(str(path), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(22050)
            f.writeframes(array.array("h", (int(max(-32767, min(32767, v * loudness))) for v in clip)).tobytes())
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


def kit_text(p, s, rect, size, color):
    f = QFont("DejaVu Sans"); f.setPixelSize(size); f.setBold(True); f.setItalic(True); p.setFont(f)
    p.setPen(QColor(color)); p.drawText(rect, Qt.AlignCenter, s)

def shirt(p, body, wear):
    """Match shirt: white with gold and navy trim, number 10, Mochi's own badge and sponsor."""
    if "madrid" not in wear:
        return
    r = body.boundingRect(); x, y, w, h = r.left(), r.top(), r.width(), r.height()
    cx = r.center().x()
    p.save()
    p.setClipPath(body, Qt.IntersectClip)
    cloth = QLinearGradient(x, 0, x + w, 0)
    for stop, c in ((0, "#cfd3e0"), (0.22, "#ffffff"), (0.7, "#ffffff"), (1, "#d5d8e6")):
        cloth.setColorAt(stop, QColor(c))
    p.fillRect(QRectF(x, y, w, h * 0.86), cloth)
    # side panels and hem
    for side, edge in ((1, x), (-1, x + w)):
        panel = shape_path((edge, y), (edge + side * w * 0.17, y), (edge + side * w * 0.2, y + h * 0.4, edge + side * w * 0.08, y + h * 0.6, edge + side * w * 0.13, y + h * 0.86), (edge, y + h * 0.86))
        p.fillPath(panel, QColor("#1f2a6b"))
        p.strokePath(panel, QPen(QColor("#e8b923"), 1.6))
    p.fillRect(QRectF(x, y + h * 0.86 - 5, w, 5), QColor("#1f2a6b"))
    p.fillRect(QRectF(x, y + h * 0.86 - 6.5, w, 1.5), QColor("#e8b923"))
    # fabric folds
    p.setPen(QPen(QColor(90, 100, 140, 55), 1.4)); p.setBrush(Qt.NoBrush)
    for side in (-1, 1):
        p.drawPath(shape_path((cx + side * 20, y + h * 0.45), (cx + side * 14, y + h * 0.58, cx + side * 17, y + h * 0.68, cx + side * 9, y + h * 0.76), close=False))
    # Mochi's own paw badge
    bx, by = cx + 15, y + h * 0.43
    badge = shape_path((bx - 7, by - 7), (bx + 7, by - 7), (bx + 7, by + 2, bx + 4, by + 6, bx, by + 9), (bx - 4, by + 6, bx - 7, by + 2, bx - 7, by - 7))
    p.fillPath(badge, QColor("#e8b923")); p.strokePath(badge, QPen(QColor("#1f2a6b"), 1.3))
    p.setPen(Qt.NoPen); p.setBrush(QColor("#1f2a6b"))
    p.drawEllipse(QPointF(bx, by + 2), 3, 2.6)
    for dx, dy in ((-3.6, -2), (0, -3.6), (3.6, -2)):
        p.drawEllipse(QPointF(bx + dx, by + dy), 1.4, 1.5)
    kit_text(p, "10", QRectF(cx - 28, by - 9, 22, 18), 14, "#1f2a6b")
    kit_text(p, "MOCHI", QRectF(x, y + h * 0.54, w, h * 0.22), int(h * 0.2), "#1f2a6b")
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
    """Sitting still: slow breathing, a blink, the tail tip and now and then an ear."""
    breath = math.sin(frame / 20) * 0.8
    sway = math.sin(frame / (14 if mood == "happy" else 30))
    lifted = mood == "alert"   # picked up with the mouse
    face = {"happy": "happy", "sad": "sad", "alert": "alert", "yawn": "yawn", "groom": "closed"}.get(
        mood, "closed" if frame % 120 < 4 else "open")

    shadow(p, 100, 58)
    tail(p, (128, 152), (170, 166), (184 + sway * 2, 132), (164 + sway * 9, 108))
    body = shape_path((100, 92 - breath), (136, 92 - breath, 148, 166, 122, 166), (108, 168, 92, 168, 78, 166),
                      (52, 166, 64, 92 - breath, 100, 92 - breath))
    blob(p, body)
    dot(p, 100, 138, 21, 25, CREAM)
    shirt(p, body, wear)
    for k in (-1, 1):
        if lifted:
            paw(p, 100 + k * 21, 165 + math.sin(frame / 8 + k) * 2, 11, 10)
        elif not (mood == "groom" and k > 0):
            paw(p, 100 + k * 17, 161)
    collar(p, 100, 108 - breath, wear)
    twitch = 9 * math.sin(frame % 180 / 12 * math.pi) ** 2 if frame % 180 < 12 else 0
    lick = math.sin(frame / 7) * 3
    tilt = {"groom": 8 + lick * 0.5, "yawn": -4}.get(mood, 0)
    head(p, 100, 70 - breath, face, look, tilt, twitch, wear)
    if mood == "groom":   # licking a paw
        stroke(p, (128, 140), (122, 112 + lick), 21)
        stroke(p, (128, 140), (122, 112 + lick), 16, COAT)
        dot(p, 111, 100 + lick, 4.5, 6, "#f07f93")
        paw(p, 121, 107 + lick, 11, 11)


STRIDE, PLANTED = 24, 0.65   # frames for one full stride, and the share a paw stays down
WALK_PACE = 2.6              # design units he travels each frame, so planted paws don't slide


def paw_path(u):
    """Where a paw is, u of the way through its stride: (forward, height)."""
    reach = WALK_PACE * STRIDE * PLANTED / 2
    u %= 1
    if u < PLANTED:   # on the ground, carried back exactly as fast as he moves
        return reach - 2 * reach * u / PLANTED, 0.0
    s = (u - PLANTED) / (1 - PLANTED)
    # leaves and meets the ground at ground speed, so there is no jerk
    m = -2 * reach / PLANTED * (1 - PLANTED)
    h = -reach * (2 * s**3 - 3 * s**2 + 1) + m * (s**3 - 2 * s**2 + s) + reach * (-2 * s**3 + 3 * s**2) + m * (s**3 - s**2)
    return h, 6.0 * math.sin(math.pi * s) ** 2


def walk_cat(p, frame, wear):
    """A calm walk: one paw lifts at a time and the body stays level."""
    step = frame / STRIDE
    up = 0.6 - 0.6 * math.cos(step * 2 * math.tau)

    def stepping(x, phase, far):
        forward, lift = paw_path(step + phase)
        leg(p, (x + forward * 0.25, 137 - up), (x + forward, 159 - lift), far)

    shadow(p, 98, 60)
    sway = math.sin(step * math.tau)
    tail(p, (56, 128 - up), (24, 126 - up), (20 + sway * 2, 96 - up), (36 + sway * 5, 74 - up))
    stepping(80, 0.5, True)     # far hind, then far front
    stepping(130, 0.75, True)
    stepping(62, 0.0, False)    # near hind, then near front
    stepping(112, 0.25, False)
    body = shape_path((44, 130), (42, 98, 74, 96, 100, 99), (136, 100, 152, 114, 146, 134),
                      (140, 154, 56, 156, 44, 130))
    body.translate(0, -up)
    blob(p, body)
    for x in (66, 82, 98):
        stroke(p, (x, 106 - up), (x + 2, 116 - up), 5, SHADE)
    shirt(p, body, wear)
    collar(p, 130, 118 - up, wear)
    p.save()
    p.translate(134, 86 - up * 0.6)
    p.scale(0.92, 0.92)
    head(p, 0, 0, "closed" if frame % 120 < 4 else "open", (0.6, 0), 0, 0, wear, turn=9)
    p.restore()


def run_cat(p, frame, wear):
    """A bounding run: stretch out in the air, then bunch up to push off again."""
    step = frame / 15
    stretch = math.sin(step * math.tau)            # 1 stretched out, -1 bunched up
    air = ((stretch + 1) / 2) ** 2 * 7
    lag = math.sin((step - 0.18) * math.tau)
    shadow(p, 98, 62 - air * 1.5)
    p.save()
    p.translate(0, -air)
    back, front = 62 - stretch * 7, 124 + stretch * 7
    tail(p, (back - 6, 124), (back - 30, 124 + lag * 2), (back - 34, 100 + lag * 4), (back - 52, 98 + lag * 7))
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
    head(p, 0, 0, "open", (0.8, 0), 3 + lag, -15, wear, turn=10)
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
    x = 150 + roll * 14
    reach = swell(t, 1, 0.25) ** 2   # the paw meets the ball as it comes close
    shadow(p, 90, 58)
    swish(p, t, (108, 150), (160, 172), (178, 128), (166, 100), 9)
    p.save()
    p.translate(-16, 0)
    body_sit(p, wear)
    paw(p, 83, 161)
    collar(p, 100, 108, wear)
    head(p, 100, 72, "open", (roll, 0.8), osc(t, 1, 0.08) * 2, wear=wear)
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
    breath = osc(t)
    shadow(p, 100, 66)
    swish(p, t, (146, 148), (182, 168), (150, 176), (108, 164), 5)
    body = shape_path((46, 148), (40, 96 - breath * 2, 76, 94 - breath * 2, 100, 94 - breath * 2),
                      (130, 94 - breath * 2, 166, 100, 154, 148), (150, 170, 50, 170, 46, 148))
    blob(p, body)
    shirt(p, body, wear)
    head(p, 100, 88 - breath * 1.5, "open" if 0.45 < t < 0.62 else "closed", (0, 0.3), 0, wear=wear)
    for x in (82, 118):
        paw(p, x, 162, 13, 7)
    collar(p, 100, 123 - breath * 1.5, wear)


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
    chew = swell(t - 0.28, 7) * down
    left = 1 - ease(0.28, 0.68, t)   # food still in the bowl
    shadow(p, 100, 66)
    swish(p, t, (128, 152), (178, 168), (186, 122), (166, 100), 11, 2)
    body_sit(p, wear)
    collar(p, 100, 108, wear)
    face = "closed" if down > 0.6 else "happy" if t > 0.74 else "alert" if t < 0.14 else "open"
    head(p, 100, 71 + down * 25 + chew * 5, face, (0, ease(0.03, 0.14, t) * (1 - ease(0.74, 0.8, t))),
         0, wear=wear)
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
        paw(p, 100 + k * 47, 162)
    hearts = ease(0.76, 0.82, t) * (1 - ease(0.93, 1.0, t))
    word(p, "♥", 160, 70 - (t - 0.76) * 110, 22, "#ff5c7c", 255 * hearts)


CLUB_COLOURS = ("#ffffff", "#e8b923", "#1f2a6b")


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
        color = QColor(("#e8b923", "#1f2a6b", "#ff6f7d")[i % 3])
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
    word(p, "HALA MADRID!", 36, 8 + osc(t, 4) * 2, 19, "#1f2a6b")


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
CALM_ACTS = ("loaf", "stretch", "yarn")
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


BERNABEU = "Santiago Bernab\u00e9u, Madrid"
# opponent: (competition, stadium), for the built-in list. None means not known.
FIXTURES = {
    "Getafe": ("La Liga", BERNABEU), "Europa": ("Copa del Rey", None), "Levante": ("La Liga", BERNABEU),
    "Malaga": ("La Liga", "La Rosaleda, M\u00e1laga"), "LASK": ("Champions League", BERNABEU),
    "Real Betis": ("La Liga", BERNABEU), "Shakhtar Donetsk": ("Champions League", None),
    "Rayo Vallecano": ("La Liga", "Vallecas, Madrid"), "Athletic Club": ("La Liga", BERNABEU),
    "Sevilla": ("La Liga", "Ram\u00f3n S\u00e1nchez-Pizju\u00e1n, Seville"), "Valencia": ("La Liga", BERNABEU),
    "Villarreal": ("La Liga", "La Cer\u00e1mica, Villarreal"), "Espanyol": ("La Liga", BERNABEU),
}
HOME_GAMES = {who for who, (_, ground) in FIXTURES.items() if ground == BERNABEU}
CUP_NAMES = {"esp.1": "La Liga", "uefa.champions": "Champions League", "esp.copa_del_rey": "Copa del Rey",
             "esp.super_cup": "Spanish Super Cup"}
NEPAL = timezone(timedelta(hours=5, minutes=45))


def match_details(who):
    """(competition, stadium, played at home) for an opponent."""
    competition, ground = FIXTURES.get(who, (None, None))
    return competition or "Competition to be confirmed", ground or "Stadium to be confirmed", who in HOME_GAMES


def parse_matches(reply, cup=None):
    """Pull (kick-off, opponent, time confirmed) out of ESPN's reply, skipping anything odd."""
    found = []
    for event in reply.get("events", []):
        try:
            game = event["competitions"][0]
            other = next(c["team"] for c in game["competitors"] if str(c["team"]["id"]) != MADRID_ID)
            when = event["date"]
            kickoff(when)   # must be a readable date
            who = other["displayName"]
            found.append((when, who, bool(game.get("timeValid", True))))
            old = FIXTURES.get(who, (None, None))
            ground = (game.get("venue") or {}).get("fullName")
            FIXTURES[who] = (CUP_NAMES.get(cup) or old[0], ground or old[1])
            ours = next((c for c in game["competitors"] if str(c["team"]["id"]) == MADRID_ID), {})
            if ours.get("homeAway") == "home":
                HOME_GAMES.add(who)
            elif ours.get("homeAway") == "away":
                HOME_GAMES.discard(who)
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
            found += parse_matches(fetch_json(MADRID_URL.format(cup)), cup)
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


class MatchCard(QWidget):
    """A match-night card with a live countdown to kick-off, in Nepal time."""

    W, H = 340, 448

    def __init__(self, pet, match):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedSize(self.W, self.H)
        self.pet, self.match, self.frame = pet, match, 0
        self.competition, self.ground, self.home = match_details(match[1])
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.animate)
        self.timer.start(33)

    def animate(self):
        self.frame += 1
        self.update()

    def mousePressEvent(self, event):
        x, y = event.position().x(), event.position().y()
        if (x > self.W - 44 and y < 44) or y > self.H - 62:
            self.close()

    def closeEvent(self, event):
        self.timer.stop()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        self.paint(p, datetime.now(timezone.utc))

    def text(self, p, s, rect, size, color, bold=True, align=Qt.AlignCenter):
        font = QFont()
        font.setBold(bold)
        while size > 8:   # shrink long names until they fit
            font.setPixelSize(size)
            p.setFont(font)
            if QFontMetrics(font).horizontalAdvance(s) <= rect.width():
                break
            size -= 1
        p.setPen(QColor(color))
        p.drawText(rect, align, s)

    def box(self, p, rect, radius, color, edge=None):
        p.setPen(QPen(QColor(edge), 1.5) if edge else Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(rect, radius, radius)

    def paint(self, p, now):
        w, h = self.W, self.H
        when, who, sure = self.match
        local = when.astimezone(NEPAL)
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0, QColor("#ffffff"))
        sky.setColorAt(1, QColor("#eef0f8"))
        p.setPen(QPen(QColor("#e8b923"), 2.5))
        p.setBrush(sky)
        p.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 22, 22)
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(3, 3, w - 6, h - 6), 21, 21)
        p.setClipPath(clip)
        p.fillRect(QRectF(0, 0, w, 150), QColor("#1f2a6b"))   # header band
        p.fillRect(QRectF(0, 150, w, 5), QColor("#e8b923"))
        for x, side in ((0, 1), (w, -1)):   # floodlights
            beam = shape_path((x, 0), (x + side * 150, 150), (x + side * 60, 150))
            p.fillPath(beam, QColor(255, 255, 255, 22 + int(10 * math.sin(self.frame / 20 + side))))
        for i in range(22):   # gold confetti drifting down
            u = (self.frame / 260 + i * 0.137) % 1
            color = QColor("#e8b923" if i % 3 else "#8f7ad1")
            color.setAlpha(int(150 * math.sin(u * math.pi)))
            p.fillRect(QRectF((i * 67) % w + 6 * math.sin(u * 9 + i), u * h, 4, 6), color)
        p.restore()

        self.text(p, "MATCH REMINDER", QRectF(0, 14, w, 18), 13, "#e8b923")
        self.text(p, "\u2715", QRectF(w - 38, 10, 26, 26), 14, "#c9cdea")
        p.save()
        p.translate(w / 2 - 70, 26)
        paint_pet(p, "idle", 1, self.frame, (0, 0), {"madrid"})
        p.restore()

        first, second = ("Real Madrid", who) if self.home else (who, "Real Madrid")
        self.text(p, first, QRectF(16, 158, w - 32, 28), 24, "#1f2a6b")
        self.text(p, "vs", QRectF(0, 184, w, 18), 13, "#b8890c")
        self.text(p, second, QRectF(16, 200, w - 32, 28), 24, "#1f2a6b")

        self.box(p, QRectF(70, 234, w - 140, 24), 12, "#e8b923")
        self.text(p, self.competition, QRectF(76, 234, w - 152, 24), 13, "#1f2a6b")
        self.text(p, self.ground, QRectF(16, 264, w - 32, 20), 13, "#1f2a6b")
        clock = local.strftime("%I:%M %p").lstrip("0") + " Nepal time" if sure else "time to be confirmed"
        self.text(p, f"{local:%A}, {local.day} {local:%B %Y}", QRectF(16, 288, w - 32, 18), 13, "#6b6f8f", False)
        self.text(p, clock, QRectF(16, 306, w - 32, 24), 18, "#1f2a6b")

        left = max(0, int((when - now).total_seconds())) if sure else None
        if left == 0:
            self.text(p, "KICK-OFF!", QRectF(16, 334, w - 32, 50), 30, "#b8890c")
        else:
            parts = (("--",) * 4 if left is None else
                     (f"{left // 86400:02}", f"{left // 3600 % 24:02}", f"{left // 60 % 60:02}", f"{left % 60:02}"))
            for i, (value, unit) in enumerate(zip(parts, ("DAYS", "HOURS", "MINS", "SECS"))):
                r = QRectF(22 + i * 76, 336, 68, 46)
                self.box(p, r, 10, "#1f2a6b", "#e8b923")
                self.text(p, value, QRectF(r.x(), r.y() + 3, r.width(), 28), 24, "#ffffff")
                self.text(p, unit, QRectF(r.x(), r.y() + 29, r.width(), 13), 9, "#e8b923")

        self.box(p, QRectF(60, h - 54, w - 120, 36), 18, "#e8b923")
        self.text(p, "Hala Madrid!", QRectF(60, h - 54, w - 120, 36), 15, "#1f2a6b")


class Matches:
    """Keeps the Real Madrid fixture list fresh without freezing the pet."""

    def __init__(self, pet):
        self.pet = pet
        self.list = []
        self.result = None
        self.next_check = 0
        self.card = None
        self.card_timer = QTimer(pet)   # five minutes after the laptop is opened
        self.card_timer.setSingleShot(True)
        self.card_timer.timeout.connect(self.show_card)
        self.card_timer.start(5 * 60 * 1000)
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

    def show_card(self):
        """The big reminder for the next match, only when match day is switched on."""
        match = self.upcoming()
        if not match or not self.pet.data.get("madrid") or self.pet.data["focus"]:
            return
        self.card = MatchCard(self.pet, match)
        area = self.pet.area()
        self.card.move(area.right() - self.card.width() - 24, area.bottom() - self.card.height() - 24)
        self.card.show()
        self.pet.chant()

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

        slider = QSlider(Qt.Horizontal)
        slider.setRange(0, 100)
        slider.setSingleStep(10)
        slider.setPageStep(10)
        slider.setValue(d["volume"])
        slider.setFixedWidth(84)
        slider.setStyleSheet(
            "QSlider::groove:horizontal{height:6px;border-radius:3px;background:#f1e3d4;}"
            "QSlider::sub-page:horizontal{border-radius:3px;background:#ffb561;}"
            "QSlider::handle:horizontal{width:14px;margin:-5px 0;border-radius:7px;background:#ff8fa3;}")
        percent = label(f"{d['volume']}%", 11, "#6b6560")
        percent.setFixedWidth(32)
        apply = QTimer(slider)   # wait until the slider rests before making a sound
        apply.setSingleShot(True)
        apply.setInterval(300)
        apply.timeout.connect(lambda: pet.set_volume(slider.value()))
        slider.valueChanged.connect(lambda v: (percent.setText(f"{v}%"), apply.start()))
        self.body.addWidget(row(label("Volume"), None, slider, percent))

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
        self.last_chant, self.preview_until = 0, 0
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
        self.sounds = make_sounds(self.data["volume"])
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
        if not self.data["sound"] or not self.data["volume"]:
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
            if self.matches:
                self.matches.card_timer.start()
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
                if self.step_toward(self.path[0], 4.5 if self.mood == "run" else WALK_PACE * 0.7 * W / BW):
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
            pool = MATCH_ACTS if match_day and random.random() < 0.75 else CALM_ACTS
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
        """Cheer "Hala Madrid!" at most once every few minutes, unless asked for."""
        if not self.data["sound"] or not self.data["volume"] or (self.data["focus"] and not force):
            return
        if not force and time.time() - self.last_chant < 150:
            return
        self.last_chant = time.time()
        play_sound(self.sounds["hala"])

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

    def set_volume(self, value):
        self.data["volume"] = value
        self.save()
        self.sounds = make_sounds(value)
        self.noise("mew")   # let him hear how loud that is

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
