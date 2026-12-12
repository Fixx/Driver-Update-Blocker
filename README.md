# Sürücü Kilidi / Driver Lock

> **Dil / Language:** [Türkçe](#türkçe) | [English](#english)

---

<a id="türkçe"></a>
## Türkçe — Sürücü Kilidi (Driver Lock)

Bu küçük program, **yalnızca seçtiğin donanım** için Windows'un sürücüyü otomatik olarak değiştirmesini / güncellemesini engeller.

Örnek senaryoda: **Realtek ALC1220** ses yongasında kurulu olan **AAF Optimus** (veya özel/eski bir) sürücüyü kilitler; Windows Update artık bu cihaza Microsoft/Realtek imzalı başka bir sürücü kuramaz. İstediğin an tek tuşla **her şeyi eski haline döndürebilirsin**.

### Dil Seçeneği (TR / EN)

- Arayüzün sağ üst köşesindeki **`TR | EN`** düğmeleriyle Türkçe ve İngilizce arasında anında geçiş yapabilirsin.
- Seçimin `driver_lock_state.json` dosyasına kaydedilir ve sonraki açılışlarda hatırlanır (ilk açılışta Windows diline göre otomatik seçilir).
- Komut satırından `--lang tr` veya `--lang en` parametresiyle de dil seçilebilir.

### Hızlı başlangıç

1. **`SurucuKilidi.exe`** dosyasını çift tıkla (UAC penceresinde "Evet" de).
   Python gerekmez; tek dosya, her şey içinde.
   *(Python kuruluysa `SozcuKilitle.bat` veya `python driver_lock.py` de olur.)*
2. Üstteki renkli bant durumu gösterir: **KIRMIZI = koruma yok**, **YEŞİL = koruma aktif**.
3. Listede **Realtek(R) Audio** (veya korumak istediğin ses aygıtı) satırını seç.
4. **Kilitle** butonuna bas.

Bu kadar. Artık Windows Update / başka bir yol o cihaza yeni sürücü kuramaz.

### Ekranda ne görüyorsun?

| Alan | Anlamı |
|---|---|
| Renkli bant | `KORUMA AKTİF` (yeşil) / `KORUMA YOK` (kırmızı) / `KİLİT VAR AMA SÜRÜCÜ DEĞİŞMİŞ` (sarı) |
| Koruma durumu | Kaç donanım ID'sinin yasaklı olduğu |
| Hedef aygıt | Seçili ses aygıtının adı |
| Şu anki sürücü | Cihaza kurulu sürücünün sağlayıcısı, sürümü ve INF dosyası |
| Kilitleme anındaki sürücün | Kilitlerken yedeklediğimiz sürücü; kurulu olanla karşılaştırılır |
| Yasaklı donanım ID | Windows'a "kurma" denilen ID'lerin tam listesi |
| Zaten kurulu cihazları sökme | `DenyDeviceIDsRetroactive` değeri; **HAYIR - güvenli** olmalı |
| Otomatik denetim görevi | Saatlik bekçi görevinin kurulu olup olmadığı |
| Windows Update sürücü araması | Global ayar (bu program için değiştirilmesi gerekmez) |

Ekran 5 saniyede bir kendini yeniler; sağdaki butonlar:

- **Kilitle** – seçili cihazı korumaya alır (sürücü bilgisi yedeklenir)
- **Kilidi Kaldır (Geri Al)** – yalnızca bizim yazdığımız kayıtları siler
- **10 Dakika Geçici Aç** – kendi sürücünü kurman için kilidi geçici kaldırır, süresi dolunca geri koyar
- **Sürücümü Geri Yükle** – Windows sürücünü değiştirdiyse kayıtlı paketi `pnputil` ile geri kurar
- **Şimdi Denetle** – kilit + sürücü kontrolü (bir şey değiştirmez)
- **Otomatik Denetim** – saatlik bekçi görevini kurar/siler
- **Politikayı Yenile** – `gpupdate /force`
- **Masaüstü Kısayolu** – yönetici olarak açılan kısayol oluşturur

### Ne yapıyor? (teknik olarak)

Windows'un kendi resmî ilkesi olan **Aygıt Yükleme Kısıtlamaları**nı kullanır:

```text
HKLM\SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions
    DenyDeviceIDs                = 1   (REG_DWORD)  -> kısıtlama AÇIK
    DenyDeviceIDsRetroactive     = 0   (REG_DWORD)  -> ZATEN KURULU cihazı SÖKME
    \DenyDeviceIDs
        "1" = HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3&REV_1001
        "2" = HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3
```

Önemli noktalar:

- Listeye **sadece o cihazın donanım ID'leri** yazılır. Anakartın ses yongası dışındaki hiçbir aygıt (ekran kartı sesiyse bile ayrı ID'dir) etkilenmez.
- `DenyDeviceIDsRetroactive = 0` **kritiktir**: bu 1 bırakılırsa Windows "zaten kurulu olan" cihazı da kaldırır. Program bunu otomatik 0 yapar.
- Mevcut sürücüne dokunulmaz; sadece yeni sürücü **kurulumu** engellenir.
- Yazılan her değer `driver_lock_state.json` içinde kayıt altına alınır; **Kilidi Kaldır** yalnızca bizim yazdıklarımızı siler, başka politikalara dokunmaz.

