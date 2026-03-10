#!/usr/bin/env python3
"""
HumanType — macOS Human Typing Simulator
Mimics realistic human typing: variable speed, natural pauses, and occasional typos.
"""
from __future__ import annotations

import sys
import time
import math
import random
import string
import threading
import subprocess
import ctypes
import tkinter as tk
from typing import Optional, Callable

try:
    from pynput.keyboard import Key, Controller
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False


# ──────────────────────────────────────────────────────────────────────────────
#  Human Typing Engine
# ──────────────────────────────────────────────────────────────────────────────

class HumanTypingEngine:
    """
    Simulates realistic human typing behaviour including:
      - Variable inter-keystroke delays derived from target WPM
      - Gaussian timing noise for natural rhythm
      - Sinusoidal momentum waves (speed bursts and lulls)
      - Post-punctuation and paragraph thinking pauses
      - Adjacent-key substitution typos with correction
      - Transposition typos ("teh" instead of "the")
      - Faster bigrams for common letter pairs
      - Recoverable pause/stop mid-run
    """

    # Adjacent keys on a standard QWERTY layout (lowercase only)
    ADJACENT_KEYS: dict = {
        'a': 'sqwz',  'b': 'vghn',  'c': 'xdfv',  'd': 'serfcx',
        'e': 'wsdr',  'f': 'drtgvc', 'g': 'ftyhbv', 'h': 'gyujnb',
        'i': 'ujko',  'j': 'huikmn', 'k': 'jiolm',  'l': 'kop',
        'm': 'njk',   'n': 'bhjm',   'o': 'iklp',   'p': 'ol',
        'q': 'wa',    'r': 'etdf',   's': 'awedxz',  't': 'ryfg',
        'u': 'yhji',  'v': 'cfgb',   'w': 'qase',    'x': 'zsdc',
        'y': 'tugh',  'z': 'asx',
    }

    # Bigrams typed faster due to hand alternation or natural roll
    FAST_BIGRAMS: frozenset = frozenset({
        'th', 'he', 'in', 'er', 'an', 'en', 'ed', 'on', 'es', 'at',
        'st', 'it', 'io', 're', 'nd', 'ou', 'ti', 'ha', 'to', 'is',
        'de', 'or', 'nt', 'ar', 'te', 'ng', 'se', 'al', 'le', 'ly',
        'ro', 'ri', 'no', 'me', 'hi', 'as', 'ca', 'co', 'ac', 'il',
    })

    # Very common short words are typed almost automatically (faster)
    FAST_WORDS: frozenset = frozenset({
        'the', 'and', 'to', 'of', 'a', 'in', 'is', 'it', 'that',
        'for', 'on', 'are', 'as', 'with', 'be', 'was', 'at', 'this',
        'or', 'by', 'an', 'not', 'but', 'if', 'so', 'do', 'up', 'can',
        'my', 'we', 'he', 'she', 'they', 'you', 'i', 'its', 'his', 'her',
    })

    def __init__(self) -> None:
        self.keyboard = Controller() if PYNPUT_AVAILABLE else None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Set = not paused

    # ── Control ─────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self._stop_event.clear()
        self._pause_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        self._pause_event.set()  # Unblock any waiting thread so it can exit

    def pause(self) -> None:
        self._pause_event.clear()

    def resume(self) -> None:
        self._pause_event.set()

    # ── Sleep helpers ────────────────────────────────────────────────────────

    def _sleep(self, seconds: float) -> bool:
        """Sleep in small increments, respecting pause and stop. Returns False if stopped."""
        deadline = time.perf_counter() + seconds
        while time.perf_counter() < deadline:
            if self._stop_event.is_set():
                return False
            self._pause_event.wait(timeout=0.05)
            if self._stop_event.is_set():
                return False
        return True

    # ── Timing model ─────────────────────────────────────────────────────────

    def _base_delay(self, wpm: float) -> float:
        """Convert WPM to seconds-per-character (avg 5 chars per word)."""
        return 60.0 / (wpm * 5.0)

    def _momentum(self, index: int) -> float:
        """Overlapping sine waves produce realistic speed bursts and lulls."""
        w1 = math.sin(index / 45.0) * 0.12
        w2 = math.sin(index / 17.0) * 0.06
        w3 = math.sin(index / 7.0)  * 0.02
        return max(0.5, 1.0 + w1 + w2 + w3)

    def _char_delay(
        self,
        char: str,
        prev_char: Optional[str],
        base: float,
        variability: float,
        word_boost: float,
    ) -> float:
        delay = base * word_boost

        # Common bigrams come faster
        if prev_char and (prev_char + char).lower() in self.FAST_BIGRAMS:
            delay *= 0.72

        # Brief hesitation before starting a new word
        if prev_char == ' ':
            delay *= random.uniform(0.85, 1.25)

        # Shifted / punctuation keys take longer
        if char.isupper() or char in string.punctuation:
            delay *= random.uniform(1.10, 1.45)

        # Gaussian noise scaled by variability
        noise = random.gauss(0, variability * base)
        return max(0.018, delay + noise)

    def _punctuation_pause(self, char: str, base: float) -> float:
        """Natural thinking pause after punctuation."""
        if char in '.!?':
            return random.uniform(0.25, 0.80)
        if char in ',;:':
            return random.uniform(0.08, 0.25)
        if char == '\n':
            return random.uniform(0.15, 0.55)
        return 0.0

    # ── Typo helpers ─────────────────────────────────────────────────────────

    def _adjacent_typo(self, char: str) -> Optional[str]:
        """Return a random adjacent key, or None if unavailable."""
        adjacents = self.ADJACENT_KEYS.get(char.lower(), '')
        if not adjacents:
            return None
        typo = random.choice(adjacents)
        return typo.upper() if char.isupper() else typo

    # ── Main entry point ─────────────────────────────────────────────────────

    def type_text(
        self,
        text: str,
        wpm: float,
        typo_rate: float,
        variability: float,
        on_progress: Optional[Callable] = None,
        on_complete: Optional[Callable] = None,
    ) -> None:
        """
        Type `text` with human-like behaviour.
        Runs synchronously — call from a background thread.
        """
        if not self.keyboard:
            return

        base = self._base_delay(wpm)
        total = len(text)
        prev_char: Optional[str] = None
        i = 0

        # Pre-tokenise words for the fast-word boost
        # Build a set of char ranges that belong to fast words
        # We detect word boundaries on the fly using prev_char context
        current_word_chars: list[str] = []
        in_fast_word = False

        while i < total:
            if self._stop_event.is_set():
                break

            # Block while paused
            self._pause_event.wait()
            if self._stop_event.is_set():
                break

            char = text[i]
            momentum = self._momentum(i)
            effective_base = base * momentum

            # Track the current word to detect fast words
            if char.isalpha() or char == "'":
                current_word_chars.append(char.lower())
            else:
                word = ''.join(current_word_chars)
                in_fast_word = word in self.FAST_WORDS
                current_word_chars.clear()

            word_boost = 0.75 if in_fast_word else 1.0

            # ── Transposition typo ──────────────────────────────────────────
            # Occasionally swap this char with the next one
            did_transpose = False
            if (
                typo_rate > 0
                and char.isalpha()
                and i + 1 < total
                and text[i + 1].isalpha()
                and random.random() < typo_rate * 0.3
            ):
                next_char = text[i + 1]
                # Type next char first
                delay = self._char_delay(next_char, prev_char, effective_base, variability, word_boost)
                if not self._sleep(delay):
                    break
                try:
                    self.keyboard.type(next_char)
                except Exception:
                    pass
                # Then type this char
                delay = self._char_delay(char, next_char, effective_base, variability, word_boost)
                if not self._sleep(delay):
                    break
                try:
                    self.keyboard.type(char)
                except Exception:
                    pass
                # Notice the mistake after a brief pause
                if not self._sleep(random.uniform(0.08, 0.35)):
                    break
                # Delete both
                for _ in range(2):
                    self.keyboard.press(Key.backspace)
                    self.keyboard.release(Key.backspace)
                    if not self._sleep(0.04):
                        break
                if self._stop_event.is_set():
                    break
                # Retype both correctly
                for correct in (char, next_char):
                    delay = self._char_delay(correct, prev_char, effective_base, variability, word_boost)
                    if not self._sleep(delay * 0.8):
                        break
                    try:
                        self.keyboard.type(correct)
                    except Exception:
                        pass
                if self._stop_event.is_set():
                    break
                prev_char = next_char
                i += 2
                did_transpose = True

            # ── Adjacent-key typo (delayed correction) ──────────────────────
            # Type the wrong key, keep going for a few chars, then notice
            # and backspace back to fix it — like a real human does.
            if not did_transpose and char.isalpha() and random.random() < typo_rate:
                typo_char = self._adjacent_typo(char)
                if typo_char:
                    # 1. Type the wrong key
                    delay = self._char_delay(typo_char, prev_char, effective_base, variability, word_boost)
                    if not self._sleep(delay):
                        break
                    try:
                        self.keyboard.type(typo_char)
                    except Exception:
                        pass

                    # 2. Blindly type 1–4 more characters before noticing
                    extra_chars = list(text[i + 1 : i + 1 + random.randint(1, 4)])
                    ec_prev = typo_char
                    for ec in extra_chars:
                        if self._stop_event.is_set():
                            break
                        ec_delay = self._char_delay(ec, ec_prev, effective_base, variability, word_boost)
                        if not self._sleep(ec_delay):
                            break
                        try:
                            self.keyboard.type(ec)
                        except Exception:
                            pass
                        ec_prev = ec
                    if self._stop_event.is_set():
                        break

                    # 3. Pause — realise something looks wrong
                    if not self._sleep(random.uniform(0.20, 0.60)):
                        break

                    # 4. Backspace over extra chars + the original typo
                    bs_count = len(extra_chars) + 1
                    for _ in range(bs_count):
                        if self._stop_event.is_set():
                            break
                        self.keyboard.press(Key.backspace)
                        self.keyboard.release(Key.backspace)
                        if not self._sleep(random.uniform(0.04, 0.09)):
                            break
                    if self._stop_event.is_set():
                        break

                    # 5. Brief pause then carefully retype: correct char + extras
                    if not self._sleep(random.uniform(0.06, 0.18)):
                        break
                    rt_prev = prev_char
                    for correct in [char] + extra_chars:
                        if self._stop_event.is_set():
                            break
                        rt_delay = self._char_delay(correct, rt_prev, effective_base * 0.85, variability * 0.5, word_boost)
                        if not self._sleep(rt_delay):
                            break
                        try:
                            self.keyboard.type(correct)
                        except Exception:
                            pass
                        rt_prev = correct
                    if self._stop_event.is_set():
                        break

                    # 6. Advance past the extra chars (current char already handled)
                    prev_char = extra_chars[-1] if extra_chars else char
                    i += 1 + len(extra_chars)
                    did_transpose = True  # skip the normal type block below

            # ── Type the correct character ──────────────────────────────────
            if not did_transpose:
                delay = self._char_delay(char, prev_char, effective_base, variability, word_boost)
                if not self._sleep(delay):
                    break
                try:
                    self.keyboard.type(char)
                except Exception:
                    pass

                # Post-punctuation pause
                punct_pause = self._punctuation_pause(char, base)
                if punct_pause > 0:
                    if not self._sleep(punct_pause):
                        break

                prev_char = char
                i += 1

            if on_progress and not self._stop_event.is_set():
                on_progress(i, total)

        if on_complete:
            on_complete()


