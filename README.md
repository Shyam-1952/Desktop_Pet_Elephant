# Desktop Baby Elephant for Ubuntu (v5.0)

A modular, sculpted-2D desktop baby elephant companion built with Python, GTK3, and Cairo — zero sprites, zero GPU pipeline, zero focus stealing.

## Highlights

- **Non-intrusive windowing:** Runs as an X11 override-redirect (`Gtk.WindowType.POPUP`) window so GNOME/Mutter excludes it from `_NET_CLIENT_LIST_STACKING` and focus-stealing prevention. Single-instance lock (`fcntl.flock`) prevents duplicates; optional `GtkLayerShell` activates on Wayland when installed.
- **v5.0 UI/UX craft:**
  - **Floating quick-action bar** on hover (**Feed · Fetch · Water · Focus · Sleep · Settings**) + compact **status micro-pill** (`Lv. X · cups · streak`).
  - **Subtle body-part hover glow** and **native cursor feedback** (pointer on buttons, grab/grabbing on pet).
  - **Live animated preview** & **color-swatch theme picker** inside a modern GTK CSS–styled Preferences window.
  - **Smooth fades** for `F9` hide/show, hover bar, and bubbles.
  - **Opacity slider** (`40%`–`100%`) + one-click **Ghost Mode** (`F6`: 45% translucent + full click-through).
  - **Dock bottom margin** (default `52px`, sits cleanly above the Ubuntu dock) + **magnetic edge snapping** when dragged.
  - **4-second Undo toast** after logging water, **`−` / `+` buttons**, and **interactive 7-day chart** (hover tooltip + click `+1` / Shift+click `−1`).
  - **First-run 3-step tips tour** (replayable from Preferences).
- **Themes, outfits, XP & seasons:** 5 palettes (**Classic Gray**, **Pastel Pink**, **Sky Blue**, **Mint Fresh**, **Honey Gold**); XP levels `1`–`10` unlocking **Cozy Scarf**, **Sprout Leaf**, **Royal Crown**, and **Wizard Hat**; **Auto** mode adds **nightcap + moon & stars** at night, reading **glasses** during Focus, **Santa** (Dec), and **Witch** (Oct) hats.
- **Playful physics & 17 bundled sounds:** **Cross-Screen Fetch!**, **Follow Mouse**, **Dance!**, **Yawn & Stretch**, **Blow Bubbles**, **Toss Ball/Peanut**, chewing animations, confetti bursts, and 17 `.wav` sound effects (`eat`, `bubbles`, `yawn`, `focus_done`, `dance` + original 12).
- **Desktop awareness & wellness:** Auto-sleep on idle (`Mutter IdleMonitor` / `xprintidle`), music vibe bob (`playerctl` / MPRIS), **Focus / Pomodoro timer**, inline water & break reminders with custom messages, **quiet hours**, **weekly summary**, **CSV export**, **multi-monitor**, **autostart**, and optional **tray icon** (`gir1.2-ayatanaappindicator3-0.1`).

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
