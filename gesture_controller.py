"""
╔══════════════════════════════════════════════════════════════════╗
║     GESTURE-CONTROLLED COMPUTER INTERFACE  v2.1 — HIGH ACCURACY ║
╠══════════════════════════════════════════════════════════════════╣
║   • Air Scroll  — Index+Middle raised close → scroll up/down    ║
║   • Swipe Slide — Fast wrist horizontal move → Arrow key        ║
║   • Clutch Lock — Pinky must be DOWN to enable mouse/volume     ║
║   • VIDEO mode  — MediaPipe temporal filtering for stability     ║
║   • Adaptive EMA— Fast when sweeping, smooth when precise       ║
╚══════════════════════════════════════════════════════════════════╝
"""

import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision
import numpy as np
import pyautogui
import ctypes
import math
import time
import urllib.request
import os
from collections import deque
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

# ════════════════════════════════════════════════════════════════
#  MODEL DOWNLOAD
# ════════════════════════════════════════════════════════════════
MODEL_PATH = "hand_landmarker.task"
MODEL_URL  = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task"
)
if not os.path.exists(MODEL_PATH):
    print("[Setup] Downloading hand landmarker model (~10 MB)...")
    urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
    print("[Setup] Done!")

# ════════════════════════════════════════════════════════════════
#  FEATURE TOGGLES  
# ════════════════════════════════════════════════════════════════
FEATURE_AIR_SCROLL   = True    # Index+Middle up & close → scroll
FEATURE_APP_SWITCH   = True    # Middle+Ring up → Swipe left/right for Alt+Tab

# ════════════════════════════════════════════════════════════════
#  CONFIGURATION
# ════════════════════════════════════════════════════════════════
FRAME_W, FRAME_H = 640, 480

# Active tracking box (inner area maps to full screen)
BOX_MARGIN = 120
BOX_X1, BOX_Y1 = BOX_MARGIN, BOX_MARGIN
BOX_X2, BOX_Y2 = FRAME_W - BOX_MARGIN, FRAME_H - BOX_MARGIN

# Adaptive EMA: slow (smooth) when nearly still, fast when sweeping
SMOOTH_SLOW       = 0.15   
SMOOTH_FAST       = 0.55   
SMOOTH_THRESH     = 80     

CLICK_THRESHOLD   = 30     # px distance: thumb ↔ index → left click
CLICK_COOLDOWN    = 0.4    # seconds between clicks
VOL_MIN_DIST      = 25     # px distance for min volume
VOL_MAX_DIST      = 180    # px distance for max volume

# Air Scroll
SCROLL_PAIR_DIST  = 40     
SCROLL_DEAD_ZONE  = 15     
SCROLL_SPEED_MULT = 0.5    

# UI colours (BGR)
C_GREEN  = (0,  220,  80)
C_CYAN   = (0,  220, 220)
C_RED    = (30,  60, 230)
C_YELLOW = (0,  210, 255)
C_WHITE  = (240, 240, 240)
C_DARK   = (20,  20,  20)
C_JOINT  = (255, 180,  60)

HAND_CONNECTIONS = [
    (0,1),(1,2),(2,3),(3,4),
    (0,5),(5,6),(6,7),(7,8),
    (5,9),(9,10),(10,11),(11,12),
    (9,13),(13,14),(14,15),(15,16),
    (13,17),(17,18),(18,19),(19,20),
    (0,17)
]

def init_audio():
    devices = AudioUtilities.GetSpeakers()
    volume  = devices.EndpointVolume
    r       = volume.GetVolumeRange()
    return volume, r[0], r[1]

def lm_px(lm, w=FRAME_W, h=FRAME_H):
    return int(lm.x * w), int(lm.y * h)

def dist(p1, p2):
    return math.hypot(p1[0]-p2[0], p1[1]-p2[1])

def finger_up(lm, tip, pip):
    return lm[tip].y < lm[pip].y

