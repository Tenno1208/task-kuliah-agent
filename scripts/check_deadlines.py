import os
import sys
import requests
from dotenv import load_dotenv
load_dotenv()
from datetime import datetime, timezone, timedelta

# Tambahkan root folder ke path agar bisa import core
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.firebase_client import db

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

def send_notif(text: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    requests.post(url, json={"chat_id": CHAT_ID, "text": text, "parse_mode": "Markdown"})

def check_deadlines():
    wib = timezone(timedelta(hours=7))
    now = datetime.now(wib)
    
    docs = db.collection("tasks").where("is_done", "==", False).stream()
    for doc in docs:
        task = doc.to_dict()
        try:
            deadline = datetime.fromisoformat(task["deadline"])
        except Exception:
            continue

        hours_left = (deadline - now).total_seconds() / 3600

        # Reminder H-3 Jam (Urgent)
        if 0 < hours_left <= 3 and not task.get("notified_3h"):
            send_notif(
                f"🚨 *DEADLINE MEPET (< 3 JAM)!*\n\n"
                f"• **Tugas:** {task['title']}\n"
                f"• **Matkul:** {task['course']}\n"
                f"• **Sisa waktu:** {int(hours_left * 60)} menit lagi!\n\n"
                f"Segera selesaikan dan kumpulkan ya!"
            )
            db.collection("tasks").document(doc.id).update({"notified_3h": True, "notified_24h": True})

        # Reminder H-24 Jam
        elif 3 < hours_left <= 24 and not task.get("notified_24h"):
            send_notif(
                f"⏰ *PENGINGAT TUGAS (H-1)*\n\n"
                f"• **Tugas:** {task['title']}\n"
                f"• **Matkul:** {task['course']}\n"
                f"• **Deadline:** `{task['deadline']}`\n\n"
                f"Butuh rangkuman materi buat ngerjain? Tanya aja di sini!"
            )
            db.collection("tasks").document(doc.id).update({"notified_24h": True})

if __name__ == "__main__":
    check_deadlines()