import os
import sys
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
load_dotenv()

import requests

# Pastikan folder root ikut terbaca saat dijalankan dari GitHub Actions
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.firebase_client import get_pending_tasks

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

def format_deadline_id(iso_str: str) -> str:
    """Mengubah 2026-12-07T12:00:00+07:00 menjadi Senin, 07 Des 2026 • 12:00 WIB."""
    try:
        dt = datetime.fromisoformat(iso_str)
        hari = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"][dt.weekday()]
        bulan = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"][dt.month]
        return f"{hari}, {dt.day:02d} {bulan} {dt.year} • {dt.strftime('%H:%M')} WIB"
    except Exception:
        return iso_str

def format_sisa_waktu(remaining: timedelta) -> str:
    """Mengubah selisih waktu menjadi teks rapi seperti '14 jam 25 menit'."""
    total_menit = int(remaining.total_seconds() // 60)
    jam = total_menit // 60
    menit = total_menit % 60
    if jam > 0 and menit > 0:
        return f"{jam} jam {menit} menit"
    elif jam > 0:
        return f"{jam} jam"
    else:
        return f"{menit} menit"

def send_alert(text: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": TELEGRAM_CHAT_ID, "text": text, "parse_mode": "HTML"})

def check_deadlines():
    wib = timezone(timedelta(hours=7))
    now = datetime.now(wib)
    tasks = get_pending_tasks()

    for task in tasks:
        try:
            deadline = datetime.fromisoformat(task["deadline"])
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=wib)
        except Exception as e:
            print(f"Format deadline tidak valid pada tugas {task['id']}: {e}")
            continue

        remaining = deadline - now
        hours_left = remaining.total_seconds() / 3600

        # Kirim pengingat setiap jam selama sisa waktu <= 24 jam (dan belum lewat deadline)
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

if __name__ == "__main__":
    check_deadlines()