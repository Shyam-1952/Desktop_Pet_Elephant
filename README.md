# Desktop Baby Elephant for Ubuntu (v6.1)

A modular desktop baby elephant companion built with Python, GTK3, and Cairo — featuring a **photorealistic Indian temple elephant** with an articulated 4-leg biomechanical rig (default) plus a **Cute Chibi Vector** mode with themes & outfits. Zero GPU pipeline, zero focus stealing.

## Highlights

- **Photorealistic Baby Elephant Mode (default):**
  - Articulated **pure-Cairo 4-leg rig** (`assets/rig/`) with real **lateral-sequence elephant gait** (`BL → FL → BR → FR`), **2-segment knee/ankle bends**, ground-locked stride speed, **smooth start/stop walk easing**, **per-foot moving contact shadows**, live **trunk sway**, **tail swish**, and **pixel-matched blinking** both standing and mid-step.
  - Dedicated photorealistic poses for **sitting**, **peacefully sleeping** (with `Zzz` + night crescent moon & stars), **happy trunk-raised** (`spray`, `bubbles`, `trumpet`, `wave`, `dance`), and **playful toy-nudge** (`toy`, `fetch`, reaching for food).
  - Footfall-synced soft **brass *gajjelu* ankle-bell chime** (`sounds/gajjelu_step.wav`) + dust puffs, landing bounce on drag drop, and warm breathing **Focus Mode** halo.
- **Cute Chibi Vector Mode:**
  - 5 color themes (**Classic Gray**, **Pastel Pink**, **Sky Blue**, **Mint Fresh**, **Honey Gold**), Sri Venkateswara Swamy tilakam & temple markings, anklet bells & marigold garland, XP-unlocked outfits (**Cozy Scarf**, **Sprout Leaf**), **Flower Crown**, **Sunglasses**, **Ribbon Bow**, and reading glasses during Focus.
- **Non-intrusive windowing:** X11 override-redirect (`Gtk.WindowType.POPUP`) so GNOME/Mutter skips taskbar/focus stealing; single-instance lock (`fcntl.flock`); optional `GtkLayerShell` on Wayland; custom elephant **system tray icon** (`gir1.2-ayatanaappindicator3-0.1`).
- **UI/UX craft:**
  - Context-aware GTK CSS–styled **Preferences** dialog with live animated preview, theme swatch cards, size presets (`S/M/L/XL`), opacity slider (`40%`–`100%`), **Ghost Mode** (`F6`), dock bottom margin (default `52px`), magnetic edge snapping, optional hover quick-action bar, **4-second Undo toast**, interactive **7-day hydration chart** (click `+1` / Shift+click `−1`), CSV export, and 3-step tips tour.
- **Playful physics & 18 bundled sounds:** **Cross-Screen Fetch!**, **Follow Mouse**, **Dance!**, **Yawn & Stretch**, **Blow Bubbles**, **Toss Ball/Peanut** (click the ball to bounce it!), chewing animations, confetti bursts, and 18 `.wav` sound effects.
- **Desktop awareness & wellness:** Auto-sleep on idle (`Mutter IdleMonitor` / `xprintidle`), music vibe bob (`playerctl` / MPRIS), **Focus / Pomodoro timer**, inline water & break reminders with custom messages, **quiet hours**, **weekly summary**, **multi-monitor**, and **autostart**.

## Hotkeys (customizable in Preferences)

- **`F9`** — Hide / Show (smooth fade)
- **`F10`** — Quick-log a water cup
- **`F8`** — Start / Stop 25-min Focus timer
- **`F7`** — Cross-Screen Fetch!
- **`F6`** — Toggle Ghost Mode (click-through)
- **`Print Screen`** — Best-effort instant auto-hide

## Install & run

```bash
chmod +x install.sh
./install.sh
python3 desktop_pet.py
```

## Running tests

```bash
python3 -m unittest discover -s tests -v
```