# ──────────────────────────────────────────────────────────────────────────────
#  UI — Theme, helpers, custom widgets
# ──────────────────────────────────────────────────────────────────────────────

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"


def _ax_is_trusted() -> bool:
    """Return True if this process has macOS Accessibility permission."""
    if not IS_MAC:
        return True
    try:
        appsvcs = ctypes.cdll.LoadLibrary(
            '/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices')
        appsvcs.AXIsProcessTrusted.restype = ctypes.c_bool
        return bool(appsvcs.AXIsProcessTrusted())
    except Exception:
        return True  # Can't check → assume OK


def _open_accessibility_prefs() -> None:
    """Open System Settings → Privacy & Security → Accessibility."""
    try:
        subprocess.Popen([
            'open',
            'x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility'
        ])
    except Exception:
        pass

def _sf(size: int, weight: str = "normal") -> tuple:
    if IS_MAC:
        fam = "SF Pro Display" if size >= 18 else "SF Pro Text"
    elif IS_WIN:
        fam = "Segoe UI"
    else:
        fam = "Helvetica"
    return (fam, size, weight)

def _sfmono(size: int) -> tuple:
    if IS_MAC:
        return ("SF Mono", size)
    elif IS_WIN:
        return ("Consolas", size)
    return ("Courier New", size)

