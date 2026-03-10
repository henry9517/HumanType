# HumanType

A macOS app that mimics realistic human typing. Paste in any text and HumanType will type it with natural variation in speed, rhythm, and occasional typos — indistinguishable from a real person typing.

## Features

- **Variable speed** — WPM-based timing with Gaussian noise and sinusoidal momentum waves
- **Natural rhythm** — bigram speed boosts, word-boundary hesitation, punctuation pauses
- **Realistic typos** — adjacent-key substitutions and transpositions, with delayed self-correction (types a few more chars before noticing and backspacing)
- **Liquid Glass UI** — Apple-inspired design with glass cards, pill buttons, and a smooth progress bar
- **Configurable** — Speed (WPM), variability, typo rate, and start delay

## Requirements

- Python 3.10+
- Tkinter (usually bundled with Python; on macOS use Homebrew `python-tk@3.12` for Tk 9.0)
- [pynput](https://pypi.org/project/pynput/) (`pip install pynput`)

## Running from source

**macOS / Linux**
```bash
pip install pynput
python3 humantype.py
```
Or use the launcher (auto-installs pynput):
```bash
./launch.sh
```

**Windows**
```bat
pip install pynput
python humantype.py
```
Or double-click `launch.bat`.

## Building a standalone executable

### macOS (.app)

> Requires Homebrew Python with Tk 9.0: `brew install python-tk@3.12`

```bash
pip install pyinstaller
python3 -m PyInstaller \
  --windowed \
  --name HumanType \
  --hidden-import pynput.keyboard._darwin \
  --hidden-import pynput.mouse._darwin \
  humantype.py
```

The `.app` will appear in `dist/`.

> **Accessibility permission:** macOS requires HumanType to have Accessibility access to inject keystrokes. The app detects this automatically and guides you to System Settings → Privacy & Security → Accessibility. After every rebuild you must re-add the new `.app` to the list.

### Windows (.exe)

```bat
pip install pyinstaller
python -m PyInstaller ^
  --windowed ^
  --name HumanType ^
  --hidden-import pynput.keyboard._win32 ^
  --hidden-import pynput.mouse._win32 ^
  humantype.py
```

The `.exe` will appear in `dist\HumanType\`. No special permissions are required on Windows.
