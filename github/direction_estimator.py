"""
Stereo veya 7.1 bloktan yön (açı) ve mesafe (yakınlık) tahmini.
Dinamik: kanal sayısına göre STEREO (tahmini) veya SURROUND (yüksek güven).
"""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np

from audio_capture import (
    compute_band_energy,
    compute_high_low_ratio,
    compute_interaural_phase_difference,
    compute_rms,
    compute_rms_decay,
    compute_spectral_centroid,
    compute_stereo_balance,
    compute_transient_intensity,
)
from config import (
    CHANNEL_ORDER_7_1,
    DISTANCE_FAR_STRICT,
    DISTANCE_NEAR_STRICT,
    DISTANCE_RMS_MULT,
    SAMPLE_RATE,
)

# #region agent log (proje klasöründe, .gitignore'da)
_DEBUG_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug.log") if "__file__" in dir() else None
_dir_log_count = [0]
def _d_dir(loc: str, msg: str, data: dict):
    try:
        if not _DEBUG_LOG:
            return
        _dir_log_count[0] += 1
        if _dir_log_count[0] % 25 != 0:
            return
        with open(_DEBUG_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"location": loc, "message": msg, "data": data, "timestamp": time.time()}, ensure_ascii=False) + "\n")
    except Exception:
        pass
# #endregion


# Mod sabitleri (UI'da gösterilir)
MODE_STEREO = "stereo"
MODE_SURROUND = "surround"
CONFIDENCE_ESTIMATED = "estimated"
CONFIDENCE_HIGH = "high"


@dataclass
class DirectionResult:
    """Yön, mesafe, mod ve güven bilgisi."""
    angle_deg: float
    balance: float
    distance: str
    rms: float
    is_silent: bool
    elevation: Optional[str] = None
    # Dinamik mod: kanal sayısına göre
    channel_mode: str = MODE_STEREO       # "stereo" | "surround"
    direction_confidence: str = CONFIDENCE_ESTIMATED  # "estimated" | "high"
    angle_spread_deg: float = 30.0         # Stereo'da yay genişliği (±)
    front_probability: float = 0.5         # 0..1, ön/arka tahmini (stereo)


# Varsayılan 7.1 açıları (Windows: FL FR FC LFE BL BR SL SR)
# radar: 0°=sağ, 90°=arka, 180°=sol, 270°=ön
_DEFAULT_CHANNEL_ANGLES_7_1: Tuple[Optional[float], ...] = (
    225,   # 0 FL Front Left
    315,   # 1 FR Front Right
    270,   # 2 FC Center
    None,  # 3 LFE
    135,   # 4 BL Back Left (arkadan sol)
    45,    # 5 BR Back Right (arkadan sağ)
    180,   # 6 SL Side Left (sağdan sol)
    0,     # 7 SR Side Right (Right Surround, sağdan)
)
# Alt sıra: FL FR FC LFE SL SR BL BR (bazı sürücüler Side, Back'ten önce)
_DEFAULT_CHANNEL_ANGLES_7_1_ALT: Tuple[Optional[float], ...] = (
    225,   # 0 FL
    315,   # 1 FR
    270,   # 2 FC
    None,  # 3 LFE
    180,   # 4 SL Side Left
    0,     # 5 SR Side Right (Right Surround)
    135,   # 6 BL Back Left
    45,    # 7 BR Back Right
)


def get_channel_angles_7_1() -> Tuple[Optional[float], ...]:
    """Runtime'ta kalibrasyonla güncellenebilir; channel_angles_7_1.json ile override."""
    return CHANNEL_ANGLES_7_1


def save_calibration_angles_7_1(angles: Tuple[Optional[float], ...]) -> bool:
    """
    Kalibrasyon açılarını channel_angles_7_1.json dosyasına yazar.
    angles: 8 eleman (derece), LFE için None. Sonraki açılışta yüklenir.
    """
    global CHANNEL_ANGLES_7_1
    if len(angles) < 8:
        return False
    base = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(base, "channel_angles_7_1.json")
    try:
        lst = [float(a) if a is not None else None for a in angles[:8]]
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"angles": lst}, f, indent=2)
        CHANNEL_ANGLES_7_1 = tuple(lst)
        return True
    except Exception:
        return False


# Modül yüklendiğinde varsayılanı kullan; kalibrasyon dosyası varsa yükle
def _load_calibration_angles() -> Tuple[Optional[float], ...]:
    base = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(base, "channel_angles_7_1.json")
    default = _DEFAULT_CHANNEL_ANGLES_7_1_ALT if CHANNEL_ORDER_7_1 == "alt" else _DEFAULT_CHANNEL_ANGLES_7_1
    if not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        lst = data.get("angles")
        if isinstance(lst, list) and len(lst) >= 8:
            out: List[Optional[float]] = []
            for i in range(8):
                v = lst[i] if i < len(lst) else None
                out.append(float(v) if v is not None else None)
            return tuple(out)
    except Exception:
        pass
    return default


# Modül seviyesinde kalibrasyon; import'ta yüklenir
CHANNEL_ANGLES_7_1: Tuple[Optional[float], ...] = _load_calibration_angles()


