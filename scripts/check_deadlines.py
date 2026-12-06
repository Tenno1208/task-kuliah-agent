import os
import sys
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
load_dotenv()

import requests

# Pastikan folder root ikut terbaca saat dijalankan dari GitHub Actions
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.firebase_client import db, get_pending_tasks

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

        tgl_rapi = format_deadline_id(task["deadline"])
        catatan_str = f"\n• <b>Catatan:</b> {task['notes']}" if task.get("notes") and task["notes"] != "-" else ""

        # Notifikasi 1: H-1 (antara 3 sampai 24 jam sebelum deadline)
        if 3 < hours_left <= 24 and not task.get("notified_24h", False):
            msg = (
                f"⏰ <b>PENGINGAT TUGAS (H-1)</b>\n\n"
                f"• <b>Tugas:</b> {task['title']}\n"
                f"• <b>Matkul:</b> {task['course']}\n"
                f"• <b>Deadline:</b> {tgl_rapi}{catatan_str}\n\n"
                f"Butuh rangkuman materi buat ngerjain? Tanya aja di sini!"
            )
            send_alert(msg)
            db.collection("tasks").document(task["id"]).update({"notified_24h": True})

        # Notifikasi 2: Urgent (kurang dari 3 jam sebelum deadline)
        elif 0 < hours_left <= 3 and not task.get("notified_3h", False):
            sisa_menit = int(remaining.total_seconds() // 60)
            jam = sisa_menit // 60
            menit = sisa_menit % 60
            waktu_sisa = f"{jam} jam {menit} menit" if jam > 0 else f"{menit} menit"

            msg = (
                f"🚨 <b>DEADLINE MEFET! (Sisa {waktu_sisa})</b>\n\n"
                f"• <b>Tugas:</b> {task['title']}\n"
                f"• <b>Matkul:</b> {task['course']}\n"
                f"• <b>Deadline:</b> {tgl_rapi}{catatan_str}\n\n"
                f"Segera selesaikan dan kumpulkan sebelum terlambat!"
            )
            send_alert(msg)
            db.collection("tasks").document(task["id"]).update({"notified_3h": True})

if __name__ == "__main__":
    check_deadlines()