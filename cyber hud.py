"""
CYBER HUD - Windows 10 hand-tracking control panel
نصب:  pip install opencv-python mediapipe==0.10.14 psutil pycaw comtypes numpy
اجرا:  python cyber_hud.py
کنترل: نوک انگشت اشاره = موس | نزدیک کردن شست و اشاره (Pinch) = کلیک / کشیدن
خروج: Q یا ESC | تمام صفحه: F
"""
import cv2, time, math, random, subprocess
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


def main():
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    cap.set(3, 1280); cap.set(4, 720)
    hands = mp.solutions.hands.Hands(max_num_hands=1, min_detection_confidence=0.6, min_tracking_confidence=0.6)
    conn = mp.solutions.hands.HAND_CONNECTIONS
    widgets = [SysW("SYS//MONITOR", 20, 60, 280, 175), ClockW("CHRONO", 20, 255, 280, 110),
               VolW("AUDIO//CTRL", 20, 385, 280, 115), LaunchW("QUICK//EXEC", 980, 60, 280, 165),
               RadarW("RADAR//NET", 960, 245, 300, 230)]
    grid = np.zeros((H, W, 3), np.uint8)
    for gx in range(0, W, 80): cv2.line(grid, (gx, 0), (gx, H), (45, 30, 0), 1)
    for gy in range(0, H, 80): cv2.line(grid, (0, gy), (W, gy), (45, 30, 0), 1)
    cx = cy = 0.0
    pinch = was = False
    drag = press = None
    off = (0, 0)
    fs, t0, fps = False, time.time(), 0
    win = "CYBER HUD"
    cv2.namedWindow(win, cv2.WINDOW_NORMAL)

    while True:
        ok, f = cap.read()
        if not ok: break
        f = cv2.resize(cv2.flip(f, 1), (W, H))
        f = cv2.add(cv2.addWeighted(f, 0.55, np.zeros_like(f), 0.45, 0), np.full_like(f, (40, 20, 0)))
        f[::3] = (f[::3] * 0.75).astype(np.uint8)
        f = cv2.add(f, grid)

        res = hands.process(cv2.cvtColor(f, cv2.COLOR_BGR2RGB))
        seen = False
        if res.multi_hand_landmarks:
            seen = True
            lm = res.multi_hand_landmarks[0].landmark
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

        cv2.imshow(win, f)
        k = cv2.waitKey(1) & 0xFF
        if k in (27, ord("q")): break
        if k == ord("f"):
            fs = not fs
            cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN if fs else cv2.WINDOW_NORMAL)
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