def _angle_from_7_1(block: np.ndarray) -> float:
    """
    8 kanallı bloktan yön: en güçlü 2 kanalın enerji ağırlıklı ortalaması.
    LFE (indeks 3) hesaba katılmaz.
    """
    angles = get_channel_angles_7_1()
    nch = min(8, block.shape[1])
    weights = np.sqrt(np.mean(block.astype(np.float64) ** 2, axis=0)) + 1e-12
    # LFE'yi sıfırla
    if nch > 3 and len(angles) > 3 and angles[3] is None:
        weights = weights.copy()
        weights[3] = 0.0
    # En güçlü 2 kanal
    idx = np.argsort(weights)[::-1]
    x, y, w_sum = 0.0, 0.0, 0.0
    for k in range(min(2, nch)):
        i = idx[k]
        if i < len(angles) and angles[i] is not None and weights[i] > 1e-12:
            rad = math.radians(angles[i])
            x += weights[i] * math.cos(rad)
            y += weights[i] * math.sin(rad)
            w_sum += weights[i]
    if w_sum < 1e-12:
        return 0.0
    return math.degrees(math.atan2(y, x))


def balance_to_angle_deg(balance: float) -> float:
    """
    Stereo dengeyi radar açısına çevirir (derece).
    Radar: 0° = sağ, 90° = arka, 180° = sol, 270° = ön.
    balance +1 -> 0° (sağ), 0 -> 270° (ön), -1 -> 180° (sol).
    """
    balance = max(-1.0, min(1.0, balance))
    return 90.0 * (balance - 1.0)


def _estimate_elevation(block: np.ndarray, is_silent: bool, channels: int) -> Optional[str]:
    """Basit frekans tabanlı kat tahmini: bas ağırlıklı = üst kat, tiz ağırlıklı = alt kat (oyunlara göre ters olabilir)."""
    if is_silent or block.size == 0:
        return None
    mono = np.mean(block, axis=1) if block.ndim > 1 else block.ravel()
    low = compute_band_energy(mono, SAMPLE_RATE, (50, 250))
    high = compute_band_energy(mono, SAMPLE_RATE, (2000, 8000))
    total = low + high + 1e-12
    # Oyunlarda üst kat genelde daha bas ağırlıklı olabiliyor; ters ise swap edildi
    if high > low * 1.5:
        return "alt"
    if low > high * 1.5:
        return "üst"
    return None


# Mesafe: yüksek RMS = yakın, düşük RMS = uzak (ters çevirme YOK; kalibre edilmiş)
# Kullanıcı "yüksek sesleri uzak sanıyor" dediğinde invert kaldırıldı


def _distance_metrics(
    block: np.ndarray, rms: float, sample_rate: int = SAMPLE_RATE
) -> Tuple[float, float, float, float]:
    """RMS, high/low oranı, spektral centroid, transient yoğunluğu (mesafe + ön/arka)."""
    high_low = 0.5
    centroid = 0.0
    transient = 0.0
    if block.size > 0:
        mono = np.mean(block, axis=1) if block.ndim > 1 else block.ravel()
        high_low = compute_high_low_ratio(mono, sample_rate)
        centroid = compute_spectral_centroid(mono, sample_rate)
        transient = compute_transient_intensity(mono, sample_rate)
    return rms, high_low, centroid, transient


def rms_to_distance(
    rms: float,
    threshold_low: float = 0.008,
    threshold_high: float = 0.15,
    high_low_ratio: float = 0.5,
    spectral_centroid_hz: float = 0.0,
    transient_intensity: float = 0.0,
    near_strict: float = 1.0,
    far_strict: float = 1.0,
) -> str:
    """
    Yakınlık etiketi: yüksek RMS = yakın, düşük RMS = uzak.
    near_strict>1 = daha az "yakın", far_strict>1 = daha fazla "uzak".
    """
    if rms < threshold_low * 0.5:
        return "sessiz"
    if rms < threshold_low:
        return "çok uzak"
    # far_strict: uzak bandı genişliği (6 * far_strict)
    far_limit = threshold_low * 6 * max(0.5, far_strict)
    # near_strict: yakın için gereken RMS daha yüksek (çoğu ses orta kalır)
    near_orta = threshold_high * 0.5 * max(0.3, near_strict)
    near_yakin = threshold_high * 0.9 * max(0.3, near_strict)
    if rms < far_limit:
        raw = "uzak"
    elif rms < near_orta:
        raw = "orta"
    elif rms < near_yakin:
        raw = "yakın"
    else:
        raw = "çok yakın"
    if raw in ("orta", "uzak") and transient_intensity > 1.8:
        if raw == "uzak":
            raw = "orta"
        elif raw == "orta":
            raw = "yakın"
    return raw