def draw_hand(frame, lm_list):
    pts = [lm_px(lm) for lm in lm_list]
    for a, b in HAND_CONNECTIONS:
        cv2.line(frame, pts[a], pts[b], (80, 180, 80), 2)
    for i, p in enumerate(pts):
        r = 7 if i in (4, 8, 12, 16, 20) else 4
        cv2.circle(frame, p, r, C_JOINT, cv2.FILLED)
        cv2.circle(frame, p, r, C_WHITE, 1)

def draw_vol_bar(frame, pct):
    x, y_top, bar_h, bar_w = 15, 90, 240, 28
    y_bot = y_top + bar_h
    fill  = y_bot - int(bar_h * pct)
    cv2.rectangle(frame, (x, y_top), (x+bar_w, y_bot), (50,50,50), cv2.FILLED)
    cv2.rectangle(frame, (x, fill),  (x+bar_w, y_bot), C_GREEN,    cv2.FILLED)
    cv2.rectangle(frame, (x, y_top), (x+bar_w, y_bot), C_WHITE,    1)
    cv2.putText(frame, f"{int(pct*100)}%", (x-4, y_top-10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, C_GREEN, 2)
    cv2.putText(frame, "VOL", (x+2, y_bot+20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, C_WHITE, 1)

def draw_hud(frame, mode, fps, msg, msg_t, now):
    ov = frame.copy()
    cv2.rectangle(ov, (0,0), (FRAME_W, 40), C_DARK, cv2.FILLED)
    cv2.addWeighted(ov, 0.55, frame, 0.45, 0, frame)

    if (now - msg_t) < 0.8:
        mode = msg

    colour = C_YELLOW if mode in ["SCROLL", "CLICK!"] else C_CYAN
    if mode == "VOLUME": colour = C_GREEN

    cv2.putText(frame, f"MODE: {mode}", (10, 27),
                cv2.FONT_HERSHEY_DUPLEX, 0.7, colour, 1)
    cv2.putText(frame, f"FPS: {fps:.0f}", (FRAME_W-100, 27),
                cv2.FONT_HERSHEY_DUPLEX, 0.7, C_GREEN, 1)

    cv2.rectangle(frame, (BOX_X1, BOX_Y1), (BOX_X2, BOX_Y2), (80, 80, 80), 1)

def draw_legend(frame):
    lines = [
        "1. MOUSE:   Index UP",
        "2. CLICK:   Pinch Thumb+Index",
        "3. SCROLL:  Index+Middle UP",
        "4. APP SWIPE: Middle+Ring UP",
        "5. VOLUME:  Index+Pinky UP (Rock On)",
        "Q to Quit"
    ]
    for i, t in enumerate(lines):
        cv2.putText(frame, t, (FRAME_W-250, FRAME_H-100+i*18),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, C_WHITE, 1)

class ScrollProcessor:
    def __init__(self):
        self.anchor_y = None

    def reset(self):
        self.anchor_y = None

    def process(self, frame, lm, idx_up, mid_up, rng_up, pky_up):
        # Must be ONLY Index + Middle up. (No ring or pinky)
        if not (idx_up and mid_up and not rng_up and not pky_up):
            self.reset()
            return None, False

        index_pt  = lm_px(lm[8])
        middle_pt = lm_px(lm[12])
        if dist(index_pt, middle_pt) > SCROLL_PAIR_DIST:
            self.reset()
            return None, False

        mid_y = (index_pt[1] + middle_pt[1]) / 2
        mid_x = int((index_pt[0] + middle_pt[0]) / 2)

        if self.anchor_y is None:
            self.anchor_y = mid_y

        cv2.line(frame, (mid_x - 30, int(self.anchor_y)), (mid_x + 30, int(self.anchor_y)), C_WHITE, 2)
        cv2.circle(frame, (mid_x, int(mid_y)), 8, C_YELLOW, cv2.FILLED)
        cv2.line(frame, (mid_x, int(self.anchor_y)), (mid_x, int(mid_y)), C_YELLOW, 2)

        delta = mid_y - self.anchor_y

        if abs(delta) > SCROLL_DEAD_ZONE:
            velocity = int((abs(delta) - SCROLL_DEAD_ZONE) * SCROLL_SPEED_MULT)
            direction = -1 if delta > 0 else 1 
            pyautogui.scroll(direction * velocity)
            return "SCROLL ▲" if direction == 1 else "SCROLL ▼", True

        return "SCROLL", True

class AppSwitchProcessor:
    """
    App Switcher — Middle and Ring fingers raised.
    Move hand left or right to trigger Alt+Tab / Alt+Shift+Tab
    """
    def __init__(self):
        self.anchor_x = None
        self.cooldown = 0.0

    def reset(self):
        self.anchor_x = None

    def process(self, frame, lm, idx_up, mid_up, rng_up, pky_up):
        # Must be ONLY Middle + Ring up. (No index or pinky)
        if not (mid_up and rng_up and not idx_up and not pky_up):
            self.reset()
            return None, False

        now = time.time()
        mid_pt = lm_px(lm[12])
        rng_pt = lm_px(lm[16])
        
        # Center point between the two fingers
        cx = (mid_pt[0] + rng_pt[0]) // 2
        cy = (mid_pt[1] + rng_pt[1]) // 2

        if self.anchor_x is None:
            self.anchor_x = cx

        # Draw UI
        cv2.line(frame, (int(self.anchor_x), cy - 40), (int(self.anchor_x), cy + 40), C_WHITE, 2)
        cv2.circle(frame, (cx, cy), 8, C_YELLOW, cv2.FILLED)
        cv2.line(frame, (int(self.anchor_x), cy), (cx, cy), C_YELLOW, 3)

        if (now - self.cooldown) < 0.8:
            return "SWITCHING...", True

        delta = cx - self.anchor_x
        SWIPE_THRESHOLD = 70  # px distance to trigger app switch

        if delta > SWIPE_THRESHOLD:
            # Hand moved right -> Switch App
            pyautogui.hotkey('alt', 'tab')
            self.cooldown = now
            self.anchor_x = cx
            return "APP ▶", True

        elif delta < -SWIPE_THRESHOLD:
            # Hand moved left -> Switch App Backwards
            pyautogui.hotkey('alt', 'shift', 'tab')
            self.cooldown = now
            self.anchor_x = cx
            return "◀ APP", True

        return "APP SWITCHER", True

class GestureController:
    def __init__(self):
        user32  = ctypes.windll.user32
        self.SW = user32.GetSystemMetrics(0)
        self.SH = user32.GetSystemMetrics(1)

        base_opts = mp_python.BaseOptions(model_asset_path=MODEL_PATH)
        opts = mp_vision.HandLandmarkerOptions(
            base_options=base_opts,
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.75,
            min_hand_presence_confidence=0.75,
            min_tracking_confidence=0.75,
        )
        self.det = mp_vision.HandLandmarker.create_from_options(opts)
        self.frame_ts_ms = 0

        self.prev_x = self.SW / 2
        self.prev_y = self.SH / 2

        self.last_click = 0.0
        self.flash      = False
        self.msg        = ""
        self.msg_t      = 0.0

        self.vol_ctrl, self.vol_min, self.vol_max = init_audio()
        self.vol_pct    = 0.5
        self.scroller   = ScrollProcessor()
        self.app_switch = AppSwitchProcessor()

        for cam_id in [0, 1, 2]:
            self.cap = cv2.VideoCapture(cam_id)
            if self.cap.isOpened():
                break
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH,  FRAME_W)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_H)
        self.cap.set(cv2.CAP_PROP_FPS, 30)

        self.prev_t = time.time()
        self.fps    = 30.0
        pyautogui.FAILSAFE = False

    def run(self):
        print("[GestureController] Running — press Q to quit.")
        while True:
            ret, frame = self.cap.read()
            if not ret: break

            frame = cv2.flip(frame, 1)
            rgb   = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            now       = time.time()
            self.fps  = 0.9*self.fps + 0.1/(max(now-self.prev_t, 1e-6))
            self.prev_t = now

            self.frame_ts_ms += int(1000 / 30)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = self.det.detect_for_video(mp_img, self.frame_ts_ms)
            mode   = "IDLE"

            if result.hand_landmarks:
                lm = result.hand_landmarks[0]
                draw_hand(frame, lm)

                thumb  = lm_px(lm[4])
                index  = lm_px(lm[8])
                middle = lm_px(lm[12])

                idx_up = finger_up(lm, 8,  6)
                mid_up = finger_up(lm, 12, 10)
                rng_up = finger_up(lm, 16, 14)
                pky_up = finger_up(lm, 20, 18)

                # ── APP SWITCHER ──
                app_mode, consumed = False, False
                if FEATURE_APP_SWITCH:
                    app_mode, consumed = self.app_switch.process(frame, lm, idx_up, mid_up, rng_up, pky_up)
                
                if consumed:
                    mode = app_mode or "APP SWITCHER"
                    # Log message so it persists briefly
                    if "APP" in str(app_mode) and "SWITCHER" not in str(app_mode) and "SWITCHING" not in str(app_mode):
                        self.msg = app_mode
                        self.msg_t = now
                else:
                    # ── AIR SCROLL ──
                    scroll_mode, consumed = False, False
                    if FEATURE_AIR_SCROLL:
                        scroll_mode, consumed = self.scroller.process(frame, lm, idx_up, mid_up, rng_up, pky_up)
                        
                    if consumed:
                        mode = scroll_mode or "SCROLL"
                    else:
                        # ── VOLUME: Rock On gesture (Index UP, Pinky UP, Middle DOWN) ──
                        if idx_up and pky_up and not mid_up and not rng_up:
                            mode = "VOLUME"
                        
                        # Use distance between THUMB and INDEX for volume
                            d = max(VOL_MIN_DIST, min(VOL_MAX_DIST, dist(thumb, index)))
                            target_pct  = (d - VOL_MIN_DIST) / (VOL_MAX_DIST - VOL_MIN_DIST)
                            self.vol_pct += (target_pct - self.vol_pct) * 0.2
                            
                            vol_db = self.vol_min + self.vol_pct*(self.vol_max - self.vol_min)
                            self.vol_ctrl.SetMasterVolumeLevel(vol_db, None)
                            
                            cv2.line(frame, thumb, index, C_GREEN, 2)
                            cv2.circle(frame, thumb,  8, C_GREEN, cv2.FILLED)
                            cv2.circle(frame, index, 8, C_GREEN, cv2.FILLED)

                        # ── MOUSE + CLICK: Only Index UP (Pinky DOWN, Middle DOWN) ──
                        elif idx_up and not mid_up and not pky_up and not rng_up:
                            mode = "MOUSE"
                            ix, iy = index

                            target_sx = np.interp(ix, (BOX_X1, BOX_X2), (0, self.SW))
                            target_sy = np.interp(iy, (BOX_Y1, BOX_Y2), (0, self.SH))

                            velocity = math.hypot(target_sx - self.prev_x, target_sy - self.prev_y)
                            alpha = SMOOTH_FAST if velocity >= SMOOTH_THRESH else SMOOTH_SLOW
                            self.prev_x += alpha * (target_sx - self.prev_x)
                            self.prev_y += alpha * (target_sy - self.prev_y)

                            pyautogui.moveTo(int(self.prev_x), int(self.prev_y), duration=0)
                            cv2.circle(frame, index, 10, C_GREEN, cv2.FILLED)
                            cv2.line(frame, thumb, index, C_WHITE, 1)

                            if dist(thumb, index) < CLICK_THRESHOLD and (now - self.last_click) > CLICK_COOLDOWN:
                                pyautogui.click()
                                self.last_click = now
                                self.flash      = True
                                self.msg        = "CLICK!"
                                self.msg_t      = now

                            if self.flash and (now - self.last_click) < 0.25:
                                cv2.circle(frame, index, 22, C_RED, cv2.FILLED)
                            else:
                                self.flash = False

            draw_vol_bar(frame, self.vol_pct)
            draw_hud(frame, mode, self.fps, self.msg, self.msg_t, now)
            draw_legend(frame)

            cv2.imshow("Gesture Controller v3.0  [Q to quit]", frame)
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

        self.cap.release()
        cv2.destroyAllWindows()
        self.det.close()
        print("[GestureController] Session ended.")

if __name__ == "__main__":
    GestureController().run()
