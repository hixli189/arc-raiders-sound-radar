"""
Gerçek zamanlı stereo ses yakalama.
Oyun sesini dinlemek için varsayılan giriş cihazı veya "Stereo Mix" kullanın.
"""
from __future__ import annotations

import threading
from typing import Callable, Optional

import numpy as np
import sounddevice as sd

from config import CHANNELS, SAMPLE_RATE, BLOCK_SAMPLES


def list_devices() -> list[tuple[int, str]]:
    """Stereo (2 kanal) destekleyen cihazları listeler."""
    devices = sd.query_devices()
    return [(i, str(d.get("name", "?"))) for i, d in enumerate(devices) if d.get("max_input_channels", 0) >= 2]


def list_all_input_devices() -> list[tuple[int, str]]:
    """Tüm giriş cihazlarını listeler (en az 1 kanal)."""
    devices = sd.query_devices()
    return [(i, str(d.get("name", "?"))) for i, d in enumerate(devices) if d.get("max_input_channels", 0) >= 1]


# Oyun / sistem sesi = hoparlör çıkışını giriş olarak dinleyen cihazlar (mikrofon değil)
SYSTEM_SOUND_KEYWORDS = (
    "stereo mix", "wave out", "what u hear", "loopback", "cable", "vb-audio",
    "sanal kablo", "çıkış", "output mix", "waveout mix", "speakers (loopback)",
    "wave out mix", "ses kaydı", "monitor of",
)


def _is_system_sound_device(name: str) -> bool:
    """İsim oyun/sistem sesi cihazı mı (mikrofon değil)."""
    lower = name.lower()
    if any(k in lower for k in SYSTEM_SOUND_KEYWORDS):
        return True
    return False


def get_input_device_display_name(name: str) -> str:
    """Tüm PC sesi cihazlarını listede 'Tüm PC sesi' diye etiketler (Stereo Mix vb.)."""
    if _is_system_sound_device(name):
        return f"Tüm PC sesi (Stereo Mix) - {name}"
    return name


def list_system_sound_devices() -> list[tuple[int, str]]:
    """Sadece oyun/sistem sesi cihazlarını listeler (Stereo Mix, sanal kablo vb.). Mikrofon dahil değil."""
    all_devs = list_all_input_devices()
    return [(i, name) for i, name in all_devs if _is_system_sound_device(name)]


def prefer_system_sound_device(devices: list[tuple[int, str]]) -> Optional[int]:
    """Stereo Mix / sanal kablo / loopback varsa onun indeksini döner."""
    for idx, name in devices:
        if _is_system_sound_device(name):
            return idx
    return None


def _get_input_channels(device: Optional[int]) -> int:
    """Cihazın giriş kanal sayısı (1 veya 2)."""
    if device is None:
        idx = sd.default.device[0] if hasattr(sd.default, "device") else 0
        dev = sd.query_devices(idx)
    else:
        dev = sd.query_devices(device)
    return min(CHANNELS, max(1, dev.get("max_input_channels", 1)))


def open_stream(
    device: Optional[int] = None,
    channels: Optional[int] = None,
    callback: Optional[Callable[[np.ndarray], None]] = None,
) -> sd.InputStream:
    """Giriş stream'i açar (1 veya 2 kanal). callback her zaman (N, 2) float32 alır."""
    ch = channels if channels is not None else _get_input_channels(device)
    stream = sd.InputStream(
        device=device,
        channels=ch,
        samplerate=SAMPLE_RATE,
        blocksize=BLOCK_SAMPLES,
        dtype=np.float32,
        callback=callback,
    )
    return stream


def compute_stereo_balance(left: np.ndarray, right: np.ndarray) -> float:
    """
    Stereo denge: -1 = tam sol, 0 = orta, +1 = tam sağ.
    Ses hangi kanalda daha güçlüyse o yönü verir.
    """
    rms_l = np.sqrt(np.mean(left.astype(np.float64) ** 2)) + 1e-12
    rms_r = np.sqrt(np.mean(right.astype(np.float64) ** 2)) + 1e-12
    total = rms_l + rms_r
    if total < 1e-10:
        return 0.0
    return (rms_r - rms_l) / total


def compute_rms(stereo_block: np.ndarray) -> float:
    """Tüm kanalların ortak RMS seviyesi (yakınlık için)."""
    return float(np.sqrt(np.mean(stereo_block.astype(np.float64) ** 2)))


def compute_band_energy(samples: np.ndarray, sample_rate: int, band: tuple[int, int]) -> float:
    """Belirli frekans bandındaki enerji (Hz cinsinden band)."""
    n = len(samples)
    if n < 2:
        return 0.0
    windowed = samples * np.hanning(n)
    spectrum = np.abs(np.fft.rfft(windowed))
    freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
    low, high = band
    mask = (freqs >= low) & (freqs <= high)
    return float(np.sqrt(np.mean(spectrum[mask] ** 2)) + 1e-12)


