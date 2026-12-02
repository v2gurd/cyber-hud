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
        roi[:] = cv2.convertScaleAbs(roi, alpha=0.28)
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
        if time.time() - getattr(s, "ct", 0) > 1:
            s.ct = time.time()
            s.vals = (psutil.cpu_percent(), psutil.virtual_memory().percent, psutil.disk_usage("C:\\").percent)
        cpu, ram, disk = s.vals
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


HAND_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
            "hand_landmarker/float16/1/hand_landmarker.task")
FACE_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/"
            "blaze_face_short_range/float16/1/blaze_face_short_range.tflite")
HERE = os.path.dirname(os.path.abspath(__file__))
HAND_MODEL = os.path.join(HERE, "hand_landmarker.task")
FACE_MODEL = os.path.join(HERE, "blaze_face_short_range.tflite")
CONN = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12),
        (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]
TIPS = {4: "THUMB", 8: "INDEX", 12: "MIDDLE", 16: "RING", 20: "PINKY"}


def get_model(path, url, required):
    if os.path.exists(path): return path
    print(f"Downloading {os.path.basename(path)} (one time)...")
    try:
        urllib.request.urlretrieve(url, path)
        return path
    except Exception as e:
        if required:
            raise SystemExit(f"Could not download the model: {e}\nDownload it manually from:\n{url}\n"
                             f"and put it next to cyber_hud.py as {os.path.basename(path)}")
        print("Face model download failed, face tracking is off:", e)
        return None


class Vision(threading.Thread):
    """Runs hand + face detection in the background so the UI stays smooth."""

    def __init__(s):
        super().__init__(daemon=True)
        B, V = mp.tasks.BaseOptions, mp.tasks.vision
        hp, fp = get_model(HAND_MODEL, HAND_URL, True), get_model(FACE_MODEL, FACE_URL, False)
        with open(hp, "rb") as fh: hb = fh.read()
        s.hl = V.HandLandmarker.create_from_options(V.HandLandmarkerOptions(
            base_options=B(model_asset_buffer=hb), running_mode=V.RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6, min_tracking_confidence=0.6))
        s.fd = None
        if fp:
            try:
                with open(fp, "rb") as fh: fb = fh.read()
                s.fd = V.FaceDetector.create_from_options(V.FaceDetectorOptions(
                    base_options=B(model_asset_buffer=fb), running_mode=V.RunningMode.VIDEO,
                    min_detection_confidence=0.5))
            except Exception as e:
                print("Face detector failed, face tracking is off:", e)
        s.frame, s.ev, s.ts, s.alive = None, threading.Event(), 0, True
        s.hand, s.faces = None, []

    def submit(s, small):
        s.frame = small
        s.ev.set()

    def run(s):
        while s.alive:
            s.ev.wait(1)
            s.ev.clear()
            fr, s.frame = s.frame, None
            if fr is None: continue
            try:
                img = mp.Image(image_format=mp.ImageFormat.SRGB, data=cv2.cvtColor(fr, cv2.COLOR_BGR2RGB))
                s.ts = max(s.ts + 1, int(time.time() * 1000))
                h = s.hl.detect_for_video(img, s.ts)
                s.hand = h.hand_landmarks[0] if h.hand_landmarks else None
                if s.fd:
                    sh, sw = fr.shape[:2]
                    out = []
                    for d in s.fd.detect_for_video(img, s.ts).detections:
                        b = d.bounding_box
                        out.append((b.origin_x / sw, b.origin_y / sh, b.width / sw, b.height / sh,
                                    [(k.x, k.y) for k in d.keypoints]))
                    s.faces = out
            except Exception as e:
                print("vision error:", e)


