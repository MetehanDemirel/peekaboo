# Peekaboo

🇬🇧 [English](README.md) · 🇹🇷 **Türkçe**

*Peekaboo — seni görüyorum.*

**İki servo üzerinde duran, hedefi bulan, takip eden ve kilitlenen bir web kamerası.**
Arduino Uno R3, iki SG90 servo, bir lazer modülü ve bir breadboard ile yapıldı. Görüntü işlemeyi
bilgisayar yapar, servoları Arduino hareket ettirir.

![Peekaboo bir hedefi izliyor ve kilitleniyor](docs/demo.gif)

<sub>Demo, gerçek uygulamanın simüle edilmiş bir kamerayla çalıştırılmasıdır (`python tools/make_demo.py`).</sub>

## Özellikler

- **Dört takip modu:** Hareket (ilk hareket eden şey), Hedef (herhangi bir şeyin etrafına kutu çiz),
  Renk (bir nesneye tıkla), Yüz.
- **Yatay ve dikey:** sağa-sola ve yukarı-aşağı takip eder.
- **Kararlı kilit:** kontrolcü kamera gecikmesini ve servo hızını hesaba katar, hareket eden hedefin
  biraz önüne nişan alır ve kilidin titrememesi için histerezis kullanır.
- **Kaybolan hedefi** görünüşünden yeniden bulur, hemen vazgeçmez.
- **Kilitlenince lazer**, kur/güvenli anahtarı, Esc ile acil kapatma ve kart üzerinde zaman aşımı korumasıyla.
- Hedef kaybolunca **devriye** ve **son görülen yere dönme**.
- **Geniş ya da dikey ekran:** dikey ekranda kontroller videonun altına geçer.
- **Türkçe ve İngilizce:** dili üst çubuktan değiştir.

<p align="center">
  <img src="docs/screenshot-tr.png" width="68%" alt="Ana pencere">
  <img src="docs/screenshot-portrait.png" width="27%" alt="Dikey düzen">
</p>

## Gerekenler