# ── Apple Liquid Glass palette ────────────────────────────────────────────────
_BG     = "#E8EEFF"   # window — soft lavender tint
_GLASS  = "#FFFFFF"   # card face — pure white
_BORDER = "#BBC8F5"   # glass rim
_SHADOW = "#C2CCEC"   # depth shadow layer
_HI     = "#F2F5FF"   # hover / subtle highlight
_TEXT   = "#1A1A2E"   # primary label
_SUB    = "#5A5F82"   # secondary label
_DIM    = "#9CA3C8"   # placeholder / disabled
_BLUE   = "#0A84FF"   # Apple blue
_BLUE_H = "#3A9FFF"   # blue hover
_GREEN  = "#30D158"   # success
_AMBER  = "#FF9F0A"   # warning / countdown
_RED    = "#FF453A"   # danger
_TRACK  = "#CDD5F5"   # progress track
_SEP    = "#CDD5F2"   # separator line


# ── Drawing helpers ───────────────────────────────────────────────────────────

def _pill_pts(x1: float, y1: float, x2: float, y2: float) -> list:
    """
    Control points for a pill/capsule shape using Tk's smooth polygon.
    Doubled corner-points force the B-spline to pass through them exactly.
    """
    r = (y2 - y1) / 2
    return [
        x1+r, y1,   x1+r, y1,
        x2-r, y1,   x2-r, y1,
        x2,   y1,   x2,   y1+r,
        x2,   y1+r, x2,   y2-r,
        x2,   y2-r, x2,   y2,
        x2-r, y2,   x2-r, y2,
        x1+r, y2,   x1+r, y2,
        x1,   y2,   x1,   y2-r,
        x1,   y2-r, x1,   y1+r,
        x1,   y1+r, x1,   y1,
    ]


