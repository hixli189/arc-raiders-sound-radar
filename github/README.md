# Arc Raiders Ses Radar

**Ses tabanlı yön ve mesafe tahmin sistemi.** Oyun sürecine veya belleğine erişmez; yalnızca Windows ses çıkışını (WASAPI loopback) dinler. Analiz edilen ses **elektronik** (oyun motoru çıkışı): gürültü yok, kaynak tutarlı, frekans stabil — makine bu veriyi milisaniyede ve tutarlı ölçer. Stereo’da **tek kriter yok**, **oylama**: HF/LF oranı, spektral centroid, IPD (interaural phase), RMS decay, transient yoğunluğu birleştirilir. Ön/arka **yüzde** olarak gösterilir (Ön %72 / Arka %28). Anti-cheat uyumludur.

## Özellikler

- **Dinamik mod**: Kanal sayısına göre **STEREO (ESTIMATED)** veya **SURROUND (HIGH CONFIDENCE)**; arayüzde MODE etiketi gösterilir.
- **Konum (yön + mesafe)**: Stereo’da sol/sağ dengesi + spektral özelliklerle tahmini yön ve yay (koni); 7.1’de en güçlü 2 kanalın ağırlıklı açısı.
- **Mesafe**: RMS + HF/LF oranı + spektral centroid + transient yoğunluğu ile etiket; metre iddiası yok.
- **Ön/arka (stereo)**: Oylama ile front_probability; arayüzde "Ön %X / Arka %Y" gösterilir.
- **Ses türü** (Arc Raiders’a göre): ayak, robot, kapı, cam, silah tipleri, patlama, mermi, sırt/envanter, ortam, diğer (kural tabanlı).
- **Radar**: Stereo’da yay (tahmini alan), surround’da nokta; son N olay nokta olarak.
- **Kalibrasyon**: 8 kanal için `channel_angles_7_1.json` ile açılar runtime’ta güncellenebilir (`kalibre_7_1.py` ile test WAV üretilir).

## Kurulum

```bash
cd arc-raiders-sound-radar
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Çalıştırma

```bash
python app.py
```

Windows’ta hızlı başlatma:

```bash
run.bat
```

## Oyun sesini dinletme

Uygulama **varsayılan ses giriş cihazından** stereo dinler. Oyun sesini göstermek için:

1. **Stereo Mix**: Windows’ta “Stereo Mix” veya “What U Hear” gibi bir kaynak varsa, varsayılan girişi ona alın; oyun sesi buradan gelir.
2. **Sanal kablo**: [VB-Audio Cable](https://vb-audio.com/Cable/) vb. kurun; oyun çıkışını bu kabloya yönlendirin, Windows ses girişini de bu kabloyu kullanan cihaz yapın.
3. **Kulaklık mikrofonu**: Oyun sesi hoparlörden geliyorsa ve mikrofon hoparlöre yakınsa, mikrofondan da kısmen duyulur (kalite düşer).

Ses seviyesi çok düşükse `config.py` içinde `THRESHOLD_RMS` ve `THRESHOLD_PEAK` değerlerini düşürebilirsiniz.

## Konum (yön) nasıl hesaplanır?

- **2 kanal (stereo):** Sol/sağ denge ana yönü verir; ön/arka ayrımı spektral özelliklerle tahmin edilir. Kesin 360° mümkün değildir; radar **yay (koni)** olarak çizilir ve arayüzde **MODE: STEREO (ESTIMATED)** yazar.
- **6 veya 8 kanal (surround):** En güçlü 2 kanalın enerji ağırlıklı açısı kullanılır; arayüzde **MODE: SURROUND (HIGH CONFIDENCE)** gösterilir. Windows çoğu zaman stereo’ya indirgediği için 8 kanal her donanımda gelmeyebilir.
- Mesafe yalnızca etiket olarak verilir; oyun içi metre iddiası yoktur.

## Mobil radar (telefon üzerinden WiFi)

PC ses yakalar, oyun monitörde oynarken **radarı telefonda** takip edebilirsiniz. Aynı WiFi ağında:

1. PC'de `python app.py` çalıştırın.
2. Pencerede "Telefonda aç: http://192.168.x.x:8765" yazacak.
3. Telefon tarayıcısında bu adresi açın.
4. Radar anlık güncellenir (~80 ms polling).

`config.py` içinde `MOBILE_RADAR_ENABLED = False` ile kapatabilirsiniz. Port: `MOBILE_RADAR_PORT = 8765`.

## Arayüz

- **MODE**: `STEREO (ESTIMATED)` veya `SURROUND (HIGH CONFIDENCE)` — kanal sayısına göre otomatik.
- **Radar**: Stereo’da turuncu **yay (koni)** = tahmini yön alanı; surround’da **nokta + ok** = yüksek güven yönü.
- **Alt metin**: Yön (derece/etiket), mesafe etiketi, ses türü.

## Yapılandırma

`config.py`:

- `SAMPLE_RATE`, `CHANNELS`, `BLOCK_MS`: Ses girişi ve blok süresi (küçük = hızlı, daha fazla CPU).
- `THRESHOLD_RMS`, `THRESHOLD_PEAK`: Sessizlik ve “ani ses” eşikleri.
- `BAND_*`: Frekans bantları (ses türü tahmini).
- `STEREO_ANGLE_SPREAD_DEG`: Stereo'da yön yay genişliği (± derece).
- `RADAR_SIZE`, `SHOW_LAST_N`: Pencere ve son olay sayısı.

## Anti-cheat uyumu

Uygulama **oyun sürecine veya belleğine erişmez**; sadece Windows ses girişinden (mikrofon / Stereo Mix / sanal kablo) dinler. Enjeksiyon, bellek okuma veya oyun penceresine overlay yok. **ARC Raiders’ın neyi yasakladığı** (resmi listeler ve ARAV kodları) için `ARC-YASAKLARI.md`, **neden tespit edilmediği** için `ANTI-CHEAT-UYUM.md` dosyasına bakın. Aynı anda Auto Hotkey / makro / Auto Clicker kullanmayın; normal kullanıcı olarak çalıştırmanız yeterlidir (yönetici gerekmez).

## Notlar

- **Stereo’da** kesin 360° veya ön/arka ayrımı iddia edilmez; tahmini yön ve yay gösterilir.
- **Surround’da** (6/8 kanal) yön yüksek güvenle hesaplanır; donanım/sürücü 8 kanal vermiyorsa stereo moda düşer.
- Mesafe yalnızca etiket (çok yakın … çok uzak); metre cinsinden değer verilmez.
- 7.1 kalibrasyonu: `kalibre_7_1.py` ile WAV üretip hangi kanalın hangi yönden geldiğini doğrulayın; `channel_angles_7_1.json` ile açıları kaydedebilirsiniz (`direction_estimator.save_calibration_angles_7_1`).

## GitHub / Geliştirme

Projeyi paylaşırken **kişisel veriler** repoya gitmez (`.gitignore` ile):

- `sesviz_ayar.json` — cihaz seçimi ve kalibrasyon (senin ayarların)
- `channel_angles_7_1.json` — 7.1 kalibrasyon (varsa)
- `debug.log` — hata ayıklama logu
- `*.wav` — kayıt ve kalibrasyon WAV’ları

Yeni kopyalarda `sesviz_ayar.example.json` örnek alınarak `sesviz_ayar.json` oluşturulabilir. Katkı için PR açabilirsiniz; geliştirme ve fork serbesttir.