| Parça | Not |
|---|---|
| Arduino Uno R3 | CH340 USB çipli klonlar çalışır (bkz. [sorun giderme](#sorun-giderme)) |
| 2 × SG90 mikro servo + pan/tilt braketi | Alttaki = yatay, üstteki = eğim |
| USB web kamerası | Brakete takılır. Hafif olsun, SG90 güçsüzdür |
| KY-008 / HW-493 lazer modülü | İsteğe bağlı |
| Breadboard + erkek-erkek jumper kablolar | 5V ve GND'yi paylaştırır |
| USB kablo | Servolara güç yetmezse DC girişine isteğe bağlı 7–12 V adaptör |
| 470–1000 µF kondansatör | İsteğe bağlı, iki servo aynı anda dönünce kartın resetlenmesini önler |

## Bağlantı

![Bağlantı şeması](docs/wiring.svg)

| Nereden | Nereye |
|---|---|
| Arduino **5V** | breadboard **+** hattı |
| Arduino **GND** | breadboard **–** hattı |
| Servo 1 (yatay, alt): kahverengi / kırmızı / turuncu | – hattı / + hattı / **D9** |
| Servo 2 (eğim, üst): kahverengi / kırmızı / turuncu | – hattı / + hattı / **D10** |
| Lazer: – / orta / S | – hattı / + hattı / **D7** |

- Servo kabloları: **kahverengi = GND, kırmızı = +5V, turuncu = sinyal.**
- Birçok breadboard'un güç hatları ortadan ikiye bölünmüştür. Her şeyi tek yarıda tut ya da iki yarıyı köprüle.
- Kart üzerindeki **L** LED'i (D13) hedef kilitlenince yanar.

## Kurulum (yaklaşık 5 dakika)

**1. Arduino yazılımını yükle**

1. [Arduino IDE 2](https://www.arduino.cc/en/software)'yi kur.
2. `firmware/hw_test/hw_test.ino` dosyasını aç, **Araçlar → Kart → Arduino Uno** ve portunu seç, yükle.
3. Seri Monitör'ü aç (115200 baud). L LED'i yanıp söner, lazer yanıp söner ve iki servo da döner.
   Bunlar oluyorsa bağlantıların doğru.
4. `firmware/pan_tilt/pan_tilt.ino` dosyasını aç ve yükle.
5. **Seri Monitör'ü kapat.** Port aynı anda yalnızca bir program tarafından kullanılabilir.

**2. Uygulamayı çalıştır** (Python 3.10 veya üstü)

En kolayı: [Releases](https://github.com/MetehanDemirel/peekaboo/releases/latest) sayfasından zip'i indir, aç ve **`start.bat`**'a çift tıkla. Eksik olanları kurar ve uygulamayı başlatır. Ya da terminalden:

```
git clone https://github.com/MetehanDemirel/peekaboo.git
cd peekaboo
pip install -r requirements.txt
python run.py
```

Uygulama kartın portunu kendisi bulur ve bağlanır. Dili sağ üstten **Türkçe** yap.

**3. Bir kez kalibre et**

1. **Kamera sekmesi:** web kameranı seç, 640×480'i seç ve Uygula'ya bas.
2. **Kontrol sekmesi:** ok tuşlarıyla düzeneği oynat, hiçbir şeyin brakete çarpmadığını kontrol et.
3. **Kalibrasyon → Sınırlar:** her iki uca ve ortaya getir, yatay ve eğim için min / merkez / maks'a bas.
4. **Kalibrasyon → Otomatik kalibrasyon:** detaylı ve hareketsiz bir sahneye çevir, Başlat'a bas.
   Bu, görüş açısını ölçer ve her servonun hangi yöne döndüğünü bulur.
5. **Kalibrasyon → Lazer nişan noktası** (lazer varsa): 1–3 m uzaktaki bir duvara çevir ve Noktayı bul'a bas.

**4. Takip et**

Bir mod seç (**1–4** tuşları), sonra takip için **F**'ye bas. Hedef modunda videoda bir şeyin etrafına kutu çiz.

## Kontroller

| Tuş | İşlev |
|---|---|
| **1 / 2 / 3 / 4** | Hareket / Hedef / Renk / Yüz modu (0 = kapalı) |
| **F** | Takip aç/kapa |
| **Oklar** | Düzeneği oynat |
| **C** | Ortala |
| **T** | Sonraki hedef |
| **G** | Devriye aç/kapa |
| **Ctrl+L** | Lazeri kur/kapat |
| **Esc** | Güvenli: takibi durdur, lazeri kapat |

Videoda: nişan için tıkla, hedef seçmek için sürükle, temizlemek için sağ tıkla. Tüm tuşlar
**Tuşlar** sekmesinden değiştirilebilir.

## Nasıl çalışır

```
Kamera ─► vision.py ─► control.py ─► serial_link.py ══USB══► Arduino ─► servolar + lazer
          hedefi        nereye           "P97 T84 L1 Z1 E1"
          bulur         bakılacağına     gibi satırlar gönderir
                        karar verir
```

- **Bilgisayar düşünür, Arduino hareket ettirir.** Her satır yatay (`P`), eğim (`T`), kilit LED'i (`L`),
  lazer (`Z`) ve eğim servosu açık/kapalı (`E`) değerlerini ayarlar. Kart `POS ...` ile cevap verir.
- **Yumuşak hareket:** kart her servoyu 10 ms'de en fazla 2° hedefe doğru adımlar.
- **Gecikme düzeltmesi:** uygulama aynı 200°/s hızı modeller, böylece her kare çekildiğinde kameranın
  gerçekte nereye baktığını bilir. Bu, hedefi geçip gitmesini önler.
- **Güvenlik:** lazer yalnızca kilitliyken *ve* kuruluyken yanar, Yüz modunda asla yanmaz. Bilgisayar
  1,5 sn sessiz kalırsa kart lazeri kapatır.

| Dosya | Görevi |
|---|---|
| `firmware/pan_tilt/pan_tilt.ino` | Arduino yazılımı |
| `firmware/hw_test/hw_test.ino` | Bağlantı testi, uygulama gerekmez |
| `tracker/vision.py` | Hareket / hedef / renk / yüz algılama ve takip |
| `tracker/control.py` | Takip döngüsü, kilit mantığı, kayıp hedef |
| `tracker/calibration.py` | Otomatik görüş açısı ve lazer nişan noktası |
| `tracker/app.py`, `hud.py`, `theme.py` | Pencere, video kaplaması, görünüm |
| `tracker/i18n.py` | Türkçe / İngilizce arayüz metinleri |
| `tools/make_demo.py` | Demo GIF'ini ve ekran görüntülerini oluşturur |

## Sorun giderme

| Sorun | Çözüm |
|---|---|
| **"Cannot configure port… device not functioning"** (her COM numarasında) | Windows 2023 tarihli CH340 sürücüsünü (3.8.2023.x) kurmuş; bu sürücü birçok klon çipi reddeder. Aygıt Yöneticisi → USB-SERIAL CH340 → Sürücü'den **3.5.2019.1** sürümüne geri al ya da 2023 sürücü paketini kaldır, sonra kartı çıkarıp tak. |
| **Yükleme başarısız: "programmer is not responding"** | Seri Monitör'ü ve uygulamayı kapat. Yüklerken servoların 5V kablosunu çıkar. Hâlâ olmuyorsa **Arduino Nano → ATmega328P (Old Bootloader)** seç. |
| **Servolar dönünce kart resetleniyor ya da bağlantı kopuyor** | Servolar fazla akım çekiyor. + ve – arasına 470–1000 µF kondansatör ekle, 7–12 V adaptör kullan ya da servoları GND'leri birleştirilmiş ayrı bir 5 V kaynaktan besle. |
| **Servo vızıldıyor ama dönmüyor** | Zorlanıyor: kamera çok ağır, servo kolu 90°'de ortalanmamış ya da güç yetersiz. Önce kamerasız dene. |
| **Düzenek hedefi geçip gidiyor** | Gelişmiş → Takip: Kazancı düşür ya da Kamera gecikmesini biraz artır. |
| **Yanlış yöne dönüyor** | Otomatik kalibrasyonu çalıştır ya da Gelişmiş → Kalibrasyon'dan yön ters çevirmeyi değiştir. |
| **"Karttan READY gelmedi"** | Yazılım yüklenmemiş ya da yanlış port seçilmiş. |

## Lazer güvenliği

Lazeri asla gözlere, insanlara ya da hayvanlara doğrultma. Düzeneğin önünde insanlar varken
**Kilitlenince otomatik ateşle** seçeneğini (Takip sekmesi) kapat. Yüz modu lazeri her zaman engeller.

## Katkıda bulunanlar

İki kişi tarafından yapıldı, iş eşit bölündü:

| | |
|---|---|
| [**Metehan Demirel**](https://github.com/MetehanDemirel) | %50: donanım ve bağlantılar, Arduino yazılımı, servo/lazer testleri, takip uygulaması |
| [**Samet Baldan**](https://github.com/Sametbaldan) | %50: donanım ve bağlantılar, Arduino yazılımı, servo/lazer testleri, takip uygulaması |

## Lisans

[MIT](LICENSE)