def _rrect_pts(x1: float, y1: float, x2: float, y2: float, r: float) -> list:
    """Control points for a rounded rectangle."""
    return [
        x1+r, y1,   x1+r, y1,
        x2-r, y1,   x2-r, y1,
        x2,   y1,   x2,   y1+r,
        x2,   y1+r, x2,   y2-r,
        x2,   y2-r, x2,   y2,
        x2-r, y2,   x2-r, y2,
        x1+r, y2,   x1+r, y2,
        x1,   y2,   x1,   y2-r,
        x1,   y2-r, x1,   y1+r,
        x1,   y1+r, x1,   y1,
    ]


# ── Custom widget: pill button ────────────────────────────────────────────────

class _PillButton(tk.Canvas):
    """Pill-shaped button with hover highlight and glass specular effect."""

    H = 38

    def __init__(self, parent, text: str, command=None,
                 variant: str = "secondary", width: int = 120) -> None:
        super().__init__(parent, width=width, height=self.H,
                         bg=_BG, highlightthickness=0, cursor="hand2")
        self._text = text
        self._cmd  = command
        self._var  = variant
        self._dis  = False
        self._hov  = False

        self.bind("<Configure>", lambda _: self._draw())
        self.bind("<Enter>",     lambda _: self._on_hover(True))
        self.bind("<Leave>",     lambda _: self._on_hover(False))
        self.bind("<Button-1>",  lambda _: self._on_click())

    def _palette(self):
        if self._dis:
            return _TRACK, None, _DIM
        if self._var == "primary":
            return (_BLUE_H if self._hov else _BLUE), None, "#FFFFFF"
        if self._var == "danger":
            return ("#FF6561" if self._hov else _RED), None, "#FFFFFF"
        # secondary
        return (_HI if self._hov else _GLASS), _BORDER, _BLUE

    def _draw(self) -> None:
        self.delete("all")
        W, H = self.winfo_width(), self.winfo_height()
        if W < 4 or H < 4:
            return
        bg, bdr, fg = self._palette()
        solid = self._var in ("primary", "danger") and not self._dis

        # Drop shadow for solid buttons
        if solid:
            self.create_polygon(
                _pill_pts(1, 2, W - 1, H + 2),
                smooth=True, fill=_SHADOW, outline="")

        # Button body
        self.create_polygon(
            _pill_pts(0, 0, W, H),
            smooth=True, fill=bg, outline=bdr or bg,
            width=1 if bdr else 0)

        # Glass specular highlight on top edge
        if solid:
            r = H / 2
            self.create_line(r + 3, H * 0.27, W - r - 3, H * 0.27,
                             fill="white", width=1.3, capstyle="round")

        # Label
        self.create_text(W // 2, H // 2, text=self._text,
                         fill=fg, font=_sf(12, "bold"), anchor="center")

    def _on_hover(self, v: bool) -> None:
        if not self._dis:
            self._hov = v
            self._draw()

    def _on_click(self) -> None:
        if not self._dis and self._cmd:
            self._cmd()

    def config(self, state=None, text=None, **_) -> None:
        if state is not None:
            self._dis = (state == tk.DISABLED)
            self._hov = False
        if text is not None:
            self._text = text
        self._draw()

    configure = config


