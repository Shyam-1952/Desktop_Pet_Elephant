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

Same as the last working version:
- Sits at the bottom-right corner by default; only moves via drag or
  the menu's **Walk** (patrols all four screen edges).
- **Only the elephant's own area is clickable** — elsewhere in the
  window, clicks pass straight through to your desktop.
- Right-click for the menu: **Walk / Sit / Sleep / Go Home**, gestures
  **Wave Trunk / Flap Ears / Spray Water / Trumpet!**, **Remind me
  now**, **Hide (for screenshot)**, **Quit**.
- **`F9`** instantly hides/shows it (for taking screenshots without it
  in frame).
- Best-effort auto-hide on Print Screen.
- Water reminder every clock multiple of 15 minutes (:00, :15, :30,
  :45) — speech bubble + desktop notification.

## Notes / troubleshooting

- **Click-through relies on X11** (confirmed you're on `x11` — good,
  this should work).
- **Transparency needs a compositor** — GNOME has one on by default.
- **No notification popup?** Check `libnotify-bin` is installed.
- If anything still looks or behaves oddly, run it from a terminal
  (not backgrounded with `nohup ... &`) so any warning/error prints
  directly where you can see and share it.