def compute_spectral_centroid(samples: np.ndarray, sample_rate: int) -> float:
    """Spektral ağırlık merkezi (Hz). Tiz seslerde yüksek; ön/arka tahmininde kullanılır."""
    n = len(samples)
    if n < 2:
        return 0.0
    windowed = samples * np.hanning(n)
    spectrum = np.abs(np.fft.rfft(windowed)) ** 2
    freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
    total = np.sum(spectrum) + 1e-12
    return float(np.sum(freqs * spectrum) / total)


def compute_high_low_ratio(samples: np.ndarray, sample_rate: int) -> float:
    """Yüksek frekans (2–8 kHz) / düşük frekans (50–500 Hz) enerji oranı."""
    high = compute_band_energy(samples, sample_rate, (2000, 8000))
    low = compute_band_energy(samples, sample_rate, (50, 500))
    if low < 1e-12:
        return 10.0
    return float(high / low)


def compute_interaural_phase_difference(
    left: np.ndarray, right: np.ndarray, sample_rate: int, band: tuple[int, int] = (300, 2000)
) -> float:
    """
    İki kanal arasında seçilen bantta ortalama faz farkı (IPD).
    Elektronik stereo'da ön/arka ve genişlik ipucu verir.
    Dönüş: -1 (ters faz) .. +1 (aynı faz); 0 = belirsiz.
    """
    n = min(len(left), len(right))
    if n < 8:
        return 0.0
    windowed_l = left[:n] * np.hanning(n)
    windowed_r = right[:n] * np.hanning(n)
    fft_l = np.fft.rfft(windowed_l)
    fft_r = np.fft.rfft(windowed_r)
    freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
    low, high = band
    mask = (freqs >= low) & (freqs <= high)
    phase_l = np.angle(fft_l[mask])
    phase_r = np.angle(fft_r[mask])
    mag_l = np.abs(fft_l[mask]) + 1e-12
    mag_r = np.abs(fft_r[mask]) + 1e-12
    # Ağırlıklı ortalama faz farkı; cos(phase_l - phase_r) = in-phase 1, opposite -1
    cos_diff = np.cos(phase_l - phase_r)
    weight = mag_l * mag_r
    total = np.sum(weight) + 1e-12
    return float(np.sum(cos_diff * weight) / total)


def compute_rms_decay(samples: np.ndarray) -> float:
    """
    Blok içi RMS düşüşü: ikinci yarı / ilk yarı RMS oranı.
    Düşük oran = hızlı decay (doğrudan/ön); yüksek = uzun kuyruk (reverb/arka).
    Dönüş: 0..2 civarı; 1 = dengeli.
    """
    n = len(samples)
    if n < 4:
        return 1.0
    half = n // 2
    rms_first = np.sqrt(np.mean(samples[:half].astype(np.float64) ** 2)) + 1e-12
    rms_second = np.sqrt(np.mean(samples[half:].astype(np.float64) ** 2)) + 1e-12
    return float(rms_second / rms_first)


def compute_transient_intensity(samples: np.ndarray, sample_rate: int, attack_ms: float = 8.0) -> float:
    """
    Atak (transient) yoğunluğu: ilk birkaç ms enerji / blok ortalaması.
    Yüksek = keskin başlangıç (tıklama, vurma); elektronik seslerde tutarlı.
    """
    n = len(samples)
    if n < 2:
        return 0.0
    attack_samples = min(n, max(2, int(sample_rate * attack_ms / 1000)))
    attack_energy = np.sqrt(np.mean(samples[:attack_samples].astype(np.float64) ** 2)) + 1e-12
    full_rms = np.sqrt(np.mean(samples.astype(np.float64) ** 2)) + 1e-12
    ratio = attack_energy / full_rms
    return float(min(5.0, ratio))


def run_capture_loop(
    device: Optional[int] = None,
    on_block: Optional[Callable[[np.ndarray], None]] = None,
    stop_event: Optional[threading.Event] = None,
) -> None:
    """
    Ses yakalama döngüsü. on_block(stereo_block) her blokta çağrılır.
    Blok her zaman (BLOCK_SAMPLES, 2) float32 (mono cihazda kanal kopyalanır).
    stop_event.set() ile döngü durur.
    """
    if on_block is None:
        return
    stop = stop_event or threading.Event()
    channels = _get_input_channels(device)

    def callback(indata: np.ndarray, frames: int, time_info, status) -> None:
        if status:
            print("Audio status:", status)
        try:
            block = indata.copy()
            if block.ndim == 1 or block.shape[1] == 1:
                mono = block.ravel()
                block = np.column_stack([mono, mono])
            on_block(block)
        except Exception as e:
            print("Block callback error:", e)

    with open_stream(device=device, channels=channels, callback=callback) as stream:
        stream.start()
        try:
            while stream.active and not stop.is_set():
                sd.sleep(50)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