# ── Custom widget: glass progress bar ────────────────────────────────────────

class _ProgressBar(tk.Canvas):
    """Rounded pill progress bar with glass specular highlight."""

    H = 11

    def __init__(self, parent) -> None:
        super().__init__(parent, height=self.H, bg=_BG, highlightthickness=0)
        self._pct = 0.0
        self.bind("<Configure>", lambda _: self._draw())

    def set(self, pct: float) -> None:
        self._pct = max(0.0, min(100.0, float(pct)))
        self._draw()

    def _draw(self) -> None:
        self.delete("all")
        W, H = self.winfo_width(), self.winfo_height()
        if W < 4 or H < 4:
            return

        # Track
        self.create_polygon(_pill_pts(0, 0, W, H),
                            smooth=True, fill=_TRACK, outline="")

        if self._pct > 0:
            fw = max(float(H), W * self._pct / 100.0)
            color = _GREEN if self._pct >= 100.0 else _BLUE
            self.create_polygon(_pill_pts(0, 0, fw, H),
                                smooth=True, fill=color, outline="")
            # Specular highlight
            r = H / 2
            hx2 = fw - r
            if hx2 > r + 6:
                self.create_line(r + 3, H * 0.28, hx2, H * 0.28,
                                 fill="white", width=1.3, capstyle="round")


# ──────────────────────────────────────────────────────────────────────────────
#  Application
# ──────────────────────────────────────────────────────────────────────────────

