# Desktop Baby Elephant for Ubuntu (Shaded 2D)

Back on the Cairo 2D renderer — the one that's run reliably through
every earlier version on this machine — after the true-3D OpenGL
attempt turned out to render as a blank box and broke right-click/quit
on this setup (GLArea + Overlay + input-shape didn't cooperate here,
with no crash/error to debug from). Rather than keep guessing blind
against a display I can't see, this version goes back to what's proven
to actually work, with radial-gradient shading (light-to-dark on every
shape, plus a soft contact shadow) added for a more sculpted, dimensional
look than the flat cartoon had.

Gestures still really move the trunk and ears (they're vector shapes
with control points, not a static image) — it's just not literal
rotatable 3D geometry.

## 1. Install dependencies (one-time)

```bash
chmod +x install.sh
./install.sh
```

`python3-opengl` is **no longer needed** — this version doesn't touch
OpenGL at all.

## 2. Run it

```bash
python3 desktop_pet.py
```

## Behavior

- Sits at the bottom-right corner by default; only moves via drag or
  the menu's **Walk** (patrols all four screen edges).
- **Only the elephant's own area is clickable** — elsewhere in the
  window, clicks pass straight through to your desktop. The click-through
  mask mirrors automatically when the elephant turns left or right.
- **Interactive clicks:** Click the head, ear, trunk, body, tail, or
  feet for part-specific reactions; double-click for a surprise jump.
- Right-click for the menu:
  - States: **Walk / Stand / Sit / Sleep / Wake Up / Go Home**
  - Feeding: **Feed Apple / Feed Banana / Feed Carrot**
  - Gestures: **Wave Trunk / Flap Ears / Spray Water / Trumpet!**
  - Utilities: **Remind me now**, **Hide (for screenshot)**, **Quit**
- **Mood, time-of-day & audio:** Mood shifts with interactions and time
  of day (morning/day/evening/night), with random idle movements,
  blinking, breathing, and `.wav` sound effects from `sounds/` via `paplay`.
- **`F9`** instantly hides/shows it (for taking screenshots without it
  in frame).
- Best-effort auto-hide on Print Screen.
- **Water reminder:** Every 30 minutes (`:00`, `:30`, paused while
  sleeping) — speech bubble + desktop notification, followed by a
  "Did you drink water?" prompt after 10 seconds. Choosing **No** (or
  closing the dialog) snoozes the reminder for 2 minutes.

## Notes / troubleshooting

- **Click-through relies on X11** (confirmed you're on `x11` — good,
  this should work).
- **Transparency needs a compositor** — GNOME has one on by default.
- **No notification popup?** Check `libnotify-bin` is installed.
- **No sound?** Check `pulseaudio-utils` (provides `paplay`) is installed.
- If anything still looks or behaves oddly, run it from a terminal
  (not backgrounded with `nohup ... &`) so any warning/error prints
  directly where you can see and share it.
