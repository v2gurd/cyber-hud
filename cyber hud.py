"""
CYBER HUD - Windows 10 hand-tracking control panel
نصب:  pip install opencv-python mediapipe psutil pycaw comtypes numpy
اجرا:  python cyber_hud.py
کنترل: نوک انگشت اشاره = موس | نزدیک کردن شست و اشاره (Pinch) = کلیک / کشیدن
خروج: Q یا ESC | تمام صفحه: F
"""
import cv2, time, math, random, subprocess, os, json, ctypes, threading, urllib.request
import numpy as np, psutil, mediapipe as mp

W, H = 1280, 720
CY, MG, GR, DIM = (255, 230, 0), (255, 0, 200), (120, 255, 0), (120, 90, 0)
FONT = cv2.FONT_HERSHEY_SIMPLEX
TH = 30  # title bar height


def txt(img, s, x, y, sz=0.55, c=CY, t=1):
    cv2.putText(img, s, (x, y), FONT, sz, (0, 0, 0), t + 2, cv2.LINE_AA)
    cv2.putText(img, s, (x, y), FONT, sz, c, t, cv2.LINE_AA)


def bar(img, x, y, w, h, v, c=CY):
    v = max(0, min(1, v))
    cv2.rectangle(img, (x, y), (x + w, y + h), DIM, 1)
    cv2.rectangle(img, (x + 2, y + 2), (x + 2 + int((w - 4) * v), y + h - 2), c, -1)


def get_volume():
    try:
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        from comtypes import CLSCTX_ALL
        from ctypes import cast, POINTER
        d = AudioUtilities.GetSpeakers()
        ep = getattr(d, "EndpointVolume", None)
        if ep is None:
            ep = cast(d.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None),
                      POINTER(IAudioEndpointVolume))
        return ep
    except Exception:
        return None


class Widget:
    def __init__(s, title, x, y, w, h):
        s.title, s.x, s.y, s.w, s.h = title, x, y, w, h

    def hit(s, px, py):
        return s.x <= px <= s.x + s.w and s.y <= py <= s.y + s.h

    def in_title(s, px, py):
        return s.hit(px, py) and py <= s.y + TH

    def draw(s, img, hot):
        x, y, w, h = s.x, s.y, s.w, s.h
        roi = img[y:y + h, x:x + w]
        roi[:] = (roi * 0.28).astype(np.uint8)
        c = MG if hot else CY
        cv2.rectangle(img, (x, y), (x + w, y + h), c, 1)
        cv2.rectangle(img, (x, y), (x + w, y + TH), c, -1)
        cv2.putText(img, s.title, (x + 10, y + 21), FONT, 0.55, (20, 10, 0), 1, cv2.LINE_AA)
        for i in range(3):
            cv2.circle(img, (x + w - 16 - i * 14, y + 15), 4, (20, 10, 0), -1)
        s.body(img, x, y + TH, w, h - TH)

    def body(s, img, x, y, w, h): pass
    def on_press(s, px, py): pass
    def on_hold(s, px, py): pass


class SysW(Widget):
    def body(s, img, x, y, w, h):
        cpu, ram = psutil.cpu_percent(), psutil.virtual_memory().percent
        disk = psutil.disk_usage("C:\\").percent
        for i, (n, v) in enumerate([("CPU", cpu), ("RAM", ram), ("DISK", disk)]):
            yy = y + 28 + i * 38
            txt(img, f"{n}", x + 14, yy, 0.5)
            txt(img, f"{v:4.0f}%", x + w - 62, yy, 0.5, GR if v < 80 else MG)
            bar(img, x + 14, yy + 8, w - 28, 12, v / 100, GR if v < 80 else MG)
        b = psutil.sensors_battery()
        if b:
            txt(img, f"PWR {b.percent:.0f}% {'AC' if b.power_plugged else 'BAT'}", x + 14, y + h - 6, 0.45, DIM)


class ClockW(Widget):
    def body(s, img, x, y, w, h):
        txt(img, time.strftime("%H:%M:%S"), x + 18, y + 48, 1.3, CY, 2)
        txt(img, time.strftime("%A  %Y-%m-%d").upper(), x + 18, y + 72, 0.5, GR)