Etki anında geçer (cihaz kurulum motoru bu anahtarları kurulum sırasında okur). Emin olmak istersen **Politikayı Yenile** butonuna basabilir, komut satırından `python driver_lock.py --gpupdate` çalıştırabilir veya bilgisayarı yeniden başlatabilirsin.

### Kendi sürücünü tekrar kurmak istersen

Kilitliyken **hiçbir** sürücü kurulamaz (kendi özel sürücü kurulumun da engellenir). Bu yüzden:

1. Cihazı seç → **10 Dakika Geçici Aç** butonuna bas.
2. Kendi sürücünün (ör. AAF Optimus) kurulumunu yap.
3. 10 dakika sonunda program kilidi **otomatik geri koyar**.

### Windows sürücüyü değiştirmişse

**Sürücümü Geri Yükle** butonu, kilitleme anında kaydedilen sürücü paketini (ör. `C:\Windows\INF\oem2.inf`) `pnputil` ile geri kurar. Gerekirse kilidi geçici açıp kurulumdan sonra geri koyar.

### Otomatik denetim (isteğe bağlı)

**Otomatik Denetim** butonu, Zamanlanmış Görevlere saatte bir çalışan bir görev (`DriverLockWatchdog`) ekler: kilit kaybolduysa geri koyar, sürücün değiştiyse senin paketini geri kurar. Kayıt dosyası: `driver_lock_watchdog.log`. Aynı buton görevi siler.

### Komut satırı (arayüz olmadan)

Aynı komutlar hem `SurucuKilidi.exe` hem `driver_lock.py` için geçerlidir:

```text
SurucuKilidi.exe --lang tr|en        arayüz ve çıktı dilini seç
SurucuKilidi.exe --list              ses cihazlarını listele
SurucuKilidi.exe --status            kilit + politika durumu
SurucuKilidi.exe --block             Realtek ses cihazını kilitle
SurucuKilidi.exe --unblock           kilidi kaldır (geri al)
SurucuKilidi.exe --unblock-all       tüm kilitleri kaldır
SurucuKilidi.exe --check             sürücün hâlâ yerinde mi?
SurucuKilidi.exe --restore           kayıtlı sürücü paketini geri yükle
SurucuKilidi.exe --temp-unlock 10    10 dakikalığına kilidi aç
SurucuKilidi.exe --watchdog install|remove|status
SurucuKilidi.exe --wu-drivers on|off|status   (TÜM sistemi etkiler!)
SurucuKilidi.exe --shortcut          masaüstüne kısayol ekle
SurucuKilidi.exe --gpupdate          politikayı hemen yenile
SurucuKilidi.exe --id "HDAUDIO\..." --block    belirli cihazı kilitle
SurucuKilidi.exe --block --dry-run             hiçbir şey yazmadan dene
```

Python ile de aynı şekilde çalışır: `python driver_lock.py --status`