def _stereo_front_probability(block: np.ndarray, left: np.ndarray, right: np.ndarray) -> float:
    """
    Stereo'da ön/arka olasılığı: TEK KRİTER YOK, OYLAMA.
    HF/LF, spectral centroid, IPD, RMS decay, transient yoğunluğu birleştirilir.
    Elektronik ses: aynı ses tutarlı spektrum verir; makine avantajlı.
    Dönüş: 0 = arkaya yakın, 1 = öne yakın.
    """
    mono = np.mean(block, axis=1) if block.ndim > 1 else block.ravel()
    if len(mono) < 2:
        return 0.5
    votes: List[float] = []
    weights: List[float] = []
    # 1) High/Low: tiz baskın -> ön
    high_low = compute_high_low_ratio(mono, SAMPLE_RATE)
    v_hl = min(1.0, (high_low - 0.3) / 2.0) if high_low > 0.3 else 0.0
    votes.append(max(0.0, min(1.0, 0.5 + (v_hl - 0.5) * 0.6)))
    weights.append(1.2)
    # 2) Spectral centroid: yüksek -> ön
    centroid = compute_spectral_centroid(mono, SAMPLE_RATE)
    v_c = (centroid - 1000) / 6000 if centroid > 1000 else 0.0
    votes.append(max(0.0, min(1.0, 0.5 + v_c * 0.4)))
    weights.append(1.0)
    # 3) IPD: aynı faz (1) genelde merkez/ön; ters faz arkaya kayabilir
    ipd = compute_interaural_phase_difference(left, right, SAMPLE_RATE)
    v_ipd = (ipd + 1.0) / 2.0
    votes.append(max(0.0, min(1.0, v_ipd)))
    weights.append(0.8)
    # 4) RMS decay: hızlı düşüş (düşük oran) -> önden; uzun kuyruk -> arkadan
    decay = compute_rms_decay(mono)
    v_decay = 1.0 - min(1.0, (decay - 0.3) / 1.2)
    votes.append(max(0.0, min(1.0, 0.5 + v_decay * 0.5)))
    weights.append(1.0)
    # 5) Transient: keskin atak -> doğrudan/ön
    trans = compute_transient_intensity(mono, SAMPLE_RATE)
    v_trans = min(1.0, trans / 2.5)
    votes.append(max(0.0, min(1.0, 0.5 + v_trans * 0.5)))
    weights.append(1.0)
    total_w = sum(weights) + 1e-12
    p = sum(v * w for v, w in zip(votes, weights)) / total_w
    return float(max(0.0, min(1.0, p)))


def estimate_direction(
    block: np.ndarray,
    threshold_rms: float = 0.008,
    swap_left_right: bool = False,
    stereo_angle_spread_deg: float = 30.0,
    near_strict_override: Optional[float] = None,
) -> DirectionResult:
    """
    Tek blok için yön ve mesafe tahmini.
    Kanal sayısına göre: 2 = STEREO (tahmini), >=6 = SURROUND (>=8 ise yüksek güven).
    """
    from config import STEREO_ANGLE_SPREAD_DEG

    rms = compute_rms(block)
    is_silent = rms < threshold_rms
    channels = int(block.shape[1]) if block.ndim > 1 and block.shape[1] else 1

    channel_mode = MODE_SURROUND if channels >= 6 else MODE_STEREO
    direction_confidence = CONFIDENCE_HIGH if channels >= 8 else CONFIDENCE_ESTIMATED
    angle_spread_deg = 0.0 if channels >= 6 else (stereo_angle_spread_deg or STEREO_ANGLE_SPREAD_DEG)
    front_probability = 0.5
    balance = 0.0

    if channels >= 6:
        angle = _angle_from_7_1(block) if not is_silent else 0.0
    else:
        if block.shape[1] >= 2:
            if swap_left_right:
                left = block[:, 1]
                right = block[:, 0]
            else:
                left = block[:, 0]
                right = block[:, 1]
            balance = compute_stereo_balance(left, right)
            if is_silent:
                balance = 0.0
            angle = balance_to_angle_deg(balance)
            if is_silent:
                angle = 0.0
            front_probability = _stereo_front_probability(block, left, right)
        else:
            angle = 0.0
        _d_dir("direction_estimator.estimate_direction", "stereo", {"swap": swap_left_right, "balance": round(balance, 4), "angle_deg": round(angle, 2)})

    rms, high_low, centroid, transient = _distance_metrics(block, rms)
    distance = rms_to_distance(
        rms,
        threshold_low=threshold_rms * 0.5,
        threshold_high=threshold_rms * max(20, DISTANCE_RMS_MULT),
        high_low_ratio=high_low,
        spectral_centroid_hz=centroid,
        transient_intensity=transient,
        near_strict=near_strict_override if near_strict_override is not None else DISTANCE_NEAR_STRICT,
        far_strict=DISTANCE_FAR_STRICT,
    )
    if channels < 8 and not is_silent and abs(balance) < 0.35:
        distance = "yakın"
    elevation = _estimate_elevation(block, is_silent, channels)

    return DirectionResult(
        angle_deg=angle,
        balance=balance,
        distance=distance,
        rms=rms,
        is_silent=is_silent,
        elevation=elevation,
        channel_mode=channel_mode,
        direction_confidence=direction_confidence,
        angle_spread_deg=angle_spread_deg,
        front_probability=front_probability,
    )
