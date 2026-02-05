"""
Ses görselleştirici: ses türü, yön ve mesafe gösterir.
Tamamen dış ses girişi kullanır; oyun sürecine veya belleğine erişmez (anti-cheat ile uyumlu tasarım).
"""
from __future__ import annotations

import math
import os
import threading
import tkinter as tk
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import Deque, List, Optional

import json
import time

import numpy as np

# #region agent log (proje klasöründe, .gitignore'da)
_DEBUG_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug.log") if "__file__" in dir() else None
def _d(loc: str, msg: str, data: dict, hid: str):
    try:
        if not _DEBUG_LOG:
            return
        with open(_DEBUG_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"location": loc, "message": msg, "data": data, "hypothesisId": hid, "timestamp": time.time()}, ensure_ascii=False) + "\n")
    except Exception:
        pass
# #endregion

from audio_capture import (
    get_input_device_display_name,
    list_system_sound_devices,
    run_capture_loop,
)
from config import (
    MOBILE_RADAR_ENABLED,
    MOBILE_RADAR_PORT,
    RADAR_SIZE,
    SAMPLE_RATE,
    SHOW_LAST_N,
    STEREO_ANGLE_SPREAD_DEG,
    STEREO_SWAP_LEFT_RIGHT,
    THRESHOLD_RMS,
)
from device_config import load_calibration, load_device, save_calibration, save_device
from direction_estimator import (
    CONFIDENCE_ESTIMATED,
    CONFIDENCE_HIGH,
    MODE_STEREO,
    MODE_SURROUND,
    DirectionResult,
    estimate_direction,
)
from loopback_capture import (
    get_default_output_device_index,
    is_loopback_available,
    list_loopback_devices,
    run_loopback_loop,
)
from radar_server import _get_local_ip, start_radar_server
from sound_classifier import SoundType, classify_block


@dataclass
class SoundEvent:
    """Tek ses olayı (radar noktası veya yay)."""
    angle_deg: float
    distance_label: str
    rms: float
    sound_type: SoundType
    confidence: float
    elevation: Optional[str] = None
    balance: float = 0.0
    angle_spread_deg: float = 0.0   # Stereo'da yay genişliği (±)
    front_probability: float = 0.5
    channel_mode: str = MODE_STEREO


# Mesafe etiketinden radar yarıçapı (0=merkez, 1=dış halka)
# Gerçek radar: merkez = sen, yakın ses = merkeze yakın, uzak ses = kenara yakın
DISTANCE_TO_RADIUS = {
    "sessiz": 0.0,
    "çok yakın": 0.2,
    "yakın": 0.4,
    "orta": 0.6,
    "uzak": 0.8,
    "çok uzak": 1.0,
}


def angle_to_radar_xy(angle_deg: float, radius_frac: float, center: float, scale: float) -> tuple[float, float]:
    """
    Açı (derece, 0–360) ve yarıçap oranından radar koordinatı.
    0° = sağ, 90° = arka (aşağı), 180° = sol, 270° = ön (yukarı).
    """
    a = angle_deg % 360
    rad = math.radians(-a)  # tk y ekseni aşağı
    r = radius_frac * scale
    x = center + r * math.cos(rad)
    y = center - r * math.sin(rad)
    return x, y


# 360° radar: (açı, etiket, anchor); 7.1 kanal adları parantez içinde (SR=Right Surround, BR=Back Right, BL=Back Left, SL=Side Left)
RADAR_LABELS_360 = (
    (0, "SAĞ (SR)", tk.E),        # Side Right = Right Surround
    (45, "ARKA-SAĞ (BR)", tk.SE), # Back Right
    (90, "ARKA", tk.S),           # Back center (BL+BR arası)
    (135, "ARKA-SOL (BL)", tk.SW),# Back Left
    (180, "SOL (SL)", tk.W),      # Side Left
    (225, "ÖN-SOL (FL)", tk.NW),  # Front Left
    (270, "ÖN (FC)", tk.N),       # Front Center
    (315, "ÖN-SAĞ (FR)", tk.NE),  # Front Right
)


class RadarApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("Ses Görselleştirici")
        self.root.geometry(f"{RADAR_SIZE + 100}x{RADAR_SIZE + 280}")
        self.root.resizable(True, True)
        self.root.configure(bg="#0d1117")

        self.center = RADAR_SIZE / 2
        self.scale = (RADAR_SIZE / 2) * 0.9

        self.events: Deque[SoundEvent] = deque(maxlen=SHOW_LAST_N)
        self.current: Optional[DirectionResult] = None
        self.current_type: Optional[SoundType] = None
        self.current_confidence: float = 0.0
        self._last_rms: float = 0.0
        self._swap_left_right: bool = STEREO_SWAP_LEFT_RIGHT
        self._lock = threading.Lock()
        self._stop_capture = threading.Event()
        self._capture_thread: Optional[threading.Thread] = None
        self._recording = False
        self._record_buffer: List[np.ndarray] = []
        self._record_lock = threading.Lock()
        self._device_list: list[tuple[str, str]] = []
        self._selected_device: Optional[str] = None
        self._radar_server_obj = None

        # Sadece loopback + Stereo Mix (mikrofon yok)
        loopback = list_loopback_devices() if is_loopback_available() else []
        self._has_loopback = len(loopback) > 0
        loopback_names = {n for _, n in loopback} | {n.replace("Varsayılan - ", "") for _, n in loopback}
        for idx, name in loopback:
            self._device_list.append((f"loopback:{idx}", name))
        for idx, name in list_system_sound_devices():
            if name.strip() in loopback_names:
                continue
            self._device_list.append((f"sd:{idx}", get_input_device_display_name(name)))

        saved = load_device()
        valid_saved = saved and any(k == saved for k, _ in self._device_list)
        if valid_saved:
            self._selected_device = saved
        elif self._device_list:
            self._selected_device = self._device_list[0][0]
        else:
            self._selected_device = None

        self._build_ui()
        if MOBILE_RADAR_ENABLED:
            self._start_mobile_server()
        self._start_audio_thread()
        if self._selected_device:
            save_device(self._selected_device)
        self._tick()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._closed = False

    def _build_ui(self) -> None:
        main = tk.Frame(self.root, bg="#0d1117", padx=8, pady=8)
        main.pack(fill=tk.BOTH, expand=True)

        title = tk.Label(main, text="Ses Yön / Mesafe", font=("Segoe UI", 12, "bold"), fg="#58a6ff", bg="#0d1117")
        title.pack(pady=(0, 4))

        # Oyun/PC çıkış sesi (mikrofon değil)
        self.dev_frame = tk.Frame(main, bg="#0d1117")
        self.dev_frame.pack(pady=(0, 4), fill=tk.X)
        tk.Label(self.dev_frame, text="Oyun/PC sesi:", font=("Segoe UI", 9), fg="#8b949e", bg="#0d1117").pack(side=tk.LEFT, padx=(0, 6))
        names = [name for _, name in self._device_list]
        if not names:
            names = ["— Oyun sesi cihazı yok (aşağıya bakın) —"]
            self.device_var = tk.StringVar(value=names[0])
            self.device_menu = tk.OptionMenu(self.dev_frame, self.device_var, names[0])
            self.device_menu.config(bg="#21262d", fg="#8b949e", font=("Segoe UI", 9), width=28)
            self.device_menu.pack(side=tk.LEFT)
            self._no_system_device = True
        else:
            self._no_system_device = False
            self.device_var = tk.StringVar(value=self._current_device_name())
            self.device_menu = tk.OptionMenu(
                self.dev_frame,
                self.device_var,
                *names,
                command=self._on_device_changed,
            )
            self.device_menu.config(bg="#21262d", fg="#c9d1d9", font=("Segoe UI", 9), width=28)
            self.device_menu.pack(side=tk.LEFT)
        self.refresh_btn = tk.Button(
            self.dev_frame,
            text="Cihazları yenile",
            command=self._refresh_devices,
            font=("Segoe UI", 8),
            bg="#21262d",
            fg="#58a6ff",
            relief=tk.FLAT,
            padx=6,
            pady=2,
        )
        self.refresh_btn.pack(side=tk.LEFT, padx=(8, 0))

        # Sol/sağ takası
        swap_frame = tk.Frame(main, bg="#0d1117")
        swap_frame.pack(pady=(0, 2))
        self.swap_var = tk.BooleanVar(value=self._swap_left_right)
        tk.Checkbutton(
            swap_frame,
            text="Sol/sağ kanal takası (yön ters ise işaretle)",
            variable=self.swap_var,
            command=self._on_swap_changed,
            font=("Segoe UI", 9),
            fg="#8b949e",
            bg="#0d1117",
            selectcolor="#21262d",
            activeforeground="#c9d1d9",
            activebackground="#0d1117",
        ).pack(anchor=tk.W)

        # Kalibrasyon: kendi ayak sesini bastır + yakın/uzak bar
        cal = load_calibration()
        cal_frame = tk.LabelFrame(main, text=" Kalibrasyon ", font=("Segoe UI", 9, "bold"), fg="#58a6ff", bg="#0d1117", highlightbackground="#30363d")
        cal_frame.pack(pady=(4, 2), fill=tk.X)
        self.suppress_var = tk.BooleanVar(value=cal["suppress_footsteps"])
        tk.Checkbutton(
            cal_frame,
            text="Kendi ayak sesini bastır (bu eşiğin altı + yakın/çok yakın gizlenir)",
            variable=self.suppress_var,
            command=self._on_calibration_changed,
            font=("Segoe UI", 9),
            fg="#8b949e",
            bg="#0d1117",
            selectcolor="#21262d",
            activeforeground="#c9d1d9",
            activebackground="#0d1117",
        ).pack(anchor=tk.W)
        # Ayak sesi eşiği (RMS): 0-100 -> 0.002 - 0.04
        self._footstep_var = tk.DoubleVar(value=cal["footstep_rms_pct"])
        af_frame = tk.Frame(cal_frame, bg="#0d1117")
        af_frame.pack(pady=2, fill=tk.X)
        tk.Label(af_frame, text="Ayak sesi eşiği:", font=("Segoe UI", 8), fg="#8b949e", bg="#0d1117", width=14, anchor=tk.W).pack(side=tk.LEFT)
        self.footstep_scale = tk.Scale(af_frame, from_=0, to=100, orient=tk.HORIZONTAL, length=180, showvalue=True, variable=self._footstep_var, command=self._on_footstep_scale, bg="#21262d", fg="#c9d1d9", troughcolor="#161b22", highlightthickness=0)
        self.footstep_scale.pack(side=tk.LEFT, padx=4)
        self.label_footstep = tk.Label(af_frame, text="", font=("Consolas", 8), fg="#6e7681", bg="#0d1117")
        self.label_footstep.pack(side=tk.LEFT)
        # Yakın/Uzak bar: 0=uzak ağırlıklı, 100=yakın ağırlıklı
        self._near_var = tk.DoubleVar(value=cal["distance_near_pct"])
        nf_frame = tk.Frame(cal_frame, bg="#0d1117")
        nf_frame.pack(pady=2, fill=tk.X)
        tk.Label(nf_frame, text="Yakın/Uzak:", font=("Segoe UI", 8), fg="#8b949e", bg="#0d1117", width=14, anchor=tk.W).pack(side=tk.LEFT)
        self.near_scale = tk.Scale(nf_frame, from_=0, to=100, orient=tk.HORIZONTAL, length=180, showvalue=True, variable=self._near_var, command=self._on_near_scale, bg="#21262d", fg="#c9d1d9", troughcolor="#161b22", highlightthickness=0)
        self.near_scale.pack(side=tk.LEFT, padx=4)
        self.label_near = tk.Label(nf_frame, text="", font=("Consolas", 8), fg="#6e7681", bg="#0d1117")
        self.label_near.pack(side=tk.LEFT)
        self._update_calibration_labels()

        self.canvas = tk.Canvas(
            main,
            width=RADAR_SIZE,
            height=RADAR_SIZE,
            bg="#161b22",
            highlightthickness=1,
            highlightbackground="#30363d",
        )
        self.canvas.pack(pady=4)

        # Mod: STEREO (ESTIMATED) veya SURROUND (HIGH CONFIDENCE)
        self.label_mode = tk.Label(
            main,
            text="MODE: --",
            font=("Segoe UI", 9, "bold"),
            fg="#58a6ff",
            bg="#0d1117",
        )
        self.label_mode.pack(pady=2)

        self.label_status = tk.Label(
            main,
            text="Yön: -- | Mesafe: -- | Tür: --",
            font=("Consolas", 10),
            fg="#8b949e",
            bg="#0d1117",
        )
        self.label_status.pack(pady=4)

        self.label_legend = tk.Label(
            main,
            text="Düşman: yürüme · koşma · silah · patlama · mermi · robot",
            font=("Segoe UI", 8),
            fg="#8b949e",
            bg="#0d1117",
        )
        self.label_legend.pack(pady=2)
        self.label_konum = tk.Label(
            main,
            text="SR/BR/BL (Right Surround, Back) sadece 8 kanalda ayrı görünür. Stereo'da sol/sağ.",
            font=("Segoe UI", 8),
            fg="#484f58",
            bg="#0d1117",
        )
        self.label_konum.pack(pady=1)
        # Mobil radar (telefon WiFi)
        self.label_mobile = tk.Label(
            main,
            text="",
            font=("Segoe UI", 8),
            fg="#3fb950",
            bg="#0d1117",
            wraplength=RADAR_SIZE + 60,
        )
        self.label_mobile.pack(pady=4)
        # ——— Ses uygulamaya giriyor mu? (çubuk + 10 sn kayıt) ———
        level_box = tk.LabelFrame(
            main,
            text=" Ses girişi (ses geliyor mu?) ",
            font=("Segoe UI", 9, "bold"),
            fg="#58a6ff",
            bg="#0d1117",
            highlightbackground="#30363d",
            highlightthickness=1,
        )
        level_box.pack(pady=8, fill=tk.X, padx=0)
        level_frame = tk.Frame(level_box, bg="#0d1117")
        level_frame.pack(pady=6, padx=8, fill=tk.X)
        tk.Label(level_frame, text="Seviye:", font=("Segoe UI", 9), fg="#8b949e", bg="#0d1117").pack(side=tk.LEFT, padx=(0, 6))
        self.level_canvas = tk.Canvas(level_frame, height=28, width=240, bg="#161b22", highlightthickness=1, highlightbackground="#58a6ff")
        self.level_canvas.pack(side=tk.LEFT)
        self.label_level = tk.Label(level_frame, text="0.0000", font=("Consolas", 11), fg="#c9d1d9", bg="#0d1117")
        self.label_level.pack(side=tk.LEFT, padx=10)
        self.label_ses_durum = tk.Label(level_frame, text="Ses yok", font=("Segoe UI", 10, "bold"), fg="#f85149", bg="#0d1117")
        self.label_ses_durum.pack(side=tk.LEFT)
        rec_frame = tk.Frame(level_box, bg="#0d1117")
        rec_frame.pack(pady=4, padx=8, fill=tk.X)
        self.record_btn = tk.Button(
            rec_frame,
            text="10 saniye kaydet (sonra WAV dinle)",
            command=self._start_record_10s,
            font=("Segoe UI", 10),
            bg="#238636",
            fg="#ffffff",
            relief=tk.RAISED,
            padx=14,
            pady=6,
            cursor="hand2",
        )
        self.record_btn.pack(side=tk.LEFT)
        self.label_record = tk.Label(rec_frame, text="", font=("Segoe UI", 9), fg="#3fb950", bg="#0d1117")
        self.label_record.pack(side=tk.LEFT, padx=12)
        if getattr(self, "_no_system_device", False):
            uyari_metni = "Oyun sesi için: 'pip install pyaudiowpatch' yazın, sonra 'Cihazları yenile' tıklayın."
        elif not getattr(self, "_has_loopback", True):
            uyari_metni = "Tüm PC sesi için: 'pip install pyaudiowpatch' yazın. Sonra 'Cihazları yenile' tıklayın."
        else:
            uyari_metni = (
                "PUSAT için: Windows Ses -> Kayıttan Yürüt -> PUSAT -> Varsayılan yap. "
                "Sonra burada 'Cihazları yenile' tıkla, 'Tüm PC sesi (çıkış) - PUSAT' seç. "
                "Uygulama sadece Windows'un varsayılan çıkışından ses alır; varsayılanı değiştirmezsen PUSAT'tan ses gelmez."
            )
        self.label_uyari = tk.Label(
            main,
            text=uyari_metni,
            font=("Segoe UI", 8),
            fg="#f85149" if getattr(self, "_no_system_device", False) else "#8b949e",
            bg="#0d1117",
            wraplength=RADAR_SIZE + 60,
        )
        self.label_uyari.pack(pady=2)

    def _draw_radar(self) -> None:
        c = self.canvas
        c.delete("all")
        cx, s = self.center, self.scale

        # Daireler (mesafe halkaları): iç = yakın, dış = uzak
        RING_LABELS = ("yakın", "orta", "uzak", "çok uzak")
        label_deg = 45
        label_rad = math.radians(-label_deg)
        for i in range(1, 5):
            r = s * (i / 4)
            c.create_oval(cx - r, cx - r, cx + r, cx + r, outline="#30363d", width=1)
            lx = cx + (r + 6) * math.cos(label_rad)
            ly = cx - (r + 6) * math.sin(label_rad)
            c.create_text(lx, ly, text=RING_LABELS[i - 1], anchor=tk.SW, fill="#484f58", font=("Segoe UI", 7))
        # Merkez nokta (sen = oyuncu) — daha belirgin
        c.create_oval(cx - 5, cx - 5, cx + 5, cx + 5, fill="#58a6ff", outline="#1f6feb", width=2)

        # 360° yön çizgileri (her 45°)
        for deg in range(0, 360, 45):
            rad = math.radians(-deg)
            x2 = cx + s * math.cos(rad)
            y2 = cx - s * math.sin(rad)
            c.create_line(cx, cx, x2, y2, fill="#21262d", width=1)

        # 8 yön etiketi (tam 360°)
        label_r = s * 1.04
        for deg, text, anchor in RADAR_LABELS_360:
            rad = math.radians(-deg)
            lx = cx + label_r * math.cos(rad)
            ly = cx - label_r * math.sin(rad)
            c.create_text(lx, ly, text=text, anchor=anchor, fill="#6e7681", font=("Segoe UI", 8))

        # Son olaylar + güncel yön
        with self._lock:
            events = list(self.events)
            current = self.current
            current_type = self.current_type
            current_conf = self.current_confidence

        # Yön göstergesi: merkezden dışa çizgi; merkez ses = radar merkezinde kısa çizgi
        if current is not None:
            rad = math.radians(-current.angle_deg)
            r_out = s * 0.05 if abs(current.balance) < 0.25 else s * 0.95
            x_end = cx + r_out * math.cos(rad)
            y_end = cx - r_out * math.sin(rad)
            if current.is_silent:
                # Ses yokken soluk çizgi (yine de yönü göster)
                c.create_line(cx, cx, x_end, y_end, fill="#484f58", width=2)
                c.create_oval(x_end - 5, y_end - 5, x_end + 5, y_end + 5, fill="#6e7681", outline="#484f58", width=1)
            else:
                c.create_line(cx, cx, x_end, y_end, fill="#ffa657", width=4)
                c.create_oval(x_end - 8, y_end - 8, x_end + 8, y_end + 8, fill="#ffa657", outline="#e08630", width=2)

        # Son olaylar: en yeni parlak, eskiler giderek soluk; merkez ses = radar merkezinde
        n_ev = len(events)
        for i, ev in enumerate(events):
            r_frac = 0.05 if abs(getattr(ev, "balance", 1)) < 0.25 else DISTANCE_TO_RADIUS.get(ev.distance_label, 0.5)
            if r_frac <= 0:
                continue
            x, y = angle_to_radar_xy(ev.angle_deg, r_frac, cx, s)
            color = {
                SoundType.AYAK: "#3fb950",
                SoundType.KOSMA: "#2ea043",
                SoundType.ROBOT: "#58a6ff",
                SoundType.ROBOT_ARAMA: "#79c0ff",
                SoundType.ROBOT_SAVAS: "#1f6feb",
                SoundType.ROBOT_IDLE: "#58a6ff",
                SoundType.KAPI: "#d29922",
                SoundType.CAM: "#f85149",
                SoundType.SILAH: "#ff7b72",
                SoundType.SILAH_POMBALI: "#bd6b00",
                SoundType.SILAH_TUFENK: "#ff7b72",
                SoundType.SILAH_TABANCA: "#ffa657",
                SoundType.PATLAMA: "#bd6b00",
                SoundType.MERMI: "#a371f7",
                SoundType.SIRT_ENVANTER: "#79c0ff",
                SoundType.ORTAM: "#6e7681",
                SoundType.DIGER: "#8b949e",
                SoundType.SESSIZ: "#484f58",
            }.get(ev.sound_type, "#8b949e")
            # Yaş: en eski (i=0) küçük, en yeni (i=n_ev-1) büyük
            size = 3 + int(4 * (i / max(1, n_ev - 1))) if n_ev > 1 else 5
            c.create_oval(x - size, y - size, x + size, y + size, fill=color, outline="#21262d", width=1)
            # Üst/alt kat: küçük ↑ veya ↓
            if getattr(ev, "elevation", None) == "üst":
                c.create_text(x, y - size - 4, text="↑", fill="#8b949e", font=("Segoe UI", 8))
            elif getattr(ev, "elevation", None) == "alt":
                c.create_text(x, y + size + 4, text="↓", fill="#8b949e", font=("Segoe UI", 8))

        # Ana göstergenin tam yeri: stereo'da yay, surround'da nokta
        show_main = (
            current is not None and not current.is_silent and current_type
            and current_type != SoundType.SESSIZ and current_conf > 0.2
        )
        if show_main and current is not None:
            r_frac = 0.05 if abs(current.balance) < 0.25 else DISTANCE_TO_RADIUS.get(current.distance, 0.5)
            if r_frac <= 0:
                r_frac = 0.05
            if r_frac > 0:
                spread = getattr(current, "angle_spread_deg", 0.0) or 0.0
                is_stereo = getattr(current, "channel_mode", MODE_STEREO) == MODE_STEREO
                if is_stereo and spread > 0:
                    # Stereo: yay (koni) çiz — tahmini yön alanı (tk arc: 0=sağ, saat tersi)
                    r_px = r_frac * s
                    start_deg = (-current.angle_deg + spread) % 360
                    extent_deg = 2 * spread
                    c.create_arc(
                        cx - r_px, cx - r_px, cx + r_px, cx + r_px,
                        start=start_deg, extent=extent_deg,
                        style=tk.PIESLICE, outline="#ffa657", fill="#ffa657", width=1, stipple="gray50"
                    )
                    # Merkez nokta + ok
                    x, y = angle_to_radar_xy(current.angle_deg, r_frac, cx, s)
                    c.create_oval(x - 8, y - 8, x + 8, y + 8, outline="#e08630", width=2)
                    rad = math.radians(-current.angle_deg)
                    ax = x + 14 * math.cos(rad)
                    ay = y - 14 * math.sin(rad)
                    c.create_line(x, y, ax, ay, fill="#e08630", width=2, arrow=tk.LAST, arrowshape=(6, 8, 3))
                else:
                    # Surround: dar açı / nokta (yüksek güven)
                    x, y = angle_to_radar_xy(current.angle_deg, r_frac, cx, s)
                    c.create_oval(x - 14, y - 14, x + 14, y + 14, outline="#ffa657", width=2)
                    c.create_oval(x - 6, y - 6, x + 6, y + 6, fill="#ffa657", outline="#ffa657")
                    rad = math.radians(-current.angle_deg)
                    ax = x + 18 * math.cos(rad)
                    ay = y - 18 * math.sin(rad)
                    c.create_line(x, y, ax, ay, fill="#ffa657", width=2, arrow=tk.LAST, arrowshape=(8, 10, 4))
                # Üst/alt kat etiketi
                elev = getattr(current, "elevation", None)
                x, y = angle_to_radar_xy(current.angle_deg, r_frac, cx, s)
                if elev == "üst":
                    c.create_text(x, y - 22, text="↑ üst kat", fill="#ffa657", font=("Segoe UI", 8))
                elif elev == "alt":
                    c.create_text(x, y + 22, text="↓ alt kat", fill="#ffa657", font=("Segoe UI", 8))


    def _on_audio_block(self, block: np.ndarray) -> None:
        if getattr(self, "_recording", False):
            with self._record_lock:
                if self._recording:
                    self._record_buffer.append(block.copy())
        try:
            near_strict = self._near_strict_from_slider()
        except Exception:
            near_strict = 1.0
        direction = estimate_direction(
            block,
            threshold_rms=THRESHOLD_RMS,
            swap_left_right=self._swap_left_right,
            stereo_angle_spread_deg=STEREO_ANGLE_SPREAD_DEG,
            near_strict_override=near_strict,
        )
        classification = classify_block(block)
        with self._lock:
            self.current = direction
            self.current_type = classification.sound_type
            self.current_confidence = classification.confidence
            self._last_rms = direction.rms
            if not direction.is_silent and classification.sound_type != SoundType.SESSIZ and classification.confidence > 0.25:
                suppress = self.suppress_var.get() if hasattr(self, "suppress_var") else False
                footstep_thr = self._footstep_rms_threshold() if hasattr(self, "_footstep_var") else 0.02
                skip = False
                if suppress:
                    if direction.rms < footstep_thr:
                        skip = True
                    elif direction.distance in ("yakın", "çok yakın"):
                        skip = True
                if not skip:
                    self.events.append(
                        SoundEvent(
                            angle_deg=direction.angle_deg,
                            distance_label=direction.distance,
                            rms=direction.rms,
                            sound_type=classification.sound_type,
                            confidence=classification.confidence,
                            elevation=getattr(direction, "elevation", None),
                            balance=direction.balance,
                            angle_spread_deg=getattr(direction, "angle_spread_deg", 0.0),
                            front_probability=getattr(direction, "front_probability", 0.5),
                            channel_mode=getattr(direction, "channel_mode", MODE_STEREO),
                        )
                    )

    def _current_device_name(self) -> str:
        for key, name in self._device_list:
            if key == self._selected_device:
                return name
        return "Varsayılan" if not self._device_list else self._device_list[0][1]

    def _on_swap_changed(self) -> None:
        self._swap_left_right = self.swap_var.get()

    def _footstep_rms_threshold(self) -> float:
        """Ayak sesi eşiği: slider 0-100 -> RMS 0.002 - 0.04"""
        try:
            pct = float(self._footstep_var.get())
        except Exception:
            pct = 50
        return 0.002 + (pct / 100.0) * 0.038

    def _near_strict_from_slider(self) -> float:
        """Yakın/Uzak slider: 0=uzak ağırlıklı (3.0), 100=yakın ağırlıklı (0.5)"""
        try:
            pct = float(self._near_var.get())
        except Exception:
            pct = 50
        return 3.0 - (pct / 100.0) * 2.5

    def _update_calibration_labels(self) -> None:
        thr = self._footstep_rms_threshold()
        ns = self._near_strict_from_slider()
        if hasattr(self, "label_footstep"):
            self.label_footstep.config(text=f"RMS<{thr:.4f} bastırılır")
        if hasattr(self, "label_near"):
            self.label_near.config(text=f"near_strict={ns:.2f}")

    def _on_footstep_scale(self, _val: str) -> None:
        self._update_calibration_labels()
        self._on_calibration_changed()

    def _on_near_scale(self, _val: str) -> None:
        self._update_calibration_labels()
        self._on_calibration_changed()

    def _on_calibration_changed(self) -> None:
        save_calibration(
            self.suppress_var.get(),
            float(self._footstep_var.get()),
            float(self._near_var.get()),
        )

    def _start_record_10s(self) -> None:
        """10 saniye kaydeder; WAV dosyasına yazar. Ses geliyor mu dinleyerek kontrol edebilirsin."""
        if getattr(self, "_recording", False):
            return
        self._recording = True
        with self._record_lock:
            self._record_buffer.clear()
        self.record_btn.config(state=tk.DISABLED, text="Kaydediliyor...")
        self.label_record.config(text="10 sn kayıt başladı, ses çal...")
        self.root.after(10000, self._stop_and_save_record)

    def _stop_and_save_record(self) -> None:
        import wave
        self._recording = False
        self.record_btn.config(state=tk.NORMAL, text="10 sn kaydet (test)")
        with self._record_lock:
            blocks = list(self._record_buffer)
        if not blocks:
            self.label_record.config(text="Kayıt boş (ses gelmemiş olabilir)")
            return
        try:
            data = np.vstack(blocks).astype(np.float64)
            # float32 [-1,1] -> int16
            data = (data * 32767).clip(-32768, 32767).astype(np.int16)
            nch = data.shape[1]
            # wave: interleaved frames
            frames = data.tobytes()
            base = os.path.dirname(os.path.abspath(__file__))
            name = f"test_kayit_10sn_{datetime.now().strftime('%Y%m%d_%H%M%S')}.wav"
            path = os.path.join(base, name)
            with wave.open(path, "wb") as wav:
                wav.setnchannels(nch)
                wav.setsampwidth(2)
                wav.setframerate(SAMPLE_RATE)
                wav.writeframes(frames)
            self.label_record.config(text=f"Kaydedildi: {name}")
        except Exception as e:
            self.label_record.config(text=f"Hata: {e}")

    def _refresh_devices(self) -> None:
        """Cihaz listesini yeniden al (sadece loopback + Stereo Mix)."""
        loopback = list_loopback_devices() if is_loopback_available() else []
        self._has_loopback = len(loopback) > 0
        loopback_names = {n for _, n in loopback} | {n.replace("Varsayılan - ", "") for _, n in loopback}
        self._device_list.clear()
        for idx, name in loopback:
            self._device_list.append((f"loopback:{idx}", name))
        for idx, name in list_system_sound_devices():
            if name.strip() in loopback_names:
                continue
            self._device_list.append((f"sd:{idx}", get_input_device_display_name(name)))
        names = [name for _, name in self._device_list]
        if not names:
            self._no_system_device = True
            self.device_var.set("— Oyun sesi cihazı yok (aşağıya bakın) —")
            self.device_menu.destroy()
            self.device_menu = tk.OptionMenu(self.dev_frame, self.device_var, "— Oyun sesi cihazı yok (aşağıya bakın) —")
            self.device_menu.config(bg="#21262d", fg="#8b949e", font=("Segoe UI", 9), width=28)
            self.refresh_btn.pack_forget()
            self.device_menu.pack(side=tk.LEFT)
            self.refresh_btn.pack(side=tk.LEFT, padx=(8, 0))
            self._update_uyari()
            return
        self._no_system_device = False
        prev_key = self._selected_device
        self.device_menu.destroy()
        self.device_var.set(names[0] if prev_key not in [k for k, _ in self._device_list] else self._current_device_name())
        if prev_key and any(k == prev_key for k, _ in self._device_list):
            self._selected_device = prev_key
            self.device_var.set(self._current_device_name())
        else:
            self._selected_device = self._device_list[0][0]
            self.device_var.set(self._device_list[0][1])
        self.device_menu = tk.OptionMenu(
            self.dev_frame,
            self.device_var,
            *names,
            command=self._on_device_changed,
        )
        self.device_menu.config(bg="#21262d", fg="#c9d1d9", font=("Segoe UI", 9), width=28)
        self.refresh_btn.pack_forget()
        self.device_menu.pack(side=tk.LEFT)
        self.refresh_btn.pack(side=tk.LEFT, padx=(8, 0))
        self._update_uyari()
        save_device(self._selected_device)
        self._restart_capture()

    def _update_uyari(self) -> None:
        if hasattr(self, "label_uyari"):
            if getattr(self, "_no_system_device", False):
                t = "Oyun sesi için: 'pip install pyaudiowpatch' yazın, sonra 'Cihazları yenile' tıklayın."
            elif not getattr(self, "_has_loopback", True):
                t = "Tüm PC sesi için: 'pip install pyaudiowpatch' yazın. Sonra 'Cihazları yenile' tıklayın."
            else:
                t = "PUSAT için: Windows Ses -> Kayıttan Yürüt -> PUSAT -> Varsayılan yap, sonra Cihazları yenile ve PUSAT seç."
            self.label_uyari.config(text=t)

    def _on_device_changed(self, name: str) -> None:
        for key, n in self._device_list:
            if n == name:
                save_device(key)
                self._selected_device = key
                self._restart_capture()
                return

    def _restart_capture(self) -> None:
        self._stop_capture.set()
        if self._capture_thread and self._capture_thread.is_alive():
            self._capture_thread.join(timeout=2.0)
        self._stop_capture.clear()
        self._start_audio_thread()

    def _start_audio_thread(self) -> None:
        if not self._device_list or self._selected_device is None:
            return
        key = self._selected_device

        def run() -> None:
            try:
                if key.startswith("loopback:"):
                    idx = int(key.split(":", 1)[1])
                    # Varsayılan çıkış cihazını aç (PUSAT vb. sürücülerde loopback sessiz kalabiliyor)
                    is_first = bool(self._device_list and self._device_list[0][0] == key)
                    default_out = get_default_output_device_index() if is_first else None
                    # #region agent log
                    _d("app._start_audio_thread", "loopback_start", {"key": key, "idx": idx, "is_first": is_first, "default_out": default_out}, "H1")
                    # #endregion
                    run_loopback_loop(
                        device_index=idx,
                        on_block=self._on_audio_block,
                        stop_event=self._stop_capture,
                        default_output_index=default_out,
                    )
                else:
                    idx = int(key.split(":", 1)[1])
                    run_capture_loop(
                        device=idx,
                        on_block=self._on_audio_block,
                        stop_event=self._stop_capture,
                    )
            except Exception as e:
                if not getattr(self, "_closed", True):
                    print("Ses hatası:", e)

        self._capture_thread = threading.Thread(target=run, daemon=True)
        self._capture_thread.start()

    def _tick(self) -> None:
        if getattr(self, "_closed", False):
            return
        self._draw_radar()
        with self._lock:
            cur = self.current
            ctype = self.current_type
            rms = self._last_rms
        if cur is not None:
            mode = getattr(cur, "channel_mode", MODE_STEREO)
            conf = getattr(cur, "direction_confidence", CONFIDENCE_ESTIMATED)
            if mode == MODE_SURROUND and conf == CONFIDENCE_HIGH:
                self.label_mode.config(text="MODE: SURROUND (HIGH CONFIDENCE)")
            else:
                self.label_mode.config(text="MODE: STEREO (ESTIMATED)")
            if abs(cur.balance) < 0.25:
                dir_str = "Merkez (ön/arka)"
            else:
                angle_360 = int(round(cur.angle_deg)) % 360
                dir_name = min(RADAR_LABELS_360, key=lambda t: min(abs(t[0] - angle_360), abs(t[0] - angle_360 + 360), abs(t[0] - angle_360 - 360)))[1]
                dir_str = f"{angle_360}° ({dir_name})"
            elev = getattr(cur, "elevation", None)
            elev_str = f" | {elev}" if elev else ""
            type_str = ctype.value if ctype else "--"
            front_p = getattr(cur, "front_probability", 0.5)
            mode = getattr(cur, "channel_mode", MODE_STEREO)
            if mode == MODE_STEREO and not getattr(cur, "is_silent", True):
                front_pct = int(round(front_p * 100))
                back_pct = 100 - front_pct
                front_back_str = f" | Ön %{front_pct} / Arka %{back_pct}"
            else:
                front_back_str = ""
            self.label_status.config(
                text=f"Yön: {dir_str} | Mesafe: {cur.distance} | Tür: {type_str}{elev_str}{front_back_str}"
            )
        else:
            self.label_mode.config(text="MODE: --")
            self.label_status.config(text="Yön: -- | Mesafe: -- | Tür: --")
        # Ses girişi çubuğu (0–0.05 RMS = tam dolu)
        self.level_canvas.delete("level")
        w = self.level_canvas.winfo_width() or 240
        h = self.level_canvas.winfo_height() or 28
        frac = min(1.0, rms / 0.05)
        self.level_canvas.create_rectangle(0, 0, w * frac, h, fill="#3fb950", outline="", tags="level")
        self.label_level.config(text=f"{rms:.4f}")
        if hasattr(self, "label_ses_durum"):
            if rms >= THRESHOLD_RMS:
                self.label_ses_durum.config(text="Ses geliyor", fg="#3fb950")
            else:
                self.label_ses_durum.config(text="Ses yok", fg="#f85149")
        self.root.after(50, self._tick)  # ~20 FPS

    def _get_radar_state(self) -> dict:
        """Mobil sunucu için JSON state (thread-safe)."""
        with self._lock:
            cur = self.current
            events = list(self.events)
            ctype = self.current_type
            conf = self.current_confidence
        evs = [
            {
                "angle_deg": e.angle_deg,
                "distance_label": e.distance_label,
                "sound_type": e.sound_type.value if hasattr(e.sound_type, "value") else str(e.sound_type),
                "balance": e.balance,
                "elevation": e.elevation,
            }
            for e in events
        ]
        mode = "MODE: --"
        channel_mode = "stereo"
        cur_dict = None
        if cur is not None:
            channel_mode = getattr(cur, "channel_mode", "stereo")
            conf_val = getattr(cur, "direction_confidence", "estimated")
            mode = "MODE: SURROUND (HIGH CONFIDENCE)" if (channel_mode == "surround" and conf_val == "high") else "MODE: STEREO (ESTIMATED)"
            cur_dict = {
                "angle_deg": cur.angle_deg,
                "balance": cur.balance,
                "distance": cur.distance,
                "is_silent": cur.is_silent,
                "elevation": cur.elevation,
                "channel_mode": channel_mode,
                "front_probability": getattr(cur, "front_probability", 0.5),
            }
        return {
            "current": cur_dict,
            "current_type": ctype.value if ctype and hasattr(ctype, "value") else (str(ctype) if ctype else ""),
            "current_confidence": float(conf) if conf is not None else 0.0,
            "events": evs,
            "last_rms": getattr(self, "_last_rms", 0.0),
            "mode": mode,
            "channel_mode": channel_mode,
        }

    def _start_mobile_server(self) -> None:
        """Mobil radar HTTP sunucusunu başlatır."""
        result = start_radar_server(MOBILE_RADAR_PORT, self._get_radar_state)
        if result:
            self._radar_server_obj, _ = result
            ip = _get_local_ip()
            url = f"http://{ip}:{MOBILE_RADAR_PORT}"
            self.label_mobile.config(
                text=f"Telefonda aç: {url}\n(Aynı WiFi, oyun monitörde)",
                fg="#3fb950",
            )
        else:
            self.label_mobile.config(text="Mobil sunucu başlatılamadı (port meşgul?)", fg="#f85149")

    def _on_close(self) -> None:
        self._closed = True
        if self._radar_server_obj is not None:
            try:
                self._radar_server_obj.shutdown()
            except Exception:
                pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    app = RadarApp()
    app.run()


if __name__ == "__main__":
    main()
