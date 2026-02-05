"""
Ses türü sınıflandırma: ayak sesi, robot, kapı, cam kırılma.
Frekans bantları ve kısa süreli enerji ile hızlı tahmin (ML yok, düşük gecikme).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np

from audio_capture import compute_band_energy, compute_rms
from config import (
    BAND_HIGH,
    BAND_LOW,
    BAND_MID,
    BAND_VERY_HIGH,
    BAND_WEAPON_HIGH,
    BAND_WEAPON_LOW,
    BAND_WEAPON_MID,
    BAND_ROBOT_BEEP,
    BAND_ROBOT_HUM,
    BAND_ROBOT_MECH,
    SAMPLE_RATE,
    THRESHOLD_PEAK,
    THRESHOLD_RMS,
)


class SoundType(str, Enum):
    """Düşman/oyun sesleri: yürüme, koşma, silah tipleri, robot tipleri vb."""
    SESSIZ = "sessiz"
    AYAK = "yürüme"
    KOSMA = "koşma"
    ROBOT = "robot"
    ROBOT_ARAMA = "robot (arama)"
    ROBOT_SAVAS = "robot (savaş)"
    ROBOT_IDLE = "robot (bekleme)"
    KAPI = "kapı"
    CAM = "cam kırılma"
    SILAH = "silah"
    SILAH_POMBALI = "pompalı"
    SILAH_TUFENK = "tüfek"
    SILAH_TABANCA = "tabanca / keskin"
    PATLAMA = "patlama"
    MERMI = "mermi"
    SIRT_ENVANTER = "sırt / envanter"
    ORTAM = "ortam"
    DIGER = "diğer"


@dataclass
class ClassificationResult:
    sound_type: SoundType
    confidence: float  # 0..1
    band_low: float
    band_mid: float
    band_high: float
    band_very_high: float


def classify_block(stereo_block: np.ndarray) -> ClassificationResult:
    """
    Arc Raiders sesleri: silah tipleri (pompalı/tüfek/tabanca), robot tipleri (arama/savaş/bekleme),
    yürüme, koşma, patlama, mermi, kapı, cam. Frekans bantlarına göre tahmin.
    """
    mono = np.mean(stereo_block, axis=1)
    rms = compute_rms(stereo_block)

    band_low = compute_band_energy(mono, SAMPLE_RATE, BAND_LOW)
    band_mid = compute_band_energy(mono, SAMPLE_RATE, BAND_MID)
    band_high = compute_band_energy(mono, SAMPLE_RATE, BAND_HIGH)
    band_very_high = compute_band_energy(mono, SAMPLE_RATE, BAND_VERY_HIGH)
    w_low = compute_band_energy(mono, SAMPLE_RATE, BAND_WEAPON_LOW)
    w_mid = compute_band_energy(mono, SAMPLE_RATE, BAND_WEAPON_MID)
    w_high = compute_band_energy(mono, SAMPLE_RATE, BAND_WEAPON_HIGH)
    r_hum = compute_band_energy(mono, SAMPLE_RATE, BAND_ROBOT_HUM)
    r_mech = compute_band_energy(mono, SAMPLE_RATE, BAND_ROBOT_MECH)
    r_beep = compute_band_energy(mono, SAMPLE_RATE, BAND_ROBOT_BEEP)

    total = band_low + band_mid + band_high + band_very_high + 1e-12
    pl, pm, ph, pvh = band_low / total, band_mid / total, band_high / total, band_very_high / total
    w_total = w_low + w_mid + w_high + 1e-12
    pw_low, pw_mid, pw_high = w_low / w_total, w_mid / w_total, w_high / w_total
    r_total = r_hum + r_mech + r_beep + 1e-12
    pr_hum, pr_mech, pr_beep = r_hum / r_total, r_mech / r_total, r_beep / r_total

    if rms < THRESHOLD_RMS:
        return ClassificationResult(SoundType.SESSIZ, 0.0, band_low, band_mid, band_high, band_very_high)

    # --- Silah / patlama (yüksek ani enerji) ---
    if rms >= THRESHOLD_PEAK:
        # Patlama: çok bas ağırlıklı
        if pl > 0.45 and (pl + pm) > 0.65:
            return ClassificationResult(SoundType.PATLAMA, min(1.0, (pl + pm) * 1.0), band_low, band_mid, band_high, band_very_high)
        # Silah alt tipleri: pompalı (bas), tüfek (orta), tabanca/keskin (tiz)
        if (ph + pvh) > 0.35 or (pw_mid + pw_high) > 0.5:
            if pw_low > 0.5 and pl > 0.35:
                return ClassificationResult(SoundType.SILAH_POMBALI, min(1.0, (pw_low + pl) * 0.9), band_low, band_mid, band_high, band_very_high)
            if pw_mid > pw_high and pw_mid > 0.35:
                return ClassificationResult(SoundType.SILAH_TUFENK, min(1.0, (pw_mid + pm) * 0.9), band_low, band_mid, band_high, band_very_high)
            if pw_high > 0.35 or (ph + pvh) > 0.45:
                return ClassificationResult(SoundType.SILAH_TABANCA, min(1.0, (pw_high + ph + pvh) * 0.8), band_low, band_mid, band_high, band_very_high)
            return ClassificationResult(SoundType.SILAH, min(1.0, (ph + pvh + pm) * 0.8), band_low, band_mid, band_high, band_very_high)
        # Cam kırılma
        if pvh > 0.2 or ph > 0.4:
            return ClassificationResult(SoundType.CAM, min(1.0, (pvh + ph) * 1.2), band_low, band_mid, band_high, band_very_high)
        # Kapı
        if pl > 0.5:
            return ClassificationResult(SoundType.KAPI, min(1.0, pl * 1.5), band_low, band_mid, band_high, band_very_high)

    # --- Mermi / projektil (tiz, kısa) ---
    if (ph + pvh) > 0.5 and pm < 0.35 and rms > THRESHOLD_RMS * 2:
        return ClassificationResult(SoundType.MERMI, min(1.0, (ph + pvh) * 0.9), band_low, band_mid, band_high, band_very_high)

    # --- Robot tipleri (mekanik/vızıltı/bip) ---
    robot_energy = r_hum + r_mech + r_beep
    if robot_energy > (band_low + band_mid) * 0.3 and (pm + ph) > 0.25:
        if pr_beep > 0.4 and rms < THRESHOLD_PEAK:
            return ClassificationResult(SoundType.ROBOT_ARAMA, min(1.0, (pr_beep + ph) * 0.9), band_low, band_mid, band_high, band_very_high)
        if pr_mech > 0.4 and rms > THRESHOLD_RMS * 3:
            return ClassificationResult(SoundType.ROBOT_SAVAS, min(1.0, (pr_mech + pm) * 0.9), band_low, band_mid, band_high, band_very_high)
        if pr_hum > 0.4:
            return ClassificationResult(SoundType.ROBOT_IDLE, min(1.0, (pr_hum + pl) * 0.9), band_low, band_mid, band_high, band_very_high)
        return ClassificationResult(SoundType.ROBOT, min(1.0, (pm + ph) * 0.9), band_low, band_mid, band_high, band_very_high)

    # --- Sırt / envanter ---
    if pl + pm > 0.6 and ph + pvh < 0.3 and rms < THRESHOLD_PEAK:
        return ClassificationResult(SoundType.SIRT_ENVANTER, min(1.0, (pl + pm) * 0.8), band_low, band_mid, band_high, band_very_high)

    # --- Ortam ---
    if rms < THRESHOLD_PEAK * 0.7 and max(pl, pm, ph, pvh) < 0.45:
        return ClassificationResult(SoundType.ORTAM, 0.4, band_low, band_mid, band_high, band_very_high)

    # --- Yürüme / koşma ---
    if pl > 0.48 and pm < 0.3 and ph < 0.22:
        return ClassificationResult(SoundType.AYAK, min(1.0, pl * 1.3), band_low, band_mid, band_high, band_very_high)
    if pl > 0.32 and (pl + pm) > 0.55 and pm > 0.18 and ph < 0.4:
        return ClassificationResult(SoundType.KOSMA, min(1.0, (pl + pm) * 0.9), band_low, band_mid, band_high, band_very_high)

    # --- Robot genel (orta-yüksek metalik) ---
    if (pm > 0.3 or ph > 0.25) and (pm + ph) > (pl + pvh):
        return ClassificationResult(SoundType.ROBOT, min(1.0, (pm + ph) * 0.9), band_low, band_mid, band_high, band_very_high)

    if pl > 0.5:
        return ClassificationResult(SoundType.KAPI, min(1.0, pl * 1.2), band_low, band_mid, band_high, band_very_high)
    if ph + pvh > 0.35:
        return ClassificationResult(SoundType.CAM, min(1.0, (ph + pvh) * 1.1), band_low, band_mid, band_high, band_very_high)

    return ClassificationResult(SoundType.DIGER, 0.5, band_low, band_mid, band_high, band_very_high)
