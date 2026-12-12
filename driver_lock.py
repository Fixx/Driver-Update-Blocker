#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Surucu Kilidi (Driver Lock)
===========================
Belirli bir donanim (orn. Realtek ALC1220 ses yongasi) icin Windows'un
surucuyu otomatik olarak degistirmesini / guncellemesini engeller.

Nasil calisir?
--------------
Windows'un resmi "Aygit Yukleme Kisitlamalari" ilkesi kullanilir:

    HKLM\\SOFTWARE\\Policies\\Microsoft\\Windows\\DeviceInstall\\Restrictions
        DenyDeviceIDs            REG_DWORD = 1   (kisitlama acik)
        DenyDeviceIDsRetroactive REG_DWORD = 0   (zaten kurulu cihazi SOKME)
        \\DenyDeviceIDs           "1","2",... REG_SZ = engellenen donanim ID'leri

Yalnizca sectigin cihazin donanim ID'leri listeye eklenir; baska hicbir
aygit etkilenmez. Mevcut surucune dokunulmaz, sadece Windows'un yeni bir
surucu kurmasi engellenir.

Tum degisiklikler driver_lock_state.json dosyasinda kayit altina alinir ve
"Kilidi Kaldir" ile tamamen geri alinabilir.

Kullanim:
    python driver_lock.py                -> grafik arayuz
    python driver_lock.py --list         -> ses cihazlarini listele
    python driver_lock.py --status       -> kilit durumunu goster
    python driver_lock.py --block        -> cihazi kilitle
    python driver_lock.py --unblock      -> kilidi kaldir (geri al)
    python driver_lock.py --check        -> surucun hala yerinde mi kontrol et
    python driver_lock.py --help         -> tum komutlar
