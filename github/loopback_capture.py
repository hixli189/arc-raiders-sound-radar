"""
Kulaklığa / hoparlöre giden sesi (WASAPI loopback) doğrudan yakalar.
Mikrofon değil: Windows çıkış cihazının çaldığı sesi okur.
"""
from __future__ import annotations

import json
import threading
import time
from typing import Callable, List, Optional, Tuple

import numpy as np

# #region agent log (proje klasöründe, .gitignore'da)
import os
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

from config import CHANNELS, CHANNELS_7_1, SAMPLE_RATE, BLOCK_SAMPLES, USE_7_1_WHEN_AVAILABLE

_LOOPBACK_AVAILABLE = False
_pyaudio = None

try:
    import pyaudiowpatch as _pyaudio
    _LOOPBACK_AVAILABLE = True
except ImportError:
    pass


def is_loopback_available() -> bool:
    return _LOOPBACK_AVAILABLE and _pyaudio is not None


def _device_name_keywords(name: str) -> list:
    """Cihaz adından eşleştirme için anahtar kelimeler (PUSAT, GAMING, HEADSET vb.)."""
    if not name:
        return []
    # Hoparlör PUSAT GAMING HEADSET -> ["PUSAT", "GAMING", "HEADSET"]
    skip = {"hoparlör", "speakers", "headphones", "çıkış", "output", "(", ")", "-"}
    words = []
    for w in name.replace(",", " ").replace("(", " ").split():
        w = w.strip().upper()
        if len(w) > 1 and w.lower() not in skip:
            words.append(w)
    return words


def _get_default_loopback_device(p):
    """Varsayılan çıkış (örn. PUSAT GAMING HEADSET) loopback cihazını bulur."""
    try:
        wasapi_info = p.get_host_api_info_by_type(_pyaudio.paWASAPI)
    except OSError:
        return None
    default_speakers = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
    default_name = (default_speakers.get("name") or "").strip()
    if default_speakers.get("isLoopbackDevice"):
        return default_speakers
    keywords = _device_name_keywords(default_name)
    for loopback in p.get_loopback_device_info_generator():
        lb_name = (loopback.get("name") or "").upper()
        if default_name and default_name.upper() in lb_name:
            return loopback
        if lb_name and default_name and default_name.upper() in lb_name:
            return loopback
        for kw in keywords:
            if kw in lb_name:
                return loopback
    return None


def list_loopback_devices() -> List[Tuple[int, str]]:
    """Loopback cihazlarını tekilleştirilmiş listeler. Varsayılan çıkış en başta, kısa isimler."""
    if not _LOOPBACK_AVAILABLE:
        return []
    result: List[Tuple[int, str]] = []
    seen: set[int] = set()
    try:
        with _pyaudio.PyAudio() as p:
            default_loopback = _get_default_loopback_device(p)
            loopbacks = list(p.get_loopback_device_info_generator())

            try:
                wasapi_info = p.get_host_api_info_by_type(_pyaudio.paWASAPI)
                default_out_idx = wasapi_info.get("defaultOutputDevice")
            except (OSError, KeyError, TypeError):
                default_out_idx = None

            # Önce varsayılan çıkış (tek giriş)
            if default_loopback is not None:
                idx = default_loopback.get("index", -1)
                name = (default_loopback.get("name") or "?").strip()
                if idx >= 0 and idx not in seen:
                    seen.add(idx)
                    result.append((idx, f"Varsayılan - {name}"))
            elif default_out_idx is not None and default_out_idx not in seen:
                try:
                    dev = p.get_device_info_by_index(default_out_idx)
                    name = (dev.get("name") or "Varsayılan").strip()
                    seen.add(default_out_idx)
                    result.append((default_out_idx, f"Varsayılan - {name}"))
                except Exception:
                    pass

            # Diğer loopback'ler (tekrarsız, kısa isim)
            for lb in loopbacks:
                idx = lb.get("index", -1)
                name = (lb.get("name") or "?").strip()
                if idx < 0 or idx in seen:
                    continue
                seen.add(idx)
                result.append((idx, name))
    except Exception:
        pass
    return result


def get_default_output_device_index() -> Optional[int]:
    """
    WASAPI varsayılan çıkış cihazının indeksini döndürür.
    PUSAT gibi sürücülerde loopback endpoint ses vermeyebilir;
    bu indeksle çıkış cihazını doğrudan açmak ses almayı sağlayabilir.
    """
    # #region agent log
    if not _LOOPBACK_AVAILABLE:
        _d("loopback_capture.get_default_output_device_index", "loopback not available", {}, "H1")
        return None
    try:
        with _pyaudio.PyAudio() as p:
            wasapi_info = p.get_host_api_info_by_type(_pyaudio.paWASAPI)
            out = wasapi_info.get("defaultOutputDevice")
            _d("loopback_capture.get_default_output_device_index", "result", {"defaultOutputDevice": out}, "H1")
            return out
    except Exception as e:
        _d("loopback_capture.get_default_output_device_index", "exception", {"error": str(e)}, "H1")
    # #endregion
    return None