def draw_face(img, b, kps, t):
    x, y, w, h = [int(v) for v in b]
    x2, y2, L = x + w, y + h, max(14, w // 5)
    for ax, ay, dx, dy in ((x, y, 1, 1), (x2, y, -1, 1), (x, y2, 1, -1), (x2, y2, -1, -1)):
        cv2.line(img, (ax, ay), (ax + dx * L, ay), CY, 2, cv2.LINE_AA)
        cv2.line(img, (ax, ay), (ax, ay + dy * L), CY, 2, cv2.LINE_AA)
    sy = y + int((math.sin(t * 3) * 0.5 + 0.5) * h)
    cv2.line(img, (x, sy), (x2, sy), GR, 1)
    c = (x + w // 2, y + h // 2)
    for i in range(3):
        cv2.ellipse(img, c, (int(w * 0.78), int(h * 0.78)), 0, t * 90 + i * 120, t * 90 + i * 120 + 60, MG, 2, cv2.LINE_AA)
    pts = [(int(a * W), int(b_ * H)) for a, b_ in kps[:3]]
    if len(pts) == 3:
        for p in pts[:2]:
            cv2.circle(img, p, 9, MG, 1, cv2.LINE_AA)
            cv2.line(img, (p[0] - 14, p[1]), (p[0] + 14, p[1]), MG, 1)
            cv2.line(img, (p[0], p[1] - 14), (p[0], p[1] + 14), MG, 1)
        cv2.line(img, pts[0], pts[1], CY, 1, cv2.LINE_AA)
        cv2.line(img, pts[0], pts[2], CY, 1, cv2.LINE_AA)
        cv2.line(img, pts[1], pts[2], CY, 1, cv2.LINE_AA)
        cv2.circle(img, pts[2], 4, GR, -1)
    txt(img, "TARGET LOCKED", x, max(52, y - 26), 0.5, MG, 1)
    txt(img, f"ID-0427  {w}x{h}", x, max(66, y - 8), 0.4, CY)


def draw_hand(img, pts, t):
    for a, b in CONN: cv2.line(img, pts[a], pts[b], CY, 2, cv2.LINE_AA)
    for p in pts: cv2.circle(img, p, 3, MG, -1)
    px, py = pts[9]
    r = int(math.dist(pts[0], pts[9]) * 0.6)
    for i in range(3):
        cv2.ellipse(img, (px, py), (r, r), 0, -t * 120 + i * 120, -t * 120 + i * 120 + 70, MG, 2, cv2.LINE_AA)
    for i, (idx, name) in enumerate(TIPS.items()):
        x, y = pts[idx]
        cv2.circle(img, (x, y), 10, MG, 2, cv2.LINE_AA)
        cv2.circle(img, (x, y), 4, GR, -1)
        cv2.ellipse(img, (x, y), (18, 18), 0, t * 200 + i * 70, t * 200 + i * 70 + 100, CY, 2, cv2.LINE_AA)
        cv2.line(img, (x + 8, y - 8), (x + 22, y - 26), CY, 1, cv2.LINE_AA)
        txt(img, name, x + 24, y - 28, 0.4, CY)


def count_fingers(pts):
    n = sum(pts[t][1] < pts[p][1] for t, p in ((8, 6), (12, 10), (16, 14), (20, 18)))
    return n + (math.dist(pts[4], pts[17]) > math.dist(pts[3], pts[17]) * 1.05)


def main():
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # much faster on most webcams
    cap.set(3, W); cap.set(4, H); cap.set(cv2.CAP_PROP_FPS, 30); cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    vis = Vision()
    vis.start()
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
    add_ov = cv2.add(grid, np.full((H, W, 3), (40, 20, 0), np.uint8))  # grid + tint, precomputed
    scan = np.zeros((H, W, 3), np.uint8)
    scan[::3] = 22                                                     # scanlines, precomputed
    cx = cy = 0.0
    pinch = was = False
    drag = press = None
    off = (0, 0)
    fs, t0, fps = False, time.time(), 0
    toast, fbox, lost = None, None, 0
    win = "CYBER HUD"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    while True:
        ok, raw = cap.read()
        if not ok: break
        raw = cv2.flip(raw, 1)
        vis.submit(cv2.resize(raw, (640, 360)))
        f = raw if raw.shape[:2] == (H, W) else cv2.resize(raw, (W, H))
        f = cv2.subtract(cv2.add(cv2.convertScaleAbs(f, alpha=0.55), add_ov), scan)
        now = time.time()

        faces = vis.faces
        if faces:
            fx, fy, fw, fh, kps = max(faces, key=lambda a: a[2] * a[3])
            tgt = np.array([fx * W, fy * H, fw * W, fh * H])
            fbox = tgt if fbox is None else fbox * 0.6 + tgt * 0.4
            lost = 0
            draw_face(f, fbox, kps, now)
        else:
            lost += 1
            if lost > 20: fbox = None

        lm = vis.hand
        seen, pts, nf = False, None, 0
        if lm:
            seen = True
            pts = [(int(p.x * W), int(p.y * H)) for p in lm]
            cx, cy = cx * 0.55 + pts[8][0] * 0.45, cy * 0.55 + pts[8][1] * 0.45
            r = math.dist(pts[4], pts[8]) / (math.dist(pts[0], pts[9]) + 1e-6)
            if r < 0.28: pinch = True
            elif r > 0.45: pinch = False
            nf = count_fingers(pts)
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
        if seen: draw_hand(f, pts, now)

        fps = fps * 0.9 + (1 / max(now - t0, 1e-3)) * 0.1
        t0 = now
        cv2.rectangle(f, (0, 0), (W, 40), (30, 15, 0), -1)
        cv2.line(f, (0, 40), (W, 40), CY, 1)
        txt(f, "NEURAL-LINK // ONLINE", 20, 27, 0.7, CY, 2)
        txt(f, f"FPS {fps:3.0f}  FACE: {'LOCKED' if fbox is not None else '---'}  "
               f"HAND: {'LOCKED' if seen else '---'}  FINGERS: {nf}", W - 560, 27, 0.5, GR if seen else MG)
        if seen:
            c = MG if pinch else GR
            cv2.circle(f, (px, py), 16 if not pinch else 8, c, 2, cv2.LINE_AA)
            cv2.circle(f, (px, py), 3, c, -1)

        if toast and now - toast[1] < 3:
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
    vis.alive = False
    vis.ev.set()
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
