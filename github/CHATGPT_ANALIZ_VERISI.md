# Arc Raiders Ses Radar – ChatGPT Analiz / Öneri İçin Veri

Bu belge, **Arc Raiders Ses Radar** uygulamasının ChatGPT’ye taratılıp analiz ve öneri alınması için hazırlanmış özet veridir. Uygulamanın amacı, yapısı, akışı ve sınırları kısaca anlatılıyor; öneri isteyeceğiniz alanlar en sonda listeleniyor.

---

## 1. Uygulama Özeti

- **Ne yapar:** Oyun sesini (Windows ses çıkışı veya Stereo Mix / loopback) dinleyerek **ses türünü** (ayak, silah, robot, kapı, cam, patlama vb.) tahmin eder ve **konumu** (yön + mesafe) 360° radar üzerinde gösterir.
- **Hedef oyun:** Arc Raiders (isteğe bağlı ses tipleri buna göre ayarlanmış).
- **Anti-cheat:** Oyun sürecine veya belleğine erişmez; sadece ses girişinden dinler (WASAPI loopback veya sounddevice ile mikrofon/Stereo Mix).

---

## 2. Teknoloji ve Bağımlılıklar

- **Python 3**, **Tkinter** (UI)
- **sounddevice** – genel ses girişi (mikrofon, Stereo Mix)
- **pyaudiowpatch** – WASAPI loopback (kulaklığa/hoparlöre giden sesi doğrudan yakalama)
- **numpy**, **scipy** – ses işleme (RMS, frekans bantları, FFT)

`requirements.txt`: sounddevice>=0.4.6, numpy>=1.24.0, scipy>=1.10.0, pyaudiowpatch>=0.2.12.0

---

## 3. Proje Yapısı (Dosya Özeti)

| Dosya | Görev |
|-------|--------|
| **app.py** | Ana uygulama: Tkinter penceresi, cihaz seçimi, radar çizimi, ses blokları için `_on_audio_block` (yön + sınıflandırma → olay listesi), 10 sn kayıt, seviye çubuğu. |
| **config.py** | Tüm sabitler: SAMPLE_RATE (48k), CHANNELS (2), BLOCK_MS (50), eşikler (THRESHOLD_RMS, THRESHOLD_PEAK), frekans bantları (BAND_LOW/MID/HIGH, silah/robot bantları), ONLY_FAR_SOUNDS, STEREO_SWAP_LEFT_RIGHT, RADAR_SIZE, SHOW_LAST_N. |
| **direction_estimator.py** | Yön (açı) ve mesafe: stereo balance → açı (`balance_to_angle_deg`), 7.1 için `CHANNEL_ANGLES_7_1` ve `_angle_from_7_1`, `rms_to_distance` (yakın/orta/uzak etiketleri, ters çevirme map’i), `_estimate_elevation` (üst/alt kat tahmini), `estimate_direction()` tek giriş noktası. |
| **sound_classifier.py** | Ses türü: `SoundType` enum (ayak, koşma, robot/arama/savaş/bekleme, silah/pompalı/tüfek/tabanca, patlama, mermi, kapı, cam, sırt/envanter, ortam, diğer). `classify_block()` frekans bantlarına göre kural tabanlı sınıflandırma. |
| **loopback_capture.py** | WASAPI loopback: cihaz listesi, varsayılan çıkış eşlemesi (PUSAT vb.), `run_loopback_loop(device_index, callback, default_output_index?)`. 8 kanal destekliyorsa 7.1, yoksa stereo. |
| **audio_capture.py** | Genel ses girişi: `list_system_sound_devices`, `run_capture_loop`, `compute_rms`, `compute_stereo_balance`, `compute_band_energy`. |
| **device_config.py** | Seçilen cihazı kaydetme/yükleme (JSON). |
| **kalibre_7_1.py** | 7.1 kalibrasyon WAV’ı üretir (her kanalda sırayla ton). |

Yardımcı: README.md, ANTI-CHEAT-UYUM.md, run.bat, launcher.py, Baslat.vbs.