def run_loopback_loop(
    device_index: int,
    on_block: Callable[[np.ndarray], None],
    stop_event: Optional[threading.Event] = None,
    default_output_index: Optional[int] = None,
) -> None:
    """
    Kulaklığa giden sesi yakalar; on_block(stereo_block) float32 (N, 2) 48kHz ile çağrılır.
    default_output_index verilirse stream bu çıkış cihazı indeksiyle açılır (PUSAT vb. uyumluluk).
    """
    if not _LOOPBACK_AVAILABLE or on_block is None:
        return
    stop = stop_event or threading.Event()
    chunk_queue = []
    chunk_lock = threading.Lock()
    target_sr = SAMPLE_RATE
    target_len = BLOCK_SAMPLES

    # PUSAT gibi sürücülerde loopback endpoint sessiz kalabiliyor; varsayılan çıkışı açmayı dene
    open_index = default_output_index if default_output_index is not None else device_index

    # #region agent log
    with _pyaudio.PyAudio() as p:
        dev = p.get_device_info_by_index(open_index)
        dev_name = dev.get("name", "?")
        dev_sr = int(dev.get("defaultSampleRate", 48000))
        ch_in = dev.get("maxInputChannels", 2)
    _d("loopback_capture.run_loopback_loop", "params", {"device_index": device_index, "default_output_index": default_output_index, "open_index": open_index, "dev_name": str(dev_name), "dev_sr": dev_sr, "ch_in": ch_in}, "H2")
    # #endregion

    with _pyaudio.PyAudio() as p:
        dev = p.get_device_info_by_index(open_index)
        dev_sr = int(dev.get("defaultSampleRate", 48000))
        ch_in = dev.get("maxInputChannels", 2)
        # Çıkış cihazı (PUSAT) maxInputChannels=0 bildirirse stream "[Errno -9998] Invalid number of channels" verir; loopback cihazına dön
        if default_output_index is not None and open_index == default_output_index and (ch_in is None or int(ch_in) < 1):
            open_index = device_index
            dev = p.get_device_info_by_index(open_index)
            dev_sr = int(dev.get("defaultSampleRate", 48000))
            ch_in = dev.get("maxInputChannels", 2)
            # #region agent log
            _d("loopback_capture.run_loopback_loop", "fallback_loopback", {"open_index": open_index, "ch_in": ch_in}, "H5")
            # #endregion
        if ch_in is None or ch_in < 1:
            ch_in = 2
        # 7.1 kulaklık: 8 kanal varsa kullan (yön için ön/arka/sol/sağ)
        if USE_7_1_WHEN_AVAILABLE and int(ch_in) >= CHANNELS_7_1:
            ch = CHANNELS_7_1
        else:
            ch = min(CHANNELS, max(1, int(ch_in)))
        chunk_size = 1024

        # #region agent log
        _d("loopback_capture.run_loopback_loop", "ch", {"ch": ch, "open_index": open_index}, "H4")
        # #endregion

        # WASAPI loopback çoğu sürücüde paFloat32 desteklemez; resmi örnek paInt16 kullanır
        use_int16 = True

        callback_count = [0]
        def callback(in_data, frame_count, time_info, status):
            # #region agent log
            callback_count[0] += 1
            n = callback_count[0]
            if n <= 10 or n % 500 == 0:
                try:
                    rms = 0.0
                    if in_data:
                        arr = np.frombuffer(in_data, dtype=np.int16)
                        rms = float(np.sqrt(np.mean(arr.astype(np.float64) ** 2)) / 32768.0)
                    _d("loopback_capture.callback", "data", {"call": n, "frames": frame_count, "rms": round(rms, 6), "status": str(status) if status else None}, "H3")
                except Exception:
                    pass
            # #endregion
            if status:
                print("Loopback status:", status)
            try:
                if use_int16:
                    arr = np.frombuffer(in_data, dtype=np.int16)
                    arr = arr.astype(np.float32) / 32768.0
                else:
                    arr = np.frombuffer(in_data, dtype=np.float32)
                if ch == 1:
                    arr = np.column_stack([arr, arr])
                else:
                    arr = arr.reshape(-1, ch).copy()
                with chunk_lock:
                    chunk_queue.append(arr)
            except Exception as e:
                print("Loopback callback error:", e)
            return (in_data, _pyaudio.paContinue)

        try:
            stream = p.open(
                format=_pyaudio.paInt16 if use_int16 else _pyaudio.paFloat32,
                channels=ch,
                rate=dev_sr,
                frames_per_buffer=chunk_size,
                input=True,
                input_device_index=open_index,
                stream_callback=callback,
            )
            stream.start_stream()
            # #region agent log
            _d("loopback_capture.run_loopback_loop", "stream_started", {"open_index": open_index}, "H5")
            # #endregion
        except Exception as open_err:
            # #region agent log
            _d("loopback_capture.run_loopback_loop", "open_failed", {"error": str(open_err)}, "H5")
            # #endregion
            raise

        try:
            from scipy import signal
        except ImportError:
            signal = None

        buf = np.zeros((0, ch), dtype=np.float32)
        need_raw = int(round(target_len * dev_sr / target_sr))
        block_count = [0]

        while not stop.is_set():
            time.sleep(0.02)
            with chunk_lock:
                parts = list(chunk_queue)
                chunk_queue.clear()
            for part in parts:
                buf = np.vstack([buf, part]) if len(buf) > 0 else part
            while len(buf) >= need_raw:
                raw = buf[:need_raw]
                buf = buf[need_raw:]
                if dev_sr != target_sr and signal is not None:
                    block = np.column_stack([
                        signal.resample(raw[:, c], target_len) for c in range(ch)
                    ]).astype(np.float32)
                else:
                    block = raw[:target_len].astype(np.float32) if len(raw) >= target_len else raw.astype(np.float32)
                if block.shape[0] == target_len:
                    try:
                        # #region agent log
                        block_count[0] += 1
                        if block_count[0] <= 5 or block_count[0] % 100 == 0:
                            rms = float(np.sqrt(np.mean(block.astype(np.float64) ** 2)))
                            _d("loopback_capture.run_loopback_loop", "on_block", {"n": block_count[0], "rms": round(rms, 6)}, "H3")
                        # #endregion
                        on_block(block)
                    except Exception as e:
                        print("on_block error:", e)

        try:
            stream.stop_stream()
            stream.close()
        except Exception:
            pass
