# Anti-Cheat ile Uyum (Tespit Edilmeme)

Bu uygulama **oyun sürecine veya oyun belleğine hiç dokunmaz**. Sadece Windows’un ses girişi API’sini kullanır; anti-cheat’ın baktığı davranışlardan hiçbirini yapmaz.

**Resmi yasak listesi ve ARAV kodları** → **`YASAKLAR-ANTI-CHEAT.md`**

## Anti-cheat neyi tespit eder?

Yaygın sistemler (Easy Anti-Cheat, BattlEye, VAC vb.) şunları arar:

| Tespit edilen | Bu uygulama |
|---------------|-------------|
| Oyun sürecine erişim (OpenProcess, handle) | **Yok** – oyun süreci hiç açılmaz |
| Bellek okuma/yazma (ReadProcessMemory vb.) | **Yok** – sadece kendi prosesinin belleği |
| DLL / kod enjeksiyonu | **Yok** – sadece standalone Python uygulaması |
| Oyun penceresine çizim (overlay enjeksiyonu) | **Yok** – ayrı bir masaüstü penceresi |
| Şüpheli sürücü / kernel modülü | **Yok** – sadece ses API (sounddevice/PortAudio) |
| Makro / otomatik tıklama / script enjeksiyonu | **Yok** – sadece ses işleme, giriş yok |

## Bu uygulamanın çalışma şekli

1. **Ses**: Windows’un varsayılan **kayıt cihazı**ndan (mikrofon veya Stereo Mix / sanal kablo) stereo ses alır.
2. **İşleme**: Sadece bu ses verisi üzerinde FFT ve basit hesaplama yapar (kendi prosesinde).
3. **Arayüz**: Tkinter ile **ayrı bir pencere** açar; oyun penceresinin üzerine çizim veya enjeksiyon yok.

Yani oyunla tek bağlantı: **ses sinyali**. Oyun, sesi hoparlöre/sanal kablo çıkışına veriyor; bu uygulama da o sesi sistem ses girişinden okuyor. Oyunun çalıştığı proses ile bu uygulama arasında handle paylaşımı, bellek erişimi veya enjeksiyon yok.

## ARC'ye özel: "Oyunla etkileşim" riski

Embark diyor ki: *"Oyunla etkileşen harici yazılım – istemeden de olsa – ihlal tetikleyebilir."* Bu uygulama **oyunla etkileşmez**: oyun process'ine handle yok, bellek okuma/yazma yok, dosya değişikliği yok, enjeksiyon yok, klavye/fare makrosu yok. Sadece Windows'un **ses giriş cihazı** API'sinden veri alır; oyun sadece hoparlör/kabloya ses verir, uygulama da o sesi sistem girişinden okur. Dolayısıyla Embark'ın tarif ettiği "oyunla etkileşen yazılım" kapsamına girmiyor. ARAV kodlarıyla tespit edilen (VM, AHK, Auto Clicker, Cheat Engine, script, injector, Nvidia Profile Inspector vb.) hiçbir şeyi kullanmıyor – detay için `YASAKLAR-ANTI-CHEAT.md`.

## Önerilen kullanım

- **Yönetici olarak çalıştırmayın** – normal kullanıcı olarak çalıştırın (birçok cheat aracı admin ister; bu uygulama gerekmez).
- Pencere başlığı ve görünüm oyun/cheat ismi içermez; genel bir “ses görselleştirici” gibi davranır.
- Oyun sesini **Stereo Mix** veya **sanal kablo** (VB-Audio Cable vb.) ile ses girişine yönlendirirseniz, uygulama sadece bu girişi dinler; oyun prosesine erişim gerekmez.
- **Aynı anda Auto Hotkey, Auto Clicker veya makro/script çalıştırmayın** – ARC bunları ayrıca yasaklıyor ve tespit ediyor; bu uygulama onları kullanmasa da sistemde açık olmaları ARAV hatası verebilir.
- Oyunu **sanal makinede** çalıştırmayın (ARC VM'i yasaklıyor).

Bu tasarım, “oyuna dokunmadan sadece sesi dinleyen dış araç” olduğu için anti-cheat tarafından taranan türde bir davranış sergilemez. Yine de oyunun kullanım koşullarını (ToS) okumak ve buna göre kullanmak kullanıcıya aittir.
