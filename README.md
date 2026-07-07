# KB-FIX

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
