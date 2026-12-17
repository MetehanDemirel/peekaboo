"""UI language. English is the source text; tr() returns the Turkish version when it is active.

    tr("Connect")                 -> "Bağlan"
    tr("MODE {m}") style messages  are matched by PATTERNS, so f-strings built in English
                                   are translated without changing every call site.

Untranslated text falls back to English, so a missing entry never breaks anything.
"""

import re

LANGUAGES = {"en": "English", "tr": "Türkçe"}
_lang = "en"


def set_language(code: str):
    global _lang
    _lang = code if code in LANGUAGES else "en"


def language() -> str:
    return _lang


def tr(text: str) -> str:
    if _lang == "en" or not text:
        return text
    hit = TR.get(text)
    if hit is not None:
        return hit
    for rx, repl in _PATTERNS:
        m = rx.fullmatch(text)
        if m:
            return repl.format(*(tr(g) if g else g for g in m.groups()))
    return text


def translate_tree(root):
    """Translate the fixed labels of an already built widget tree in place."""
    if _lang == "en":
        return
    from PySide6.QtWidgets import QAbstractButton, QGroupBox, QLabel, QTabWidget
    for w in [root, *root.findChildren(QLabel), *root.findChildren(QAbstractButton),
              *root.findChildren(QGroupBox), *root.findChildren(QTabWidget)]:
        if isinstance(w, QTabWidget):
            for i in range(w.count()):
                w.setTabText(i, tr(w.tabText(i)))
        elif isinstance(w, QGroupBox):
            w.setTitle(tr(w.title()))
        elif isinstance(w, (QLabel, QAbstractButton)):
            w.setText(tr(w.text()))