class VolW(Widget):
    def __init__(s, *a):
        super().__init__(*a)
        s.ep, s.level, s.t = get_volume(), 0.5, 0

    def geo(s):
        return s.x + 20, s.y + TH + 55, s.w - 40, 24

    def body(s, img, x, y, w, h):
        if s.ep and time.time() - s.t > 0.5:
            try: s.level = s.ep.GetMasterVolumeLevelScalar()
            except Exception: pass
            s.t = time.time()
        txt(img, f"MASTER VOLUME  {s.level * 100:3.0f}%", x + 20, y + 30, 0.5)
        bx, by, bw, bh = s.geo()
        bar(img, bx, by, bw, bh, s.level, CY)
        if not s.ep: txt(img, "no audio device", x + 20, y + h - 6, 0.4, MG)

    def on_press(s, px, py): s.on_hold(px, py)

    def on_hold(s, px, py):
        bx, by, bw, bh = s.geo()
        if by - 20 <= py <= by + bh + 20:
            s.level = max(0, min(1, (px - bx) / bw))
            s.t = time.time() + 1
            if s.ep:
                try: s.ep.SetMasterVolumeLevelScalar(s.level, None)
                except Exception: pass


class LaunchW(Widget):
    APPS = [("CHROME", "start chrome"), ("NOTEPAD", "start notepad"),
            ("CALC", "start calc"), ("FILES", "start explorer")]

    def rects(s):
        bw, bh = (s.w - 36) // 2, 50
        return [(s.x + 12 + (i % 2) * (bw + 12), s.y + TH + 10 + (i // 2) * (bh + 8), bw, bh)
                for i in range(4)]

    def body(s, img, x, y, w, h):
        for (bx, by, bw, bh), (n, _) in zip(s.rects(), s.APPS):
            cv2.rectangle(img, (bx, by), (bx + bw, by + bh), CY, 1)
            cv2.rectangle(img, (bx + 4, by + 4), (bx + 14, by + 14), GR, -1)
            txt(img, n, bx + 14, by + 34, 0.55)

    def on_press(s, px, py):
        for (bx, by, bw, bh), (_, cmd) in zip(s.rects(), s.APPS):
            if bx <= px <= bx + bw and by <= py <= by + bh:
                subprocess.Popen(cmd, shell=True)


class RadarW(Widget):
    def __init__(s, *a):
        super().__init__(*a)
        s.ang, s.blips, s.hexl, s.ht = 0, [], [""] * 3, 0
        n = psutil.net_io_counters()
        s.prev, s.pt, s.down, s.up = n, time.time(), 0, 0

    def body(s, img, x, y, w, h):
        cx, cy, r = x + 78, y + 85, 62
        for k in (1, 2 / 3, 1 / 3):
            cv2.circle(img, (cx, cy), int(r * k), DIM, 1)
        cv2.line(img, (cx - r, cy), (cx + r, cy), DIM, 1)
        cv2.line(img, (cx, cy - r), (cx, cy + r), DIM, 1)
        s.ang = (s.ang + 6) % 360
        a = math.radians(s.ang)
        cv2.line(img, (cx, cy), (int(cx + r * math.cos(a)), int(cy + r * math.sin(a))), GR, 2)
        if random.random() < 0.08:
            s.blips.append([random.uniform(0, 6.28), random.uniform(10, r - 5), 40])
        s.blips = [b for b in s.blips if b[2] > 0]
        for b in s.blips:
            b[2] -= 1
            c = tuple(int(v * b[2] / 40) for v in MG)
            cv2.circle(img, (int(cx + b[1] * math.cos(b[0])), int(cy + b[1] * math.sin(b[0]))), 4, c, -1)
        now = time.time()
        if now - s.pt > 0.5:
            n = psutil.net_io_counters()
            dt = now - s.pt
            s.down, s.up = (n.bytes_recv - s.prev.bytes_recv) / dt / 1024, (n.bytes_sent - s.prev.bytes_sent) / dt / 1024
            s.prev, s.pt = n, now
        txt(img, "NET", x + 160, y + 40, 0.5)
        txt(img, f"DN {s.down:7.1f} KB/s", x + 160, y + 64, 0.45, GR)
        txt(img, f"UP {s.up:7.1f} KB/s", x + 160, y + 86, 0.45, MG)
        if now - s.ht > 0.15:
            s.hexl = [s.hexl[1], s.hexl[2], " ".join(f"{random.randrange(256):02X}" for _ in range(9))]
            s.ht = now
        for i, l in enumerate(s.hexl):
            txt(img, l, x + 10, y + h - 40 + i * 16, 0.4, DIM)


ACTIONS = []
VK = {"prev": 0xB1, "play": 0xB3, "next": 0xB0}
SAFE = {"system", "registry", "explorer.exe", "python.exe", "pythonw.exe", "svchost.exe", "csrss.exe",
        "winlogon.exe", "dwm.exe", "lsass.exe", "wininit.exe", "services.exe", "smss.exe", "memcompression",
        "system idle process", "fontdrvhost.exe", "sihost.exe", "taskhostw.exe", "ctfmon.exe",
        "searchhost.exe", "runtimebroker.exe", "conhost.exe", "windowsterminal.exe", "securityhealthservice.exe"}


def press_key(vk):
    u = ctypes.windll.user32
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 2, 0)


def take_shot(kind, frame, win):
    d = os.path.join(os.path.expanduser("~"), "Pictures", "CyberHUD")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, f"{kind}_{time.strftime('%Y%m%d_%H%M%S')}.png")
    if kind == "hud":
        _, buf = cv2.imencode(".png", frame)
        with open(p, "wb") as fh: fh.write(buf.tobytes())
    else:
        from PIL import ImageGrab
        u = ctypes.windll.user32
        h = u.FindWindowW(None, win)
        u.ShowWindow(h, 6)  # minimize HUD
        time.sleep(0.8)
        ImageGrab.grab().save(p)
        u.ShowWindow(h, 9)  # restore
    return "SAVED: " + os.path.basename(p)