"""

import argparse
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta

import winreg

APP_NAME = "Surucu Kilidi"
APP_VERSION = "2.1"

SUPPORTED_LANGS = ("tr", "en")
CURRENT_LANG = "tr"


def detect_system_lang():
    try:
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        if (lang_id & 0xFF) == 0x1F:  # LANG_TURKISH
            return "tr"
    except Exception:
        pass
    return "en"


STRINGS = {
    "tr": {
        "app_name": "Sürücü Kilidi",
        "win_title": "%s v%s  -  Windows'un sürücüyü değiştirmesini engelle",
        "err_no_hwids": "Bu aygıtın donanım ID'si bulunamadı.",
        "log_already_listed": "  zaten listeye ekli: %s",
        "log_added": "  eklendi [%s] = %s",
        "log_removed": "  silindi [%s] = %s",
        "log_remove_warn": "  UYARI: [%s] silinemedi (yetki mi?)",
        "log_old_removed": "  eski değer kaldırıldı: %s",
        "log_old_restored": "  eski değer geri yazıldı: %s = %s",
        "log_subkey_deleted": "  alt anahtar silindi: DenyDeviceIDs",
        "err_no_media": "Ses sınıfında (MEDIA) hiç aygıt bulunamadı.",
        "err_no_match": "Eşleşen aygıt yok: %s",
        "log_auto_picked": "Otomatik seçilen aygıt: %s",
        "log_no_realtek": "UYARI: Realtek ses aygıtı bulunamadı, ilk aygıt seçiliyor: %s",
        "err_no_inf": "Geri yüklenecek sürücü paketi (oemXX.inf) kayıtlı değil. Kendi sürücünü kendin kurman gerekiyor.",
        "err_inf_missing": "%s sürücü deposunda bulunamadı. Kendi sürücünü (ör. AAF Optimus) tekrar kurman gerekiyor.",
        "log_temp_unlock_restore": "Kilit geçici olarak kaldırılıyor (sürücü kurulumu için)...",
        "log_restoring": "Sürücü geri yükleniyor: %s",
        "log_relocking": "Kilit yeniden uygulanacak...",
        "log_no_entries": "Kayıtlı kilit yok. Önce --block ile bir aygıt kilitle.",
        "log_dev_missing": "UYARI: kayıtlı aygıt artık bulunamadı: %s",
        "log_lock_lost": "UYARI: kilit kaybolmuş (%s) -> yeniden uygulanacak",
        "log_relock_fail": "Kilit yeniden konamadı: %s",
        "log_driver_changed": "SÜRÜCÜ DEĞİŞMİŞ: %s | seninki: %s %s (%s) | şimdi: %s %s (%s)",
        "log_restore_fail": "Geri yükleme başarısız: %s",
        "log_check_ok": "Sorun yok: %s -> %s %s (%s)",
        "log_wd_installed": "Denetim görevi oluşturuldu.",
        "log_wd_install_fail": "Denetim görevi oluşturulamadı: %s",
        "log_wd_interval": "Her 60 dakikada bir çalışacak: %s",
        "log_wd_removed": "Denetim görevi silindi.",
        "log_wd_remove_fail": "Denetim görevi silinemedi: %s",
        "wu_off": "KAPALI - Windows hiçbir cihaz için sürücü araması yapmıyor",
        "wu_on": "AÇIK - Windows sürücü araması yapabilir (varsayılan ayar)",
        "wu_default": "varsayılan / ayarlanmamış",
        "log_gp_ok": "Politika yenilendi.",
        "log_gp_fail": "gpupdate hata verdi: %d",
        "log_wu_on": "Windows Update sürücü araması AÇIK (eski haline döndürüldü).",
        "log_wu_off": "Windows Update sürücü araması KAPALI. Dikkat: bu TÜM sistemi etkiler.",
        "shortcut_name": "Surucu Kilidi.lnk",
        "shortcut_desc": "Windows un surucunu degistirmesini engeller",
        "log_sc_fail": "Kısayol oluşturulamadı: %s",
        "log_sc_admin_fail": "Kısayola 'yönetici olarak çalıştır' eklenemedi: %s",
        "log_sc_ok": "Masaüstüne kısayol oluşturuldu: %s",
        "row_status": "Koruma durumu",
        "row_device": "Hedef aygıt",
        "row_current_driver": "Şu anki sürücü",
        "row_locked_driver": "Kilitleme anındaki sürücün",
        "row_denied_ids": "Yasaklı donanım ID",
        "row_retroactive": "Zaten kurulu cihazları sökme",
        "row_watchdog": "Otomatik denetim görevi",
        "row_wu_search": "Windows Update sürücü araması",
        "devices_header": "Ses aygıtları  (kilitlemek istediğini seç)",
        "col_status": "Durum",
        "col_device": "Aygıt",
        "col_provider": "Sürücü",
        "col_version": "Sürüm",
        "col_inf": "INF",
        "state_locked": "KİLİTLİ",
        "state_unlocked": "açık",
        "btn_lock": "Kilitle",
        "btn_unlock": "Kilidi Kaldır (Geri Al)",
        "btn_temp": "10 Dakika Geçici Aç",
        "btn_restore": "Sürücümü Geri Yükle",
        "btn_check": "Şimdi Denetle",
        "btn_watch": "Otomatik Denetim: %s",
        "state_on": "AÇIK",
        "state_off": "KAPALI",
        "btn_gpupdate": "Politikayı Yenile",
        "btn_shortcut": "Masaüstü Kısayolu",
        "btn_refresh": "Yenile",
        "log_title": "İşlem günlüğü",
        "need_admin_msg": "Bu işlem için yönetici yetkisi gerekli.\n\nProgram yönetici olarak yeniden başlatılsın mı?",
        "log_no_admin": "Yetki verilmedi, işlem yapılmadı.",
        "log_enum_err": "Aygıtlar okunamadı: %s",
        "banner_nodev_t": "AYGIT BULUNAMADI",
        "banner_nodev_s": "Listede ses aygıtı bulunamadı.",
        "banner_nolock_t": "KORUMA YOK",
        "banner_nolock_s": "Windows Update sürücüyü istediği zaman değiştirebilir.",
        "banner_changed_t": "KİLİT VAR AMA SÜRÜCÜ DEĞİŞMİŞ",
        "banner_changed_s": "Kurulu sürücü, kilitlediğimiz sürücüyle aynı değil. 'Sürücümü Geri Yükle' düğmesini kullan.",
        "banner_retro_t": "KİLİT VAR - RİSKLİ AYAR",
        "banner_retro_s": "'Zaten kurulu cihazları sökme' AÇIK: Windows mevcut cihazı kaldırabilir.",
        "banner_ok_t": "KORUMA AKTİF",
        "banner_ok_s": "Windows bu cihaza yeni sürücü kuramaz. Kendi sürücün güvende.",
        "banner_ro_suffix": "     (Yetkisiz mod: değişiklik yapamazsın)",
        "val_temp_left": "GEÇİCİ AÇIK - %d dk sonra tekrar kilitlenecek",
        "val_relocking": "Tekrar kilitleniyor...",
        "val_status_active": "AKTİF  (%d donanım ID yasaklı)",
        "val_status_off": "KAPALI",
        "val_driver_fmt": "%s   |   sürüm %s   |   %s",
        "val_snap_same": "   (kurulu olanla aynı)",
        "val_snap_diff": "   (KURULU OLANDAN FARKLI)",
        "val_snap_none": "kayıt yok - önce 'Kilitle' düğmesine bas",
        "val_retro_safe": "HAYIR - güvenli",
        "val_retro_risky": "EVET - riskli!",
        "val_wd_on": "KURULU (her saat kontrol eder)",
        "val_wd_off": "kurulu değil",
        "footer_fmt": "Son güncelleme: %s   -   ekran kendiliğinden yenilenir   -   v%s",
        "log_status_err": "Durum okunamadı: %s",
        "msg_select_device": "Önce listeden bir aygıt seç.",
        "msg_already_locked": "Bu aygıt zaten kilitli.",
        "ask_lock": "Aygıt kilitlenecek:\n\n   %s\n\nDonanım ID'leri Windows'un 'sürücü yüklenemez' listesine eklenecek.\nWindows Update artık bu cihaza sürücü kuramayacak.\n\nOnaylıyor musun?",
        "err_lock_fail": "Kilitlenemedi: %s",
        "msg_lock_done": "Kilitleme tamamlandı.\n\nÜstteki bant yeşil olmalı. Artık Windows bu cihaza sürücü kuramaz.",
        "msg_not_locked": "Bu aygıt zaten kilitli değil.",
        "ask_unlock": "Kilit kaldırılacak:\n\n   %s\n\nWindows Update tekrar bu cihaza sürücü kurabilir.\n\nEmin misin?",
        "err_unlock_fail": "Kilit kaldırılamadı: %s",
        "msg_unlock_done": "Kilit kaldırıldı.",
        "msg_not_locked_install": "Bu aygıt zaten kilitli değil; sürücüyü şimdi kurabilirsin.",
        "ask_temp": "Kilit %d dakikalığına kaldırılacak.\n\nŞimdi kendi sürücünü (ör. AAF Optimus) kurabilirsin.\nProgram açık kalsın; süre bitince kilit geri konur.",
        "msg_temp_done": "Kilit %d dakikalığına kaldırıldı.\n\nSürücüyü şimdi kur. Program açık kalsın; süre bitince kilit geri konur.",
        "log_temp_missing": "Geçici açılma bitti ama aygıt bulunamadı.",
        "log_relocked": "Kilit geri kondu.",
        "log_relock_err": "Kilit geri konamadı: %s",
        "msg_temp_expired": "Süre doldu, kilit geri kondu.",
        "msg_no_backup": "Bu aygıt için kayıtlı sürücü yedeği yok.\n\nÖnce 'Kilitle' düğmesiyle kaydet; Windows sürücüyü değiştirirse bu düğmeyle geri yüklersin.",
        "ask_restore": "Geri yüklenecek sürücü:\n\n   %s   sürüm %s   (%s)\n\nOnaylıyor musun?",
        "err_restore_fail": "Geri yükleme hatası: %s",
        "msg_check_problems": "Sorun bulundu:\n\n - %s\n\nGerekirse 'Sürücümü Geri Yükle' düğmesini kullan.",
        "msg_check_ok": "Her şey yolunda.\n\nKilitler yerinde, sürücün değişmemiş.",
        "ask_wd_remove": "Otomatik denetim görevi SİLİNECEK.\n\nWindows sürücünü değiştirirse artık kendiliğinden geri yüklenmez.\n\nEmin misin?",
        "ask_wd_install": "Otomatik denetim KURULACAK.\n\nArka planda her saat kontrol eder; Windows sürücünü değiştirdiyse kaydettiği sürücüyü geri yükler.\n\nOnaylıyor musun?",
        "msg_gp_done": "Politikalar yenilendi.",
        "ask_shortcut": "Masaüstüne kısayol oluşturulsun mu?\n\n(Çift tıkladığında yönetici olarak açılır)",
        "msg_shortcut_done": "Masaüstüne kısayol oluşturuldu.",
        "log_started": "Program başladı.   Yönetici yetkisi: %s",
        "yes_cap": "VAR",
        "no_cap": "YOK",
        "log_lang_changed": "Dil değiştirildi: Türkçe",
        "cli_no_media": "Ses sınıfında (MEDIA) aygıt bulunamadı.",
        "cli_inst": "     aygıt örneği : %s",
        "cli_hwid": "     donanım id   : %s",
        "cli_pol": "Kısıtlama politikası (DenyDeviceIDs)      : %s",
        "cli_retro": "Zaten kurulu cihazları sökme (Retroactive): %s",
        "cli_retro_bad": "AÇIK  <-- kötü, cihazını sökebilir!",
        "cli_retro_good": "kapalı (doğru olan budur)",
        "cli_denied_hdr": "Yasaklanan donanım ID'leri:",
        "cli_no_denied": "Yasaklanan donanım ID'si yok.",
        "cli_state_hdr": "Program kaydı: %d aygıt (%s)",
        "cli_wu_lbl": "Windows Update sürücü araması : %s",
        "cli_wd_lbl": "Otomatik denetim görevi       : %s",
        "cli_wd_inst": "KURULU",
        "cli_wd_none": "yok",
        "cli_desc": "%s v%s - belirli bir donanım için Windows'un sürücü değiştirmesini engeller.",
        "cli_epilog": "Örnekler:\n"
                      "  driver_lock.py                       grafik arayüz\n"
                      "  driver_lock.py --lang en             İngilizce arayüz\n"
                      "  driver_lock.py --list                ses cihazlarını listele\n"
                      "  driver_lock.py --block               Realtek ses cihazını kilitle\n"
                      "  driver_lock.py --status              kilit durumunu göster\n"
                      "  driver_lock.py --check               sürücün hâlâ yerinde mi\n"
                      "  driver_lock.py --unblock             kilidi kaldır (geri al)\n"
                      "  driver_lock.py --temp-unlock 10      10 dk kilidi kaldır\n",
        "arg_list": "ses cihazlarını listele",
        "arg_status": "kilit/politika durumunu göster",
        "arg_block": "seçili aygıtı kilitle",
        "arg_unblock": "seçili aygıtın kilidini kaldır",
        "arg_unblock_all": "tüm kilitleri kaldır",
        "arg_temp_metavar": "DAKIKA",
        "arg_temp": "kilidi N dakika kaldır, sonra geri koy",
        "arg_check": "sürücü/kilit denetimi yap",
        "arg_restore_auto": "--check ile birlikte: sürücü değiştiyse geri yükle",
        "arg_restore": "kayıtlı sürücü paketini geri yükle",
        "arg_watchdog": "saatlik otomatik denetim görevi",
        "arg_wu": "Windows Update sürücü araması (TÜM sistemi etkiler!)",
        "arg_shortcut": "masaüstüne kısayol ekle",
        "arg_gpupdate": "politikaları hemen yenile (gpupdate /force)",
        "arg_id": "aygıt örneği veya donanım ID'si (belirterek seçmek için)",
        "arg_dry": "hiçbir şey yazmadan ne yapacağını göster",
        "arg_no_elevate": "yönetici olmaya çalışma",
        "arg_lang": "arayüz ve çıktı dili (tr veya en)",
        "cli_ro_gui": "Yönetici yetkisi verilmedi; arayüz salt-okunur çalışacak.",
        "cli_need_admin": "HATA: bu işlem için yönetici yetkisi gerekli (UAC penceresini onayla).",
        "cli_dev": "Aygıt        : %s",
        "cli_locked_ok": "KİLİTLENDİ. Kesinleştirmek için: python driver_lock.py --gpupdate veya bilgisayarı yeniden başlat.",
        "cli_dry_none": "DRY-RUN: hiçbir şey yazılmadı.",
        "cli_unlocked_ok": "KİLİT KALDIRILDI.",
        "cli_dry_nodel": "DRY-RUN: hiçbir şey silinmedi.",
        "cli_all_unlocked": "TÜM KİLİTLER KALDIRILDI.",
        "cli_temp_ok": "Kilit %d dakikalığına kaldırıldı. Şimdi kendi sürücünü kurabilirsin.",
        "cli_temp_keep": "Bu pencereyi KAPATMA; süre bitince kilit geri konacak.",
        "cli_wu_status": "Windows Update sürücü araması: %s",
        "cli_err": "HATA: %s",
    },
    "en": {
        "app_name": "Driver Lock",
        "win_title": "%s v%s  -  Prevent Windows from changing your driver",
        "err_no_hwids": "No hardware IDs found for this device.",
        "log_already_listed": "  already in deny list: %s",
        "log_added": "  added [%s] = %s",
        "log_removed": "  removed [%s] = %s",
        "log_remove_warn": "  WARNING: could not remove [%s] (permissions?)",
        "log_old_removed": "  removed previous value: %s",
        "log_old_restored": "  restored previous value: %s = %s",
        "log_subkey_deleted": "  deleted subkey: DenyDeviceIDs",
        "err_no_media": "No audio devices (MEDIA class) found.",
        "err_no_match": "No matching device found: %s",
        "log_auto_picked": "Auto-selected device: %s",
        "log_no_realtek": "WARNING: No Realtek audio device found, selecting first device: %s",
        "err_no_inf": "No driver package (oemXX.inf) recorded to restore. Please install your driver manually.",
        "err_inf_missing": "%s was not found in the driver store. Please reinstall your driver (e.g., AAF Optimus) manually.",
        "log_temp_unlock_restore": "Temporarily removing lock for driver installation...",
        "log_restoring": "Restoring driver: %s",
        "log_relocking": "Re-applying driver lock...",
        "log_no_entries": "No locked devices recorded. Lock a device first with --block.",
        "log_dev_missing": "WARNING: recorded device is no longer present: %s",
        "log_lock_lost": "WARNING: lock missing (%s) -> re-applying",
        "log_relock_fail": "Could not re-apply lock: %s",
        "log_driver_changed": "DRIVER CHANGED: %s | yours: %s %s (%s) | now: %s %s (%s)",
        "log_restore_fail": "Restore failed: %s",
        "log_check_ok": "OK: %s -> %s %s (%s)",
        "log_wd_installed": "Watchdog scheduled task created.",
        "log_wd_install_fail": "Could not create watchdog task: %s",
        "log_wd_interval": "Will run every 60 minutes: %s",
        "log_wd_removed": "Watchdog task removed.",
        "log_wd_remove_fail": "Could not remove watchdog task: %s",
        "wu_off": "OFF - Windows does not search for drivers for any device",
        "wu_on": "ON - Windows may search for drivers (default)",
        "wu_default": "default / not set",
        "log_gp_ok": "Policy refreshed.",
        "log_gp_fail": "gpupdate failed with code: %d",
        "log_wu_on": "Windows Update driver search ON (restored to previous state).",
        "log_wu_off": "Windows Update driver search OFF. Note: this affects the ENTIRE system.",
        "shortcut_name": "Driver Lock.lnk",
        "shortcut_desc": "Prevents Windows from changing your driver",
        "log_sc_fail": "Could not create shortcut: %s",
        "log_sc_admin_fail": "Could not set 'Run as administrator' on shortcut: %s",
        "log_sc_ok": "Desktop shortcut created: %s",
        "row_status": "Protection status",
        "row_device": "Target device",
        "row_current_driver": "Current driver",
        "row_locked_driver": "Locked driver snapshot",
        "row_denied_ids": "Blocked hardware IDs",
        "row_retroactive": "Remove installed devices",
        "row_watchdog": "Auto-check task",
        "row_wu_search": "Windows Update driver search",
        "devices_header": "Audio devices  (select one to lock)",
        "col_status": "Status",
        "col_device": "Device",
        "col_provider": "Provider",
        "col_version": "Version",
        "col_inf": "INF",
        "state_locked": "LOCKED",
        "state_unlocked": "unlocked",
        "btn_lock": "Lock Device",
        "btn_unlock": "Unlock (Revert)",
        "btn_temp": "Temp Unlock (10 min)",
        "btn_restore": "Restore My Driver",
        "btn_check": "Check Now",
        "btn_watch": "Auto-Check: %s",
        "state_on": "ON",
        "state_off": "OFF",
        "btn_gpupdate": "Refresh Policy",
        "btn_shortcut": "Desktop Shortcut",
        "btn_refresh": "Refresh",
        "log_title": "Activity log",
        "need_admin_msg": "Administrator privileges are required for this action.\n\nRestart the application as Administrator?",
        "log_no_admin": "Permission not granted; action cancelled.",
        "log_enum_err": "Could not read devices: %s",
        "banner_nodev_t": "NO DEVICE FOUND",
        "banner_nodev_s": "No audio devices found in the list.",
        "banner_nolock_t": "NO PROTECTION",
        "banner_nolock_s": "Windows Update can change this driver at any time.",
        "banner_changed_t": "LOCKED BUT DRIVER CHANGED",
        "banner_changed_s": "Installed driver differs from the locked snapshot. Use 'Restore My Driver'.",
        "banner_retro_t": "LOCKED - RISKY SETTING",
        "banner_retro_s": "Retroactive removal is ON: Windows may uninstall the current device.",
        "banner_ok_t": "PROTECTION ACTIVE",
        "banner_ok_s": "Windows cannot install a new driver for this device. Your driver is safe.",
        "banner_ro_suffix": "     (Read-only mode: run as Administrator to make changes)",
        "val_temp_left": "TEMP UNLOCKED - re-locking in %d min",
        "val_relocking": "Re-locking...",
        "val_status_active": "ACTIVE  (%d hardware ID(s) blocked)",
        "val_status_off": "OFF",
        "val_driver_fmt": "%s   |   version %s   |   %s",
        "val_snap_same": "   (matches installed)",
        "val_snap_diff": "   (DIFFERS FROM INSTALLED)",
        "val_snap_none": "none recorded - click 'Lock Device' first",
        "val_retro_safe": "NO - safe",
        "val_retro_risky": "YES - risky!",
        "val_wd_on": "INSTALLED (checks hourly)",
        "val_wd_off": "not installed",
        "footer_fmt": "Last updated: %s   -   auto-refreshes   -   v%s",
        "log_status_err": "Could not read status: %s",
        "msg_select_device": "Select a device from the list first.",
        "msg_already_locked": "This device is already locked.",
        "ask_lock": "Lock device:\n\n   %s\n\nIts hardware IDs will be added to Windows' 'deny driver install' policy.\nWindows Update will no longer be able to install drivers for this device.\n\nProceed?",
        "err_lock_fail": "Failed to lock: %s",
        "msg_lock_done": "Device locked.\n\nThe top banner should now be green. Windows can no longer install drivers for this device.",
        "msg_not_locked": "This device is not currently locked.",
        "ask_unlock": "Unlock device:\n\n   %s\n\nWindows Update will be able to install drivers for this device again.\n\nAre you sure?",
        "err_unlock_fail": "Failed to unlock: %s",
        "msg_unlock_done": "Lock removed.",
        "msg_not_locked_install": "This device is not locked; you can install your driver right now.",
        "ask_temp": "The lock will be removed for %d minutes.\n\nYou can now install your own driver (e.g., AAF Optimus).\nKeep this window open; the lock will be re-applied when the timer ends.",
        "msg_temp_done": "Lock removed for %d minutes.\n\nInstall your driver now. Keep this window open; the lock will be re-applied automatically.",
        "log_temp_missing": "Temporary unlock ended, but the device was not found.",
        "log_relocked": "Lock re-applied.",
        "log_relock_err": "Could not re-apply lock: %s",
        "msg_temp_expired": "Time expired; the lock has been re-applied.",
        "msg_no_backup": "No saved driver snapshot found for this device.\n\nLock it first to save a snapshot; if Windows changes your driver, use this button to restore it.",
        "ask_restore": "Driver to restore:\n\n   %s   version %s   (%s)\n\nProceed?",
        "err_restore_fail": "Restore error: %s",
        "msg_check_problems": "Issues found:\n\n - %s\n\nUse 'Restore My Driver' if needed.",
        "msg_check_ok": "Everything looks good.\n\nLocks are active and your driver has not changed.",
        "ask_wd_remove": "The scheduled auto-check task will be REMOVED.\n\nYour driver will no longer be restored automatically if Windows changes it.\n\nAre you sure?",
        "ask_wd_install": "The scheduled auto-check task will be INSTALLED.\n\nIt checks every hour in the background and restores your saved driver if Windows changes it.\n\nProceed?",
        "msg_gp_done": "Policies refreshed.",
        "ask_shortcut": "Create a desktop shortcut?\n\n(Automatically runs as Administrator when double-clicked)",
        "msg_shortcut_done": "Desktop shortcut created.",
        "log_started": "Application started.   Administrator privileges: %s",
        "yes_cap": "YES",
        "no_cap": "NO",
        "log_lang_changed": "Language changed: English",
        "cli_no_media": "No audio devices (MEDIA class) found.",
        "cli_inst": "     instance id  : %s",
        "cli_hwid": "     hardware id  : %s",
        "cli_pol": "Restriction policy (DenyDeviceIDs)          : %s",
        "cli_retro": "Retroactive removal (DenyDeviceIDsRetroactive): %s",
        "cli_retro_bad": "ON  <-- risky, may remove your device!",
        "cli_retro_good": "off (recommended)",
        "cli_denied_hdr": "Blocked hardware IDs:",
        "cli_no_denied": "No blocked hardware IDs.",
        "cli_state_hdr": "Recorded state: %d device(s) (%s)",
        "cli_wu_lbl": "Windows Update driver search : %s",
        "cli_wd_lbl": "Auto-check scheduled task    : %s",
        "cli_wd_inst": "INSTALLED",
        "cli_wd_none": "none",
        "cli_desc": "%s v%s - prevents Windows from changing the driver for a specific hardware device.",
        "cli_epilog": "Examples:\n"
                      "  driver_lock.py                       launch GUI\n"
                      "  driver_lock.py --lang tr             launch GUI in Turkish\n"
                      "  driver_lock.py --list                list audio devices\n"
                      "  driver_lock.py --block               lock Realtek audio device\n"
                      "  driver_lock.py --status              show lock status\n"
                      "  driver_lock.py --check               verify driver is unchanged\n"
                      "  driver_lock.py --unblock             remove lock (revert)\n"
                      "  driver_lock.py --temp-unlock 10      temporarily unlock for 10 min\n",
        "arg_list": "list audio devices",
        "arg_status": "show lock/policy status",
        "arg_block": "lock selected device",
        "arg_unblock": "unlock selected device",
        "arg_unblock_all": "remove all locks",
        "arg_temp_metavar": "MINUTES",
        "arg_temp": "remove lock for N minutes, then re-lock",
        "arg_check": "check driver and lock integrity",
        "arg_restore_auto": "with --check: auto-restore if driver changed",
        "arg_restore": "restore saved driver package",
        "arg_watchdog": "hourly scheduled auto-check task",
        "arg_wu": "Windows Update driver search (affects ENTIRE system!)",
        "arg_shortcut": "create desktop shortcut",
        "arg_gpupdate": "refresh policies immediately (gpupdate /force)",
        "arg_id": "device instance ID or hardware ID (to select a specific device)",
        "arg_dry": "preview actions without writing anything",
        "arg_no_elevate": "do not request elevation",
        "arg_lang": "UI and output language (tr or en)",
        "cli_ro_gui": "Administrator privileges not granted; GUI will run in read-only mode.",
        "cli_need_admin": "ERROR: Administrator privileges required for this action (confirm UAC prompt).",
        "cli_dev": "Device       : %s",
        "cli_locked_ok": "LOCKED. To enforce immediately: python driver_lock.py --gpupdate or reboot.",
        "cli_dry_none": "DRY-RUN: nothing was written.",
        "cli_unlocked_ok": "LOCK REMOVED.",
        "cli_dry_nodel": "DRY-RUN: nothing was deleted.",
        "cli_all_unlocked": "ALL LOCKS REMOVED.",
        "cli_temp_ok": "Lock removed for %d minute(s). You can now install your own driver.",
        "cli_temp_keep": "DO NOT close this window; the lock will be re-applied when time expires.",
        "cli_wu_status": "Windows Update driver search: %s",
        "cli_err": "ERROR: %s",
    },
}


def t(key, *args):
    table = STRINGS.get(CURRENT_LANG, STRINGS["tr"])
    msg = table.get(key, STRINGS["tr"].get(key, key))
    if args:
        return msg % args
    return msg


def app_title_name():
    return t("app_name")


def init_lang(cli_lang=None):
    global CURRENT_LANG
    if cli_lang in SUPPORTED_LANGS:
        CURRENT_LANG = cli_lang
        return CURRENT_LANG
    saved = load_state().get("lang")
    if saved in SUPPORTED_LANGS:
        CURRENT_LANG = saved
        return CURRENT_LANG
    CURRENT_LANG = detect_system_lang()
    return CURRENT_LANG


def set_lang(lang):
    global CURRENT_LANG
    if lang not in SUPPORTED_LANGS:
        return
    CURRENT_LANG = lang
    try:
        state = load_state()
        state["lang"] = lang
        save_state(state)
    except OSError:
        pass

# exe olarak mi calisiyoruz, python scripti olarak mi?
FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    HERE = os.path.dirname(os.path.abspath(sys.executable))
    APP_PATH = os.path.abspath(sys.executable)
else:
    HERE = os.path.dirname(os.path.abspath(__file__))
    APP_PATH = os.path.abspath(__file__)

STATE_FILE = os.path.join(HERE, "driver_lock_state.json")
WATCH_LOG = os.path.join(HERE, "driver_lock_watchdog.log")
TASK_NAME = "DriverLockWatchdog"

MEDIA_CLASS_GUID = "{4d36e96c-e325-11ce-bfc1-08002be10318}"

HKLM = winreg.HKEY_LOCAL_MACHINE
ENUM_BASE = r"SYSTEM\CurrentControlSet\Enum"
CLASS_BASE = r"SYSTEM\CurrentControlSet\Control\Class"

POLICY_ROOT = r"SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions"
POLICY_LIST = POLICY_ROOT + r"\DenyDeviceIDs"
V_ENABLED = "DenyDeviceIDs"
V_RETRO = "DenyDeviceIDsRetroactive"

# Windows Update'in surucu aramasi (istege bagli, TUM sistemi etkiler)
WU_SEARCH_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\DriverSearching"
WU_POLICY_KEY = r"SOFTWARE\Policies\Microsoft\Windows\WindowsUpdate"


# --------------------------------------------------------------------------
# kucuk yardimcilar
# --------------------------------------------------------------------------
def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def echo(msg):
    """Konsola yazilir (pythonw calisirken stdout yoktur, sessizce gecilir)."""
    line = "[%s] %s" % (now_str(), msg)
    try:
        if sys.stdout is not None:
            print(line, flush=True)
    except Exception:
        try:
            if sys.stdout is not None:
                print(line.encode("ascii", "replace").decode("ascii"), flush=True)
        except Exception:
            pass
    return line


def watch_log(msg):
    try:
        with open(WATCH_LOG, "a", encoding="utf-8") as fh:
            fh.write("[%s] %s\n" % (now_str(), msg))
    except Exception:
        pass


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _decode(raw):
    """Konsol komutlarinin ciktisini kod sayfasina bakarak cozumler."""
    if not raw:
        return ""
    try:
        oem = "cp%s" % ctypes.windll.kernel32.GetOEMCP()
    except Exception:
        oem = "cp850"
    for enc in (oem, "utf-8", "mbcs"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def run_cmd(args):
    proc = subprocess.run(args, capture_output=True)
    return proc.returncode, _decode(proc.stdout), _decode(proc.stderr)



def hide_console():
    """exe cerceveden cift tiklaninca acilan siyah kutuyu gizler."""
    try:
        hwnd = ctypes.windll.kernel32.GetConsoleWindow()
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except Exception:
        pass


def runner_cmd(extra_args):
    """Zamanlanmis gorev / kisayol icin komut satiri (exe veya python)."""
    if FROZEN:
        parts = ['"%s"' % APP_PATH]
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        parts = ['"%s"' % (pyw if os.path.exists(pyw) else exe), '"%s"' % APP_PATH]
    return " ".join(parts + list(extra_args))


def relaunch_elevated(gui=False):
    """Ayni komutu yonetici olarak yeniden baslatir."""
    exe = APP_PATH if FROZEN else sys.executable
    if (not FROZEN) and gui:
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(pyw):
            exe = pyw
    args = sys.argv[1:]
    params = subprocess.list2cmdline(args if FROZEN else [sys.argv[0]] + args)
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        return rc > 32
    except Exception:
        return False


# --------------------------------------------------------------------------
# kayit defteri yardimcilari
# --------------------------------------------------------------------------
def reg_open(path, write=False, create=False):
    access = winreg.KEY_WOW64_64KEY | (winreg.KEY_SET_VALUE if write else winreg.KEY_READ)
    if create:
        return winreg.CreateKeyEx(HKLM, path, 0, access)
    return winreg.OpenKey(HKLM, path, 0, access)


def reg_get_dword(path, name):
    try:
        with reg_open(path) as k:
            return int(winreg.QueryValueEx(k, name)[0])
    except OSError:
        return None


def reg_set_dword(path, name, value):
    with reg_open(path, write=True, create=True) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, int(value))


def reg_del_value(path, name):
    try:
        with reg_open(path, write=True) as k:
            winreg.DeleteValue(k, name)
        return True
    except OSError:
        return False


def reg_list_values(path):
    out = {}
    try:
        with reg_open(path) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                name, value, _t = winreg.EnumValue(k, i)
                out[name] = value
    except OSError:
        pass
    return out


def reg_subkeys(path):
    out = []
    try:
        with reg_open(path) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                out.append(winreg.EnumKey(k, i))
    except OSError:
        pass
    return out


def reg_delete_key(path):
    parent, sep, name = path.rpartition("\\")
    if not sep:
        return False
    try:
        with winreg.OpenKey(HKLM, parent, 0,
                            winreg.KEY_WOW64_64KEY | winreg.KEY_ALL_ACCESS) as pk:
            winreg.DeleteKey(pk, name)
        return True
    except OSError:
        return False


def reg_read_all(path):
    out = {}
    try:
        with reg_open(path) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                name, value, _t = winreg.EnumValue(k, i)
                out[name] = value
    except OSError:
        pass
    return out


def clean_name(raw):
    """'@oem1.inf,%ExtendedFriendlyName%;Realtek(R) Audio' -> 'Realtek(R) Audio'"""
    raw = str(raw or "")
    if raw.startswith("@") and ";" in raw:
        return raw.rsplit(";", 1)[-1]
    return raw


# --------------------------------------------------------------------------
# durum dosyasi (neyi biz ekledik -> onu sileriz)
# --------------------------------------------------------------------------
def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        data = {}
    data.setdefault("schema", 1)
    data.setdefault("entries", {})
    data.setdefault("previous", {})
    data.setdefault("created_list_key", False)
    data.setdefault("wu", {})
    return data


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, STATE_FILE)


# --------------------------------------------------------------------------
# aygit sorgulama (yalnizca okuma - yonetici gerektirmez)
# --------------------------------------------------------------------------
def _read_instance(ipath, instance_id):
    vals = reg_read_all(ipath)
    if not vals:
        return None
    hw = vals.get("HardwareID")
    compat = vals.get("CompatibleIDs")
    dev = {
        "instance_id": instance_id,
        "class_guid": str(vals.get("ClassGUID", "")),
        "hardware_ids": [str(x) for x in hw] if isinstance(hw, list) else [],
        "compatible_ids": [str(x) for x in compat] if isinstance(compat, list) else [],
        "service": str(vals.get("Service", "")),
        "driver_ref": str(vals.get("Driver", "")),
        "name": clean_name(vals.get("FriendlyName")) or clean_name(vals.get("DeviceDesc")) or instance_id,
        "desc": clean_name(vals.get("DeviceDesc")),
        "location": clean_name(vals.get("LocationInformation")),
        "provider": "", "version": "", "date": "", "inf_path": "",
        "driver_sys": "", "driver_desc": "", "matching_device_id": "",
    }
    if dev["driver_ref"]:
        cvals = reg_read_all(CLASS_BASE + "\\" + dev["driver_ref"])
        dev["provider"] = str(cvals.get("ProviderName", ""))
        dev["version"] = str(cvals.get("DriverVersion", ""))
        dev["date"] = str(cvals.get("DriverDate", ""))
        dev["inf_path"] = str(cvals.get("InfPath", ""))
        dev["driver_sys"] = str(cvals.get("Driver", ""))
        dev["driver_desc"] = str(cvals.get("DriverDesc", ""))
        dev["matching_device_id"] = str(cvals.get("MatchingDeviceId", ""))
    return dev


def enumerate_devices(class_guid=MEDIA_CLASS_GUID):
    """Sinif GUID'ine gore takili aygitlari listeler (class_guid=None -> hepsi)."""
    devices = []
    for branch in reg_subkeys(ENUM_BASE):
        bpath = ENUM_BASE + "\\" + branch
        for parent in reg_subkeys(bpath):
            ppath = bpath + "\\" + parent
            for inst in reg_subkeys(ppath):
                dev = _read_instance(ppath + "\\" + inst,
                                     branch + "\\" + parent + "\\" + inst)
                if not dev:
                    continue
                if class_guid and dev["class_guid"].lower() != class_guid.lower():
                    continue
                devices.append(dev)
    devices.sort(key=lambda d: (d["name"].lower(), d["instance_id"].lower()))
    return devices