TR = {
    # ---- tabs / groups ----
    "Control": "Kontrol", "Tracking": "Takip", "Calibrate": "Kalibrasyon", "Camera": "Kamera",
    "Keys": "Tuşlar", "Advanced": "Gelişmiş", "Connection": "Bağlantı", "Manual": "Manuel",
    "Target": "Hedef", "Mode": "Mod", "When the target is lost": "Hedef kaybolunca",
    "Response": "Tepki", "Lock": "Kilit", "Timing": "Zamanlama", "Detection": "Algılama",
    "Laser": "Lazer", "Servos": "Servolar", "Auto calibration": "Otomatik kalibrasyon",
    "Limits from current position": "Mevcut konumdan sınırlar", "Laser aim point": "Lazer nişan noktası",
    "Source": "Kaynak", "Overlay": "Kaplama", "Limits": "Sınırlar", "Direction": "Yön",
    "Field of view": "Görüş açısı", "Key bindings": "Tuş atamaları", "Language": "Dil",

    # ---- buttons / checkboxes ----
    "Connect": "Bağlan", "Disconnect": "Bağlantıyı kes", "Auto-connect on start": "Açılışta otomatik bağlan",
    "Follow": "Takip et", "Following": "Takip ediliyor", "Lock LED": "Kilit LED'i",
    "Safe (Esc)": "Güvenli (Esc)", "Aim at target": "Hedefe nişan al", "Clear target": "Hedefi temizle",
    "Snapshot": "Ekran görüntüsü", "Overlay on/off": "Kaplama aç/kapa",
    "Off": "Kapalı", "Motion": "Hareket", "Color": "Renk", "Face": "Yüz",
    "Patrol when no target": "Hedef yokken devriye gez", "Add patrol point here": "Buraya devriye noktası ekle",
    "Clear": "Temizle", "Arm laser": "Lazeri kur", "Laser armed": "Lazer kurulu",
    "Fire automatically on lock": "Kilitlenince otomatik ateşle", "Test fire": "Deneme atışı",
    "Tilt servo (top) installed": "Eğim servosu (üst) takılı", "Run": "Başlat", "Cancel": "İptal",
    "Reset to defaults": "Varsayılana sıfırla", "Find dot": "Noktayı bul", "Click to set": "Tıklayarak ayarla",
    "Reset to center": "Merkeze sıfırla", "Mirror image": "Görüntüyü aynala", "Apply": "Uygula",
    "Stop": "Durdur", "Show overlay": "Kaplamayı göster", "Show other detections": "Diğer algılananları göster",
    "Grid (thirds)": "Izgara (üçte bir)", "Invert pan": "Yatay yönü ters çevir",
    "Invert tilt": "Dikey yönü ters çevir", "Reset defaults": "Varsayılanlar", "Done": "Tamam",
    "Pan min": "Yatay min", "Pan center": "Yatay merkez", "Pan max": "Yatay maks",
    "Tilt min": "Eğim min", "Tilt center": "Eğim merkez", "Tilt max": "Eğim maks",

    # ---- form labels ----
    "Port": "Port", "Baud": "Baud", "Pan": "Yatay", "Tilt": "Eğim", "Step": "Adım",
    "Object tracker": "Nesne izleyici", "Go to": "Git", "Gain": "Kazanç", "Deadband": "Ölü bant",
    "Max step": "Maks adım", "Lead": "Öngörü", "Camera latency": "Kamera gecikmesi",
    "Radius": "Yarıçap", "Release at radius ×": "Bırakma (yarıçap ×)", "Hold time": "Tutma süresi",
    "Dropout grace": "Kayıp toleransı", "Lost after": "Kayıp sayılma", "Patrol after": "Devriye başlangıcı",
    "Patrol dwell": "Devriye bekleme", "Sweep step": "Tarama adımı", "Motion threshold": "Hareket eşiği",
    "Min area": "Min alan", "Device": "Cihaz", "Resolution": "Çözünürlük",
    "Horizontal": "Yatay", "Vertical": "Dikey", "Safe (fixed)": "Güvenli (sabit)",
    "Last seen": "Son görülen yer", "Hold": "Yerinde kal", "Center": "Merkez",

    # ---- help text ----
    "Video: click to aim, drag to pick a target, right-click to clear.":
        "Video: nişan için tıkla, hedef seçmek için sürükle, temizlemek için sağ tıkla.",
    "T next target · G patrol · Esc safe": "T sonraki hedef · G devriye · Esc güvenli",
    "The laser is on only while locked. Face mode blocks it. Esc makes it safe. The board cuts it if the app goes silent.":
        "Lazer yalnızca kilitliyken yanar. Yüz modunda engellenir. Esc güvenli yapar. "
        "Uygulama sessiz kalırsa kart lazeri kapatır.",
    "Off = pan only: the top servo is switched off and tracking only turns left and right.":
        "Kapalı = yalnızca yatay: üst servo kapatılır, takip sadece sağa sola döner.",
    "Aim at a detailed, still scene (shelf, poster, room corner). The mount moves pan and tilt 10° and measures the image shift. This sets the field of view and flips directions if needed.":
        "Detaylı ve hareketsiz bir sahneye çevir (raf, poster, oda köşesi). Düzenek yatay ve dikey "
        "10° döner ve görüntü kaymasını ölçer. Bu, görüş açısını ayarlar ve gerekirse yönleri çevirir.",
    "Jog the mount with the arrows to each end/center, then press:":
        "Düzeneği oklarla her uca / merkeze getir, sonra bas:",
    "The laser sits beside the lens, so its dot is not at the image center. Tracking centers the target on the dot instead. Calibrate at the distance your targets will usually be.":
        "Lazer merceğin yanında olduğu için noktası görüntünün ortasında değildir. Takip, hedefi bu "
        "noktaya hizalar. Hedeflerin genelde bulunacağı mesafede kalibre et.",
    "Device names come from Windows. If the picture is from the wrong camera, pick the other entry and press Apply. 640x480 gives the highest frame rate for tracking. Leave Mirror off on the mount.":
        "Cihaz adları Windows'tan gelir. Görüntü yanlış kameradansa diğerini seçip Uygula'ya bas. "
        "Takip için en yüksek kare hızını 640x480 verir. Düzenekte aynalamayı kapalı bırak.",
    "Click a field and press the new key. Shortcuts work while the video has focus (click it). Esc = safe: stops following, laser off.":
        "Bir alana tıkla ve yeni tuşa bas. Kısayollar video seçiliyken çalışır (videoya tıkla). "
        "Esc = güvenli: takibi durdurur, lazeri kapatır.",
    "Manual control only.": "Yalnızca manuel kontrol.",
    "Keep the mount still: the first thing that moves is acquired, then followed with the object tracker.":
        "Düzeneği sabit tut: ilk hareket eden şey yakalanır ve nesne izleyiciyle takip edilir.",
    "Drag a box around anything on the video to follow it.":
        "Takip etmek için videoda herhangi bir şeyin etrafına kutu çiz.",
    "Click an object on the video to sample its color; the biggest blob of that color is followed. Best with bright, solid colors.":
        "Rengini almak için videoda bir nesneye tıkla; o renkteki en büyük alan takip edilir. "
        "Parlak, düz renklerle en iyi çalışır.",
    "Follows the nearest face. The laser is blocked in this mode.":
        "En yakın yüzü takip eder. Bu modda lazer engellidir.",
    "No points: sweeps the whole pan range. Jog and add points to set stops.":
        "Nokta yok: tüm yatay aralığı tarar. Durak eklemek için düzeneği oynat ve nokta ekle.",

    # ---- key actions (config.ACTIONS) ----
    "Pan left": "Sola dön", "Pan right": "Sağa dön", "Tilt up": "Yukarı eğ", "Tilt down": "Aşağı eğ",
    "Center mount": "Düzeneği ortala", "Toggle lock LED": "Kilit LED'ini aç/kapa",
    "Step size +": "Adım +", "Step size -": "Adım -", "Show / hide overlay": "Kaplamayı göster / gizle",
    "Fullscreen video": "Tam ekran video", "Connect / disconnect": "Bağlan / bağlantıyı kes",
    "Auto-follow on / off": "Takip aç / kapa", "Mode: OFF": "Mod: KAPALI", "Mode: MOTION": "Mod: HAREKET",
    "Mode: TARGET": "Mod: HEDEF", "Mode: COLOR": "Mod: RENK", "Mode: FACE": "Mod: YÜZ",
    "Arm / disarm laser": "Lazeri kur / kapat", "Switch to next target": "Sonraki hedefe geç",
    "Patrol on / off": "Devriye aç / kapa",

    # ---- header / overlay ----
    "Idle": "Beklemede", "Searching": "Aranıyor", "Lost": "Kayıp", "Patrol": "Devriye",
    "Locked": "Kilitlendi", "Locked · firing": "Kilitlendi · ateşleniyor",
    "following": "takip ediliyor", "not following": "takip edilmiyor",
    "laser on": "lazer açık", "laser armed": "lazer kurulu", "No camera": "Kamera yok",
    "Click the laser dot": "Lazer noktasına tıkla", "online": "bağlı", "offline": "bağlı değil",
    "connecting": "bağlanıyor", "error": "hata", "pan": "yatay", "tilt": "eğim",

    # ---- vision status ----
    "LOCKED ON MOVER": "Hareketliye kilitlendi", "REACQUIRING": "Yeniden yakalanıyor",
    "MOUNT SLEWING": "Düzenek dönüyor", "LEARNING BACKGROUND": "Arka plan öğreniliyor",
    "SCANNING FOR MOTION": "Hareket aranıyor", "GLOBAL CHANGE - RELEARN": "Tüm görüntü değişti, yeniden öğreniliyor",
    "LOOKING FOR ANOTHER MOVER": "Başka hareketli aranıyor", "MOVER ACQUIRED": "Hareketli yakalandı",
    "DRAG A BOX AROUND THE TARGET": "Hedefin etrafına kutu çiz",
    "TARGET LOST - REDESIGNATE": "Hedef kayboldu, yeniden seç", "OPTICAL TRACK": "Optik takip",
    "COASTING": "Tahminle devam", "CLICK THE OBJECT TO SAMPLE ITS COLOR": "Rengini almak için nesneye tıkla",
    "COLOR NOT IN VIEW": "Renk görüşte yok", "COLOR TRACK": "Renk takibi",
    "NO FACE IN VIEW": "Görüşte yüz yok", "FACE TRACK": "Yüz takibi",

    # ---- flash messages ----
    "Tilt is off (Calibrate tab)": "Eğim kapalı (Kalibrasyon sekmesi)",
    "SELECT A TRACK MODE FIRST": "Önce bir takip modu seç", "SAFE": "Güvenli",
    "LASER BLOCKED IN FACE MODE": "Yüz modunda lazer engelli", "NO TARGET": "Hedef yok",
    "SWITCH: USE MOTION / COLOR / FACE": "Geçiş: hareket / renk / yüz modunda çalışır",
    "CONNECT THE BOARD FIRST": "Önce kartı bağla", "NO CAMERA FEED": "Kamera görüntüsü yok",
    "CALIBRATION APPLIED": "Kalibrasyon uygulandı", "NEED BOARD + CAMERA": "Kart ve kamera gerekli",
    "AIM POINT SET": "Nişan noktası ayarlandı", "SNAPSHOT SAVED": "Görüntü kaydedildi",
    "Restart to apply": "Uygulamak için yeniden başlat",

    # ---- log ----
    "Started": "Başlatıldı", "Esc is reserved for SAFE": "Esc, Güvenli için ayrılmıştır",
    "KEYS RESET TO DEFAULTS": "Tuşlar varsayılana sıfırlandı", "MOUNT CENTERED": "Düzenek ortalandı",
    "FACE MODE: laser disarmed": "Yüz modu: lazer kapatıldı",
    "Pick a mode (1-4) before enabling auto-follow": "Takibi açmadan önce bir mod seç (1-4)",
    "SAFE: follow off, laser off": "Güvenli: takip kapalı, lazer kapalı",
    "TARGET LOCKED": "Hedef kilitlendi", "LOCK RELEASED": "Kilit bırakıldı",
    "SLEWING TO TARGET": "Hedefe dönülüyor", "TARGET CLEARED": "Hedef temizlendi",
    "SWITCHING TARGET": "Hedef değiştiriliyor", "Patrol runs while AUTO-FOLLOW is on": "Devriye yalnızca takip açıkken çalışır",
    "PATROL POINTS CLEARED (sweeps full range)": "Devriye noktaları temizlendi (tüm aralık taranır)",
    "Auto calibration needs the board connected": "Otomatik kalibrasyon için kart bağlı olmalı",
    "CAL: cancelled": "Kalibrasyon: iptal edildi", "FAILED - see log": "BAŞARISIZ - günlüğe bak",
    "CAL: no changes applied": "Kalibrasyon: değişiklik yapılmadı", "LIMITS RESET": "Sınırlar sıfırlandı",
    "Click the laser dot on the video (TEST FIRE turns the laser on)":
        "Videoda lazer noktasına tıkla (Deneme atışı lazeri açar)",
    "AIM POINT reset to center": "Nişan noktası merkeze sıfırlandı",
    "CALIBRATION START - keep the scene still": "Kalibrasyon başladı - sahneyi sabit tut",
    "NO CAMERA FRAME - aborted": "Kamera görüntüsü yok - durduruldu",
    "LASER CAL - point at a matte surface 1-3 m away": "Lazer kalibrasyonu - 1-3 m uzaktaki mat bir yüzeye çevir",
    "LASER DOT NOT FOUND - check wiring/room light, or set aim point by clicking":
        "Lazer noktası bulunamadı - kabloları / ortam ışığını kontrol et ya da tıklayarak ayarla",
    "LINK CLOSED": "Bağlantı kapatıldı", "BOARD READY - LINK ONLINE": "Kart hazır - bağlantı kuruldu",
    "NO READY FROM BOARD - is the firmware uploaded?": "Karttan READY gelmedi - yazılım yüklendi mi?",
    "CAMERA SIGNAL LOST": "Kamera sinyali kayboldu",
    "ON": "AÇIK", "OFF": "KAPALI", "MOTION": "HAREKET", "TARGET": "HEDEF", "COLOR": "RENK", "FACE": "YÜZ", "ARMED": "KURULU", "ENABLED": "AÇIK", "DISABLED (pan-only)": "KAPALI (yalnızca yatay)",
}

