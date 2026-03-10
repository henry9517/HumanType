# HumanType

A macOS app that mimics realistic human typing. Paste in any text and HumanType will type it with natural variation in speed, rhythm, and occasional typos — indistinguishable from a real person typing.

## Features

- **Variable speed** — WPM-based timing with Gaussian noise and sinusoidal momentum waves
- **Natural rhythm** — bigram speed boosts, word-boundary hesitation, punctuation pauses
- **Realistic typos** — adjacent-key substitutions and transpositions, with delayed self-correction (types a few more chars before noticing and backspacing)
- **Liquid Glass UI** — Apple-inspired design with glass cards, pill buttons, and a smooth progress bar
- **Configurable** — Speed (WPM), variability, typo rate, and start delay

## Requirements

- macOS (Apple Silicon or Intel)
- Python 3.10+ with Tk 9.0 (Homebrew `python-tk@3.12` recommended)
- [pynput](https://pypi.org/project/pynput/) (`pip install pynput`)

## Running from source

```bash
pip install pynput
python3 humantype.py
```

Or use the launcher script which installs pynput automatically:

```bash
./launch.sh
```

## Building a standalone .app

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

> **Note:** macOS Accessibility permission must be granted to HumanType for keystroke injection to work. The app will detect if permission is missing and guide you to System Settings → Privacy & Security → Accessibility. After every rebuild you must re-add the new `.app` to the list.