def find_device(instance_id, class_guid=MEDIA_CLASS_GUID):
    want = str(instance_id).lower()
    for dev in enumerate_devices(class_guid):
        if dev["instance_id"].lower() == want:
            return dev
    return None


def looks_like_realtek_audio(dev):
    text = (dev["instance_id"] + " " + dev["name"] + " " + dev["desc"]).lower()
    return "ven_10ec" in text or "realtek" in text


# --------------------------------------------------------------------------
# kilit durumu
# --------------------------------------------------------------------------
def denied_entries():
    """{deger_adi: donanim_id} -> su an yasaklanmis olanlar"""
    out = {}
    for name, value in reg_list_values(POLICY_LIST).items():
        out[name] = str(value)
    return out


def _list_key_exists():
    return "DenyDeviceIDs" in reg_subkeys(POLICY_ROOT)


def policy_info():
    return {
        "enabled": reg_get_dword(POLICY_ROOT, V_ENABLED),
        "retroactive": reg_get_dword(POLICY_ROOT, V_RETRO),
        "entries": denied_entries(),
    }


def locked_ids_of(dev):
    block = {v.lower() for v in denied_entries().values()}
    return [h for h in dev["hardware_ids"] if h.lower() in block]


def is_device_locked(dev):
    return len(locked_ids_of(dev)) > 0


