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
APP_VERSION = "2.0"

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
        raise RuntimeError("Bu aygitin donanim ID'si bulunamadi.")
    state = load_state()
    existing = denied_entries()
    taken = {v.lower() for v in existing.values()}
    used = set(existing.keys())
    if not _list_key_exists():
        state["created_list_key"] = True
    added = []
    for hwid in ids:
        if hwid.lower() in taken:
            log("  zaten listeye ekli: %s" % hwid)
            continue
        name = next_value_name(used)
        used.add(name)
        added.append((name, hwid))
        if not dry:
            with reg_open(POLICY_LIST, write=True, create=True) as k:
                winreg.SetValueEx(k, name, 0, winreg.REG_SZ, hwid)
        log("  eklendi [%s] = %s" % (name, hwid))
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
                log("  silindi [%s] = %s" % (name, value))
            else:
                log("  UYARI: [%s] silinemedi (yetki mi?)" % name)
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
                    log("  eski deger kaldirildi: %s" % nm)
                else:
                    reg_set_dword(POLICY_ROOT, nm, old)
                    log("  eski deger geri yazildi: %s = %s" % (nm, old))
        if state.get("created_list_key") and not denied_entries():
            reg_delete_key(POLICY_LIST)
            log("  alt anahtar silindi: DenyDeviceIDs")
        state["created_list_key"] = False
    save_state(state)
    return removed