> Not: Yazılı bir komut vermeden çift tıklarsan konsol penceresi otomatik gizlenir, sadece arayüz açılır. Komut satırından kullanırsan çıktı terminalde görünür.

### Tamamen geri alma / kaldırma

1. Programı yönetici olarak aç → cihazı seç → **Kilidi Kaldır (Geri Al)** (veya: `python driver_lock.py --unblock-all`).
2. Otomatik denetim görevi kurduysan: `python driver_lock.py --watchdog remove`.
3. Bu klasörü sil.

Doğrulama: `python driver_lock.py --status` çıktısında *"Yasaklanan donanım ID'si yok."* yazmalı ve *Kısıtlama politikası: KAPALI* olmalıdır.

### Sık sorulanlar

- **Başka cihazlar etkilenir mi?** Hayır. Yalnızca listeye yazdığın donanım ID'si engellenir. NVIDIA'nın ses cihazı ayrı ID'ye sahiptir, etkilenmez.
- **Denetim Masası → Aygıt Yükleme Ayarları → "Hayır" demek yetmiyor mu?** O ayar tüm sistemi etkiler ve Windows büyük güncellemelerde sıfırlayabiliyor; üstelik sürücü güncellemelerini garanti engellemez. Buradaki yöntem sadece senin ses yongasına özel olduğu için daha güvenli ve kalıcıdır.
- **Windows "Aygıt yüklenemiyor" hatası mı veriyor?** Bu, kilidin çalıştığı anlamına gelir: Windows o cihaza sürücü kurmaya çalışıyor ama engelleniyor. Kendi sürücünü kurmak için **10 Dakika Geçici Aç** kullan.
- **Programı açınca "Yönetici değilsin" uyarısı:** Kayıt defterine yazmak için yönetici yetkisi gerekir; `SozcuKilitle.bat` veya sağ tık "Yönetici olarak çalıştır" bunu sağlar.
- **Aygıt Yöneticisi'nden cihazı "sürücüyü sil" ile kaldırma!** Kilit açıkken Windows yeniden sürücü kuramaz ve ses gider. Önce **10 Dakika Geçici Aç** yap.

### Kendi kendini test etmesi (isteğe bağlı)

Programın kilit/geri-al mantığını sistemine dokunmadan doğrulamak için:

```text
python test_lock_logic.py
```

Bu test tüm işlemleri `HKCU\Software\_TestLock` altında yapar, sonunda temizler ve `SONUC: 0 hata` yazmalıdır.

### Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `SurucuKilidi.exe` | programın tek dosyalık hali (Python gerekmez, simgesi dahil) |
| `driver_lock.py` | programın kaynak kodu (Python, standart kütüphane dışı bağımlılık yok) |
| `SozcuKilitle.bat` | exe yoksa Python ile başlatan kısayol |
| `app.ico` | programın simgesi |
| `make_icon.py` | `app.ico` dosyasını üreten betik (simge değiştirmek istersen) |
| `driver_lock_state.json` | hangi değeri biz yazdık + sürücü yedeği + dil tercihi |
| `driver_lock_watchdog.log` | otomatik denetim görevinin günlüğü |
| `test_lock_logic.py` | mantığı kendi kendine test eden betik |

Exe'yi yeniden derlemek istersen:

```text
pip install pyinstaller
python make_icon.py
pyinstaller --onefile --name SurucuKilidi --icon app.ico --add-data "app.ico;." driver_lock.py
```

> İmzasız bir exe olduğu için Windows SmartScreen ilk çalıştırmada "Windows korudu" diyebilir: **Daha fazla bilgi → Yine de çalıştır** yeterli.

---

<a id="english"></a>
## English — Driver Lock (Sürücü Kilidi)

This lightweight tool prevents Windows from automatically replacing or updating the driver for **only the hardware device you choose**.

For example, if you use a custom or specific driver (such as **AAF Optimus** on a **Realtek ALC1220** audio chip), locking that device stops Windows Update from overwriting it with a Microsoft/Realtek inbox driver. You can **revert everything cleanly** with a single click at any time.

### Language Support (TR / EN)