def next_value_name(used):
    n = 1
    while str(n) in used:
        n += 1
    return str(n)


def snapshot_of(dev):
    return {
        "name": dev["name"],
        "desc": dev["desc"],
        "provider": dev["provider"],
        "version": dev["version"],
        "date": dev["date"],
        "inf_path": dev["inf_path"],
        "driver_sys": dev["driver_sys"],
        "hardware_ids": list(dev["hardware_ids"]),
    }


# --------------------------------------------------------------------------
# kilit koyma / kaldirma
# --------------------------------------------------------------------------
def add_lock(dev, log=echo, dry=False):
    """Cihazin donanim ID'lerini 'yuklenemez' listesine ekler."""
    ids = [h for h in dev["hardware_ids"] if h]
    if not ids:
        raise RuntimeError(t("err_no_hwids"))
    state = load_state()
    existing = denied_entries()
    taken = {v.lower() for v in existing.values()}
    used = set(existing.keys())
    if not _list_key_exists():
        state["created_list_key"] = True
    added = []
    for hwid in ids:
        if hwid.lower() in taken:
            log(t("log_already_listed", hwid))
            continue
        name = next_value_name(used)
        used.add(name)
        added.append((name, hwid))
        if not dry:
            with reg_open(POLICY_LIST, write=True, create=True) as k:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, hwid)
        log(t("log_added", name, hwid))
    if dry:
        return added
    # politikayi etkinlestir; AMA zaten kurulu olan cihazi sokmesini engelle
    prev = state.get("previous", {})
    if V_ENABLED not in prev:
        prev[V_ENABLED] = reg_get_dword(POLICY_ROOT, V_ENABLED)
    if V_RETRO not in prev:
        prev[V_RETRO] = reg_get_dword(POLICY_ROOT, V_RETRO)
    state["previous"] = prev
    reg_set_dword(POLICY_ROOT, V_ENABLED, 1)
    reg_set_dword(POLICY_ROOT, V_RETRO, 0)
    entry = state["entries"].get(dev["instance_id"], {})
    names = list(entry.get("value_names", []))
    names.extend(n for n, _h in added if n not in names)
    entry.update({
        "name": dev["name"],
        "hardware_ids": ids,
        "value_names": names,
        "snapshot": snapshot_of(dev),
        "locked_at": now_str(),
    })
    state["entries"][dev["instance_id"]] = entry
    save_state(state)
    return added