def pick_device(args_id=None, log=echo):
    """--id verilmisse onu, yoksa Realtek ses aygitini (ALC1220) secmeye calisir."""
    devices = enumerate_devices()
    if not devices:
        raise RuntimeError("Ses sinifinda (MEDIA) hic aygit bulunamadi.")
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
        raise RuntimeError("Eslesen aygit yok: %s" % args_id)
    realtek = [d for d in devices if looks_like_realtek_audio(d)]
    if realtek:
        best = max(realtek, key=lambda d: len(d["hardware_ids"][0]) if d["hardware_ids"] else 0)
        log("Otomatik secilen aygit: %s" % best["name"])
        return best
    log("UYARI: Realtek ses aygiti bulunamadi, ilk aygit seciliyor: %s" % devices[0]["name"])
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
        raise RuntimeError("Geri yuklenecek surucu paketi (oemXX.inf) kayitli degil. "
                           "Kendi surucunu kendin kurman gerekiyor.")
    root = os.environ.get("SystemRoot", r"C:\Windows")
    path = os.path.join(root, "INF", inf)
    if not os.path.exists(path):
        raise RuntimeError("%s surucu deposunda bulunamadi. Kendi surucunu "
                           "(AAF Optimus) tekrar kurman gerekiyor." % inf)
    was_locked = is_device_locked(dev)
    if was_locked:
        log("Kilit gecici olarak kaldiriliyor (surucu kurulumu icin)...")
        remove_lock(dev, log=log)
    log("Surucu geri yukleniyor: %s" % path)
    rc, out, err = run_cmd(["pnputil", "/add-driver", path, "/install"])
    for line in (out or "").splitlines():
        if line.strip():
            log("  pnputil: %s" % line.strip())
    for line in (err or "").splitlines():
        if line.strip():
            log("  pnputil: %s" % line.strip())
    if was_locked:
        log("Kilit yeniden uygulanacak...")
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
        log("Kayitli kilit yok. Once --block ile bir aygit kilitle.")
        return problems
    for inst, entry in list(state["entries"].items()):
        dev = find_device(inst)
        snap = entry.get("snapshot", {})
        if dev is None:
            log("UYARI: kayitli aygit artik bulunamadi: %s" % inst)
            problems.append(inst)
            continue
        if not is_device_locked(dev):
            log("UYARI: kilit kaybolmus (%s) -> yeniden uygulanacak" % dev["name"])
            try:
                add_lock(dev, log=log)
            except Exception as exc:
                log("Kilit yeniden konamadi: %s" % exc)
        same = (dev["version"] == snap.get("version") and
                dev["inf_path"] == snap.get("inf_path"))
        if not same:
            log("SURUCU DEGISMIS: %s | seninki: %s %s (%s) | simdi: %s %s (%s)" % (
                dev["name"], snap.get("provider"), snap.get("version"), snap.get("inf_path"),
                dev["provider"], dev["version"], dev["inf_path"]))
            if auto_restore:
                try:
                    restore_driver(dev, log=log)
                except Exception as exc:
                    log("Geri yukleme basarisiz: %s" % exc)
            problems.append(inst)
        else:
            log("Sorun yok: %s -> %s %s (%s)" % (dev["name"], dev["provider"],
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
    log("Denetim gorevi olusturuldu." if ok else
        "Denetim gorevi olusturulamadi: %s" % (err or out or "").strip())
    if ok:
        log("Her 60 dakikada bir calisacak: %s" % tr)
    return ok


def watchdog_remove(log=echo):
    rc, out, err = run_cmd(["schtasks", "/delete", "/tn", TASK_NAME, "/f"])
    ok = rc == 0
    log("Denetim gorevi silindi." if ok else
        "Denetim gorevi silinamadi: %s" % (err or out or "").strip())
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
        return "KAPALI - Windows hicbir cihaz icin surucu aramasi yapmiyor"
    if order == 1:
        return "ACIK - Windows surucu aramasi yapabilir (varsayilan ayar)"
    return "varsayilan / ayarlanmamis"


def gpupdate(log=echo):
    """Politikayi hemen yenilemek icin (genelde gerekmez, yeniden baslatim kesindir)."""
    rc, out, err = run_cmd(["gpupdate", "/force", "/wait:120"])
    text = (out or "").strip() or (err or "").strip()
    if text:
        for line in text.splitlines():
            log("  gpupdate: %s" % line.strip())
    log("Politika yenilendi." if rc == 0 else "gpupdate hata verdi: %d" % rc)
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
        log("Windows Update surucu aramasi ACIK (eski haline donduruldu).")
    else:
        reg_set_dword(WU_SEARCH_KEY, "SearchOrderConfig", 0)
        reg_set_dword(WU_POLICY_KEY, "DoNotIncludeDrivers", 1)
        log("Windows Update surucu aramasi KAPALI. Dikkat: bu TUM sistemi etkiler.")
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
    lnk = os.path.join(desktop, "Surucu Kilidi.lnk")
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
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
          "$s.TargetPath='%s';$s.Arguments='%s';$s.WorkingDirectory='%s';"
          "$s.Description='Windows un surucunu degistirmesini engeller';$s.Save()"
          % (lnk.replace("'", "''"), target.replace("'", "''"),
             args.replace("'", "''"), HERE.replace("'", "''")))
    if icon:
        ps = ps.replace("$s.Save()",
                        "$s.IconLocation='%s';$s.Save()" % icon.replace("'", "''"))
    rc, _out, err = run_cmd(["powershell", "-NoProfile", "-Command", ps])
    if rc != 0:
        log("Kisayol olusturulamadi: %s" % (err or "").strip())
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
        log("Kisayola 'yonetici olarak calistir' eklenemedi: %s" % exc)
    log("Masaustune kisayol olusturuldu: %s" % lnk)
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
            root.title("%s v%s  -  Windows'un surucunu degistirmesini engelle"
                       % (APP_NAME, APP_VERSION))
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
                                       font=("Segoe UI", 9), wraplength=900)
            self.banner_title.pack(pady=(13, 1))
            self.banner_sub.pack()

            card = tk.Frame(self.root, bg=C_CARD, highlightbackground=C_LINE,
                            highlightthickness=1)
            card.pack(fill="x", padx=14, pady=(12, 6))
            self.info_rows = {}
            keys = ["Koruma durumu", "Hedef aygit", "Su anki surucu",
                    "Kilitleme anindaki surucun", "Yasakli donanim ID",
                    "Zaten kurulu cihazlari sokme", "Otomatik denetim gorevi",
                    "Windows Update surucu aramasi"]
            for i, key in enumerate(keys):
                bg = C_CARD if i % 2 == 0 else C_ALT
                k = tk.Label(card, text=key, bg=bg, fg=C_MUT, anchor="w",
                             font=("Segoe UI", 9), padx=10, pady=4)
                v = tk.Label(card, text="-", bg=bg, fg=C_TEXT, anchor="w",
                             font=("Segoe UI", 9, "bold"), padx=10, pady=3,
                             wraplength=self.wrap, justify="left")
                k.grid(row=i, column=0, sticky="w")
                v.grid(row=i, column=1, sticky="w")
                self.info_rows[key] = v
            card.grid_columnconfigure(0, minsize=215)
            card.grid_columnconfigure(1, weight=1)

            body = tk.Frame(self.root, bg=C_BG)
            body.pack(fill="both", expand=True, padx=14)

            left = tk.Frame(body, bg=C_CARD, highlightbackground=C_LINE,
                            highlightthickness=1)
            left.pack(side="left", fill="both", expand=True)
            tk.Label(left, text="Ses aygitlari  (kilitlemek istedigini sec)",
                     bg=C_CARD, fg=C_TEXT, anchor="w",
                     font=("Segoe UI", 9, "bold"), padx=8, pady=6).pack(fill="x")
            cols = ("durum", "ad", "saglayici", "surum", "inf")
            self.tree = ttk.Treeview(left, columns=cols, show="headings", height=8)
            for c, t, w in (("durum", "Durum", 80), ("ad", "Aygit", 225),
                            ("saglayici", "Surucu", 170), ("surum", "Surum", 100),
                            ("inf", "INF", 80)):
                self.tree.heading(c, text=t)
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
            flat(right, "Kilitle", "lock", self.on_block).pack(pady=(0, 6))
            flat(right, "Kilidi Kaldir (Geri Al)", "unlock", self.on_unblock).pack(pady=(0, 6))
            self.b_temp = flat(right, "10 Dakika Gecici Ac", "temp", self.on_temp)
            self.b_temp.pack(pady=(0, 6))
            flat(right, "Surucumu Geri Yukle", "blue", self.on_restore).pack(pady=(0, 6))
            flat(right, "Simdi Denetle", "gray", self.on_check).pack(pady=(0, 6))
            self.b_watch = flat(right, "Otomatik Denetim", "gray", self.on_watchdog)
            self.b_watch.pack(pady=(0, 6))
            flat(right, "Politikayi Yenile", "gray", self.on_gpupdate).pack(pady=(0, 6))
            flat(right, "Masaustu Kisayolu", "gray", self.on_shortcut).pack(pady=(0, 6))

            logf = tk.Frame(self.root, bg=C_CARD, highlightbackground=C_LINE,
                            highlightthickness=1)
            logf.pack(fill="x", padx=14, pady=(10, 4))
            tk.Label(logf, text="Ilem günlüğü", bg=C_CARD, fg=C_MUT, anchor="w",
                     font=("Segoe UI", 9, "bold"), padx=8, pady=4).pack(fill="x")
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
            flat(foot, "Yenile", "gray", self.refresh_devices).pack(side="right")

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
            if messagebox.askyesno(APP_NAME,
                                   "Bu islem icin yonetici yetkisi gerekli.\n\n"
                                   "Program yonetici olarak yeniden baslatilsin mi?"):
                if relaunch_elevated():
                    self.root.destroy()
                    return False
            self.log("Yetki verilmedi, islem yapilmadi.")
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
                self.log("Aygitlar okunamadi: %s" % exc)
                self.devices = []
            keep = self.sel_inst
            self.tree.delete(*self.tree.get_children())
            self.row_map = {}
            for dev in self.devices:
                locked = is_device_locked(dev)
                iid = self.tree.insert(
                    "", "end",
                    tags=("on" if locked else "off",),
                    values=("KILITLI" if locked else "acik",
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
            self.b_watch.configure(text="Otomatik Denetim: %s"
                                   % ("ACIK" if self.watchdog_on else "KAPALI"))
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
                color, title = C_MUT, "AYGIT BULUNAMADI"
                sub = "Listede ses aygiti bulunamadi."
            elif not locked:
                color, title = C_BAD, "KORUMA YOK"
                sub = "Windows Update surucunu istedigimiz zaman degistirebilir."
            elif same is False:
                color, title = C_WARN, "KILIT VAR AMA SURUCU DEGISMIS"
                sub = "Kurulu surucu, kilitledigimiz surucuyle ayni degil. 'Surucumu Geri Yukle' dugmesini kullan."
            elif retro == 1:
                color, title = C_WARN, "KILIT VAR - RISKLI AYAR"
                sub = "'Zaten kurulu cihazlari sokme' ACIK: Windows mevcut cihazi kaldirabilir."
            else:
                color, title = C_OK, "KORUMA AKTIF"
                sub = "Windows bu cihaza yeni surucu kuramaz. Kendi surucun guvende."
            if not is_admin():
                sub += "     (Yetkisiz mod: degisiklik yapamazsin)"
            for w in (self.banner, self.banner_title, self.banner_sub):
                w.configure(bg=color)
            self.banner_title.configure(text=title)
            self.banner_sub.configure(text=sub)

            def setrow(key, text, fg=C_TEXT):
                self.info_rows[key].configure(text=text, fg=fg)

            if self.temp_until:
                left = (self.temp_until - datetime.now()).total_seconds()
                if left > 0:
                    setrow("Koruma durumu",
                           "GECICI ACIK - %d dk sonra tekrar kilitlenecek"
                           % int(left // 60), C_WARN)
                else:
                    setrow("Koruma durumu", "Tekrar kilitleniyor...", C_WARN)
            else:
                setrow("Koruma durumu",
                       ("AKTIF  (%d donanim ID yasakli)" % len(locked_ids)) if locked
                       else "KAPALI",
                       C_OK if locked else C_BAD)
            setrow("Hedef aygit", dev["name"] if dev else "-")
            setrow("Su anki surucu",
                   "%s   |   surum %s   |   %s" % (dev["provider"] or "?",
                                                   dev["version"] or "?",
                                                   dev["inf_path"] or "?")
                   if dev else "-")
            if snap:
                txt = "%s   |   surum %s   |   %s" % (snap.get("provider") or "?",
                                                      snap.get("version") or "?",
                                                      snap.get("inf_path") or "?")
                txt += "   (kurulu olanla ayni)" if same else "   (KURULU OLANDAN FARKLI)"
                setrow("Kilitleme anindaki surucun", txt,
                       C_TEXT if same else C_WARN)
            else:
                setrow("Kilitleme anindaki surucun",
                       "kayit yok - once 'Kilitle' dugmesine bas", C_MUT)
            setrow("Yasakli donanim ID",
                   "\n".join(locked_ids) if locked_ids else "-",
                   C_TEXT if locked_ids else C_MUT)
            setrow("Zaten kurulu cihazlari sokme",
                   "HAYIR - guvenli" if retro != 1 else "EVET - riskli!",
                   C_TEXT if retro != 1 else C_BAD)
            setrow("Otomatik denetim gorevi",
                   "KURULU (her saat kontrol eder)" if self.watchdog_on else "kurulu degil",
                   C_OK if self.watchdog_on else C_MUT)
            setrow("Windows Update surucu aramasi", wu_drivers_text())
            self.footer.configure(
                text="Son guncelleme: %s   -   ekran kendiliginden yenilenir   -   v%s"
                     % (datetime.now().strftime("%H:%M:%S"), APP_VERSION))

        def _timer(self):
            try:
                self.refresh_status()
            except Exception as exc:
                self.log("Durum okunamadi: %s" % exc)
            self.ticks += 1
            if self.ticks % 12 == 0:
                self.watchdog_on = watchdog_status()
                self.b_watch.configure(text="Otomatik Denetim: %s"
                                       % ("ACIK" if self.watchdog_on else "KAPALI"))
            self.root.after(5000, self._timer)

        # ---------------- dugmeler ----------------
        def ask(self, question):
            return messagebox.askyesno(APP_NAME, question)

        def on_block(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(APP_NAME, "Once listeden bir aygit sec.")
                return
            if is_device_locked(dev):
                messagebox.showinfo(APP_NAME, "Bu aygit zaten kilitli.")
                return
            if not self.ask("Aygit kilitlenecek:\n\n   %s\n\nDonanim ID'leri Windows'un "
                            "'surucu yuklenemez' listesine eklenecek.\n"
                            "Windows Update artik bu cihaza surucu kuramayacak.\n\n"
                            "Onayliyor musun?" % dev["name"]):
                return
            try:
                add_lock(dev, log=self.log)
                gpupdate(log=self.log)
            except Exception as exc:
                self.log("HATA: %s" % exc)
                messagebox.showerror(APP_NAME, "Kilitlenemedi: %s" % exc)
                return
            self.refresh_devices()
            messagebox.showinfo(APP_NAME, "Kilitleme tamamlandi.\n\n"
                                          "Ustteki bant yesil olmali. Artik Windows "
                                          "bu cihaza surucu kuramaz.")

        def on_unblock(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(APP_NAME, "Once listeden bir aygit sec.")
                return
            if not is_device_locked(dev):
                messagebox.showinfo(APP_NAME, "Bu aygit zaten kilitli degil.")
                return
            if not self.ask("Kilit kaldirilacak:\n\n   %s\n\n"
                            "Windows Update tekrar bu cihaza surucu kurabilir.\n\n"
                            "Emin misin?" % dev["name"]):
                return
            try:
                remove_lock(dev, log=self.log)
                gpupdate(log=self.log)
            except Exception as exc:
                self.log("HATA: %s" % exc)
                messagebox.showerror(APP_NAME, "Kilit kaldirilamadi: %s" % exc)
                return
            self.refresh_devices()
            messagebox.showinfo(APP_NAME, "Kilit kaldirildi.")

        def on_temp(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(APP_NAME, "Once listeden bir aygit sec.")
                return
            if not is_device_locked(dev):
                messagebox.showinfo(APP_NAME, "Bu aygit zaten kilitli degil; "
                                              "surucuyu simdi kurabilirsin.")
                return
            minutes = 10
            if not self.ask("Kilit %d dakiligina kaldirilacak.\n\n"
                            "Simdi kendi surucunu (AAF Optimus) kurabilirsin.\n"
                            "Program acik kalsin; sure bitince kilit geri konur."
                            % minutes):
                return
            try:
                remove_lock(dev, log=self.log)
                gpupdate(log=self.log)
            except Exception as exc:
                self.log("HATA: %s" % exc)
                messagebox.showerror(APP_NAME, "Kilit kaldirilamadi: %s" % exc)
                return
            self.temp_until = datetime.now() + timedelta(minutes=minutes)
            self.sel_inst = dev["instance_id"]
            threading.Thread(target=self._relock,
                             args=(dev["instance_id"], minutes * 60),
                             daemon=True).start()
            self.refresh_devices()
            messagebox.showinfo(APP_NAME, "Kilit %d dakiligina kaldirildi.\n\n"
                                          "Surucuyu simdi kur. Program acik kalsin; "
                                          "sure bitince kilit geri konur." % minutes)

        def _relock(self, instance_id, seconds):
            def say(msg):
                self.root.after(0, lambda: self.log(msg))
            time.sleep(seconds)
            dev = find_device(instance_id)
            if not dev:
                say("Gecici acilma bitti ama aygit bulunamadi.")
                self.temp_until = None
                return
            try:
                add_lock(dev, log=say)
                gpupdate(log=say)
                say("Kilit geri kondu.")
            except Exception as exc:
                say("Kilit geri konamadi: %s" % exc)
            self.temp_until = None
            self.root.after(0, self.refresh_devices)
            self.root.after(0, lambda: messagebox.showinfo(
                APP_NAME, "Sure doldu, kilit geri kondu."))

        def on_restore(self):
            if not self.need_admin():
                return
            dev = self.current_device()
            if not dev:
                messagebox.showwarning(APP_NAME, "Once listeden bir aygit sec.")
                return
            entry = load_state()["entries"].get(dev["instance_id"])
            if not entry:
                messagebox.showinfo(APP_NAME, "Bu aygit icin kayitli surucu yedegi yok.\n\n"
                                              "Once 'Kilitle' dugmesiyle kaydet; "
                                              "Windows surucuyu degistirirse bu dugmeyle "
                                              "geri yuklersin.")
                return
            snap = entry.get("snapshot", {})
            if not self.ask("Geri yuklenecek surucu:\n\n   %s   surum %s   (%s)\n\n"
                            "Onayliyor musun?" % (snap.get("provider") or "?",
                                                  snap.get("version") or "?",
                                                  snap.get("inf_path") or "?")):
                return
            restore_driver(dev, log=self.log)
            self.refresh_devices()

        def on_check(self):
            try:
                problems = check_all(log=self.log)
            except Exception as exc:
                self.log("HATA: %s" % exc)
                return
            self.refresh_devices()
            if problems:
                messagebox.showwarning(APP_NAME, "Sorun bulundu:\n\n - "
                                               + "\n - ".join(problems)
                                               + "\n\nGerekirse 'Surucumu Geri Yukle' "
                                                 "dugmesini kullan.")
            else:
                messagebox.showinfo(APP_NAME, "Her sey yolunda.\n\n"
                                              "Kilitler yerinde, surucun degismemis.")

        def on_watchdog(self):
            if not self.need_admin():
                return
            if watchdog_status():
                if not self.ask("Otomatik denetim gorevi SILINECEK.\n\n"
                                "Windows surucunu degistirirse artik kendiliginden "
                                "geri yuklenmez.\n\nEmin misin?"):
                    return
                watchdog_remove(log=self.log)
            else:
                if not self.ask("Otomatik denetim KURULACAK.\n\n"
                                "Arka planda her saat kontrol eder; Windows surucunu "
                                "degistirdiyse kaydettigi surucuyu geri yukler.\n\n"
                                "Onayliyor musun?"):
                    return
                watchdog_install(log=self.log)
            self.refresh_devices()

        def on_gpupdate(self):
            gpupdate(log=self.log)
            self.refresh_devices()
            messagebox.showinfo(APP_NAME, "Politikalar yenilendi.")

        def on_shortcut(self):
            if not self.ask("Masasustune kisayol olusturulsun mu?\n\n"
                            "(Cift tikladiginda yonetici olarak acilir)"):
                return
            make_shortcut(log=self.log)

    root = tk.Tk()
    try:
        icon_dir = getattr(sys, "_MEIPASS", HERE)
        ico = os.path.join(icon_dir, "app.ico")
        if os.path.exists(ico):
            root.iconbitmap(ico)
    except Exception:
        pass
    app = App(root)
    app.log("Program basladi.   Yonetici yetkisi: %s"
            % ("VAR" if is_admin() else "YOK"))
    root.mainloop()
    return 0



# --------------------------------------------------------------------------
# komut satiri
# --------------------------------------------------------------------------
def print_devices():
    devices = enumerate_devices()
    if not devices:
        echo("Ses sinifinda (MEDIA) aygit bulunamadi.")
        return
    for i, dev in enumerate(devices, 1):
        echo("%2d) %-32s | %-26s | %-13s | %-9s | %s" % (
            i, dev["name"][:32], (dev["provider"] or "-")[:26],
            (dev["version"] or "-")[:13], (dev["inf_path"] or "-")[:9],
            "KILITLI" if is_device_locked(dev) else "-"))
        echo("     aygit ornegi : %s" % dev["instance_id"])
        for h in dev["hardware_ids"]:
            echo("     donanim id  : %s" % h)


def print_status():
    info = policy_info()
    echo("Kisitlama politikasi (DenyDeviceIDs)      : %s"
         % ("ACIK" if info["enabled"] == 1 else "kapali"))
    echo("Zaten kurulu cihazlari sokme (Retroactive): %s"
         % ("ACIK  <-- kotu, cihazini sokebilir!" if info["retroactive"] == 1
            else "kapali (dogru olan budur)"))
    if info["entries"]:
        echo("Yasaklanan donanim ID'leri:")
        for name in sorted(info["entries"], key=lambda x: (len(x), x)):
            echo("   [%s] %s" % (name, info["entries"][name]))
    else:
        echo("Yasaklanan donanim ID'si yok.")
    st = load_state()
    echo("Program kaydi: %d aygit (%s)" % (len(st["entries"]), STATE_FILE))
    for inst, entry in st["entries"].items():
        snap = entry.get("snapshot") or {}
        echo("   %s | %s %s (%s)" % (entry.get("name"), snap.get("provider"),
                                     snap.get("version"), snap.get("inf_path")))
        echo("      -> %s" % inst)
    echo("Windows Update surucu aramasi : %s" % wu_drivers_text())
    echo("Otomatik denetim gorevi       : %s" % ("KURULU" if watchdog_status() else "yok"))


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog=os.path.basename(APP_PATH),
        description="%s v%s - belirli bir donanim icin Windows'un surucu "
                    "degistirmesini engeller." % (APP_NAME, APP_VERSION),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Ornekler:\n"
               "  driver_lock.py                       grafik arayuz\n"
               "  driver_lock.py --list                ses cihazlarini listele\n"
               "  driver_lock.py --block               Realtek ALC1220'yi kilitle\n"
               "  driver_lock.py --status              kilit durumunu goster\n"
               "  driver_lock.py --check               surucun hala yerinde mi\n"
               "  driver_lock.py --unblock             kilidi kaldir (geri al)\n"
               "  driver_lock.py --temp-unlock 10      10 dk kilidi kaldir\n")
    ap.add_argument("--list", action="store_true", help="ses cihazlarini listele")
    ap.add_argument("--status", action="store_true", help="kilit/politika durumunu goster")
    ap.add_argument("--block", action="store_true", help="secili aygiti kilitle")
    ap.add_argument("--unblock", action="store_true", help="secili aygitin kilidini kaldir")
    ap.add_argument("--unblock-all", action="store_true", help="tum kilitleri kaldir")
    ap.add_argument("--temp-unlock", type=int, metavar="DAKIKA",
                    help="kilidi N dakika kaldir, sonra geri koy")
    ap.add_argument("--check", action="store_true", help="surucu/kilit denetimi yap")
    ap.add_argument("--restore-auto", action="store_true",
                    help="--check ile birlikte: surucu degistiyse geri yukle")
    ap.add_argument("--restore", action="store_true", help="kayitli surucu paketini geri yukle")
    ap.add_argument("--watchdog", choices=["install", "remove", "status"],
                    help="saatlik otomatik denetim gorevi")
    ap.add_argument("--wu-drivers", choices=["on", "off", "status"],
                    help="Windows Update surucu aramasi (TUM sistemi etkiler!)")
    ap.add_argument("--shortcut", action="store_true", help="masaustune kisayol ekle")
    ap.add_argument("--gpupdate", action="store_true",
                    help="politikalari hemen yenile (gpupdate /force)")
    ap.add_argument("--id", dest="dev_id", metavar="ID",
                    help="aygit ornegi veya donanim ID'si (belirterek secmek icin)")
    ap.add_argument("--dry-run", action="store_true",
                    help="hicbir sey yazmadan ne yapacagini goster")
    ap.add_argument("--no-elevate", action="store_true", help="yonetici olmaya calisma")
    ap.add_argument("--selftest", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)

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
            echo("Yonetici yetkisi verilmedi; arayuz salt-okunur calisacak.")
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
        echo("HATA: bu islem icin yonetici yetkisi gerekli (UAC penceresini onayla).")
        return 2

    if args.list:
        print_devices()
    if args.status:
        print_status()
    if args.block:
        dev = pick_device(args.dev_id)
        echo("Aygit        : %s" % dev["name"])
        echo("Aygit ornegi : %s" % dev["instance_id"])
        add_lock(dev, dry=args.dry_run)
        if not args.dry_run:
            echo("KILITLENDI. Kesinlestirmek icin: python driver_lock.py --gpupdate "
                 "veya bilgisayari yeniden baslat.")
        else:
            echo("DRY-RUN: hicbir sey yazilmadi.")
    if args.unblock:
        dev = pick_device(args.dev_id)
        echo("Aygit ornegi : %s" % dev["instance_id"])
        remove_lock(dev, dry=args.dry_run)
        echo("KILIT KALDIRILDI." if not args.dry_run else "DRY-RUN: hicbir sey silinmedi.")
    if args.unblock_all:
        for inst in list(load_state()["entries"].keys()):
            dev = find_device(inst)
            if dev:
                remove_lock(dev, dry=args.dry_run)
        echo("TUM KILITLER KALDIRILDI.")
    if args.temp_unlock is not None:
        dev = pick_device(args.dev_id)
        remove_lock(dev)
        echo("Kilit %d dakiligina kaldirildi. Simdi kendi surucunu kurabilirsin."
             % args.temp_unlock)
        echo("Bu pencereyi KAPATMA; sure bitince kilit geri konacak.")
        time.sleep(max(1, args.temp_unlock) * 60)
        add_lock(find_device(dev["instance_id"]) or dev)
        echo("Kilit geri kondu.")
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
        echo("Otomatik denetim gorevi: %s" % ("KURULU" if watchdog_status() else "yok"))
    if args.wu_drivers == "status":
        echo("Windows Update surucu aramasi: %s" % wu_drivers_status())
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
        echo("HATA: %s" % exc)
        traceback.print_exc()
        sys.exit(1)