class HumanTypeApp(tk.Tk):

    def __init__(self) -> None:
        super().__init__()
        self.title("HumanType")
        self.configure(bg=_BG)
        self.resizable(True, True)
        self.minsize(600, 500)

        self._engine = HumanTypingEngine()
        self._typing_thread: Optional[threading.Thread] = None
        self._is_typing = False
        self._is_paused = False

        self._build_ui()
        self._center(700, 580)

        if not PYNPUT_AVAILABLE:
            self.after(200, self._show_missing_banner)
        elif IS_MAC:
            self.after(400, self._check_ax_on_start)

    # ── Window helpers ────────────────────────────────────────────────────────

    def _center(self, w: int, h: int) -> None:
        self.geometry(f"{w}x{h}")
        self.update_idletasks()
        x = (self.winfo_screenwidth()  - w) // 2
        y = (self.winfo_screenheight() - h) // 2
        self.geometry(f"{w}x{h}+{x}+{y}")

    # ── UI Construction ───────────────────────────────────────────────────────
    #
    # Layout strategy: pack fixed elements from BOTTOM first, then the
    # expanding text area fills whatever space remains.  This guarantees
    # buttons/settings are always visible regardless of window height.

    def _build_ui(self) -> None:
        P = 20   # horizontal padding

        # ── Buttons — pinned to very bottom ──────────────────────────────
        btn_row = tk.Frame(self, bg=_BG)
        btn_row.pack(side=tk.BOTTOM, fill=tk.X, padx=P, pady=(10, 22))

        self.start_btn = _PillButton(btn_row, "▶  Start Typing",
                                     self._start_typing, variant="primary", width=162)
        self.start_btn.pack(side=tk.LEFT)

        self.pause_btn = _PillButton(btn_row, "⏸  Pause",
                                     self._toggle_pause, variant="secondary", width=112)
        self.pause_btn.pack(side=tk.LEFT, padx=(10, 0))
        self.pause_btn.config(state=tk.DISABLED)

        self.stop_btn = _PillButton(btn_row, "⏹  Stop",
                                    self._stop_typing, variant="danger", width=100)
        self.stop_btn.pack(side=tk.LEFT, padx=(10, 0))
        self.stop_btn.config(state=tk.DISABLED)

        tk.Label(btn_row, text="Switch to target window before countdown.",
                 font=_sf(10), fg=_DIM, bg=_BG).pack(side=tk.RIGHT)

        # ── Status label ──────────────────────────────────────────────────
        self.status_label = tk.Label(
            self, text="Ready — paste text above and click Start.",
            font=_sf(11), fg=_SUB, bg=_BG, anchor=tk.W)
        self.status_label.pack(side=tk.BOTTOM, fill=tk.X, padx=P, pady=(0, 6))

        # ── Progress bar ──────────────────────────────────────────────────
        self.progress_bar = _ProgressBar(self)
        self.progress_bar.pack(side=tk.BOTTOM, fill=tk.X, padx=P)

        # ── Separator ─────────────────────────────────────────────────────
        tk.Frame(self, bg=_SEP, height=1).pack(
            side=tk.BOTTOM, fill=tk.X, padx=P, pady=(14, 10))

        # ── Settings knobs ────────────────────────────────────────────────
        settings_row = tk.Frame(self, bg=_BG)
        settings_row.pack(side=tk.BOTTOM, fill=tk.X, padx=P)

        self.wpm_var   = tk.IntVar(value=80)
        self.var_var   = tk.IntVar(value=40)
        self.typo_var  = tk.IntVar(value=4)
        self.delay_var = tk.IntVar(value=5)

        self._add_knob(settings_row, "SPEED",       self.wpm_var,   20, 200, " WPM")
        self._add_knob(settings_row, "VARIABILITY", self.var_var,    0, 100, "%")
        self._add_knob(settings_row, "TYPO RATE",   self.typo_var,   0,  15, "%")
        self._add_knob(settings_row, "DELAY",       self.delay_var,  1,  30, "s")

        tk.Label(self, text="SETTINGS", font=_sf(9, "bold"), fg=_DIM, bg=_BG
                 ).pack(side=tk.BOTTOM, anchor=tk.W, padx=P, pady=(0, 4))

        # ── Header — top ──────────────────────────────────────────────────
        header = tk.Frame(self, bg=_BG)
        header.pack(side=tk.TOP, fill=tk.X, padx=P, pady=(20, 0))

        tk.Label(header, text="HumanType",
                 font=_sf(26, "bold"), fg=_TEXT, bg=_BG).pack(side=tk.LEFT)
        tk.Label(header, text="  ·  Typing Simulator",
                 font=_sf(13), fg=_SUB, bg=_BG).pack(side=tk.LEFT, pady=(8, 0))

        tk.Label(self, text="TEXT TO TYPE", font=_sf(9, "bold"), fg=_DIM, bg=_BG
                 ).pack(side=tk.TOP, anchor=tk.W, padx=P, pady=(14, 4))

        # ── Text area — glass card, fills remaining space ─────────────────
        # Three-layer stack: shadow → border → white face
        shadow = tk.Frame(self, bg=_SHADOW)
        shadow.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=P)

        border = tk.Frame(shadow, bg=_BORDER)
        border.pack(fill=tk.BOTH, expand=True, padx=(0, 2), pady=(0, 2))

        face = tk.Frame(border, bg=_GLASS)
        face.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        # Specular top-edge highlight (glass catching light)
        tk.Frame(face, bg="#EEF3FF", height=2).pack(side=tk.TOP, fill=tk.X)

        self._placeholder_text   = "Paste or type your text here…"
        self._placeholder_active = True

        self.text_input = tk.Text(
            face, wrap=tk.WORD,
            font=_sfmono(12),
            fg=_DIM, bg=_GLASS,
            insertbackground=_BLUE,
            selectbackground=_BLUE,
            selectforeground="#FFFFFF",
            bd=0, padx=14, pady=10,
            relief=tk.FLAT,
        )
        self.text_input.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.text_input.insert("1.0", self._placeholder_text)

        sb = tk.Scrollbar(face, command=self.text_input.yview,
                          bg=_GLASS, troughcolor="#E8EDFF",
                          highlightthickness=0, bd=0)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.text_input.configure(yscrollcommand=sb.set)

        self.text_input.bind("<FocusIn>",  self._placeholder_clear)
        self.text_input.bind("<FocusOut>", self._placeholder_restore)

    def _add_knob(self, parent: tk.Frame, label: str, var: tk.IntVar,
                  from_: int, to: int, suffix: str) -> None:
        """Glass card knob with label, large value readout, and slider."""
        # Shadow → border → face (same three-layer technique as text card)
        shadow = tk.Frame(parent, bg=_SHADOW)
        shadow.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 8))

        brd = tk.Frame(shadow, bg=_BORDER)
        brd.pack(fill=tk.BOTH, expand=True, padx=(0, 2), pady=(0, 2))

        face = tk.Frame(brd, bg=_GLASS, padx=10, pady=6)
        face.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        # Specular top line
        tk.Frame(face, bg="#F4F7FF", height=1).pack(fill=tk.X)

        tk.Label(face, text=label, font=_sf(8, "bold"),
                 fg=_DIM, bg=_GLASS).pack(anchor=tk.W)

        val_lbl = tk.Label(face, text=f"{var.get()}{suffix}",
                           font=_sf(20, "bold"), fg=_TEXT, bg=_GLASS)
        val_lbl.pack(anchor=tk.W)

        tk.Scale(
            face, from_=from_, to=to, orient=tk.HORIZONTAL,
            variable=var, showvalue=False,
            bg=_GLASS, fg=_DIM,
            troughcolor=_TRACK, activebackground=_BLUE,
            highlightthickness=0, bd=0,
            sliderlength=14, sliderrelief=tk.FLAT,
        ).pack(fill=tk.X)

        def _upd(*_): val_lbl.config(text=f"{var.get()}{suffix}")
        var.trace_add("write", _upd)

    # ── Placeholder ───────────────────────────────────────────────────────────

    def _placeholder_clear(self, _=None) -> None:
        if self._placeholder_active:
            self.text_input.delete("1.0", tk.END)
            self.text_input.config(fg=_TEXT)
            self._placeholder_active = False

    def _placeholder_restore(self, _=None) -> None:
        if not self.text_input.get("1.0", tk.END).strip():
            self.text_input.insert("1.0", self._placeholder_text)
            self.text_input.config(fg=_DIM)
            self._placeholder_active = True

    def _get_text(self) -> str:
        txt = self.text_input.get("1.0", tk.END).rstrip("\n")
        if self._placeholder_active or txt.strip() == self._placeholder_text:
            return ""
        return txt

    # ── Typing control ────────────────────────────────────────────────────────

    def _check_ax_on_start(self) -> None:
        if not _ax_is_trusted():
            self._set_status(
                "⚠  Accessibility permission required — click Start for details.", _AMBER)

    def _show_accessibility_dialog(self) -> None:
        dlg = tk.Toplevel(self)
        dlg.title("Accessibility Permission Required")
        dlg.configure(bg=_BG)
        dlg.resizable(False, False)
        dlg.grab_set()
        dlg.geometry("440x210")
        self.update_idletasks()
        x = self.winfo_x() + (self.winfo_width()  - 440) // 2
        y = self.winfo_y() + (self.winfo_height() - 210) // 2
        dlg.geometry(f"440x210+{x}+{y}")

        tk.Label(dlg, text="Accessibility Permission Required",
                 font=_sf(15, "bold"), fg=_TEXT, bg=_BG).pack(pady=(22, 8))
        tk.Label(
            dlg,
            text=(
                "HumanType needs Accessibility permission to type into\n"
                "other apps.  Every time the app is rebuilt it gets a new\n"
                "identity — you must re-add it to the list.\n\n"
                "Open Settings → Privacy & Security → Accessibility,\n"
                "then add HumanType.app (remove any old entry first)."
            ),
            font=_sf(11), fg=_SUB, bg=_BG, justify=tk.CENTER,
        ).pack(padx=20)

        btn_frame = tk.Frame(dlg, bg=_BG)
        btn_frame.pack(pady=(14, 0))
        _PillButton(btn_frame, "Open Settings",
                    lambda: (_open_accessibility_prefs(), dlg.destroy()),
                    variant="primary", width=160).pack(side=tk.LEFT, padx=6)
        _PillButton(btn_frame, "Dismiss",
                    dlg.destroy, width=100).pack(side=tk.LEFT, padx=6)

    def _start_typing(self) -> None:
        text = self._get_text()
        if not text:
            self._set_status("Please enter some text first.", _AMBER)
            return
        if not PYNPUT_AVAILABLE:
            self._set_status("pynput is not installed. See the banner above.", _RED)
            return
        if IS_MAC and not _ax_is_trusted():
            self._show_accessibility_dialog()
            return
        self.start_btn.config(state=tk.DISABLED)
        self._run_countdown(self.delay_var.get(), text)

    def _run_countdown(self, seconds: int, text: str) -> None:
        def _t():
            for i in range(seconds, 0, -1):
                if not self.winfo_exists():
                    return
                self.after(0, lambda n=i: self._set_status(
                    f"Starting in {n}s … switch to your target window!", _AMBER))
                time.sleep(1)
            if self.winfo_exists():
                self.after(0, lambda: self._begin_typing(text))
        threading.Thread(target=_t, daemon=True).start()

    def _begin_typing(self, text: str) -> None:
        self._is_typing = True
        self._is_paused = False
        self._engine.reset()
        self.pause_btn.config(state=tk.NORMAL, text="⏸  Pause")
        self.stop_btn.config(state=tk.NORMAL)
        self.progress_bar.set(0)
        self._set_status("Typing…", _GREEN)

        wpm         = self.wpm_var.get()
        variability = self.var_var.get() / 100.0
        typo_rate   = self.typo_var.get() / 100.0

        def on_progress(done: int, total: int) -> None:
            if self.winfo_exists():
                pct = done / total * 100
                self.after(0, lambda: self.progress_bar.set(pct))
                self.after(0, lambda: self._set_status(
                    f"Typing…  {done} / {total} chars  ({pct:.0f}%)", _GREEN))

        def on_complete() -> None:
            if self.winfo_exists():
                self.after(0, self._on_complete)

        self._typing_thread = threading.Thread(
            target=self._engine.type_text,
            args=(text, wpm, typo_rate, variability, on_progress, on_complete),
            daemon=True)
        self._typing_thread.start()

    def _toggle_pause(self) -> None:
        if self._is_paused:
            self._engine.resume()
            self._is_paused = False
            self.pause_btn.config(text="⏸  Pause")
            self._set_status("Typing…", _GREEN)
        else:
            self._engine.pause()
            self._is_paused = True
            self.pause_btn.config(text="▶  Resume")
            self._set_status("Paused.", _AMBER)

    def _stop_typing(self) -> None:
        self._engine.stop()
        self._is_typing = False
        self._is_paused = False
        self._reset_controls()
        self._set_status("Stopped.", _RED)

    def _on_complete(self) -> None:
        self._is_typing = False
        self.progress_bar.set(100)
        self._reset_controls()
        self._set_status("Done — all text has been typed.", _GREEN)

    def _reset_controls(self) -> None:
        self.start_btn.config(state=tk.NORMAL)
        self.pause_btn.config(state=tk.DISABLED, text="⏸  Pause")
        self.stop_btn.config(state=tk.DISABLED)

    def _set_status(self, msg: str, color: Optional[str] = None) -> None:
        self.status_label.config(text=msg, fg=color or _SUB)

    # ── Missing dependency banner ─────────────────────────────────────────────

    def _show_missing_banner(self) -> None:
        banner = tk.Frame(self, bg=_RED)
        tk.Label(
            banner,
            text="  ⚠  pynput not installed.  Run:  pip install pynput  then relaunch.",
            font=_sf(11, "bold"), fg="#FFFFFF", bg=_RED,
        ).pack(side=tk.LEFT, pady=8, padx=10)
        banner.pack(side=tk.BOTTOM, fill=tk.X)


# ──────────────────────────────────────────────────────────────────────────────

def main() -> None:
    app = HumanTypeApp()
    app.mainloop()


if __name__ == "__main__":
    main()
