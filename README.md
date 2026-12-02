# CYBER HUD

Cyber-themed hand-tracking control panel for Windows 10.
Control widgets with your fingers through a webcam: system monitor, clock, volume control, app launcher and a network radar.

پنل کنترل سایبری برای ویندوز ۱۰ که با دوربین و انگشت کار می‌کند.

## Install

Python 3.10 or 3.11 is recommended.

```
pip install -r requirements.txt
python cyber_hud.py
```

## Controls

| Action | Gesture |
|---|---|
| Move cursor | Index fingertip |
| Click | Pinch (thumb + index together) |
| Move a widget | Pinch on its title bar and drag |
| Change volume | Pinch on the volume slider and slide |
| Fullscreen | `F` |
| Quit | `Q` or `ESC` |

## Widgets

- **SYS//MONITOR**: CPU, RAM, disk, battery
- **CHRONO**: clock and date
- **AUDIO//CTRL**: Windows master volume
- **QUICK//EXEC**: launch Chrome, Notepad, Calculator, Explorer
- **RADAR//NET**: radar animation and live network speed

## Tech

Python, OpenCV, MediaPipe, psutil, pycaw