- Switch instantly between **Turkish (`TR`)** and **English (`EN`)** using the **`TR | EN`** toggle in the top-right corner of the window.
- Your preference is saved to `driver_lock_state.json` and remembered across restarts (on first launch, it auto-detects your Windows UI language).
- You can also force a language from the command line using `--lang en` or `--lang tr`.

### Quick Start

1. Double-click **`SurucuKilidi.exe`** (click "Yes" on the UAC prompt).
   No Python installation is required; everything is bundled in a single executable.
   *(If Python is installed, you can also run `SozcuKilitle.bat` or `python driver_lock.py`.)*
2. The top colored banner shows your status: **RED = no protection**, **GREEN = protection active**.
3. Select **Realtek(R) Audio** (or the audio device you want to protect) from the list.
4. Click **Lock Device**.

That's it. Windows Update and automatic driver installers can no longer install a new driver for that device.

### UI Overview

| Field | Meaning |
|---|---|
| Colored banner | `PROTECTION ACTIVE` (green) / `NO PROTECTION` (red) / `LOCKED BUT DRIVER CHANGED` (amber) |
| Protection status | Number of hardware IDs currently blocked |
| Target device | Name of the selected audio device |
| Current driver | Provider, version, and INF file currently active on the device |
| Locked driver snapshot | Driver recorded when locking; compared against the active driver |
| Blocked hardware IDs | Exact hardware IDs added to Windows' deny policy |
| Remove installed devices | `DenyDeviceIDsRetroactive` value; should be **NO - safe** (`0`) |
| Auto-check task | Whether the hourly scheduled watchdog task is installed |
| Windows Update driver search | Global setting (not required for this tool to work) |

The UI refreshes automatically every 5 seconds; action buttons on the right:

- **Lock Device** – blocks new driver installations for the selected device and saves a driver snapshot
- **Unlock (Revert)** – removes only the registry entries written by this program
- **Temp Unlock (10 min)** – temporarily removes the lock so you can install your own driver, then re-locks automatically after 10 minutes
- **Restore My Driver** – if Windows managed to change your driver, reinstalls your saved package via `pnputil`
- **Check Now** – verifies lock and driver integrity (read-only check)
- **Auto-Check** – installs or removes the hourly background watchdog task
- **Refresh Policy** – runs `gpupdate /force`
- **Desktop Shortcut** – creates an elevated desktop shortcut

### How It Works (Technical Details)

It uses Windows' official **Device Installation Restrictions** Group Policy keys:

```text
HKLM\SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions
    DenyDeviceIDs                = 1   (REG_DWORD)  -> restriction ON
    DenyDeviceIDsRetroactive     = 0   (REG_DWORD)  -> DO NOT remove already-installed devices
    \DenyDeviceIDs
        "1" = HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3&REV_1001
        "2" = HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3
```

Key details:

- Only the selected device's **hardware IDs** are added. No other devices (such as NVIDIA/AMD HDMI audio, which have separate hardware IDs) are affected.
- `DenyDeviceIDsRetroactive = 0` is **critical**: if set to `1`, Windows may uninstall an already-installed device. This tool explicitly enforces `0`.
- Your existing driver is untouched; only **new driver installations** are blocked.
- Every change is tracked in `driver_lock_state.json`; **Unlock (Revert)** removes only entries added by this tool and preserves any pre-existing system policies.

Changes take effect immediately (Windows reads these keys during driver installation). To be extra sure, click **Refresh Policy**, run `python driver_lock.py --gpupdate`, or reboot.

### Reinstalling Your Own Driver

While locked, **no** driver can be installed for that device (including your own custom installer). Therefore:

1. Select the device → click **Temp Unlock (10 min)**.
2. Run your custom driver installer (e.g., AAF Optimus).
3. Keep the app open; after 10 minutes it **automatically re-applies the lock**.

### If Windows Already Replaced Your Driver

Click **Restore My Driver** to reinstall the saved driver package (e.g., `C:\Windows\INF\oem2.inf`) via `pnputil`. If the device is currently locked, the tool temporarily unlocks it, installs the package, and re-locks it afterward.

### Automatic Watchdog (Optional)

