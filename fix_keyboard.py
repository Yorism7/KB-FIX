#!/usr/bin/env python3
"""
แก้ keyboard layout บน Windows ให้เหลือเฉพาะ ไทย (เกษมณี) + US English

ตรวจ KLID จาก registry ของเครื่องจริง (บางเครื่อง 0000041E=เกษมณี, 0000041F=Turkish Q)
แก้ทั้ง HKCU และ HKEY_USERS\\.DEFAULT (ต้อง Admin — สคริปต์จะขอ UAC อัตโนมัติ)
"""

from __future__ import annotations

import argparse
import ctypes
import json
import subprocess
import sys
import winreg
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

BACKUP_DIR = Path(__file__).resolve().parent / "backups"
DEFAULT_USER_PROFILE = r".DEFAULT\Control Panel\International\User Profile"
DEFAULT_USER_PROFILE_BACKUP = r".DEFAULT\Control Panel\International\User Profile System Backup"
HKCU_USER_PROFILE_BACKUP = r"Control Panel\International\User Profile System Backup"
LANGUAGE_SYNC_PATH = r"Software\Microsoft\Windows\CurrentVersion\SettingSync\Groups\Language"
KL_ROOT = r"SYSTEM\CurrentControlSet\Control\Keyboard Layouts"
TOGGLE_PATH = r"Keyboard Layout\Toggle"
# 4 = ปุ่ม ` (~) ใต้ Esc สลับภาษา (ตัวหนอน), 3 = ปิด hotkey layout แยก
HOTKEY_GRAVE = "4"
HOTKEY_DISABLED = "3"


@dataclass(frozen=True)
class LayoutIds:
    th_klid: str      # 8 hex เช่น 0000041E
    us_klid: str      # 00000409
    th_tip: str       # 041E:0000041E
    us_tip: str       # 0409:00000409
    th_asm: str       # 0x0000041E
    us_asm: str       # 0x00000409

    @property
    def keep_klids(self) -> set[str]:
        return {self.th_klid.lower(), self.us_klid.lower()}

    @property
    def keep_asm(self) -> tuple[str, str]:
        return (self.us_asm, self.th_asm)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except AttributeError:
        return False


def relaunch_as_admin(extra_args: list[str]) -> None:
    script = str(Path(__file__).resolve())
    params = " ".join(f'"{a}"' for a in [script, *extra_args])
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)


def run_ps(script: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )


def read_reg(root: int, path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    skip = {"", "PSPath", "PSParentPath", "PSChildName", "PSDrive", "PSProvider"}
    try:
        with winreg.OpenKey(root, path) as key:
            i = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, i)
                    if name not in skip:
                        out[name] = str(value)
                    i += 1
                except OSError:
                    break
    except OSError:
        pass
    return out


def list_subkeys(root: int, path: str) -> list[str]:
    out: list[str] = []
    try:
        with winreg.OpenKey(root, path) as key:
            i = 0
            while True:
                try:
                    out.append(winreg.EnumKey(key, i))
                    i += 1
                except OSError:
                    break
    except OSError:
        pass
    return out


def detect_layout_ids() -> LayoutIds:
    """อ่าน KLID จริงจาก HKLM — ไม่ hardcode เพราะแต่ละเครื่องอาจต่างกัน"""
    th_klid = us_klid = None
    for klid in list_subkeys(winreg.HKEY_LOCAL_MACHINE, KL_ROOT):
        if not klid.startswith("0000"):
            continue
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, f"{KL_ROOT}\\{klid}") as key:
                text = winreg.QueryValueEx(key, "Layout Text")[0]
                try:
                    dll = winreg.QueryValueEx(key, "Layout File")[0].upper()
                except OSError:
                    dll = ""
        except OSError:
            continue
        if th_klid is None and ("KEDMANEE" in text.upper() or dll.startswith("KBDTH")):
            th_klid = klid.lower()
        if us_klid is None and text.strip().upper() == "US" and dll == "KBDUS.DLL":
            us_klid = klid.lower()

    if not th_klid or not us_klid:
        raise RuntimeError("หา KLID ของไทยเกษมณีหรือ US ไม่เจอใน registry")

    lang = "041e"  # Thai
    th_tip = f"{lang}:{th_klid}"
    us_tip = f"0409:{us_klid}"
    return LayoutIds(
        th_klid=th_klid,
        us_klid=us_klid,
        th_tip=th_tip,
        us_tip=us_tip,
        th_asm=f"0x{th_klid.upper()}",
        us_asm=f"0x{us_klid.upper()}",
    )


