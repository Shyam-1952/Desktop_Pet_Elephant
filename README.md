# Desktop Baby Elephant for Ubuntu (v2.0)

A lightweight, modular, shaded-2D desktop baby elephant built with Python, GTK3, and Cairo — zero sprites, zero GPU pipeline, zero focus stealing.

## Highlights

- **Non-intrusive windowing:** Runs as an X11 override-redirect (`Gtk.WindowType.POPUP`) window so GNOME/Mutter excludes it from `_NET_CLIENT_LIST_STACKING` and focus-stealing prevention. New apps, tabs, and dialogs always open directly in front.
- **Click-through mask:** Only the elephant (and its active reminder bubble) receives clicks; the mask mirrors automatically and scales dynamically from a single geometry source of truth.
- **Sculpted Cairo 2D art:** Radial-gradient shading, warm pink inner ears, trunk crease lines, crown & tail tufts, toenails, smooth squash & stretch, dynamic contact shadow, dust puffs, musical notes, hearts, sparkles, cascading `Zzz`s, and subtle hover eye tracking.
- **Interactive & expressive:**
  - Click the **head, ear, trunk, body, tail, or feet** for distinct reactions.
  - **Double-click** for a surprise jump + sparkle burst.
  - **Drag** anywhere on screen (remembers position if enabled).
  - Mood shifts with interactions and time of day (morning / day / evening / night) with idle fidgets, blinking, and breathing.
- **Inline water reminder & hydration tracker:** Shows a clickable ocean-blue bubble right above the elephant (**Drank ✓** / **Later**) plus a desktop notification, tracks daily cups against your goal, auto-resets at midnight, and pauses automatically while sleeping.
- **Live Preferences dialog:** Adjust size scale (`1.0×`–`3.0×`), walk speed, sound mute/volume (`paplay --volume`), reminder interval, snooze duration, daily goal, remembered position, and Print Screen auto-hide — saved atomically to `~/.config/desktop-pet-elephant/config.json`.
- **Screenshot-friendly:** Press **`F9`** anytime to toggle visibility; optional best-effort auto-hide on **Print Screen**.

## Install & run

```bash
chmod +x install.sh
./install.sh
python3 desktop_pet.py
```

## Context menu (right-click)

- **States:** Walk / Stand / Sit / Sleep / Wake Up / Go Home
- **Feed:** Apple / Banana / Carrot
- **Gestures:** Wave Trunk / Flap Ears / Spray Water / Trumpet!
- **Hydration & controls:** Log Cup (`X / Y cups today`), Remind me now, Pause/Resume Reminders, Mute/Unmute Sounds
- **Utilities:** Preferences…, Hide (for screenshot), Quit

## Architecture

```text
desktop_pet.py                # Thin launcher (compatible with existing autostart entries)
elephant_pet/
  constants.py                # Palette, states, moods, and animation tuning
  config.py                   # Validated, atomic JSON persistence
  geometry.py                 # Single source of truth for transforms, hitboxes, input shapes, patrol
  audio.py                    # Debounced paplay sound manager with linear volume & mute
  reminders.py                # Water reminder scheduler, snooze, and daily hydration tracker
  state.py                    # Pure headless pet state machine (no GTK dependency)
  renderer.py                 # Sculpted Cairo 2D renderer + inline reminder bubble layout
  preferences.py              # Non-blocking GTK3 Preferences window
  app.py                      # GTK3/X11 window shell, input handling, and hotkeys
tests/
  test_pet.py                 # Unit tests + headless Cairo rendering verification
sounds/                       # 12 bundled .wav sound effects
```

## Running tests

```bash
python3 -m unittest discover -s tests -v
```

## Notes & troubleshooting

- **X11 vs Wayland:** Global hotkeys (`pynput`), override-redirect layering, and X11 input-shape click-through work best on X11. On Wayland, the app degrades gracefully with a console notice.
- **No transparency?** Ensure your desktop compositor is enabled (on by default in GNOME).
- **No sound?** Ensure `pulseaudio-utils` (provides `paplay`) is installed and volume is above 0%.
- **No desktop notifications?** Ensure `libnotify-bin` is installed.
- **Debugging:** Run `python3 desktop_pet.py` directly in a terminal to see any warnings.
