import os
import sys
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
load_dotenv()

import requests

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.firebase_client import (
    get_pending_tasks,
    get_all_schedules,
    get_attendance_log,
    create_attendance_log,
    update_attendance_log,
    get_snoozed_attendance_logs,
)

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
WIB = timezone(timedelta(hours=7))


def format_deadline_id(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        hari = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"][dt.weekday()]
        bulan = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"][dt.month]
        return f"{hari}, {dt.day:02d} {bulan} {dt.year} • {dt.strftime('%H:%M')} WIB"
    except Exception:
        return iso_str


def format_sisa_waktu(remaining: timedelta) -> str:
    total_menit = int(remaining.total_seconds() // 60)
    jam = total_menit // 60
    menit = total_menit % 60
    if jam > 0 and menit > 0:
        return f"{jam} jam {menit} menit"
    elif jam > 0:
        return f"{jam} jam"
    else:
        return f"{menit} menit"


def send_alert(text: str, reply_markup: dict = None):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML",
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    requests.post(url, json=payload, timeout=10)


def build_attendance_keyboard(log_id: str) -> dict:
    return {
        "inline_keyboard": [
            [
                {"text": "✅ Sudah Absen", "callback_data": f"absen:hadir:{log_id}"},
                {"text": "⏰ Ingatkan 10m", "callback_data": f"absen:snooze:{log_id}"},
            ],
            [
                {"text": "🚫 Kelas Libur / Online", "callback_data": f"absen:libur:{log_id}"},
            ],
        ]
    }


def check_attendance_reminders():
    now = datetime.now(WIB)
    today_str = now.strftime("%Y-%m-%d")
    hari_list = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    hari_ini = hari_list[now.weekday()]

    # 1. Cek kelas yang akan mulai dalam 0 - 20 menit ke depan (atau baru mulai <= 10 menit)
    all_schedules = get_all_schedules()
    today_classes = [s for s in all_schedules if s.get("day") == hari_ini]

    for cls in today_classes:
        start_str = cls.get("start_time", "")
        if not start_str:
            continue
        try:
            hh, mm = map(int, start_str.split(":"))
            class_start = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            diff_minutes = (class_start - now).total_seconds() / 60.0

            # Rentang -10 s/d +20 menit agar aman untuk cron tiap 15 menit
            if -10 <= diff_minutes <= 20:
                log_id = f"{today_str}_{cls['id']}"
                if not get_attendance_log(log_id):
                    room = cls.get("room") or "-"
                    create_attendance_log(log_id, {
                        "date": today_str,
                        "schedule_id": cls["id"],
                        "course": cls["course"],
                        "room": room,
                        "start_time": start_str,
                        "status": "pending",
                        "snooze_until": None,
                        "updated_at": now.isoformat(),
                    })
                    msg = (
                        f"🔔 <b>PENGINGAT ABSEN KULIAH!</b>\n\n"
                        f"📘 <b>{cls['course']}</b>\n"
                        f"🕒 Jam: <code>{start_str} WIB</code>\n"
                        f"📍 Ruang: <code>{room}</code>\n\n"
                        f"Jangan lupa isi presensi di portal/kelas ya! Konfirmasi statusmu:"
                    )
                    send_alert(msg, reply_markup=build_attendance_keyboard(log_id))
        except Exception as e:
            print(f"Error cek jadwal absen {cls.get('id')}: {e}")

    # 2. Cek pengingat ulang yang di-snooze
    snoozed_logs = get_snoozed_attendance_logs(today_str)
    for item in snoozed_logs:
        snooze_iso = item.get("snooze_until")
        if snooze_iso:
            try:
                snooze_dt = datetime.fromisoformat(snooze_iso)
                if snooze_dt.tzinfo is None:
                    snooze_dt = snooze_dt.replace(tzinfo=WIB)
                if now >= snooze_dt:
                    update_attendance_log(item["id"], {
                        "status": "pending",
                        "snooze_until": None,
                        "updated_at": now.isoformat(),
                    })
                    msg = (
                        f"⏰ <b>PENGINGAT ULANG ABSEN!</b>\n\n"
                        f"📘 <b>{item.get('course')}</b>\n"
                        f"🕒 Jam: <code>{item.get('start_time')} WIB</code>\n"
                        f"📍 Ruang: <code>{item.get('room', '-')}</code>\n\n"
                        f"Sudah berhasil absen sekarang?"
                    )
                    send_alert(msg, reply_markup=build_attendance_keyboard(item["id"]))
            except Exception as e:
                print(f"Error snooze {item.get('id')}: {e}")


def check_deadlines():
    now = datetime.now(WIB)
    # Jalankan pengingat deadline 1x per jam (hanya di menit 00 - 14 agar tidak spam jika cron 15 menit)
    if now.minute >= 15:
        return

    tasks = get_pending_tasks()
    for task in tasks:
        try:
            deadline = datetime.fromisoformat(task["deadline"])
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=WIB)
        except Exception as e:
            print(f"Format deadline tidak valid pada tugas {task['id']}: {e}")
            continue

        remaining = deadline - now
        hours_left = remaining.total_seconds() / 3600

        if 0 < hours_left <= 24:
            tgl_rapi = format_deadline_id(task["deadline"])
            sisa_str = format_sisa_waktu(remaining)
            catatan_str = f"\n• <b>Catatan:</b> {task['notes']}" if task.get("notes") and task["notes"] != "-" else ""

            if hours_left <= 3:
                header = f"🚨 <b>DEADLINE MEPET! (Sisa {sisa_str})</b>"
                footer = "Segera selesaikan dan kumpulkan sebelum terlambat! Kalau sudah beres, ketik: <code>Tugas selesai</code>"
            else:
                header = f"⏰ <b>PENGINGAT TUGAS (Sisa {sisa_str})</b>"
                footer = "Pengingat otomatis tiap jam (H-1). Ketik <code>Tugas selesai</code> jika sudah dikumpulkan."

            msg = (
                f"{header}\n\n"
                f"• <b>Tugas:</b> {task['title']}\n"
                f"• <b>Matkul:</b> {task['course']}\n"
                f"• <b>Deadline:</b> {tgl_rapi}{catatan_str}\n\n"
                f"{footer}"
            )
            send_alert(msg)


def send_morning_briefing():
    now = datetime.now(WIB)
    # Jalankan Morning Briefing 1x pada jam 06:00 - 06:14 WIB
    if now.hour != 6 or now.minute >= 15:
        return

    hari_list = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
    hari_ini = hari_list[now.weekday()]

    all_schedules = get_all_schedules()
    today_classes = [s for s in all_schedules if s.get("day") == hari_ini]
    pending_tasks = get_pending_tasks()

    lines = [f"☀️ <b>Selamat Pagi! Briefing Kuliah Hari {hari_ini}</b>\n"]

    if today_classes:
        lines.append("📚 <b>Jadwal Kuliah Hari Ini:</b>")
        for c in today_classes:
            room = f" ({c['room']})" if c.get("room") and c["room"] != "-" else ""
            lines.append(f"• <code>{c['start_time']} - {c['end_time']}</code> — <b>{c['course']}</b>{room}")
    else:
        lines.append("🎉 <b>Jadwal Kuliah:</b> Hari ini nggak ada kelas! Bisa fokus nugas atau istirahat.")

    lines.append("")
    if pending_tasks:
        lines.append(f"📝 <b>Tanggungan Tugas Aktif ({len(pending_tasks)}):</b>")
        for i, t in enumerate(pending_tasks[:5], 1):
            lines.append(f"{i}. <b>{t['title']}</b> ({t['course']})")
    else:
        lines.append("✅ <b>Tugas:</b> Bersih! Nggak ada tanggungan tugas aktif.")

    lines.append("\nSemangat kuliahnya hari ini! 💪")
    send_alert("\n".join(lines))


if __name__ == "__main__":
    send_morning_briefing()
    check_deadlines()
    check_attendance_reminders()