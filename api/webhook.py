import os
import re
import requests
from datetime import datetime
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Request
from core.firebase_client import (
    add_task, get_pending_tasks, mark_task_done,
    update_task, delete_task,
    save_material_chunk, search_similar_materials
)
from core.gemini_agent import decide_action, get_embedding, answer_with_rag
from core.pdf_parser import extract_and_chunk_pdf

app = FastAPI()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ALLOWED_CHAT_ID = str(os.getenv("TELEGRAM_CHAT_ID"))

HELP_TEXT = """📚 **PANDUAN ASISTEN KULIAH**

1️⃣ **Mencatat Tugas & Deadline**
Tulis santai aja, pastikan ada **nama tugas** dan **waktu deadline**-nya.
- _Contoh:_ `Catat tugas Algoritma array 2D, deadline besok jam 20.00, kumpul di LMS`

2️⃣ **Kelola Tugas (Cek, Edit, Selesai, Hapus)**
- **Cek daftar:** `/tugas` atau `Ada tugas apa aja?`
- **Edit / Undur:** `Undur deadline tugas array 2D jadi hari Rabu jam 23.59`
- **Selesai:** `Tugas array 2D sudah selesai`
- **Hapus:** `Hapus tugas array 2D`

3️⃣ **Simpan & Tanya Materi Kuliah (RAG)**
- Kirim langsung file **PDF** materi/slide dosen ke chat ini.
- Tanya apa saja: `Jelaskan poin penting dari materi pertemuan 4`

4️⃣ **Pengingat Otomatis**
- Sistem otomatis mengirim notif saat deadline sisa **24 jam (H-1)** dan **3 jam**."""

TASK_FORMAT_GUIDE = """📝 **Format Input Tugas Kurang Lengkap**

Biar rapi dan pengingat deadlinenya akurat, sertakan minimal **Judul Tugas** dan **Deadline**-nya ya.

**Contoh penulisan:**
- `Catat tugas Matkul Algoritma bikin program matriks, deadline Jumat jam 23.59`
- `Tugas Logika Matematika hal 45, deadline besok jam 8 malam, catatan: tulis tangan`

Atau salin & isi template ini:
`Catat tugas [Nama Tugas] matkul [Nama Matkul], deadline [Hari/Tanggal & Jam], catatan: [Opsional]`"""

def register_telegram_commands():
    """Mendaftarkan tombol menu command otomatis di samping kolom ketik Telegram."""
    if not TELEGRAM_TOKEN:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/setMyCommands"
    commands = [
        {"command": "tugas", "description": "Lihat daftar tugas & deadline aktif"},
        {"command": "help", "description": "Panduan format input & fitur bot"},
        {"command": "start", "description": "Mulai / sambutan bot"}
    ]
    try:
        requests.post(url, json={"commands": commands}, timeout=5)
    except Exception:
        pass

@app.on_event("startup")
def on_startup():
    register_telegram_commands()

def send_chat_action(chat_id: str, action: str = "typing"):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendChatAction"
    try:
        requests.post(url, json={"chat_id": chat_id, "action": action}, timeout=3)
    except Exception:
        pass

def format_deadline_id(iso_str: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_str)
        hari = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"][dt.weekday()]
        bulan = ["", "Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"][dt.month]
        return f"{hari}, {dt.day:02d} {bulan} {dt.year} • {dt.strftime('%H:%M')} WIB"
    except Exception:
        return iso_str

def markdown_to_telegram_html(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r'^#{1,6}\s+(.+)$', r'<b>\1</b>', text, flags=re.MULTILINE)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'<i>\1</i>', text)
    text = re.sub(r'_(.+?)_', r'<i>\1</i>', text)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    text = re.sub(r'^\s*[\*\-]\s+', '• ', text, flags=re.MULTILINE)
    return text

def send_telegram_message(chat_id: str, text: str):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    html_text = markdown_to_telegram_html(text)
    res = requests.post(url, json={"chat_id": chat_id, "text": html_text, "parse_mode": "HTML"})
    if not res.ok:
        print(f"⚠️ HTML gagal ({res.text}), mengirim sebagai teks biasa...")
        requests.post(url, json={"chat_id": chat_id, "text": text})

@app.get("/")
@app.get("/api")
def health_check():
    return {"status": "Academic AI Agent is running!"}

