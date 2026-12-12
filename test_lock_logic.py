import json
import os
import shutil
import sys

import winreg

import driver_lock as dl

# --- test icin hedefleri HKCU'ya yonlendir (yonetici gerekmez) ---
dl.HKLM = winreg.HKEY_CURRENT_USER
dl.POLICY_ROOT = r"Software\_TestLock\Restrictions"
dl.POLICY_LIST = dl.POLICY_ROOT + r"\DenyDeviceIDs"
dl.WU_SEARCH_KEY = r"Software\_TestLock\DriverSearching"
dl.WU_POLICY_KEY = r"Software\_TestLock\WU"
dl.STATE_FILE = os.path.join(dl.HERE, "_test_state.json")

FAILS = []


def check(cond, label):
    print(("PASS  " if cond else "FAIL  ") + label)
    if not cond:
        FAILS.append(label)


def _del_tree(key, name):
    for _ in range(winreg.QueryInfoKey(key)[0]):
        sub = winreg.EnumKey(key, 0)
        with winreg.OpenKey(key, sub, 0, winreg.KEY_ALL_ACCESS) as sk:
            _del_tree(sk, None)
        winreg.DeleteKey(key, sub)


def wipe():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Software", 0, winreg.KEY_ALL_ACCESS) as pk:
            try:
                with winreg.OpenKey(pk, "_TestLock", 0, winreg.KEY_ALL_ACCESS) as tk:
                    _del_tree(tk, None)
                winreg.DeleteKey(pk, "_TestLock")
            except OSError:
                pass
    except OSError:
        pass


def mk(inst, ids, ver="1.0", inf="oem2.inf"):
    return {"instance_id": inst, "name": inst, "desc": inst, "location": "",
            "class_guid": dl.MEDIA_CLASS_GUID, "hardware_ids": list(ids),
            "compatible_ids": [], "service": "", "driver_ref": "",
            "provider": "Realtek Semiconductor Corp.", "version": ver,
            "date": "5-14-2019", "inf_path": inf, "driver_sys": "RTKVHD64.sys",
            "driver_desc": "Realtek High Definition Audio", "matching_device_id": ""}


wipe()
if os.path.exists(dl.STATE_FILE):
    os.remove(dl.STATE_FILE)

alc = mk(r"HDAUDIO\FUNC_01&VEN_10EC&DEV_1220\5&1",
         [r"HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3&REV_1001",
          r"HDAUDIO\FUNC_01&VEN_10EC&DEV_1220&SUBSYS_1458A0C3"])
nv = mk(r"HDAUDIO\FUNC_01&VEN_10DE&DEV_00A3\5&2",
        [r"HDAUDIO\FUNC_01&VEN_10DE&DEV_00A3&SUBSYS_145840C3&REV_1001"])

print("== 1) baska bir politika sahibi zaten bir deger yazmissa korunuyor mu ==")
dl.reg_set_dword(dl.POLICY_ROOT, dl.V_ENABLED, 1)
with dl.reg_open(dl.POLICY_LIST, write=True, create=True) as k:
    winreg.SetValueEx(k, "1", 0, winreg.REG_SZ, r"PCI\VEN_9999&DEV_1111")

dl.add_lock(alc)
vals = dl.denied_entries()
check(vals.get("2", "").upper() == alc["hardware_ids"][0].upper(), "bizim ID '2' adiyla eklendi")
check(vals.get("3", "").upper() == alc["hardware_ids"][1].upper(), "ikinci ID '3' adiyla eklendi")
check(vals.get("1") == r"PCI\VEN_9999&DEV_1111", "onceden var olan deger korundu")
check(dl.reg_get_dword(dl.POLICY_ROOT, dl.V_ENABLED) == 1, "DenyDeviceIDs = 1")
check(dl.reg_get_dword(dl.POLICY_ROOT, dl.V_RETRO) == 0, "DenyDeviceIDsRetroactive = 0 (onemli)")
check(dl.is_device_locked(alc), "cihaz kilitli gorunuyor")
check(not dl.is_device_locked(nv), "diger cihaz etkilenmiyor")

st = json.load(open(dl.STATE_FILE, encoding="utf-8"))
check(len(st["entries"]) == 1, "durum dosyasinda 1 kayit var")
check(st["previous"].get(dl.V_ENABLED) == 1, "onceden var olan DWORD kaydedildi")