def get_loaded_layouts(ids: LayoutIds) -> list[str]:
    user32 = ctypes.windll.user32
    n = user32.GetKeyboardLayoutList(0, None)
    arr = (ctypes.c_void_p * n)()
    user32.GetKeyboardLayoutList(n, arr)
    keep = {int(ids.th_klid, 16), int(ids.us_klid, 16)}
    lines: list[str] = []
    for hkl in arr:
        hkl = int(hkl or 0)
        klid = hkl & 0xFFFF
        ok = klid in keep
        lines.append(f"0x{hkl:08X} klid=0x{klid:04X} [{'OK' if ok else 'ลบ'}]")
    return lines


def get_state(ids: LayoutIds) -> dict:
    ps = run_ps("Get-WinUserLanguageList | ConvertTo-Json -Depth 5 -Compress")
    langs = json.loads(ps.stdout.strip()) if ps.returncode == 0 and ps.stdout.strip() else []
    if isinstance(langs, dict):
        langs = [langs]
    prof = read_reg(winreg.HKEY_USERS, DEFAULT_USER_PROFILE)
    return {
        "ids": {"th": ids.th_klid, "us": ids.us_klid, "th_tip": ids.th_tip, "us_tip": ids.us_tip},
        "languages": langs,
        "loaded_layouts": get_loaded_layouts(ids),
        "hkcu_preload": read_reg(winreg.HKEY_CURRENT_USER, "Keyboard Layout\\Preload"),
        "default_preload": read_reg(winreg.HKEY_USERS, r".DEFAULT\Keyboard Layout\Preload"),
        "default_substitutes": read_reg(winreg.HKEY_USERS, r".DEFAULT\Keyboard Layout\Substitutes"),
        "default_profile_langs": prof.get("Languages", ""),
        "default_profile_subkeys": list_subkeys(winreg.HKEY_USERS, DEFAULT_USER_PROFILE),
        "default_backup_langs": read_reg(winreg.HKEY_USERS, DEFAULT_USER_PROFILE_BACKUP).get("Languages", ""),
        "default_backup_subkeys": list_subkeys(winreg.HKEY_USERS, DEFAULT_USER_PROFILE_BACKUP),
        "hkcu_backup_langs": read_reg(winreg.HKEY_CURRENT_USER, HKCU_USER_PROFILE_BACKUP).get("Languages", ""),
        "hkcu_ctf_assembly": list_subkeys(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\CTF\SortOrder\AssemblyItem"),
        "default_ctf_assembly": list_subkeys(winreg.HKEY_USERS, r".DEFAULT\Software\Microsoft\CTF\SortOrder\AssemblyItem"),
        "hkcu_toggle": read_reg(winreg.HKEY_CURRENT_USER, TOGGLE_PATH),
        "default_toggle": read_reg(winreg.HKEY_USERS, rf".DEFAULT\{TOGGLE_PATH}"),
    }


def _has_uk_profile(subkeys: list[str], langs: str) -> bool:
    return "en-GB" in subkeys or "en-GB" in str(langs)


def needs_hkcu_fix(state: dict, ids: LayoutIds) -> bool:
    keep = ids.keep_klids
    for klid in state.get("hkcu_preload", {}).values():
        if klid.lower() not in keep:
            return True
    for item in state.get("hkcu_ctf_assembly", []):
        if item.replace("0x", "").lower() not in {ids.th_asm.lower(), ids.us_asm.lower()}:
            return True
    if _has_uk_profile([], state.get("hkcu_backup_langs", "")):
        return True
    for line in state.get("loaded_layouts", []):
        if "[ลบ]" in line:
            return True
    return False


def needs_toggle_fix(state: dict) -> bool:
    for key in ("hkcu_toggle", "default_toggle"):
        t = state.get(key, {})
        if t.get("Language Hotkey") != HOTKEY_GRAVE or t.get("Hotkey") != HOTKEY_GRAVE:
            return True
        if t.get("Layout Hotkey") != HOTKEY_DISABLED:
            return True
    # HKCU ต้องมีเสมอ; .DEFAULT อาจยังไม่มี key
    if not state.get("hkcu_toggle"):
        return True
    return False


def needs_default_fix(state: dict, ids: LayoutIds) -> bool:
    keep = ids.keep_klids
    for klid in state.get("default_preload", {}).values():
        if klid.lower() not in keep:
            return True
    if state.get("default_substitutes"):
        return True
    if "en-GB" in state.get("default_profile_subkeys", []):
        return True
    if "en-GB" in str(state.get("default_profile_langs", "")):
        return True
    if _has_uk_profile(
        state.get("default_backup_subkeys", []),
        state.get("default_backup_langs", ""),
    ):
        return True
    for item in state.get("default_ctf_assembly", []):
        if item.replace("0x", "").lower() not in {ids.th_asm.lower(), ids.us_asm.lower()}:
            return True
    return False


def needs_any_fix(state: dict, ids: LayoutIds) -> bool:
    return needs_default_fix(state, ids) or needs_toggle_fix(state) or needs_hkcu_fix(state, ids)


def backup(state: dict) -> None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    (BACKUP_DIR / f"keyboard_state_{ts}.json").write_text(
        json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    for hive, name in [
        (r"HKEY_USERS\.DEFAULT\Keyboard Layout", f"default_keyboard_layout_{ts}.reg"),
        (r"HKEY_USERS\.DEFAULT\Control Panel\International\User Profile", f"default_user_profile_{ts}.reg"),
    ]:
        subprocess.run(["reg", "export", hive, str(BACKUP_DIR / name), "/y"], capture_output=True)


def utf16_multi(*items: str) -> str:
    data = bytearray()
    for item in items:
        data.extend(item.encode("utf-16-le"))
        data.extend(b"\x00\x00")
    data.extend(b"\x00\x00")
    return "hex(7):" + ",".join(f"{b:02x}" for b in data)


def write_default_reg(path: Path, ids: LayoutIds) -> None:
    th_upper = ids.th_klid.upper()
    us_upper = ids.us_klid.upper()
    langs_hex = utf16_multi("th", "en-US")

    # ลบ assembly ที่ไม่ต้องการ (Turkish Q, UK, ฯลฯ) — ไม่ลบ th/us ที่ถูกต้อง
    bad_asm = []
    for item in list_subkeys(winreg.HKEY_USERS, r".DEFAULT\Software\Microsoft\CTF\SortOrder\AssemblyItem"):
        if item.lower() not in {ids.th_asm.lower(), ids.us_asm.lower()}:
            bad_asm.append(item)

    sub_deletes = []
    for name in read_reg(winreg.HKEY_USERS, r".DEFAULT\Keyboard Layout\Substitutes"):
        sub_deletes.append(f'"{name}"=-')

    preload_deletes = []
    for name in read_reg(winreg.HKEY_USERS, r".DEFAULT\Keyboard Layout\Preload"):
        if name.isdigit() and int(name) > 2:
            preload_deletes.append(f'"{name}"=-')

    asm_deletes = "\n".join(
        f"[-HKEY_USERS\\.DEFAULT\\Software\\Microsoft\\CTF\\SortOrder\\AssemblyItem\\{a}]"
        for a in bad_asm
    )

    wrong_th_tips = [t for t in ("041E:0000041F", "041E:0000041E") if t.upper() != ids.th_tip.upper()]
    th_clears = "\n".join(f'"{t}"=-' for t in wrong_th_tips)

    content = "\r\n".join([
        "Windows Registry Editor Version 5.00",
        "",
        f"; {datetime.now():%Y-%m-%d %H:%M:%S}  Thai={th_upper}  US={us_upper}",
        "",
        r"[HKEY_USERS\.DEFAULT\Keyboard Layout\Preload]",
        f'"1"="{th_upper}"',
        f'"2"="{us_upper}"',
        *preload_deletes,
        "",
        r"[HKEY_USERS\.DEFAULT\Keyboard Layout\Substitutes]",
        *sub_deletes,
        "",
        r"[HKEY_USERS\.DEFAULT\Software\Microsoft\CTF\SortOrder\Language]",
        f'"00000000"="{ids.th_klid}"',
        f'"00000001"="{ids.us_klid}"',
        '"00000002"=-',
        "",
        *asm_deletes.splitlines(),
        "",
        r"[HKEY_USERS\.DEFAULT\Control Panel\International\User Profile]",
        f'"Languages"={langs_hex}',
        "",
        r"[-HKEY_USERS\.DEFAULT\Control Panel\International\User Profile\en-GB]",
        "",
        r"[HKEY_USERS\.DEFAULT\Control Panel\International\User Profile System Backup]",
        f'"Languages"={langs_hex}',
        "",
        r"[-HKEY_USERS\.DEFAULT\Control Panel\International\User Profile System Backup\en-GB]",
        "",
        r"[HKEY_USERS\.DEFAULT\Control Panel\International\User Profile System Backup\th]",
        *th_clears.splitlines(),
        f'"{ids.th_tip.upper()}"=dword:00000001',
        "",
        r"[HKEY_USERS\.DEFAULT\Control Panel\International\User Profile System Backup\en-US]",
        '"0409:00020409"=-',
        f'"{ids.us_tip.upper()}"=dword:00000001',
        "",
        r"[HKEY_USERS\.DEFAULT\Control Panel\International\User Profile\th]",
        *th_clears.splitlines(),
        f'"{ids.th_tip.upper()}"=dword:00000001',
        "",
        r"[HKEY_USERS\.DEFAULT\Control Panel\International\User Profile\en-US]",
        '"0409:00020409"=-',
        f'"{ids.us_tip.upper()}"=dword:00000001',
        "",
        r"[HKEY_USERS\.DEFAULT\Keyboard Layout\Toggle]",
        f'"Language Hotkey"="{HOTKEY_GRAVE}"',
        f'"Hotkey"="{HOTKEY_GRAVE}"',
        f'"Layout Hotkey"="{HOTKEY_DISABLED}"',
        "",
    ])
    # reg import ต้องการ UTF-16 LE + BOM
    path.write_text(content, encoding="utf-16")


def apply_hkcu_fix(ids: LayoutIds) -> None:
    keep_asm = "@('" + "','".join(ids.keep_asm) + "')"
    ps = rf"""
$ErrorActionPreference = 'Stop'
$keepAsm = {keep_asm}
$list = Get-WinUserLanguageList
@($list | Where-Object {{ $_.LanguageTag -notin @('th','en-US') }}) | ForEach-Object {{ [void]$list.Remove($_) }}
if (-not ($list | Where-Object LanguageTag -eq 'th')) {{ [void]$list.Add('th') }}
if (-not ($list | Where-Object LanguageTag -eq 'en-US')) {{ [void]$list.Add('en-US') }}
($list | Where-Object LanguageTag -eq 'th').InputMethodTips.Clear()
($list | Where-Object LanguageTag -eq 'th').InputMethodTips.Add('{ids.th_tip.upper()}')
($list | Where-Object LanguageTag -eq 'en-US').InputMethodTips.Clear()
($list | Where-Object LanguageTag -eq 'en-US').InputMethodTips.Add('{ids.us_tip.upper()}')
Set-WinUserLanguageList $list -Force
Set-WinDefaultInputMethodOverride -InputTip '{ids.us_tip.upper()}'

$preload = 'HKCU:\Keyboard Layout\Preload'
$p = Get-ItemProperty $preload -EA 0
if ($p) {{ $p.PSObject.Properties | ? {{ $_.Name -match '^\d+$' }} | % {{ Remove-ItemProperty $preload -Name $_.Name -Force -EA 0 }} }}
Set-ItemProperty $preload -Name '1' -Value '{ids.th_klid.upper()}' -Type String -Force
Set-ItemProperty $preload -Name '2' -Value '{ids.us_klid.upper()}' -Type String -Force

$sub = 'HKCU:\Keyboard Layout\Substitutes'
if (Test-Path $sub) {{
    $s = Get-ItemProperty $sub -EA 0
    if ($s) {{ $s.PSObject.Properties | ? {{ $_.Name -notmatch '^PS' }} | % {{ Remove-ItemProperty $sub -Name $_.Name -Force -EA 0 }} }}
}}

$asmBase = 'HKCU:\Software\Microsoft\CTF\SortOrder\AssemblyItem'
if (Test-Path $asmBase) {{
    Get-ChildItem $asmBase -EA 0 | ? {{ $_.PSChildName -notin $keepAsm }} | % {{ Remove-Item -LiteralPath $_.PSPath -Recurse -Force -EA 0 }}
    $thAsm = Join-Path $asmBase '{ids.th_asm}'
    $usAsm = Join-Path $asmBase '{ids.us_asm}'
    if (-not (Test-Path $thAsm) -and (Test-Path $usAsm)) {{ Copy-Item $usAsm $thAsm -Recurse -Force }}
}}
$langPath = 'HKCU:\Software\Microsoft\CTF\SortOrder\Language'
if (Test-Path $langPath) {{
    $lp = Get-ItemProperty $langPath -EA 0
    if ($lp) {{ $lp.PSObject.Properties | ? {{ $_.Name -match '^\d+$' }} | % {{ Remove-ItemProperty $langPath -Name $_.Name -Force -EA 0 }} }}
    Set-ItemProperty $langPath -Name '00000000' -Value '{ids.th_klid}' -Type String -Force
    Set-ItemProperty $langPath -Name '00000001' -Value '{ids.us_klid}' -Type String -Force
}}

$prof = 'HKCU:\Control Panel\International\User Profile'
if (Test-Path (Join-Path $prof 'en-GB')) {{ Remove-Item (Join-Path $prof 'en-GB') -Recurse -Force -EA 0 }}
$th = Join-Path $prof 'th'
if (Test-Path $th) {{
    Remove-ItemProperty $th -Name '041E:0000041F' -Force -EA 0
    if ('{ids.th_tip.upper()}' -ne '041E:0000041E') {{ Remove-ItemProperty $th -Name '041E:0000041E' -Force -EA 0 }}
    Set-ItemProperty $th -Name '{ids.th_tip.upper()}' -Value 1 -Type DWord -Force
}}

# ลบ en-GB จาก System Backup (Windows ใช้คืนค่า UK หลัง reboot)
$profBackup = 'HKCU:\Control Panel\International\User Profile System Backup'
if (-not (Test-Path $profBackup)) {{ New-Item -Path $profBackup -Force | Out-Null }}
if (Test-Path (Join-Path $profBackup 'en-GB')) {{ Remove-Item (Join-Path $profBackup 'en-GB') -Recurse -Force -EA 0 }}
Set-ItemProperty $profBackup -Name 'Languages' -Value @('th','en-US') -Type MultiString -Force
$bkEn = Join-Path $profBackup 'en-US'
if (-not (Test-Path $bkEn)) {{ New-Item -Path $bkEn -Force | Out-Null }}
Set-ItemProperty $bkEn -Name '{ids.us_tip.upper()}' -Value 1 -Type DWord -Force

# ปิด cloud sync ภาษา (ป้องกัน en-GB กลับจาก Microsoft account)
$sync = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\SettingSync\Groups\Language'
if (-not (Test-Path $sync)) {{ New-Item -Path $sync -Force | Out-Null }}
Set-ItemProperty $sync -Name 'Enabled' -Value 0 -Type DWord -Force

$toggle = 'HKCU:\Keyboard Layout\Toggle'
if (-not (Test-Path $toggle)) {{ New-Item -Path $toggle -Force | Out-Null }}
Set-ItemProperty $toggle -Name 'Language Hotkey' -Value '{HOTKEY_GRAVE}' -Type String -Force
Set-ItemProperty $toggle -Name 'Hotkey' -Value '{HOTKEY_GRAVE}' -Type String -Force
Set-ItemProperty $toggle -Name 'Layout Hotkey' -Value '{HOTKEY_DISABLED}' -Type String -Force

Get-Process ctfmon -EA 0 | Stop-Process -Force -EA 0
Start-Process "$env:SystemRoot\System32\ctfmon.exe"
Write-Output OK
"""
    r = run_ps(ps)
    if r.returncode != 0 or "OK" not in r.stdout:
        print("HKCU error:", r.stderr or r.stdout, file=sys.stderr)
        sys.exit(1)


def copy_settings_to_system() -> None:
    """คัดลอกการตั้งค่าจาก HKCU ไป Welcome screen / .DEFAULT"""
    ps = """
$ErrorActionPreference = 'Stop'
Copy-UserInternationalSettingsToSystem -WelcomeScreen $true -NewUser $true
Write-Output OK
"""
    r = run_ps(ps)
    if r.returncode != 0 or "OK" not in r.stdout:
        print("Copy-UserInternationalSettingsToSystem error:", r.stderr or r.stdout, file=sys.stderr)


def set_ignore_remote_layout() -> None:
    """ป้องกัน Windows เพิ่ม layout จาก remote/session อื่น (ต้อง Admin)"""
    if not is_admin():
        return
    ps = r"""
$ErrorActionPreference = 'SilentlyContinue'
$p = 'HKLM:\SYSTEM\CurrentControlSet\Control\Keyboard Layout'
if (-not (Test-Path $p)) { New-Item -Path $p -Force | Out-Null }
Set-ItemProperty -Path $p -Name 'IgnoreRemoteKeyboardLayout' -Value 1 -Type DWord -Force
Write-Output OK
"""
    run_ps(ps)


def import_default_reg(reg_path: Path) -> bool:
    return subprocess.run(["reg", "import", str(reg_path)], capture_output=True).returncode == 0


def print_state(state: dict, title: str, ids: LayoutIds) -> None:
    print(f"\n=== {title} ===")
    print(f"KLID บนเครื่องนี้: ไทย={ids.th_klid.upper()} ({ids.th_tip})  US={ids.us_klid.upper()}")
    for lang in state.get("languages", []):
        print(f"  {lang.get('LanguageTag')}: {', '.join(lang.get('InputMethodTips') or [])}")
    print("--- Layout ใน memory ---")
    for line in state.get("loaded_layouts", []):
        print(f"  {line}")
    print("--- .DEFAULT Preload ---")
    for k, v in sorted(state.get("default_preload", {}).items(), key=lambda x: int(x[0]) if x[0].isdigit() else 0):
        mark = "OK" if v.lower() in ids.keep_klids else "ลบ"
        print(f"  [{k}] = {v}  [{mark}]")
    print(f"--- .DEFAULT Profile: langs={state.get('default_profile_langs')} subs={state.get('default_profile_subkeys')}")
    if state.get("default_backup_subkeys") or state.get("default_backup_langs"):
        print(f"--- .DEFAULT System Backup: langs={state.get('default_backup_langs')} subs={state.get('default_backup_subkeys')}")
        if _has_uk_profile(state.get("default_backup_subkeys", []), state.get("default_backup_langs", "")):
            print("    [!] en-GB ใน System Backup — สาเหตุ UK กลับหลัง reboot")
    bad_ctf = [x for x in state.get("default_ctf_assembly", []) if x.replace("0x", "").lower() not in ids.keep_klids]
    if bad_ctf:
        print(f"--- .DEFAULT CTF ต้องลบ: {bad_ctf}")
    ht = state.get("hkcu_toggle", {})
    if ht:
        print(f"--- Hotkey สลับภาษา (HKCU): Language={ht.get('Language Hotkey')} Hotkey={ht.get('Hotkey')} Layout={ht.get('Layout Hotkey')}")
        ok = ht.get("Language Hotkey") == HOTKEY_GRAVE and ht.get("Hotkey") == HOTKEY_GRAVE
        print(f"    ปุ่ม ` (~) = {'OK' if ok else 'ต้องตั้งเป็น 4'}")


def write_readme(path: Path | None = None) -> Path:
    out = path or Path(__file__).resolve().parent / "README.md"
    out.write_text(
        r"""# KB-FIX

เครื่องมือแก้ปัญหา keyboard layout บน Windows ให้เหลือเฉพาะ **ไทย (เกษมณี)** และ **English (US)** — ลบ UK, US-International, Turkish Q

## ปัญหาที่แก้ได้

- Win+Space แสดง layout เกิน
- ลบใน Settings แล้วกลับมาหลัง reboot
- ตั้งภาษา th + en-US แล้วยังสลับ layout ได้หลายแบบ

## ความต้องการ

- Windows 10 / 11
- Python 3 (standard library)
- สิทธิ์ Administrator (แก้ HKEY_USERS\\.DEFAULT)

## วิธีใช้ (แนะนำ)

1. คลิกขวา **fix_default_admin.bat** → Run as administrator
2. กด Yes ที่ UAC
3. Sign out แล้ว Sign in ใหม่
4. กด **Win+Space** — ควรเหลือ 2 layout
5. กดปุ่ม backtick ( ` ) ใต้ Esc — สลับภาษา ไทย/EN

## ปุ่มลัดสลับภาษา

สคริปต์ตั้งให้ใช้ปุ่ม backtick / ตัวหนอน ( ` ) สลับภาษา:

- `Language Hotkey` = 4
- `Hotkey` = 4
- `Layout Hotkey` = 3 (ปิด Alt+Shift / Ctrl+Shift สลับ layout)

ตั้งทั้ง HKCU และ `.DEFAULT` — sign out/in หนึ่งครั้งหลังรัน

## คำสั่ง Python

```powershell
python fix_keyboard.py --dry-run
python fix_keyboard.py
python fix_keyboard.py --write-reg-only
```

## ไฟล์

| ไฟล์ | คำอธิบาย |
|------|----------|
| fix_default_admin.bat | สคริปต์หลัก (Admin) |
| fix_keyboard.py | Python script |
| fix_default.reg | registry .DEFAULT (auto) |
| backups/ | สำรองก่อนแก้ |

## วิธีทำงาน

**HKCU** — profile ผู้ใช้: WinUserLanguageList, Preload, CTF cache, ลบ en-GB

**HKEY_USERS\\.DEFAULT** — template ตอน login; UK กลับมาหลัง reboot ถ้าไม่แก้จุดนี้

## KLID บนเครื่องที่พบปัญหา

| KLID | ทั่วไป | เครื่องนี้ |
|------|--------|-----------|
| 0000041F | ไทย เกษมณี | Turkish Q |
| 0000041E | ไทย ประแจจ | ไทย เกษมณี |
| 00000409 | US | US |
| 00000809 | UK | UK |

สคริปต์ตรวจ KLID จาก Layout Text / Layout File อัตโนมัติ

## Backup

โฟลเดอร์ backups/ เก็บ JSON และ .reg ก่อนแก้ทุกครั้ง

## แก้ปัญหา

| อาการ | วิธีแก้ |
|-------|--------|
| not a registry file | รัน bat ใหม่ |
| UK กลับมาหลัง reboot | รัน fix_default_admin.bat + ติดตั้ง guard (install_guard.bat) |
| UK ยังอยู่ | Sign out/in |
| UAC ไม่ขึ้น | Run as administrator |
| คืนค่าเดิม | Merge .reg จาก backups/ |

## ผลลัพธ์

1. ไทย — เกษมณี
2. English (United States) — US
""",
        encoding="utf-8",
    )
    return out


def install_guard_task() -> None:
    """ติดตั้ง Scheduled Task ตรวจและแก้ UK ทุกครั้งที่ login"""
    script = Path(__file__).resolve()
    python = sys.executable
    tr = f'"{python}" "{script}" --guard --elevated --no-backup'
    r = subprocess.run(
        [
            "schtasks", "/Create", "/TN", "KB-FIX-Guard", "/TR", tr,
            "/SC", "ONLOGON", "/RL", "HIGHEST", "/F",
        ],
        capture_output=True, text=True,
    )
    if r.returncode == 0:
        print("ติดตั้ง KB-FIX-Guard สำเร็จ (รันทุกครั้งที่ login)")
        print("ลบ task: schtasks /Delete /TN KB-FIX-Guard /F")
    else:
        print("ติดตั้งล้มเหลว:", r.stderr or r.stdout, file=sys.stderr)
        print("ลอง: คลิกขวา install_guard.bat → Run as administrator")


def main() -> None:
    parser = argparse.ArgumentParser(description="แก้ keyboard layout เหลือ th + US")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-backup", action="store_true")
    parser.add_argument("--elevated", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--write-reg-only", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--write-readme", action="store_true", help="สร้าง README.md")
    parser.add_argument("--guard", action="store_true", help="แก้เร็วถ้าพบ UK (สำหรับ logon task)")
    parser.add_argument("--install-guard", action="store_true", help="ติดตั้ง Scheduled Task ตรวจ UK ตอน login")
    args = parser.parse_args()

    if args.install_guard:
        install_guard_task()
        return

    ids = detect_layout_ids()
    reg_path = Path(__file__).resolve().parent / "fix_default.reg"

    if args.write_readme:
        p = write_readme()
        print(f"Wrote {p}")
        return

    if args.write_reg_only:
        write_default_reg(reg_path, ids)
        print(f"Wrote {reg_path}")
        return

    state = get_state(ids)
    print_state(state, "สถานะปัจจุบัน", ids)

    if args.dry_run:
        if needs_default_fix(state, ids):
            print("\n[!] ต้องแก้ .DEFAULT (Admin) — รัน fix_default_admin.bat")
        if needs_toggle_fix(state):
            print("[!] ตั้ง hotkey สลับภาษาเป็นปุ่ม ` (ตัวหนอน)")
        if needs_hkcu_fix(state, ids):
            print("[!] HKCU / CTF / System Backup ยังมี UK")
        if not needs_any_fix(state, ids):
            print("\n[OK] ตั้งค่าถูกต้องแล้ว")
        return

    default_bad = needs_default_fix(state, ids)
    hkcu_bad = needs_hkcu_fix(state, ids)

    if args.guard and not needs_any_fix(state, ids):
        return

    # ขอ Admin อัตโนมัติถ้า .DEFAULT ยังผิด
    if default_bad and not is_admin() and not args.elevated:
        if args.guard:
            print("[guard] .DEFAULT มี UK — ต้องรัน fix_default_admin.bat แบบ Admin")
            apply_hkcu_fix(ids)
            return
        print("\nกำลังขอสิทธิ์ Administrator เพื่อลบ UK จาก .DEFAULT...")
        print("(กด Yes ใน UAC popup)")
        relaunch_as_admin(["--elevated"])
        return

    if not args.no_backup and not args.guard:
        backup(state)
        print("\nสำรองค่าไว้ใน backups\\")

    if hkcu_bad or not args.guard:
        print("\n[1/3] แก้ HKCU...")
        apply_hkcu_fix(ids)

    reg_path = Path(__file__).resolve().parent / "fix_default.reg"
    write_default_reg(reg_path, ids)

    if default_bad or args.elevated:
        print("\n[2/3] แก้ .DEFAULT (Admin)...")
        if import_default_reg(reg_path):
            print("import .DEFAULT สำเร็จ")
        else:
            print("import .DEFAULT ล้มเหลว", file=sys.stderr)
            if not args.guard:
                sys.exit(1)
        set_ignore_remote_layout()
    else:
        print("\n[2/3] .DEFAULT OK")

    if is_admin() or args.elevated:
        print("\n[3/3] Copy settings → Welcome screen / system...")
        copy_settings_to_system()
    else:
        print("\n[3/3] ข้าม copy settings (ต้อง Admin)")

    if not args.guard:
        print_state(get_state(ids), "หลังแก้ไข", ids)
        print("\n>>> Sign out แล้ว Sign in ใหม่ แล้วกด Win+Space <<<")
        print(">>> ป้องกัน UK กลับ: รัน install_guard.bat (ครั้งเดียว) <<<")


if __name__ == "__main__":
    main()
