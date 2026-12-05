# Crimson ASCII Eye

Interactive 3D spherical Gothic Crimson ASCII Eye that tracks your mouse cursor in real time with spring-damping inertia, pupil constriction, anatomical eyelids, natural slow blinking, and optional audio-reactive glitch pulses.

Available as both a **2K/4K Web / Wallpaper Engine** version (`index.html`) and a **Python desktop app** (`crimson_eye.py`).

![Crimson ASCII Eye Preview](preview.jpg)

---

## Links

- **Wallpaper Engine (Steam Workshop):** [Crimson ASCII Eye [2K/4K]](https://steamcommunity.com/sharedfiles/filedetails/?id=3849944732)
- **Telegram (`larp.archive`):** updates, new interactive ASCII art & drops

---

## Features

- **3D Spherical Raycasted Gaze** — real 3D normal rotation with critically-damped spring physics
- **Reactive Pupil & Eyelids** — dynamic pupil constriction when the cursor approaches, organic blinking & eyelid shadows
- **2K / 4K Ready (up to 64,000 live ASCII symbols)** — GPU-accelerated pre-rendered glyph atlas running smoothly at 60 FPS
- **Full Wallpaper Engine Customization (`project.json`):**
  - `Accent / Iris Color`
  - `ASCII Detail` (`180–400` columns)
  - `Eye Size` (`0.45–1.15`)
  - `Mouse Sensitivity`
  - `Auto Blink`, `Blink Speed`, and `Blink Interval`
  - `Audio Reactive Glitch`
  - `Soft / No-Flicker Mode (Eye-Friendly)` — minimal glyph ramp & zero micro-jitter for sensitive eyes
  - `Subtle Code Backdrop`

---

## Quick Start

### 1. Browser / Wallpaper Engine / Lively Wallpaper (No install)
- **Steam Workshop:** subscribe directly [here](https://steamcommunity.com/sharedfiles/filedetails/?id=3849944732).
- **Local / Browser:** download this repo as ZIP, unpack, and open `index.html` in any browser (`F11` for fullscreen) — or import `index.html` into **Wallpaper Engine** (*Open Wallpaper → Open from File*) / **Lively Wallpaper**.

### 2. Python Interactive Window (60 FPS)
```bash
pip install -r requirements.txt
python crimson_eye.py
```

**Controls (Python):**
- `Mouse` — look around
- `Left Click` — blink & focus glitch pulse
- `Space` — blink
- `G` — glitch pulse
- `Esc` — quit

---

## License

[MIT](LICENSE)