@app.post("/webhook")
@app.post("/api/webhook")
async def telegram_webhook(request: Request):
    data = await request.json()
    message = data.get("message")
    if not message:
        return {"ok": True}

    chat_id = str(message["chat"]["id"])
    if ALLOWED_CHAT_ID and chat_id != ALLOWED_CHAT_ID:
        return {"ok": True}

    try:
        # 1. Jika user mengirim file PDF (Materi Kuliah)
        if "document" in message:
            doc = message["document"]
            if doc.get("mime_type") == "application/pdf":
                filename = doc.get("file_name", "materi.pdf")
                send_chat_action(chat_id, "typing")
                send_telegram_message(chat_id, f"⏳ Lagi baca & simpan materi **{filename}** ke memori...")
                
                send_chat_action(chat_id, "typing")
                file_info = requests.get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getFile?file_id={doc['file_id']}").json()
                file_path = file_info["result"]["file_path"]
                pdf_bytes = requests.get(f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_path}").content
                
                chunks = extract_and_chunk_pdf(pdf_bytes)
                for chunk in chunks:
                    send_chat_action(chat_id, "typing")
                    emb = get_embedding(chunk)
                    save_material_chunk(filename, chunk, emb)
                    
                send_telegram_message(chat_id, f"✅ Mantap! **{filename}** ({len(chunks)} bagian) berhasil disimpan.\nSekarang kamu bisa tanya apa aja soal materi ini.")
            else:
                send_telegram_message(chat_id, "⚠️ Saat ini baru bisa baca file format **PDF** ya.")
            return {"ok": True}

        # 2. Jika user mengirim pesan teks
        user_text = message.get("text", "")
        if not user_text:
            return {"ok": True}

        send_chat_action(chat_id, "typing")

        if user_text in ["/start", "/help"]:
            register_telegram_commands()
            send_telegram_message(chat_id, HELP_TEXT)
            return {"ok": True}

        active_tasks = get_pending_tasks()

        if user_text == "/tugas":
            if not active_tasks:
                send_telegram_message(chat_id, "🎉 Kosong! Belum ada tanggungan tugas saat ini.")
            else:
                lines = ["📋 **Daftar Tugas Aktif:**\n"]
                for i, t in enumerate(active_tasks, 1):
                    tgl_rapi = format_deadline_id(t['deadline'])
                    note_line = f"\n   📝 _{t['notes']}_" if t.get('notes') and t['notes'] != "-" else ""
                    lines.append(f"{i}. **{t['title']}** ({t['course']})\n   ⏰ {tgl_rapi}{note_line}")
                send_telegram_message(chat_id, "\n".join(lines))
            return {"ok": True}

        action = decide_action(user_text, active_tasks)

        if action.intent == "add_task":
            course_name = action.course or "Umum"
            add_task(action.task_title, course_name, action.deadline_iso, action.notes)
            tgl_rapi = format_deadline_id(action.deadline_iso)
            catatan_str = f"\n• **Catatan:** {action.notes}" if action.notes else ""
            send_telegram_message(
                chat_id,
                f"📌 **Tugas Berhasil Dicatat!**\n\n"
                f"• **Tugas:** {action.task_title}\n"
                f"• **Matkul:** {course_name}\n"
                f"• **Deadline:** {tgl_rapi}{catatan_str}"
            )

        elif action.intent == "incomplete_task":
            send_telegram_message(chat_id, TASK_FORMAT_GUIDE)

        elif action.intent == "list_tasks":
            if not active_tasks:
                send_telegram_message(chat_id, "🎉 Kosong! Belum ada tanggungan tugas saat ini.")
            else:
                lines = ["📋 **Daftar Tugas Aktif:**\n"]
                for i, t in enumerate(active_tasks, 1):
                    tgl_rapi = format_deadline_id(t['deadline'])
                    note_line = f"\n   📝 _{t['notes']}_" if t.get('notes') and t['notes'] != "-" else ""
                    lines.append(f"{i}. **{t['title']}** ({t['course']})\n   ⏰ {tgl_rapi}{note_line}")
                send_telegram_message(chat_id, "\n".join(lines))

        elif action.intent == "complete_task":
            target = next((t for t in active_tasks if t["id"] == action.target_task_id), None)
            if target:
                mark_task_done(target["id"])
                send_telegram_message(chat_id, f"✅ Mantap! Tugas **{target['title']}** ditandai selesai.")
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Nggak nemu tugas aktif yang dimaksud. Ketik `/tugas` buat cek daftarnya.")

        elif action.intent == "edit_task":
            target = next((t for t in active_tasks if t["id"] == action.target_task_id), None)
            if target:
                update_task(
                    target["id"],
                    new_title=action.task_title,
                    new_course=action.course,
                    new_deadline=action.deadline_iso,
                    new_notes=action.notes
                )
                updated_title = action.task_title or target["title"]
                updated_course = action.course or target["course"]
                updated_deadline = format_deadline_id(action.deadline_iso or target["deadline"])
                send_telegram_message(
                    chat_id,
                    f"✏️ **Tugas Berhasil Diperbarui!**\n\n"
                    f"• **Tugas:** {updated_title}\n"
                    f"• **Matkul:** {updated_course}\n"
                    f"• **Deadline Baru:** {updated_deadline}"
                )
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Tugas yang mau diedit tidak ditemukan. Ketik `/tugas` buat cek nomor atau judulnya.")

        elif action.intent == "delete_task":
            target = next((t for t in active_tasks if t["id"] == action.target_task_id), None)
            if target:
                delete_task(target["id"])
                send_telegram_message(chat_id, f"🗑️ Tugas **{target['title']}** ({target['course']}) berhasil dihapus.")
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Tugas yang mau dihapus tidak ditemukan. Ketik `/tugas` buat cek daftarnya.")

        elif action.intent == "ask_material":
            send_chat_action(chat_id, "typing")
            q_emb = get_embedding(user_text)
            context = search_similar_materials(q_emb)
            send_chat_action(chat_id, "typing")
            answer = answer_with_rag(user_text, context)
            send_telegram_message(chat_id, answer)

        else:
            send_telegram_message(chat_id, action.reply_message or "Siap! Ketik `/help` kalau mau lihat panduan cara pakai.")

    except Exception as e:
        print(f"❌ Error memproses pesan: {e}")
        send_telegram_message(chat_id, "⚠️ Maaf, server AI sedang sibuk atau terjadi kendala. Coba kirim ulang sebentar lagi ya!")

    return {"ok": True}