class BtnW(Widget):
    def __init__(s, title, x, y, w, h, items, cols):
        super().__init__(title, x, y, w, h)
        s.items, s.cols, s.fl = items, cols, (-1, 0)

    def rects(s):
        rows = (len(s.items) + s.cols - 1) // s.cols
        bw = (s.w - 12 * (s.cols + 1)) // s.cols
        bh = (s.h - TH - 10 * (rows + 1)) // rows
        return [(s.x + 12 + (i % s.cols) * (bw + 12), s.y + TH + 10 + (i // s.cols) * (bh + 10), bw, bh)
                for i in range(len(s.items))]

    def body(s, img, x, y, w, h):
        for i, ((bx, by, bw, bh), (n, _)) in enumerate(zip(s.rects(), s.items)):
            on = s.fl[0] == i and time.time() - s.fl[1] < 0.3
            if on: cv2.rectangle(img, (bx, by), (bx + bw, by + bh), MG, -1)
            cv2.rectangle(img, (bx, by), (bx + bw, by + bh), MG if on else CY, 1)
            tw = cv2.getTextSize(n, FONT, 0.5, 1)[0][0]
            txt(img, n, bx + (bw - tw) // 2, by + bh // 2 + 6, 0.5, (255, 255, 255) if on else CY)

    def on_press(s, px, py):
        for i, ((bx, by, bw, bh), (_, fn)) in enumerate(zip(s.rects(), s.items)):
            if bx <= px <= bx + bw and by <= py <= by + bh:
                s.fl = (i, time.time())
                fn()


class WeatherW(Widget):
    def __init__(s, *a):
        super().__init__(*a)
        s.data, s.err, s.t = None, False, 0

    def fetch(s):
        try:
            j = json.loads(urllib.request.urlopen("https://wttr.in/?format=j1", timeout=8).read())
            c = j["current_condition"][0]
            s.data = (j["nearest_area"][0]["areaName"][0]["value"], c["temp_C"],
                      c["weatherDesc"][0]["value"], c["humidity"], c["windspeedKmph"])
            s.err = False
        except Exception:
            s.err = True

    def body(s, img, x, y, w, h):
        if time.time() - s.t > (30 if s.err or not s.data else 900):
            s.t = time.time()
            threading.Thread(target=s.fetch, daemon=True).start()
        if not s.data:
            txt(img, "OFFLINE" if s.err else "SCANNING...", x + 14, y + 45, 0.6, MG if s.err else GR)
            return
        city, t, d, hum, wind = s.data
        txt(img, city.upper()[:22], x + 14, y + 22, 0.5, GR)
        txt(img, f"{t}C", x + 14, y + 66, 1.2, CY, 2)
        txt(img, d.upper()[:16], x + 120, y + 44, 0.45)
        txt(img, f"HUM {hum}%  WIND {wind}", x + 120, y + 66, 0.4, DIM)


class ProcW(Widget):
    def __init__(s, *a):
        super().__init__(*a)
        s.rows, s.t, s.armed, s.at = [], 0, None, 0

    def refresh(s):
        d = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            try:
                n = p.info["name"] or "?"
                d[n] = d.get(n, 0) + p.info["memory_info"].rss
            except Exception:
                pass
        s.rows = sorted(d.items(), key=lambda kv: -kv[1])[:5]

    def kill(s, name):
        for p in psutil.process_iter(["name"]):
            try:
                if p.info["name"] == name: p.terminate()
            except Exception:
                pass

    def body(s, img, x, y, w, h):
        if time.time() - s.t > 3:
            s.t = time.time()
            threading.Thread(target=s.refresh, daemon=True).start()
        for i, (n, m) in enumerate(s.rows):
            yy, bx = y + 8 + i * 34, x + w - 62
            safe = n.lower() in SAFE
            arm = s.armed == n and time.time() - s.at < 2.5
            c = MG if arm else (DIM if safe else CY)
            txt(img, n[:15], x + 12, yy + 19, 0.48, DIM if safe else CY)
            txt(img, f"{m / 1048576:5.0f}MB", x + 150, yy + 19, 0.45, GR)
            cv2.rectangle(img, (bx, yy), (bx + 50, yy + 26), c, -1 if arm else 1)
            txt(img, "LOCK" if safe else ("SURE?" if arm else "KILL"), bx + 5, yy + 19, 0.42,
                (255, 255, 255) if arm else c)

    def on_press(s, px, py):
        for i, (n, _) in enumerate(s.rows):
            yy, bx = s.y + TH + 8 + i * 34, s.x + s.w - 62
            if bx <= px <= bx + 50 and yy <= py <= yy + 26 and n.lower() not in SAFE:
                if s.armed == n and time.time() - s.at < 2.5:
                    s.armed = None
                    s.kill(n)
                else:
                    s.armed, s.at = n, time.time()


class NoteW(Widget):
    def __init__(s, *a):
        super().__init__(*a)
        s.text, s.focused, s.saved = "", False, []
        s.path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.txt")
        try:
            with open(s.path, encoding="utf-8") as fh: s.saved = fh.read().splitlines()[-2:]
        except Exception:
            pass

    def body(s, img, x, y, w, h):
        for i, l in enumerate(s.saved[-2:]):
            txt(img, "# " + l[-38:], x + 12, y + 18 + i * 18, 0.45, DIM)
        if s.focused:
            cur = "_" if int(time.time() * 2) % 2 else " "
            txt(img, "> " + s.text[-36:] + cur, x + 12, y + h - 12, 0.5, GR)
        else:
            txt(img, "pinch here, then type. ENTER=save", x + 12, y + h - 12, 0.42, CY)

    def key(s, k):
        if k == 13:
            if s.text.strip():
                with open(s.path, "a", encoding="utf-8") as fh: fh.write(s.text + "\n")
                s.saved.append(s.text)
                s.text = ""
        elif k == 8:
            s.text = s.text[:-1]
        elif 32 <= k < 127:
            s.text += chr(k)


MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")
MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hand_landmarker.task")
CONN = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
        (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]


class Tracker:
    """Hand tracking with the MediaPipe Tasks API (works on old and new mediapipe)."""

    def __init__(s):
        if not os.path.exists(MODEL):
            print("Downloading hand model (one time, ~8MB)...")
            try:
                urllib.request.urlretrieve(MODEL_URL, MODEL)
            except Exception as e:
                raise SystemExit(f"Could not download the model: {e}\nDownload it manually from:\n{MODEL_URL}\n"
                                 f"and put it next to cyber_hud.py as hand_landmarker.task")
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python import vision
        with open(MODEL, "rb") as fh: buf = fh.read()
        opts = vision.HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=buf), running_mode=vision.RunningMode.VIDEO,
            num_hands=1, min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6, min_tracking_confidence=0.6)
        s.lm, s.ts = vision.HandLandmarker.create_from_options(opts), 0

    def process(s, bgr):
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        s.ts = max(s.ts + 1, int(time.time() * 1000))
        r = s.lm.detect_for_video(img, s.ts)
        return r.hand_landmarks[0] if r.hand_landmarks else None


def main():
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    cap.set(3, 1280); cap.set(4, 720)
    tracker = Tracker()
    conn = CONN
    widgets = [SysW("SYS//MONITOR", 20, 60, 280, 175), ClockW("CHRONO", 20, 250, 280, 100),
               VolW("AUDIO//CTRL", 20, 365, 280, 110),
               BtnW("MEDIA//DECK", 20, 490, 280, 95,
                    [("PREV", lambda: press_key(VK["prev"])), ("PLAY", lambda: press_key(VK["play"])),
                     ("NEXT", lambda: press_key(VK["next"]))], 3),
               BtnW("CAPTURE", 20, 600, 280, 95,
                    [("HUD SNAP", lambda: ACTIONS.append("hud")), ("SCREEN", lambda: ACTIONS.append("screen"))], 2),
               ProcW("PROC//KILL", 330, 60, 300, 216), NoteW("QUICK//NOTE", 330, 610, 420, 85),
               LaunchW("QUICK//EXEC", 980, 60, 280, 165), RadarW("RADAR//NET", 960, 240, 300, 225),
               WeatherW("WEATHER//SCAN", 980, 480, 280, 110)]
    grid = np.zeros((H, W, 3), np.uint8)
    for gx in range(0, W, 80): cv2.line(grid, (gx, 0), (gx, H), (45, 30, 0), 1)
    for gy in range(0, H, 80): cv2.line(grid, (0, gy), (W, gy), (45, 30, 0), 1)
    cx = cy = 0.0
    pinch = was = False
    drag = press = None
    off = (0, 0)
    fs, t0, fps = False, time.time(), 0
    toast = None
    win = "CYBER HUD"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    while True:
        ok, f = cap.read()
        if not ok: break
        f = cv2.resize(cv2.flip(f, 1), (W, H))
        f = cv2.add(cv2.addWeighted(f, 0.55, np.zeros_like(f), 0.45, 0), np.full_like(f, (40, 20, 0)))
        f[::3] = (f[::3] * 0.75).astype(np.uint8)
        f = cv2.add(f, grid)

        lm = tracker.process(f)
        seen = False
        if lm:
            seen = True
            pts = [(int(p.x * W), int(p.y * H)) for p in lm]
            cx, cy = cx * 0.55 + pts[8][0] * 0.45, cy * 0.55 + pts[8][1] * 0.45
            r = math.dist(pts[4], pts[8]) / (math.dist(pts[0], pts[9]) + 1e-6)
            if r < 0.28: pinch = True
            elif r > 0.45: pinch = False
            for a, b in conn: cv2.line(f, pts[a], pts[b], CY, 1, cv2.LINE_AA)
            for p in pts: cv2.circle(f, p, 3, MG, -1)
        else:
            pinch = False
        px, py = int(cx), int(cy)

        if pinch and not was and seen:
            for w in reversed(widgets):
                if w.hit(px, py):
                    widgets.remove(w); widgets.append(w)
                    if w.in_title(px, py): drag, off = w, (px - w.x, py - w.y)
                    else: press = w; w.on_press(px, py)
                    break
            for w in widgets:
                if isinstance(w, NoteW): w.focused = press is w
        elif pinch:
            if drag:
                drag.x = int(max(0, min(W - drag.w, px - off[0])))
                drag.y = int(max(0, min(H - drag.h, py - off[1])))
            elif press:
                press.on_hold(px, py)
        else:
            drag = press = None
        was = pinch

        for w in widgets:
            w.draw(f, w is drag or (seen and w.hit(px, py)))

        fps = fps * 0.9 + (1 / max(time.time() - t0, 1e-3)) * 0.1
        t0 = time.time()
        cv2.rectangle(f, (0, 0), (W, 40), (30, 15, 0), -1)
        cv2.line(f, (0, 40), (W, 40), CY, 1)
        txt(f, "NEURAL-LINK // ONLINE", 20, 27, 0.7, CY, 2)
        txt(f, f"FPS {fps:4.0f}   HAND: {'LOCKED' if seen else 'SEARCHING'}", W - 330, 27, 0.55, GR if seen else MG)
        if seen:
            c = MG if pinch else GR
            cv2.circle(f, (px, py), 16 if not pinch else 8, c, 2, cv2.LINE_AA)
            cv2.circle(f, (px, py), 3, c, -1)

        if toast and time.time() - toast[1] < 3:
            txt(f, toast[0], W // 2 - 200, H - 20, 0.6, GR, 2)
        cv2.imshow(win, f)
        while ACTIONS:
            try: toast = (take_shot(ACTIONS.pop(0), f, win), time.time())
            except Exception as e: toast = ("CAPTURE FAILED: " + str(e)[:40], time.time())
        k = cv2.waitKey(1) & 0xFF
        note = next((w for w in widgets if isinstance(w, NoteW) and w.focused), None)
        if note and k != 255:
            if k == 27: note.focused = False
            else: note.key(k)
            continue
        if k in (27, ord("q")): break
        if k == ord("f"):
            fs = not fs
            cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN if fs else cv2.WINDOW_NORMAL)
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