def remove_lock(dev, log=echo, dry=False):
    """Bu cihaza ait yasak girdilerini siler (baskalarina dokunmaz)."""
    state = load_state()
    entry = state["entries"].get(dev["instance_id"], {})
    targets = {h.lower() for h in (entry.get("hardware_ids") or dev["hardware_ids"])}
    removed = []
    for name, value in denied_entries().items():
        if value.lower() in targets:
            if dry:
                removed.append(name)
            elif reg_del_value(POLICY_LIST, name):
                removed.append(name)
                log(t("log_removed", name, value))
            else:
                log(t("log_remove_warn", name))
    if dry:
        return removed
    state["entries"].pop(dev["instance_id"], None)
    if not state["entries"]:
        # bizim hic kilit kalmadi -> yazdigimiz degerleri eski haline dondur
        prev = state.get("previous", {})
        for nm in (V_ENABLED, V_RETRO):
            if nm in prev:
                old = prev.pop(nm)
                if old is None:
                    reg_del_value(POLICY_ROOT, nm)
                    log(t("log_old_removed", nm))
                else:
                    reg_set_dword(POLICY_ROOT, nm, old)
                    log(t("log_old_restored", nm, old))
        if state.get("created_list_key") and not denied_entries():
            reg_delete_key(POLICY_LIST)
            log(t("log_subkey_deleted"))
        state["created_list_key"] = False
    save_state(state)
    return removed


def pick_device(args_id=None, log=echo):
    """--id verilmisse onu, yoksa Realtek ses aygitini (ALC1220) secmeye calisir."""
    devices = enumerate_devices()
    if not devices:
        raise RuntimeError(t("err_no_media"))
    if args_id:
        want = args_id.lower()
        for dev in devices:
            if dev["instance_id"].lower() == want:
                return dev
        for dev in devices:
            if any(h.lower() == want for h in dev["hardware_ids"]):
                return dev
        for dev in devices:
            if want in dev["instance_id"].lower() or any(want in h.lower() for h in dev["hardware_ids"]):
                return dev
        raise RuntimeError(t("err_no_match", args_id))
    realtek = [d for d in devices if looks_like_realtek_audio(d)]
    if realtek:
        best = max(realtek, key=lambda d: len(d["hardware_ids"][0]) if d["hardware_ids"] else 0)
        log(t("log_auto_picked", best["name"]))
        return best
    log(t("log_no_realtek", devices[0]["name"]))
    return devices[0]


# --------------------------------------------------------------------------
# surucuyu geri yukleme (Windows surucuyu degistirdiyse)
# --------------------------------------------------------------------------
def restore_driver(dev, log=echo):
    state = load_state()
    entry = state["entries"].get(dev["instance_id"], {})
    snap = entry.get("snapshot") or {}
    inf = snap.get("inf_path") or dev["inf_path"]
    if not inf:
        raise RuntimeError(t("err_no_inf"))
    root = os.environ.get("SystemRoot", r"C:\Windows")
    path = os.path.join(root, "INF", inf)
    if not os.path.exists(path):
        raise RuntimeError(t("err_inf_missing", inf))
    was_locked = is_device_locked(dev)
    if was_locked:
        log(t("log_temp_unlock_restore"))
        remove_lock(dev, log=log)
    log(t("log_restoring", path))
    rc, out, err = run_cmd(["pnputil", "/add-driver", path, "/install"])
    for line in (out or "").splitlines():
        if line.strip():
            log("  pnputil: %s" % line.strip())
    for line in (err or "").splitlines():
        if line.strip():
            log("  pnputil: %s" % line.strip())
    if was_locked:
        log(t("log_relocking"))
        fresh = find_device(dev["instance_id"]) or dev
        add_lock(fresh, log=log)
    return rc == 0


# --------------------------------------------------------------------------
# denetim: surucun hala yerinde mi?
# --------------------------------------------------------------------------
def check_all(log=echo, auto_restore=False):
    state = load_state()
    problems = []
    if not state["entries"]:
        log(t("log_no_entries"))
        return problems
    for inst, entry in list(state["entries"].items()):
        dev = find_device(inst)
        snap = entry.get("snapshot", {})
        if dev is None:
            log(t("log_dev_missing", inst))
            problems.append(inst)
            continue
        if not is_device_locked(dev):
            log(t("log_lock_lost", dev["name"]))
            try:
                add_lock(dev, log=log)
            except Exception as exc:
                log(t("log_relock_fail", exc))
        same = (dev["version"] == snap.get("version") and
                dev["inf_path"] == snap.get("inf_path"))
        if not same:
            log(t("log_driver_changed",
                  dev["name"], snap.get("provider"), snap.get("version"), snap.get("inf_path"),
                  dev["provider"], dev["version"], dev["inf_path"]))
            if auto_restore:
                try:
                    restore_driver(dev, log=log)
                except Exception as exc:
                    log(t("log_restore_fail", exc))
            problems.append(inst)
        else:
            log(t("log_check_ok", dev["name"], dev["provider"],
                  dev["version"], dev["inf_path"]))
    return problems


# --------------------------------------------------------------------------
# istege bagli: saatte bir kontrol eden Zamanlanmis Gorev
# --------------------------------------------------------------------------
def watchdog_status():
    rc, _out, _err = run_cmd(["schtasks", "/query", "/tn", TASK_NAME])
    return rc == 0


def watchdog_install(log=echo):
    tr = runner_cmd(["--check", "--restore-auto"])
    cmd = ["schtasks", "/create", "/f", "/tn", TASK_NAME,
           "/sc", "MINUTE", "/mo", "60", "/ru", "SYSTEM", "/rl", "HIGHEST", "/tr", tr]
    rc, out, err = run_cmd(cmd)
    ok = rc == 0
    log(t("log_wd_installed") if ok else
        t("log_wd_install_fail", (err or out or "").strip()))
    if ok:
        log(t("log_wd_interval", tr))
    return ok


def watchdog_remove(log=echo):
    rc, out, err = run_cmd(["schtasks", "/delete", "/tn", TASK_NAME, "/f"])
    ok = rc == 0
    log(t("log_wd_removed") if ok else
        t("log_wd_remove_fail", (err or out or "").strip()))
    return ok


# --------------------------------------------------------------------------
# ek onlem (istege bagli): Windows Update'in surucu aramasini kapatmak.
# !!! Bu ayar TEK Cihazi degil, TUM sistemi etkiler. !!!
# --------------------------------------------------------------------------
def wu_drivers_status():
    return {
        "SearchOrderConfig": reg_get_dword(WU_SEARCH_KEY, "SearchOrderConfig"),
        "DoNotIncludeDrivers": reg_get_dword(WU_POLICY_KEY, "DoNotIncludeDrivers"),
    }


def wu_drivers_text():
    """Windows Update surucu aramasinin okunabilir hali."""
    st = wu_drivers_status()
    order = st.get("SearchOrderConfig")
    dn = st.get("DoNotIncludeDrivers")
    if dn == 1 or order == 0:
        return t("wu_off")
    if order == 1:
        return t("wu_on")
    return t("wu_default")


def gpupdate(log=echo):
    """Politikayi hemen yenilemek icin (genelde gerekmez, yeniden baslatim kesindir)."""
    rc, out, err = run_cmd(["gpupdate", "/force", "/wait:120"])
    text = (out or "").strip() or (err or "").strip()
    if text:
        for line in text.splitlines():
            log("  gpupdate: %s" % line.strip())
    log(t("log_gp_ok") if rc == 0 else t("log_gp_fail", rc))
    return rc == 0


def wu_drivers_set(enable_search, log=echo):
    state = load_state()
    wu = state.get("wu", {})
    if "SearchOrderConfig" not in wu:
        wu["SearchOrderConfig"] = reg_get_dword(WU_SEARCH_KEY, "SearchOrderConfig")
    if "DoNotIncludeDrivers" not in wu:
        wu["DoNotIncludeDrivers"] = reg_get_dword(WU_POLICY_KEY, "DoNotIncludeDrivers")
    state["wu"] = wu
    if enable_search:
        old = wu.pop("SearchOrderConfig", None)
        reg_set_dword(WU_SEARCH_KEY, "SearchOrderConfig", 1 if old is None else old)
        prev_dn = wu.pop("DoNotIncludeDrivers", None)
        if prev_dn is None:
            reg_del_value(WU_POLICY_KEY, "DoNotIncludeDrivers")
        else:
            reg_set_dword(WU_POLICY_KEY, "DoNotIncludeDrivers", prev_dn)
        log(t("log_wu_on"))
    else:
        reg_set_dword(WU_SEARCH_KEY, "SearchOrderConfig", 0)
        reg_set_dword(WU_POLICY_KEY, "DoNotIncludeDrivers", 1)
        log(t("log_wu_off"))
    save_state(state)
    return wu_drivers_status()