print("== 2) ikinci cihazi kilitle ==")
dl.add_lock(nv)
check(dl.is_device_locked(nv) and dl.is_device_locked(alc), "iki cihaz da kilitli")
check(len(dl.denied_entries()) == 4, "toplam 4 yasak ID")

print("== 3) tek cihazi geri al -> diger kilit kalmali ==")
dl.remove_lock(alc)
check(not dl.is_device_locked(alc), "ALC1220 kilidi kalkti")
check(dl.is_device_locked(nv), "diger cihaz hala kilitli")
check(dl.reg_get_dword(dl.POLICY_ROOT, dl.V_ENABLED) == 1, "polita hala acik (baska kilit var)")
check(dl.denied_entries().get("1") == r"PCI\VEN_9999&DEV_1111", "yabanci deger hala duruyor")

print("== 4) kalan kilidi de kaldir -> her sey eski haline donmeli ==")
dl.remove_lock(nv)
check(dl.denied_entries().get("1") == r"PCI\VEN_9999&DEV_1111", "yabanci deger korundu")
check(dl.reg_get_dword(dl.POLICY_ROOT, dl.V_ENABLED) == 1, "onceden var olan DWORD geri yazildi")
check(dl.reg_get_dword(dl.POLICY_ROOT, dl.V_RETRO) is None, "Retroactive degeri silindi (biz yazmistik)")

print("== 5) hic politika yokken kilitle ve geri al -> iz kalmamali ==")
wipe()
if os.path.exists(dl.STATE_FILE):
    os.remove(dl.STATE_FILE)
dl.add_lock(alc)
check(dl.is_device_locked(alc), "temiz ortamda kilitlendi")
dl.remove_lock(alc)
check(dl.reg_get_dword(dl.POLICY_ROOT, dl.V_ENABLED) is None, "DWORD silindi")
check(dl.reg_get_dword(dl.POLICY_ROOT, dl.V_RETRO) is None, "Retroactive silindi")
check(dl.denied_entries() == {}, "liste bos")
check(not dl._list_key_exists(), "DenyDeviceIDs alt anahtari silindi")
check(json.load(open(dl.STATE_FILE, encoding="utf-8"))["entries"] == {}, "durum dosyasi temiz")

print("== 6) Windows Update surucu aramasi ac/kapa ==")
dl.reg_set_dword(dl.WU_SEARCH_KEY, "SearchOrderConfig", 1)
dl.wu_drivers_set(False)
check(dl.reg_get_dword(dl.WU_SEARCH_KEY, "SearchOrderConfig") == 0, "arama kapatildi")
check(dl.reg_get_dword(dl.WU_POLICY_KEY, "DoNotIncludeDrivers") == 1, "DoNotIncludeDrivers = 1")
dl.wu_drivers_set(True)
check(dl.reg_get_dword(dl.WU_SEARCH_KEY, "SearchOrderConfig") == 1, "eski deger geri kondu")
check(dl.reg_get_dword(dl.WU_POLICY_KEY, "DoNotIncludeDrivers") is None, "DoNotIncludeDrivers silindi")

print("== 7) Dil destegi (TR / EN) ==")
tr_keys = set(dl.STRINGS["tr"].keys())
en_keys = set(dl.STRINGS["en"].keys())
check(tr_keys == en_keys, "TR ve EN cevirileri birebir ayni anahtarlara sahip")
dl.set_lang("en")
check(dl.CURRENT_LANG == "en", "dil 'en' olarak ayarlandi")
check(dl.t("btn_lock") == "Lock Device", "EN ceviri donuyor")
check(dl.init_lang() == "en", "kayitli dil durum dosyasindan okunuyor")
dl.set_lang("tr")
check(dl.CURRENT_LANG == "tr", "dil 'tr' olarak ayarlandi")
check(dl.t("btn_lock") == "Kilitle", "TR ceviri donuyor")

wipe()
if os.path.exists(dl.STATE_FILE):
    os.remove(dl.STATE_FILE)
print()
print("SONUC: %d hata" % len(FAILS))
for f in FAILS:
    print("  - " + f)
sys.exit(1 if FAILS else 0)