# (English regex, Turkish template). Groups are translated too, so "ON"/"OFF" etc. follow.
_PATTERNS = [(re.compile(a), b) for a, b in [
    (r"Port (\S+) not found, using (\S+)", "{0} portu bulunamadı, {1} kullanılıyor"),
    (r"KEY (\S+) was bound to (\S+) - unbound it", "{0} tuşu {1} için atanmıştı - kaldırıldı"),
    (r"KEY (\S+) = (.*)", "TUŞ {0} = {1}"),
    (r"LOCK LED \(manual\) (ON|OFF)", "Kilit LED'i (manuel) {0}"),
    (r"MODE (\w+)", "MOD {0}"),
    (r"AUTO-FOLLOW (ON|OFF)", "Takip {0}"),
    (r"LASER (ARMED|SAFE)", "Lazer {0}"),
    (r"LASER TEST (ON|OFF)", "Lazer denemesi {0}"),
    (r"TARGET DESIGNATED @ (.*)", "Hedef seçildi @ {0}"),
    (r"COLOR SAMPLED @ (.*)", "Renk alındı @ {0}"),
    (r"PATROL (ON|OFF)", "Devriye {0}"),
    (r"Patrol point (\d+): pan (.*)", "Devriye noktası {0}: yatay {1}"),
    (r"Points: (.*)", "Noktalar: {0}"),
    (r"TILT SERVO (ENABLED|DISABLED \(pan-only\))", "Eğim servosu {0}"),
    (r"CAL: applied - (.*)", "Kalibrasyon uygulandı - {0}"),
    (r"CAL: aim point (.*)", "Kalibrasyon: nişan noktası {0}"),
    (r"CAL: (.*)", "Kalibrasyon: {0}"),
    (r"(\S+) must be below center", "{0} merkezin altında olmalı"),
    (r"(\S+) must be above center", "{0} merkezin üstünde olmalı"),
    (r"AIM POINT set by click (.*)", "Nişan noktası tıklamayla ayarlandı {0}"),
    (r"SNAPSHOT (.*)", "Görüntü {0}"),
    (r"CAMERA (\d+) ONLINE (.*)", "Kamera {0} açık {1}"),
    (r"CAMERA (\d+) UNAVAILABLE", "Kamera {0} kullanılamıyor"),
    (r"LINK FAIL (\S+): (.*)", "Bağlantı hatası {0}: {1}"),
    (r"OPEN (\S+) @ (\d+) - waiting for board reset", "{0} @ {1} açıldı - kartın yeniden başlaması bekleniyor"),
    (r"WRITE FAIL: (.*)", "Yazma hatası: {0}"),
    (r"LINK LOST: (.*)", "Bağlantı koptu: {0}"),
    (r"VISION ERROR: (.*)", "Görüntü işleme hatası: {0}"),
    (r"Calibrating: (.*)", "Kalibre ediliyor: {0}"),
    (r"Board (\w+)", "Kart {0}"),
    (r"(\w+) · (following|not following)", "{0} · {1}"),
    (r"NOT ENOUGH IMAGE SHIFT for (.*?) - aim at a detailed, still scene \(not a blank wall\) and retry",
     "{0} için yeterli görüntü kayması yok - detaylı, sabit bir sahneye çevirip tekrar dene"),
]]
