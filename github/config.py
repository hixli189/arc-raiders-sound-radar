# Ses görselleştirici - yapılandırma
# Ortam veya bu dosyadan yüklenir; kod içine gömülü değildir.

# Ses girişi
SAMPLE_RATE = 48000  # Oyun sesi için yaygın
CHANNELS = 2         # Stereo (sol/sağ = yön)
CHANNELS_7_1 = 8     # 7.1 kulaklık (FL, FR, FC, LFE, RL, RR, SL, SR)
USE_7_1_WHEN_AVAILABLE = True  # Cihaz 8 kanal destekliyorsa 7.1 yön kullan
BLOCK_MS = 50        # Küçük blok = düşük gecikme (hızlı tepki)
BLOCK_SAMPLES = int(SAMPLE_RATE * BLOCK_MS / 1000)

# Sınıflandırma eşikleri (oyun ses seviyesine göre ayarlanabilir)
THRESHOLD_RMS = 0.004   # Bu seviyenin altı "sessiz" sayılır
THRESHOLD_PEAK = 0.02   # Ani yükselme (kapı/cam) için

# Mesafe kalibrasyonu: yüksek RMS = yakın, düşük = uzak
# Sesler sürekli "yakın" görünüyorsa: DISTANCE_NEAR_STRICT'i yükselt (örn. 2.0)
# Sesler sürekli "uzak" görünüyorsa: DISTANCE_NEAR_STRICT'i düşür (örn. 0.5)
DISTANCE_RMS_MULT = 60        # threshold_high = THRESHOLD_RMS * bu
DISTANCE_NEAR_STRICT = 1.5    # >1 = daha az "yakın" (1.5: orta bandı genişler)
DISTANCE_FAR_STRICT = 1.0     # >1 = daha fazla "uzak" (uzak bandı genişler)

# Frekans bantları (Hz) - ses türü tahmini için
BAND_LOW = (50, 200)         # Ayak sesi, kapı (bas)
BAND_MID = (200, 1200)       # Robot mekanik, tüfek
BAND_HIGH = (1200, 6000)     # Cam kırılma, tabanca, mermi
BAND_VERY_HIGH = (6000, 12000)
# Silah/robot ayrımı için ek bantlar
BAND_WEAPON_LOW = (80, 400)    # Pompalı, patlama (bas boom)
BAND_WEAPON_MID = (400, 2500)  # Tüfek atışı
BAND_WEAPON_HIGH = (2500, 8000)  # Tabanca, keskin nişancı (tiz crack)
BAND_ROBOT_HUM = (200, 600)     # Robot idle (homurdanma)
BAND_ROBOT_MECH = (600, 2000)   # Robot servo, mekanik
BAND_ROBOT_BEEP = (2000, 6000)  # Robot arama (sensör buzz)

# Tüm mesafeleri göster (yakın + uzak); yön ve mesafe ayrı ayrı
ONLY_FAR_SOUNDS = False
FAR_DISTANCES = ("orta", "uzak", "çok uzak")  # ONLY_FAR_SOUNDS=True iken sadece bunlar

# Sol/sağ kanal takası: yalnızca yön hâlâ ters ise True yapın (çoğu sürücü False ile doğru)
STEREO_SWAP_LEFT_RIGHT = False

# 7.1 kanal sırası: "standard" = FL FR FC LFE BL BR SL SR (Windows)
# "alt" = FL FR FC LFE SL SR BL BR (bazı sürücüler Side, Back'ten önce gelir)
# SR/BR/BL konumları yanlışsa "alt" deneyin
CHANNEL_ORDER_7_1 = "standard"

# Stereo tahmini: yön yay genişliği (derece ±)
STEREO_ANGLE_SPREAD_DEG = 30.0

# UI
RADAR_SIZE = 380
WINDOW_ALPHA = 0.92  # Pencerede hafif şeffaflık (0-1)
SHOW_LAST_N = 5      # Son N olayı göster

# Mobil radar (telefon üzerinden WiFi): PC bu portta sunucu açar
MOBILE_RADAR_PORT = 8765
MOBILE_RADAR_ENABLED = True  # False = sadece PC penceresi
