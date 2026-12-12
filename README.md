# Sürücü Kilidi (Driver Lock)

Bu küçük program, **yalnızca seçtiğin donanım** için Windows'un sürücüyü
otomatik olarak değiştirmesini/güncellemesini engeller.

Senin senaryonda: **Realtek ALC1220** ses yongasında kurulu olan **AAF Optimus**
sürücüsünü kilitler; Windows Update artık bu cihaza Microsoft/Realtek imzalı
başka bir sürücü kuramaz. İstediğin an tek tuşla **her şeyi eski haline
döndürebilirsin**.

---

## Hızlı başlangıç

1. **`SurucuKilidi.exe`** dosyasını çift tıkla (UAC'de "Evet" de).
   Python gerekmez; tek dosya, her şey içinde.
   *(Python kuruluysa `SozcuKilitle.bat` veya `python driver_lock.py` de olur.)*
2. Üstteki renkli bant durumu gösterir: **KIRMIZI = koruma yok**, **YEŞİL = koruma aktif**.
3. Listede **Realtek(R) Audio** satırını seç (donanım ID'sinde `DEV_1220` yazar).
4. **Kilitle** butonuna bas.

Bu kadar. Artık Windows Update / başka bir yol o cihaza yeni sürücü kuramaz.

## Ekranda ne görüyorsun?

| Alan | Anlamı |
|---|---|
| Renkli bant | `KORUMA AKTIF` (yeşil) / `KORUMA YOK` (kırmızı) / `KILIT VAR AMA SURUCU DEGISMIS` (sarı) |
| Koruma durumu | Kaç donanım ID'sinin yasaklı olduğu |
| Şu anki sürücü | Cihaza kurulu sürücünün sağlayıcısı, sürümü ve INF dosyası |
| Kilitleme anındaki sürücün | Kilitlerken yedeklediğimiz sürücü; kurulu olanla karşılaştırılır |
| Yasaklı donanım ID | Windows'a "kurma" denilen ID'lerin tam listesi |
| Zaten kurulu cihazları sökme | `DenyDeviceIDsRetroactive` değeri; **HAYIR - güvenli** olmalı |
| Otomatik denetim görevi | Saatlik bekçi görevinin kurulu olup olmadığı |
| Windows Update sürücü araması | Global ayar (bu programa gerek yoktur) |

Ekran 5 saniyede bir kendini yeniler; sağdaki butonlar:

- **Kilitle** – seçili cihazı korumaya alır (sürücü bilgisi yedeklenir)
- **Kilidi Kaldır (Geri Al)** – yalnızca bizim yazdığımız kayıtları siler
- **10 Dakika Geçici Aç** – kendi sürücünü kurman için kilidi geçici kaldırır, süresi dolunca geri koyar
- **Sürücümü Geri Yükle** – Windows sürücünü değiştirdiyse kayıtlı paketi `pnputil` ile geri kurar
- **Şimdi Denetle** – kilit + sürücü kontrolü (bir şey değiştirmez)
- **Otomatik Denetim** – saatlik bekçi görevini kurar/siler
- **Politikayı Yenile** – `gpupdate /force`
- **Masaüstü Kısayolu** – yönetici olarak açılan kısayol oluşturur

---

## Ne yapıyor? (teknik olarak)

Windows'un kendi resmî ilkesi olan **Aygıt Yükleme Kısıtlamaları**nı kullanır:

```
HKLM\SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions
    DenyDeviceIDs                = 1   (REG_DWORD)  -> kısıtlama AÇIK
    DenyDeviceIDsRetroactive     = 0   (REG_DWORD)  -> ZATEN KURULU cihazı SÖKME
    \DenyDeviceIDs
        "1" = HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3&REV_1001
        "2" = HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3
```

Önemli noktalar:

- Listeye **sadece o cihazın donanım ID'leri** yazılır. Anakartın ses yongası
  dışındaki hiçbir aygıt (ekran kartı sesiyse bile ayrı ID'dir) etkilenmez.
- `DenyDeviceIDsRetroactive = 0` **kritiktir**: bu 1 bırakılırsa Windows
  "zaten kurulu olan" cihazı da kaldırır. Program bunu otomatik 0 yapar.
- Mevcut sürücüne dokunulmaz; sadece yeni sürücü **kurulumu** engellenir.
- Yazılan her değer `driver_lock_state.json` içinde kayıt altına alınır;
  **Kilidi Kaldır** yalnızca bizim yazdıklarımızı siler, başka politikalara
  dokunmaz.

Etki anında geçer (cihaz kurulum motoru bu anahtarları kurulum sırasında okur).
Emin olmak istersen: **Simdi Denetle** yerine komut satırından
`python driver_lock.py --gpupdate` çalıştır veya bilgisayarı yeniden başlat.

---

## Kendi sürücünü tekrar kurmak istersen

Kilitliyken **hiçbir** sürücü kurulamaz (kendi AAF Optimus kurulumun da engellenir).
Bu yüzden:

1. Cihazı seç → **Gecici Aç (10 dk)** butonuna bas.
2. AAF Optimus kurulumunu yap.
3. 10 dakika sonunda program kilidi **otomatik geri koyar**.

## Windows sürücüyü değiştirmişse

**Surucumu Geri Yukle** butonu, kilitleme anında kaydedilen sürücü paketini
(ör. `C:\Windows\INF\oem2.inf`) `pnputil` ile geri kurar. Gerekirse kilidi
geçici açıp kurulumdan sonra geri koyar.

## Otomatik denetim (isteğe bağlı)

**Otomatik Denetim Gorevi** butonu, Zamanlanmış Görevlere saatte bir çalışan
bir görev ekler: kilit kaybolduysa geri koyar, sürücün değiştiyse senin
paketini geri kurar. Kayıt dosyası: `driver_lock_watchdog.log`.
Aynı buton görevi siler.

---

## Komut satırı (arayüz olmadan)

Aynı komutlar hem `SurucuKilidi.exe` hem `driver_lock.py` için geçerlidir:

```
SurucuKilidi.exe --list            ses cihazlarını listele
SurucuKilidi.exe --status          kilit + politika durumu
SurucuKilidi.exe --block           Realtek ses cihazını kilitle
SurucuKilidi.exe --unblock         kilidi kaldır (geri al)
SurucuKilidi.exe --unblock-all     tüm kilitleri kaldır
SurucuKilidi.exe --check           sürücün hâlâ yerinde mi?
SurucuKilidi.exe --restore         kayıtlı sürücü paketini geri yükle
SurucuKilidi.exe --temp-unlock 10  10 dakikalığına kilidi aç
SurucuKilidi.exe --watchdog install|remove|status
SurucuKilidi.exe --wu-drivers on|off|status   (TÜM sistemi etkiler!)
SurucuKilidi.exe --shortcut        masaüstüne kısayol ekle
SurucuKilidi.exe --gpupdate        politikayı hemen yenile
SurucuKilidi.exe --id "HDAUDIO\..." --block    belirli cihazı kilitle
SurucuKilidi.exe --block --dry-run             hiçbir şey yazmadan dene
```

Python ile de aynı şekilde çalışır: `python driver_lock.py --status`

> Not: Yazılı bir komut vermeden çift tıklarsan konsol penceresi otomatik gizlenir,
> sadece arayüz açılır. Komut satırından kullanırsan çıktı terminalde görünür.

## Tamamen geri alma / kaldırma

1. Programı yönetici olarak aç → cihazı seç → **Kilidi Kaldir (Geri Al)**.
   veya: `python driver_lock.py --unblock-all`
2. Otomatik denetim görevi kurduysan: `python driver_lock.py --watchdog remove`
3. Bu klasörü sil.

Doğrulama: `python driver_lock.py --status` çıktısında
*"Yasaklanan donanim ID'si yok."* yazmalı ve
*Kisitlama politikasi: kapali* olmalı.

## Sık sorulanlar

- **Başka cihazlar etkilenir mi?** Hayır. Yalnızca listeye yazdığın donanım ID'si
  engellenir. NVIDIA'nın ses cihazı ayrı ID'ye sahiptir, etkilenmez.
- **Denetim Masası → Aygıt Yükleme Ayarları → "Hayır" demek yetmiyor mu?**
  O ayar tüm sistemi etkiler ve Windows büyük güncellemelerde sıfırlayabiliyor;
  üstelik sürücü güncellemelerini garanti engellemez. Buradaki yöntem sadece
  senin ses yongasına özel olduğu için daha güvenli ve kalıcıdır.
- **Windows "Aygıt yüklenemiyor" hatası mı veriyor?** Bu, kilidin çalıştığı
  anlamına gelir: Windows o cihaza sürücü kurmaya çalışıyor ama engelleniyor.
  Kendi sürücünü kurmak için **Gecici Aç (10 dk)** kullan.
- **Programı açınca "Yönetici değilsin" uyarısı:** Kayıt defterine yazmak için
  yönetici yetkisi gerekir; `SozcuKilitle.bat` bunu otomatik yapar.
- **Aygıt Yöneticisi'nden cihazı "sürücüyü sil" ile kaldırma!** Kilit açıkken
  Windows yeniden sürücü kuramaz ve ses gider. Önce **Gecici Aç (10 dk)** yap.

## Kendi kendini test etmesi (isteğe bağlı)

Programın kilit/geri-al mantığını sistemine dokunmadan doğrulamak için:

```
python test_lock_logic.py
```

Bu test tüm işlemleri `HKCU\Software\_TestLock` altında yapar, sonunda temizler
ve `SONUC: 0 hata` yazmalıdır.

## Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `SurucuKilidi.exe` | programın tek dosyalık hali (Python gerekmez, simgesi dahil) |
| `driver_lock.py` | programın kaynak kodu (Python, ek kütüphane gerekmez) |
| `SozcuKilitle.bat` | exe yoksa Python ile başlatan kısayol |
| `app.ico` | programın simgesi |
| `make_icon.py` | `app.ico` dosyasını üreten betik (simge değiştirmek istersen) |
| `driver_lock_state.json` | hangi değeri biz yazdık + sürücü yedeği (geri alma kaydı) |
| `driver_lock_watchdog.log` | otomatik denetim görevinin günlüğü |
| `test_lock_logic.py` | mantığı kendi kendine test eden betik |

Exe'yi yeniden derlemek istersen:

```
pip install pyinstaller
python make_icon.py
pyinstaller --onefile --name SurucuKilidi --icon app.ico --add-data "app.ico;." driver_lock.py
```

> İmzasız bir exe olduğu için Windows SmartScreen ilk çalıştırmada "Windows korudu"
> diyebilir: **Daha fazla bilgi → Yine de çalıştır** yeterli.