# --------------------------------------------------------------------------
# masaustune "Yonetici olarak calistir" kisayolu
# --------------------------------------------------------------------------
def make_shortcut(log=echo):
    buf = ctypes.create_unicode_buffer(260)
    try:
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf)
        desktop = buf.value
    except Exception:
        desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not desktop or not os.path.isdir(desktop):
        desktop = os.path.expanduser("~")
    lnk = os.path.join(desktop, t("shortcut_name"))
    if FROZEN:
        target = APP_PATH
        args = ""
        icon = '"%s",0' % APP_PATH
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        target = pyw if os.path.exists(pyw) else exe
        args = '"%s"' % APP_PATH
        icon = ""
    desc = t("shortcut_desc")
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
          "$s.TargetPath='%s';$s.Arguments='%s';$s.WorkingDirectory='%s';"
          "$s.Description='%s';$s.Save()"
          % (lnk.replace("'", "''"), target.replace("'", "''"),
             args.replace("'", "''"), HERE.replace("'", "''"),
             desc.replace("'", "''")))
    if icon:
        ps = ps.replace("$s.Save()",
                        "$s.IconLocation='%s';$s.Save()" % icon.replace("'", "''"))
    rc, _out, err = run_cmd(["powershell", "-NoProfile", "-Command", ps])
    if rc != 0:
        log(t("log_sc_fail", (err or "").strip()))
        return False
    # 0x15 bayragina 0x20 (= yonetici olarak calistir) bitini ekleriz
    try:
        with open(lnk, "r+b") as fh:
            data = bytearray(fh.read())
            if len(data) > 0x15:
                data[0x15] = data[0x15] | 0x20
                fh.seek(0)
                fh.write(data)
    except Exception as exc:
        log(t("log_sc_admin_fail", exc))
    log(t("log_sc_ok", lnk))
    return True