Click **Auto-Check** to register an hourly Windows Scheduled Task (`DriverLockWatchdog`): if the lock is missing, it re-applies it; if your driver changed, it restores your saved package. Logs are written to `driver_lock_watchdog.log`. Clicking the same button again removes the task.

### Command-Line Usage (Headless)

All flags work with both `SurucuKilidi.exe` and `driver_lock.py`:

```text
SurucuKilidi.exe --lang en|tr        set UI and CLI output language
SurucuKilidi.exe --list              list audio devices
SurucuKilidi.exe --status            show lock + policy status
SurucuKilidi.exe --block             lock the Realtek audio device
SurucuKilidi.exe --unblock           remove lock (revert)
SurucuKilidi.exe --unblock-all       remove all locks
SurucuKilidi.exe --check             verify driver is unchanged
SurucuKilidi.exe --restore           restore saved driver package
SurucuKilidi.exe --temp-unlock 10    temporarily unlock for 10 minutes
SurucuKilidi.exe --watchdog install|remove|status
SurucuKilidi.exe --wu-drivers on|off|status   (affects the ENTIRE system!)
SurucuKilidi.exe --shortcut          create desktop shortcut
SurucuKilidi.exe --gpupdate          refresh policy immediately
SurucuKilidi.exe --id "HDAUDIO\..." --block    lock a specific device
SurucuKilidi.exe --block --dry-run             preview without writing
```

Works identically with Python: `python driver_lock.py --status`

> Note: Double-clicking the `.exe` without arguments automatically hides the console window and opens only the GUI. Running it from a terminal prints CLI output directly in the terminal.

### Complete Uninstall / Revert

1. Open the app as Administrator → select the device → **Unlock (Revert)** (or run `python driver_lock.py --unblock-all`).
2. If you enabled the hourly watchdog: `python driver_lock.py --watchdog remove`.
3. Delete this folder.

Verification: `python driver_lock.py --status` should report *"No blocked hardware IDs."* and *Restriction policy: OFF*.

### FAQ

- **Will other devices be affected?** No. Only the hardware IDs of the selected device are blocked. GPU audio devices have separate hardware IDs and remain unaffected.
- **Isn't Control Panel → Device Installation Settings → "No" enough?** That setting is system-wide, can be reset by major Windows feature updates, and does not reliably block driver updates. Targeting only your device's hardware IDs via policy is safer and persistent.
- **Windows shows "Device cannot be installed"?** That means the lock is working: Windows tried to install a driver for the locked device and was blocked. Use **Temp Unlock (10 min)** when you want to install your own driver.
- **"Not Administrator" warning:** Writing to `HKLM\SOFTWARE\Policies` requires elevation. Run as Administrator or use `SozcuKilitle.bat`.
- **Do not use "Uninstall device (Delete driver)" in Device Manager while locked!** While locked, Windows cannot reinstall a driver and you will lose audio. Use **Temp Unlock (10 min)** first.

### Self-Test (Optional)

To verify the lock/revert and localization logic without touching system registry keys:

```text
python test_lock_logic.py
```

All test writes go to `HKCU\Software\_TestLock` and are cleaned up afterward (`SONUC: 0 hata`).

### Files

| File | Purpose |
|---|---|
| `SurucuKilidi.exe` | standalone single-file executable (no Python needed, icon included) |
| `driver_lock.py` | source code (pure Python standard library, no external dependencies) |
| `SozcuKilitle.bat` | launcher that opens the exe or falls back to Python |
| `app.ico` | application icon |
| `make_icon.py` | script that generates `app.ico` |
| `driver_lock_state.json` | tracked registry changes, driver snapshot, and language preference |
| `driver_lock_watchdog.log` | hourly watchdog task log |
| `test_lock_logic.py` | isolated self-test script |

To rebuild the executable from source:

```text
pip install pyinstaller
python make_icon.py
pyinstaller --onefile --name SurucuKilidi --icon app.ico --add-data "app.ico;." driver_lock.py
```

> Because the executable is unsigned, Windows SmartScreen may show a prompt on first launch: click **More info → Run anyway**.
