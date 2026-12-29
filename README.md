# Desktop Baby Elephant for Ubuntu (v3.0)

A modular, sculpted-2D desktop baby elephant companion built with Python, GTK3, and Cairo — zero sprites, zero GPU pipeline, zero focus stealing.

## Highlights

- **Non-intrusive windowing:** Uses X11 override-redirect (`Gtk.WindowType.POPUP`) so GNOME/Mutter excludes it from `_NET_CLIENT_LIST_STACKING` and focus-stealing prevention. Optional `GtkLayerShell` support activates automatically on Wayland when installed.
- **Themes & outfits:** 5 sculpted palettes (**Classic Gray**, **Pastel Pink**, **Sky Blue**, **Mint Fresh**, **Honey Gold**) and outfits (**Auto**, **Flower Crown**, **Sunglasses**, **Party Hat**, **Ribbon Bow** — auto mode also adds a cozy nightcap when sleeping and tiny reading glasses during Focus sessions).
- **Rich animations & toys:** Smooth horizontal turn easing, squash & stretch, trunk reach + chewing cheeks when feeding, **Dance**, **Yawn & Stretch**, **Blow Bubbles**, **Toss Ball / Peanut** with bouncing physics, dust puffs, floating musical notes, sparkles, confetti bursts, and cascading `Zzz`s.
- **Wellness & Focus Timer:**
  - Clickable inline **water reminder** bubble (`Drank ✓` / `Later`) with **daily streaks**, a **7-day Cairo bar chart** in Preferences, and automatic midnight rollover.
  - Optional **stretch / eye-break** reminders and **quiet hours** (supports overnight ranges like `22 → 8`).
  - Built-in **Focus / Pomodoro timer** (`25 min` / `50 min` / `5 min break`) with a compact progress ring above the elephant and celebratory confetti on completion.
- **Full Preferences & system integration:**
  - Tabbed **Preferences…** dialog saved atomically to `~/.config/desktop-pet-elephant/config.json`.
  - **Multi-monitor** selector (Primary, individual monitors, or patrol across All Monitors).
  - **Autostart toggle** (automatically migrates legacy `python3.desktop` entries).
  - Optional **system tray icon** when `gir1.2-ayatanaappindicator3-0.1` is installed.
  - **`F9`** screenshot hide/show toggle + optional auto-hide on **Print Screen**.

## Install & run

```bash
chmod +x install.sh
./install.sh
python3 desktop_pet.py
```

## Context menu (right-click)

- **States:** Walk / Stand / Sit / Sleep / Wake Up / Go Home
- **Feed ▸** Apple / Banana / Carrot
- **Play & Gestures ▸** Wave Trunk / Flap Ears / Spray Water / Trumpet! / Dance! / Yawn & Stretch / Blow Bubbles / Toss Ball / Toss Peanut
- **Focus Timer ▸** Focus 25 min / Focus 50 min / Short Break (5 min) / Stop Timer
- **Controls:** Log Water Cup (`X / Y cups · Nd streak`), Remind me now, Pause/Resume Reminders, Mute/Unmute Sounds, Preferences…, Hide (for screenshot), Quit

## Architecture

```text
desktop_pet.py                # Thin launcher shim
elephant_pet/
  constants.py                # Themes, outfits, states, moods, and tuning
  config.py                   # Validated JSON config, quiet hours, 30-day history & streaks
  geometry.py                 # Single source of truth for transforms, hitboxes, masks, patrol
  audio.py                    # Debounced paplay audio manager with linear volume & mute
  focus.py                    # Pure Focus / Pomodoro timer
  reminders.py                # Water & break reminders with quiet hours and history
  state.py                    # Pure headless pet state machine (toys, bubbles, confetti, turn easing)
  renderer.py                 # Sculpted Cairo 2D renderer, outfits, focus pill & inline bubbles
  monitors.py                 # Multi-monitor bounds enumeration
  autostart.py                # XDG autostart manager (migrates legacy python3.desktop)
  tray.py                     # Optional AyatanaAppIndicator3 / AppIndicator3 tray menu
  wayland.py                  # Optional GtkLayerShell overlay backend
  preferences.py              # Tabbed GTK3 Preferences dialog + 7-day Cairo hydration chart
  app.py                      # GTK3 window shell, submenus, input handling & hotkeys
tests/
  test_pet.py                 # Unit tests + headless Cairo rendering verification
sounds/                       # 12 bundled .wav sound effects
```

## Running tests

```bash
python3 -m unittest discover -s tests -v
```

## Notes & troubleshooting

- **X11 vs Wayland:** Works best on X11. On Wayland, install `gir1.2-gtklayershell-0.1` for overlay layering.
- **Tray icon:** Optional — install `gir1.2-ayatanaappindicator3-0.1` to keep controls accessible while hidden with `F9`.
- **No sound / notifications:** Ensure `pulseaudio-utils` (`paplay`) and `libnotify-bin` (`notify-send`) are installed.