# --------------------------------------------------------------------------
# grafik arayuz
# --------------------------------------------------------------------------
def run_gui(selftest=False):
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext

    C_BG = "#f2f4f7"
    C_CARD = "#ffffff"
    C_ALT = "#f7f9fb"
    C_LINE = "#d8dee6"
    C_TEXT = "#1f2933"
    C_MUT = "#5b6672"
    C_OK = "#157347"
    C_BAD = "#b3261e"
    C_WARN = "#a86400"
    C_BLUE = "#1f5f9e"

    BTN = {
        "lock": ("#157347", "#0f5c38"),
        "unlock": ("#b3261e", "#96201a"),
        "temp": ("#a86400", "#8a5200"),
        "blue": ("#1f5f9e", "#184b7d"),
        "gray": ("#5b6672", "#4a545e"),
    }

    def flat(parent, text, kind, command):
        bg, hover = BTN[kind]
        b = tk.Button(parent, text=text, command=command, bg=bg, fg="white",
                      activebackground=hover, activeforeground="white",
                      relief="flat", bd=0, highlightthickness=0,
                      font=("Segoe UI", 10, "bold"), cursor="hand2",
                      anchor="center", pady=9, width=30)
        b.bind("<Enter>", lambda e: b.configure(bg=hover))
        b.bind("<Leave>", lambda e: b.configure(bg=bg))
        return b

    class App(object):
        ROW_KEYS = [
            "row_status", "row_device", "row_current_driver",
            "row_locked_driver", "row_denied_ids", "row_retroactive",
            "row_watchdog", "row_wu_search",
        ]

        def __init__(self, root):
            self.root = root
            self.devices = []
            self.row_map = {}
            self.sel_inst = None
            self.watchdog_on = False
            self.ticks = 0
            self.countdown = 0
            self.temp_dev = None
            self.temp_until = None
            self.banner_color = C_BAD
            root.title(t("win_title", t("app_name"), APP_VERSION))
            sw = root.winfo_screenwidth()
            sh = root.winfo_screenheight()
            w = max(700, min(1000, sw - 40))
            h = max(520, min(740, sh - 90))
            self.wrap = max(280, w - 330)
            root.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2 - 20),
                                           max(0, (sh - h) // 2 - 45)))
            root.minsize(700, 520)
            root.configure(bg=C_BG)
            try:
                from tkinter import font as tkfont
                tkfont.nametofont("TkDefaultFont").configure(family="Segoe UI", size=9)
            except Exception:
                pass
            self._build()
            self.apply_language()
            self.refresh_devices(first=True)
            self._timer()
            if selftest:
                root.geometry("%dx%d+0+0" % (w, h))
                root.after(12000, root.destroy)

        # ---------------- arayuz ----------------
        def _build(self):
            self.banner = tk.Frame(self.root, bg=C_BAD, height=68)
            self.banner.pack(fill="x")
            self.banner.pack_propagate(False)
            self.banner_title = tk.Label(self.banner, text="", bg=C_BAD, fg="white",
                                         font=("Segoe UI", 17, "bold"))
            self.banner_sub = tk.Label(self.banner, text="", bg=C_BAD, fg="#ffecec",
                                       font=("Segoe UI", 9), wraplength=max(360, self.wrap + 140))
            self.banner_title.pack(pady=(13, 1))
            self.banner_sub.pack()

            self.lang_box = tk.Frame(self.banner, bg=C_BAD, highlightbackground="#ffffff",
                                     highlightthickness=1)
            self.lang_box.place(relx=1.0, y=10, x=-12, anchor="ne")
            self.b_lang_tr = tk.Button(
                self.lang_box, text="TR", width=3, relief="flat", bd=0,
                highlightthickness=0, font=("Segoe UI", 8, "bold"),
                cursor="hand2", padx=4, pady=2,
                command=lambda: self.set_language("tr"))
            self.b_lang_en = tk.Button(
                self.lang_box, text="EN", width=3, relief="flat", bd=0,
                highlightthickness=0, font=("Segoe UI", 8, "bold"),
                cursor="hand2", padx=4, pady=2,
                command=lambda: self.set_language("en"))
            self.b_lang_tr.pack(side="left")
            self.b_lang_en.pack(side="left")

            card = tk.Frame(self.root, bg=C_CARD, highlightbackground=C_LINE,
                            highlightthickness=1)
            card.pack(fill="x", padx=14, pady=(12, 6))
            self.info_rows = {}
            self.info_key_labels = {}
            for i, key in enumerate(self.ROW_KEYS):
                bg = C_CARD if i % 2 == 0 else C_ALT
                k = tk.Label(card, text=t(key), bg=bg, fg=C_MUT, anchor="w",
                             font=("Segoe UI", 9), padx=10, pady=4)
                v = tk.Label(card, text="-", bg=bg, fg=C_TEXT, anchor="w",
                             font=("Segoe UI", 9, "bold"), padx=10, pady=3,
                             wraplength=self.wrap, justify="left")
                k.grid(row=i, column=0, sticky="w")
                v.grid(row=i, column=1, sticky="w")
                self.info_key_labels[key] = k
                self.info_rows[key] = v
            card.grid_columnconfigure(0, minsize=215)
            card.grid_columnconfigure(1, weight=1)

            body = tk.Frame(self.root, bg=C_BG)
            body.pack(fill="both", expand=True, padx=14)

            left = tk.Frame(body, bg=C_CARD, highlightbackground=C_LINE,
                            highlightthickness=1)
            left.pack(side="left", fill="both", expand=True)
            self.lbl_devices = tk.Label(left, text="",
                                        bg=C_CARD, fg=C_TEXT, anchor="w",
                                        font=("Segoe UI", 9, "bold"), padx=8, pady=6)
            self.lbl_devices.pack(fill="x")
            cols = ("durum", "ad", "saglayici", "surum", "inf")
            self.tree = ttk.Treeview(left, columns=cols, show="headings", height=8)
            for c, w in (("durum", 80), ("ad", 225),
                         ("saglayici", 170), ("surum", 100),
                         ("inf", 80)):
                self.tree.column(c, width=w, anchor="w")
            self.tree.tag_configure("on", foreground=C_OK)
            self.tree.tag_configure("off", foreground=C_MUT)
            vs = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
            self.tree.configure(yscrollcommand=vs.set)
            self.tree.pack(side="left", fill="both", expand=True,
                           padx=(6, 0), pady=(0, 6))
            vs.pack(side="right", fill="y", pady=(0, 6))
            self.tree.bind("<<TreeviewSelect>>", self.on_select)

            right = tk.Frame(body, bg=C_BG, width=252)
            right.pack(side="right", fill="y", padx=(12, 0))
            right.pack_propagate(False)
            self.b_lock = flat(right, "", "lock", self.on_block)
            self.b_lock.pack(pady=(0, 6))
            self.b_unlock = flat(right, "", "unlock", self.on_unblock)
            self.b_unlock.pack(pady=(0, 6))
            self.b_temp = flat(right, "", "temp", self.on_temp)
            self.b_temp.pack(pady=(0, 6))
            self.b_restore = flat(right, "", "blue", self.on_restore)
            self.b_restore.pack(pady=(0, 6))
            self.b_check = flat(right, "", "gray", self.on_check)
            self.b_check.pack(pady=(0, 6))
            self.b_watch = flat(right, "", "gray", self.on_watchdog)
            self.b_watch.pack(pady=(0, 6))
            self.b_gpupdate = flat(right, "", "gray", self.on_gpupdate)
            self.b_gpupdate.pack(pady=(0, 6))
            self.b_shortcut = flat(right, "", "gray", self.on_shortcut)
            self.b_shortcut.pack(pady=(0, 6))

            logf = tk.Frame(self.root, bg=C_CARD, highlightbackground=C_LINE,
                            highlightthickness=1)
            logf.pack(fill="x", padx=14, pady=(10, 4))
            self.lbl_log = tk.Label(logf, text="", bg=C_CARD, fg=C_MUT, anchor="w",
                                    font=("Segoe UI", 9, "bold"), padx=8, pady=4)
            self.lbl_log.pack(fill="x")
            self.logbox = scrolledtext.ScrolledText(logf, height=4, wrap="word",
                                                    font=("Consolas", 9),
                                                    background="#fbfcfd", relief="flat")
            self.logbox.pack(fill="x", padx=6, pady=(0, 6))
            self.logbox.configure(state="disabled")

            foot = tk.Frame(self.root, bg=C_BG)
            foot.pack(fill="x", padx=14, pady=(0, 10))
            self.footer = tk.Label(foot, text="", bg=C_BG, fg=C_MUT, anchor="w",
                                   font=("Segoe UI", 8))
            self.footer.pack(side="left")
            self.b_refresh = flat(foot, "", "gray", self.refresh_devices)
            self.b_refresh.pack(side="right")

        def _style_lang_buttons(self):
            c = self.banner_color
            self.lang_box.configure(bg=c)
            for code, btn in (("tr", self.b_lang_tr), ("en", self.b_lang_en)):
                if CURRENT_LANG == code:
                    btn.configure(bg="white", fg=c, activebackground="white", activeforeground=c)
                else:
                    btn.configure(bg=c, fg="white", activebackground=c, activeforeground="white")

        def apply_language(self):
            self.root.title(t("win_title", t("app_name"), APP_VERSION))
            for key, lbl in self.info_key_labels.items():
                lbl.configure(text=t(key))
            self.lbl_devices.configure(text=t("devices_header"))
            for c, k in (("durum", "col_status"), ("ad", "col_device"),
                         ("saglayici", "col_provider"), ("surum", "col_version"),
                         ("inf", "col_inf")):
                self.tree.heading(c, text=t(k))
            self.b_lock.configure(text=t("btn_lock"))
            self.b_unlock.configure(text=t("btn_unlock"))
            self.b_temp.configure(text=t("btn_temp"))
            self.b_restore.configure(text=t("btn_restore"))
            self.b_check.configure(text=t("btn_check"))
            self.b_gpupdate.configure(text=t("btn_gpupdate"))
            self.b_shortcut.configure(text=t("btn_shortcut"))
            self.b_refresh.configure(text=t("btn_refresh"))
            self.lbl_log.configure(text=t("log_title"))
            self.b_watch.configure(text=t("btn_watch",
                                          t("state_on") if self.watchdog_on else t("state_off")))
            self._style_lang_buttons()

        def set_language(self, lang):
            if lang == CURRENT_LANG or lang not in SUPPORTED_LANGS:
                return
            set_lang(lang)
            self.apply_language()
            self.refresh_devices()
            self.log(t("log_lang_changed"))

        # ---------------- yardimcilar ----------------
        def log(self, msg):
            self.logbox.configure(state="normal")
            self.logbox.insert("end", "%s  %s\n"
                               % (datetime.now().strftime("%H:%M:%S"), msg))
            self.logbox.see("end")
            self.logbox.configure(state="disabled")

        def need_admin(self):
            if is_admin():
                return True
            if messagebox.askyesno(t("app_name"), t("need_admin_msg")):
                if relaunch_elevated():
                    self.root.destroy()
                    return False
            self.log(t("log_no_admin"))
            return False

        def current_device(self):
            """Secili aygitin GUNEL hali (surucu degismis mi diye tekrar okunur)."""
            if self.sel_inst:
                dev = None
                try:
                    dev = _read_instance(ENUM_BASE + "\\" + self.sel_inst,
                                         self.sel_inst)
                except Exception:
                    dev = None
                if dev:
                    return dev
                for d in self.devices:
                    if d["instance_id"] == self.sel_inst:
                        return d
            for d in self.devices:
                if looks_like_realtek_audio(d):
                    return d
            return self.devices[0] if self.devices else None

        # ---------------- yenileme ----------------
        def refresh_devices(self, first=False):
            try:
                self.devices = enumerate_devices()
            except Exception as exc:
                self.log(t("log_enum_err", exc))
                self.devices = []
            keep = self.sel_inst
            self.tree.delete(*self.tree.get_children())
            self.row_map = {}
            for dev in self.devices:
                locked = is_device_locked(dev)
                iid = self.tree.insert(
                    "", "end",
                    tags=("on" if locked else "off",),
                    values=(t("state_locked") if locked else t("state_unlocked"),
                            dev["name"][:44],
                            (dev["provider"] or "-")[:26],
                            dev["version"] or "-",
                            dev["inf_path"] or "-"))
                self.row_map[iid] = dev["instance_id"]
            target = keep if keep in list(self.row_map.values()) else None
            if not target:
                for dev in self.devices:
                    if looks_like_realtek_audio(dev):
                        target = dev["instance_id"]
                        break
            for iid, inst in self.row_map.items():
                if inst == target:
                    self.tree.selection_set(iid)
                    self.tree.see(iid)
                    break
            self.watchdog_on = watchdog_status()
            self.b_watch.configure(text=t("btn_watch",
                                          t("state_on") if self.watchdog_on else t("state_off")))
            self.refresh_status()

        def on_select(self, _event=None):
            sel = self.tree.selection()
            if sel:
                self.sel_inst = self.row_map.get(sel[0])
            self.refresh_status()

        def refresh_status(self):
            dev = self.current_device()
            pol = policy_info()
            state = load_state()
            entry = state["entries"].get(dev["instance_id"]) if dev else None
            locked_ids = locked_ids_of(dev) if dev else []
            locked = bool(locked_ids)
            snap = entry.get("snapshot", {}) if entry else {}
            same = None
            if snap and dev:
                same = (snap.get("version") == dev["version"]
                        and snap.get("inf_path") == dev["inf_path"])
            retro = pol["retroactive"]

            if dev is None:
                color, title = C_MUT, t("banner_nodev_t")
                sub = t("banner_nodev_s")
            elif not locked:
                color, title = C_BAD, t("banner_nolock_t")
                sub = t("banner_nolock_s")
            elif same is False:
                color, title = C_WARN, t("banner_changed_t")
                sub = t("banner_changed_s")
            elif retro == 1:
                color, title = C_WARN, t("banner_retro_t")
                sub = t("banner_retro_s")
            else:
                color, title = C_OK, t("banner_ok_t")
                sub = t("banner_ok_s")
            if not is_admin():
                sub += t("banner_ro_suffix")
            self.banner_color = color
            for w in (self.banner, self.banner_title, self.banner_sub):
                w.configure(bg=color)
            self.banner_title.configure(text=title)
            self.banner_sub.configure(text=sub)
            self._style_lang_buttons()

            def setrow(key, text, fg=C_TEXT):
                self.info_rows[key].configure(text=text, fg=fg)

            if self.temp_until:
                left = (self.temp_until - datetime.now()).total_seconds()
                if left > 0:
                    setrow("row_status", t("val_temp_left", int(left // 60)), C_WARN)
                else:
                    setrow("row_status", t("val_relocking"), C_WARN)
            else:
                setrow("row_status",
                       t("val_status_active", len(locked_ids)) if locked
                       else t("val_status_off"),
                       C_OK if locked else C_BAD)
            setrow("row_device", dev["name"] if dev else "-")
            setrow("row_current_driver",
                   t("val_driver_fmt",
                     dev["provider"] or "?",
                     dev["version"] or "?",
                     dev["inf_path"] or "?")
                   if dev else "-")
            if snap:
                txt = t("val_driver_fmt",
                        snap.get("provider") or "?",
                        snap.get("version") or "?",
                        snap.get("inf_path") or "?")
                txt += t("val_snap_same") if same else t("val_snap_diff")
                setrow("row_locked_driver", txt, C_TEXT if same else C_WARN)
            else:
                setrow("row_locked_driver", t("val_snap_none"), C_MUT)
            setrow("row_denied_ids",
                   "\n".join(locked_ids) if locked_ids else "-",
                   C_TEXT if locked_ids else C_MUT)
            setrow("row_retroactive",
                   t("val_retro_safe") if retro != 1 else t("val_retro_risky"),
                   C_TEXT if retro != 1 else C_BAD)
            setrow("row_watchdog",
                   t("val_wd_on") if self.watchdog_on else t("val_wd_off"),
                   C_OK if self.watchdog_on else C_MUT)
            setrow("row_wu_search", wu_drivers_text())
            self.footer.configure(
                text=t("footer_fmt", datetime.now().strftime("%H:%M:%S"), APP_VERSION))

        def _timer(self):
            try:
                self.refresh_status()
            except Exception as exc:
                self.log(t("log_status_err", exc))
            self.ticks += 1
            if self.ticks % 12 == 0:
                self.watchdog_on = watchdog_status()
                self.b_watch.configure(text=t("btn_watch",
                                              t("state_on") if self.watchdog_on else t("state_off")))
            self.root.after(5000, self._timer)

        # ---------------- dugmeler ----------------
        def ask(self, question):
            return messagebox.askyesno(t("app_name"), question)

        def on_block(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(t("app_name"), t("msg_select_device"))
                return
            if is_device_locked(dev):
                messagebox.showinfo(t("app_name"), t("msg_already_locked"))
                return
            if not self.ask(t("ask_lock", dev["name"])):
                return
            try:
                add_lock(dev, log=self.log)
                gpupdate(log=self.log)
            except Exception as exc:
                self.log("ERROR: %s" % exc)
                messagebox.showerror(t("app_name"), t("err_lock_fail", exc))
                return
            self.refresh_devices()
            messagebox.showinfo(t("app_name"), t("msg_lock_done"))

        def on_unblock(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(t("app_name"), t("msg_select_device"))
                return
            if not is_device_locked(dev):
                messagebox.showinfo(t("app_name"), t("msg_not_locked"))
                return
            if not self.ask(t("ask_unlock", dev["name"])):
                return
            try:
                remove_lock(dev, log=self.log)
                gpupdate(log=self.log)
            except Exception as exc:
                self.log("ERROR: %s" % exc)
                messagebox.showerror(t("app_name"), t("err_unlock_fail", exc))
                return
            self.refresh_devices()
            messagebox.showinfo(t("app_name"), t("msg_unlock_done"))

        def on_temp(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(t("app_name"), t("msg_select_device"))
                return
            if not is_device_locked(dev):
                messagebox.showinfo(t("app_name"), t("msg_not_locked_install"))
                return
            minutes = 10
            if not self.ask(t("ask_temp", minutes)):
                return
            try:
                remove_lock(dev, log=self.log)
                gpupdate(log=self.log)
            except Exception as exc:
                self.log("ERROR: %s" % exc)
                messagebox.showerror(t("app_name"), t("err_unlock_fail", exc))
                return
            self.temp_until = datetime.now() + timedelta(minutes=minutes)
            self.sel_inst = dev["instance_id"]
            threading.Thread(target=self._relock,
                             args=(dev["instance_id"], minutes * 60),
                             daemon=True).start()
            self.refresh_devices()
            messagebox.showinfo(t("app_name"), t("msg_temp_done", minutes))

        def _relock(self, instance_id, seconds):
            def say(msg):
                self.root.after(0, lambda: self.log(msg))
            time.sleep(seconds)
            dev = find_device(instance_id)
            if not dev:
                say(t("log_temp_missing"))
                self.temp_until = None
                return
            try:
                add_lock(dev, log=say)
                gpupdate(log=say)
                say(t("log_relocked"))
            except Exception as exc:
                say(t("log_relock_err", exc))
            self.temp_until = None
            self.root.after(0, self.refresh_devices)
            self.root.after(0, lambda: messagebox.showinfo(
                t("app_name"), t("msg_temp_expired")))

        def on_restore(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(t("app_name"), t("msg_select_device"))
                return
            entry = load_state()["entries"].get(dev["instance_id"])
            if not entry:
                messagebox.showinfo(t("app_name"), t("msg_no_backup"))
                return
            snap = entry.get("snapshot", {})
            if not self.ask(t("ask_restore",
                              snap.get("provider") or "?",
                              snap.get("version") or "?",
                              snap.get("inf_path") or "?")):
                return
            try:
                restore_driver(dev, log=self.log)
            except Exception as exc:
                self.log("ERROR: %s" % exc)
                messagebox.showerror(t("app_name"), t("err_restore_fail", exc))
                return
            self.refresh_devices()

        def on_check(self):
            try:
                problems = check_all(log=self.log)
            except Exception as exc:
                self.log("ERROR: %s" % exc)
                return
            self.refresh_devices()
            if problems:
                messagebox.showwarning(t("app_name"),
                                       t("msg_check_problems", "\n - ".join(problems)))
            else:
                messagebox.showinfo(t("app_name"), t("msg_check_ok"))

        def on_watchdog(self):
            if not self.need_admin():
                return
            if watchdog_status():
                if not self.ask(t("ask_wd_remove")):
                    return
                watchdog_remove(log=self.log)
            else:
                if not self.ask(t("ask_wd_install")):
                    return
                watchdog_install(log=self.log)
            self.refresh_devices()

        def on_gpupdate(self):
            gpupdate(log=self.log)
            self.refresh_devices()
            messagebox.showinfo(t("app_name"), t("msg_gp_done"))

        def on_shortcut(self):
            if not self.ask(t("ask_shortcut")):
                return
            if make_shortcut(log=self.log):
                messagebox.showinfo(t("app_name"), t("msg_shortcut_done"))

    root = tk.Tk()
    try:
        icon_dir = getattr(sys, "_MEIPASS", HERE)
        ico = os.path.join(icon_dir, "app.ico")
        if os.path.exists(ico):
            root.iconbitmap(ico)
    except Exception:
        pass
    app = App(root)
    app.log(t("log_started", t("yes_cap") if is_admin() else t("no_cap")))
    root.mainloop()
    return 0


# --------------------------------------------------------------------------
# komut satiri
# --------------------------------------------------------------------------
def print_devices():
    devices = enumerate_devices()
    if not devices:
        echo(t("cli_no_media"))
        return
    for i, dev in enumerate(devices, 1):
        echo("%2d) %-32s | %-26s | %-13s | %-9s | %s" % (
            i, dev["name"][:32], (dev["provider"] or "-")[:26],
            (dev["version"] or "-")[:13], (dev["inf_path"] or "-")[:9],
            t("state_locked") if is_device_locked(dev) else "-"))
        echo(t("cli_inst", dev["instance_id"]))
        for h in dev["hardware_ids"]:
            echo(t("cli_hwid", h))


def print_status():
    info = policy_info()
    echo(t("cli_pol", t("state_on") if info["enabled"] == 1 else t("state_off")))
    echo(t("cli_retro",
           t("cli_retro_bad") if info["retroactive"] == 1 else t("cli_retro_good")))
    if info["entries"]:
        echo(t("cli_denied_hdr"))
        for name in sorted(info["entries"], key=lambda x: (len(x), x)):
            echo("   [%s] %s" % (name, info["entries"][name]))
    else:
        echo(t("cli_no_denied"))
    st = load_state()
    echo(t("cli_state_hdr", len(st["entries"]), STATE_FILE))
    for inst, entry in st["entries"].items():
        snap = entry.get("snapshot") or {}
        echo("   %s | %s %s (%s)" % (entry.get("name"), snap.get("provider"),
                                     snap.get("version"), snap.get("inf_path")))
        echo("      -> %s" % inst)
    echo(t("cli_wu_lbl", wu_drivers_text()))
    echo(t("cli_wd_lbl", t("cli_wd_inst") if watchdog_status() else t("cli_wd_none")))


def _preparse_lang(argv):
    seq = list(sys.argv[1:] if argv is None else argv)
    for i, item in enumerate(seq):
        if item == "--lang" and i + 1 < len(seq):
            return seq[i + 1].lower()
        if item.startswith("--lang="):
            return item.split("=", 1)[1].lower()
    return None


def main(argv=None):
    init_lang(_preparse_lang(argv))
    ap = argparse.ArgumentParser(
        prog=os.path.basename(APP_PATH),
        description=t("cli_desc", t("app_name"), APP_VERSION),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=t("cli_epilog"))
    ap.add_argument("--list", action="store_true", help=t("arg_list"))
    ap.add_argument("--status", action="store_true", help=t("arg_status"))
    ap.add_argument("--block", action="store_true", help=t("arg_block"))
    ap.add_argument("--unblock", action="store_true", help=t("arg_unblock"))
    ap.add_argument("--unblock-all", action="store_true", help=t("arg_unblock_all"))
    ap.add_argument("--temp-unlock", type=int, metavar=t("arg_temp_metavar"),
                    help=t("arg_temp"))
    ap.add_argument("--check", action="store_true", help=t("arg_check"))
    ap.add_argument("--restore-auto", action="store_true",
                    help=t("arg_restore_auto"))
    ap.add_argument("--restore", action="store_true", help=t("arg_restore"))
    ap.add_argument("--watchdog", choices=["install", "remove", "status"],
                    help=t("arg_watchdog"))
    ap.add_argument("--wu-drivers", choices=["on", "off", "status"],
                    help=t("arg_wu"))
    ap.add_argument("--shortcut", action="store_true", help=t("arg_shortcut"))
    ap.add_argument("--gpupdate", action="store_true", help=t("arg_gpupdate"))
    ap.add_argument("--id", dest="dev_id", metavar="ID", help=t("arg_id"))
    ap.add_argument("--dry-run", action="store_true", help=t("arg_dry"))
    ap.add_argument("--no-elevate", action="store_true", help=t("arg_no_elevate"))
    ap.add_argument("--lang", choices=list(SUPPORTED_LANGS), help=t("arg_lang"))
    ap.add_argument("--selftest", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

    if args.lang:
        set_lang(args.lang)

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    if args.selftest:
        if FROZEN:
            hide_console()
        run_gui(selftest=True)
        return 0

    cli_used = any([args.list, args.status, args.block, args.unblock, args.unblock_all,
                    args.check, args.restore, args.temp_unlock is not None,
                    args.watchdog is not None, args.wu_drivers is not None,
                    args.shortcut, args.gpupdate])
    if not cli_used:
        if FROZEN:
            hide_console()
        if not is_admin() and not args.no_elevate:
            if relaunch_elevated(gui=True):
                return 0
            echo(t("cli_ro_gui"))
        run_gui()
        return 0

    needs_admin = bool(args.block or args.unblock or args.unblock_all or args.restore
                       or args.temp_unlock is not None
                       or (args.check and args.restore_auto)
                       or args.watchdog in ("install", "remove")
                       or args.wu_drivers in ("on", "off") or args.shortcut
                       or args.gpupdate)
    if needs_admin and not is_admin() and not args.dry_run:
        if not args.no_elevate and relaunch_elevated():
            return 0
        echo(t("cli_need_admin"))
        return 2

    if args.list:
        print_devices()
    if args.status:
        print_status()
    if args.block:
        dev = pick_device(args.dev_id)
        echo(t("cli_dev", dev["name"]))
        echo(t("cli_inst", dev["instance_id"]))
        add_lock(dev, dry=args.dry_run)
        if not args.dry_run:
            echo(t("cli_locked_ok"))
        else:
            echo(t("cli_dry_none"))
    if args.unblock:
        dev = pick_device(args.dev_id)
        echo(t("cli_inst", dev["instance_id"]))
        remove_lock(dev, dry=args.dry_run)
        echo(t("cli_unlocked_ok") if not args.dry_run else t("cli_dry_nodel"))
    if args.unblock_all:
        for inst in list(load_state()["entries"].keys()):
            dev = find_device(inst)
            if dev:
                remove_lock(dev, dry=args.dry_run)
        echo(t("cli_all_unlocked"))
    if args.temp_unlock is not None:
        dev = pick_device(args.dev_id)
        remove_lock(dev)
        echo(t("cli_temp_ok", args.temp_unlock))
        echo(t("cli_temp_keep"))
        time.sleep(max(1, args.temp_unlock) * 60)
        add_lock(find_device(dev["instance_id"]) or dev)
        echo(t("log_relocked"))
    if args.check:
        def both(msg):
            watch_log(msg)
            return echo(msg)
        logger = both if args.restore_auto else echo
        problems = check_all(log=logger, auto_restore=args.restore_auto)
        return 0 if not problems else 1
    if args.restore:
        restore_driver(pick_device(args.dev_id))
    if args.watchdog == "install":
        watchdog_install()
    elif args.watchdog == "remove":
        watchdog_remove()
    elif args.watchdog == "status":
        echo(t("cli_wd_lbl", t("cli_wd_inst") if watchdog_status() else t("cli_wd_none")))
    if args.wu_drivers == "status":
        echo(t("cli_wu_status", wu_drivers_status()))
    elif args.wu_drivers == "off":
        wu_drivers_set(False)
    elif args.wu_drivers == "on":
        wu_drivers_set(True)
    if args.gpupdate:
        gpupdate()
    if args.shortcut:
        make_shortcut()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except Exception as exc:
        echo(t("cli_err", exc))
        traceback.print_exc()
        sys.exit(1)











