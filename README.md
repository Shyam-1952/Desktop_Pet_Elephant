# Desktop Baby Elephant for Ubuntu (v4.0)

A modular, sculpted-2D desktop baby elephant companion built with Python, GTK3, and Cairo — zero sprites, zero GPU pipeline, zero focus stealing.

## Highlights

- **Non-intrusive windowing:** Runs as an X11 override-redirect (`Gtk.WindowType.POPUP`) window so GNOME/Mutter excludes it from `_NET_CLIENT_LIST_STACKING` and focus-stealing prevention. Optional `GtkLayerShell` support activates automatically on Wayland when installed.
- **Single-instance lock & native cursors:** `fcntl.flock` prevents duplicate elephants if autostart + manual run overlap; pointer hand on buttons, open/grabbing hand when hovering or dragging.
- **Themes, outfits, XP & seasons:**
  - 5 sculpted palettes (**Classic Gray**, **Pastel Pink**, **Sky Blue**, **Mint Fresh**, **Honey Gold**).
  - Friendship **XP & levels** (`1`–`10`) unlock bonus outfits (**Cozy Scarf**, **Sprout Leaf**, **Royal Crown**, **Wizard Hat**), plus **Flower Crown**, **Sunglasses**, **Party Hat**, **Ribbon Bow**, **Auto** (cozy **nightcap** + glowing **moon & stars** at night, reading **glasses** during Focus), and seasonal **Santa** (Dec) / **Witch** (Oct) hats.
- **Playful physics & gestures:**
  - **Cross-Screen Fetch!** launches a bouncing ball across the entire active monitor — the elephant runs over to catch it.
  - **Follow Mouse** mode gently trots toward your cursor.
  - Smooth horizontal turn easing, trunk reach + shrinking food + chewing cheeks, **Dance!**, **Yawn & Stretch**, **Blow Bubbles**, **Toss Ball/Peanut**, confetti bursts, sparkles, dust puffs, and cascading `Zzz`s.
- **17 bundled `.wav` sounds:** Dedicated synthesized effects for `eat`, `bubbles`, `yawn`, `focus_done`, and `dance` alongside the original 12 sounds.
- **Desktop awareness:**
  - **Auto-sleep on idle** via Mutter `IdleMonitor` (or `xprintidle`) with `"Welcome back!"` wake-up.
  - **Music vibe mode** via `playerctl` / MPRIS — subtle head & ear bob while media plays.
- **Wellness & Focus Timer:**
  - Clickable inline **water** (`Drank ✓` / `Later`) and **stretch/eye-break** (`Done ✓` / `Later`) bubbles with customizable messages, **quiet hours**, **daily streaks**, a **7-day Cairo bar chart**, **Weekly Summary**, and **CSV export**.
  - Built-in **Focus / Pomodoro timer** (`25m` / `50m` / `5m break`) with a compact progress ring pill and chime + confetti completion.
- **Configurable global hotkeys** (in Preferences): `F9` Hide/Show, `F10` Log Water, `F8` Focus Timer, `F7` Cross-Screen Fetch, plus optional **Print Screen** auto-hide.
- **Multi-monitor, autostart & optional tray:** Choose Primary, a specific monitor, or All Monitors; manage autostart in Preferences; optional tray icon via `gir1.2-ayatanaappindicator3-0.1`.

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