---

## 4. Veri Akışı (Kısaca)

1. **Ses girişi:** Loopback (pyaudiowpatch) veya sounddevice ile 50 ms’lik bloklar (float32, stereo veya 8 kanal).
2. **Yön + mesafe:** `estimate_direction(block)` → `DirectionResult` (angle_deg, balance, distance, rms, is_silent, elevation). Stereo: balance → `balance_to_angle_deg`; 7.1: kanal enerjileri → `_angle_from_7_1`. Mesafe: `rms_to_distance` (eşikler + ters çevirme). Merkez (|balance|<0.25) → radar ortası + “yakın”.
3. **Sınıflandırma:** `classify_block(block)` → `ClassificationResult` (sound_type, confidence, bant enerjileri). Kural tabanlı (ML yok).
4. **UI:** `_on_audio_block` sonucu `events` deque’ya ekler; `_draw_radar` son N olayı + güncel yönü çizer. Durum satırı: yön (derece/etiket), mesafe, tür, üst/alt kat.

---

## 5. Önemli Algoritma / Parametre Özeti

- **Radar açıları:** 0° = sağ, 90° = arka, 180° = sol, 270° = ön. Stereo: `angle = 90 * (balance - 1)` (merkez = ön).
- **7.1:** `CHANNEL_ANGLES_7_1` kullanıcı kalibrasyonuna göre ayarlı (sol kanallar 180°, sağ 0°; sürücü çoğunlukla stereo’ya indiriyor).
- **Mesafe:** RMS eşikleri ile “sessiz / çok uzak / uzak / orta / yakın / çok yakın”; sonra `_DISTANCE_INVERT` ile etiketler ters çevrilebiliyor. Merkez sesler “yakın” zorlanıyor.
- **Üst/alt kat:** Düşük vs yüksek frekans enerjisi (heuristic).
- **Ses türü:** BAND_LOW/MID/HIGH/VERY_HIGH + BAND_WEAPON_* ve BAND_ROBOT_* ile hiyerarşik kurallar.

---

## 6. Bilinen Sınırlar

- Stereo’da gerçek 360° ve ön/arka ayrımı yok; sürücü 7.1’i stereo’ya indiriyorsa sadece sol/sağ (180° / 0°) anlamlı.
- Mesafe sadece ses şiddetine dayanıyor; oyun içi mesafe ile bire bir örtüşmez.
- Sınıflandırma kural tabanlı; oyun ses tasarımı değişirse bant/eşik ince ayarı gerekir.
- Bazı sürücüler (örn. PUSAT) loopback’te 0 giriş kanalı raporlayabiliyor; kod varsayılan çıkış indeksi ile fallback yapıyor.

---

## 7. ChatGPT’den İstenecek Öneri Alanları

Lütfen bu uygulamayı inceleyip aşağıdaki konularda **somut, uygulanabilir öneriler** sun:

1. **Mimari / kod kalitesi:** Modül sınırları, test edilebilirlik, config’in tek yerden yönetimi, hata yönetimi.
2. **Performans:** 50 ms bloklar, FFT/bant hesapları, UI güncelleme sıklığı; darboğaz ve iyileştirme fikirleri.
3. **Ses işleme:** Yön/mesafe tahmininin iyileştirilmesi (stereo sınırları dahil), sınıflandırma için basit ML veya daha iyi kurallar, gürültü bastırma.
4. **Kullanıcı deneyimi:** Radar okunabilirliği, ayarlanabilir eşikler (UI’dan), kalibrasyon sihirbazı, erişilebilirlik.
5. **Güvenilirlik:** Farklı sürücüler (PUSAT, Steam Speakers vb.), kanal sayısı/format farkları, hata durumlarında davranış.
6. **Güvenlik / gizlilik:** Sadece ses girişi kullanımı, veri saklama (cihaz tercihi vb.), anti-cheat ile uyum için dikkat edilmesi gerekenler.

İstersen sadece belirli numaralı maddelere odaklan (örn. “Sadece 3 ve 4’e öneri ver”).
