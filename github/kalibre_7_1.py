"""
7.1 Surround kalibrasyon testi (fixmyspeakers.com düzeni).
Her kanalda sırayla ton çalar: FL→FR→FC→LFE→BL→BR→SL→SR.
Radar'da beklenen: Ön-Sol, Ön-Sağ, Ön, -, Arka-Sol, Arka-Sağ, Sol, Sağ
"""
import math
import struct
import wave

SAMPLE_RATE = 48000
DURATION_PER_CH = 2
FREQ = 440
CHANNELS = 8

def main():
    out_path = "kalibre_7_1_test.wav"
    n_frames_total = int(SAMPLE_RATE * DURATION_PER_CH * CHANNELS)
    
    with wave.open(out_path, "w") as w:
        w.setnchannels(CHANNELS)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        frames_per_ch = int(SAMPLE_RATE * DURATION_PER_CH)
        for block in range(CHANNELS):
            for i in range(frames_per_ch):
                t = i / SAMPLE_RATE
                sample = math.sin(2 * math.pi * FREQ * t) * 0.5
                v = int(sample * 32767)
                v = max(-32768, min(32767, v))
                frame = []
                for ch in range(CHANNELS):
                    frame.append(struct.pack("<h", v if ch == block else 0))
                w.writeframes(b"".join(frame))
    
    print(f"Kaydedildi: {out_path}")
    print("Çal: start kalibre_7_1_test.wav")
    print("Sira (2 sn kanal): FL FR FC LFE BL BR SL SR")
    print("Radar: Ön-Sol, Ön-Sağ, Ön, -, Arka-Sol, Arka-Sağ, Sol, Sağ")

if __name__ == "__main__":
    main()
