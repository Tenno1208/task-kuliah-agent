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
    save_material_chunk, search_similar_materials,
    save_course_schedules, get_all_schedules
)
from core.gemini_agent import (
    decide_action, get_embedding, answer_with_rag,
    extract_schedule_from_file
)
from core.pdf_parser import extract_and_chunk_pdf

app = FastAPI()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ALLOWED_CHAT_ID = str(os.getenv("TELEGRAM_CHAT_ID"))

HELP_TEXT = """👋 **Halo! Aku asisten kuliah pribadimu.**

Biar urusan tugas, jadwal, & materi kuliah makin santai, ini yang bisa aku bantu:

📌 **1. Catat Tugas & Deadline**
Tinggal ketik santai aja, yang penting ada **nama tugas** & **deadlinenya**:
• `Catat tugas Algoritma array 2D, deadline besok jam 20.00, kumpul di LMS`

🗂️ **2. Atur Tugas (Cek, Edit, Selesai, Hapus)**
• **Lihat list:** `/tugas` atau `Ada tugas apa aja?`
• **Undur / edit:** `Undur deadline tugas array 2D jadi Rabu jam 23.59`
• **Tandai beres:** `Tugas array 2D udah kelar`
• **Hapus tugas:** `Hapus tugas nomor 1 dan 2` atau `Hapus semua tugas tes`

🗓️ **3. Jadwal Kuliah (KRS)**
• Kirim **screenshot KRS** atau file **PDF KRS** (kasih caption `jadwal KRS`).
• Cek kapan aja lewat `/jadwal` atau tanya: `Besok ada matkul apa?`

📚 **4. Simpan & Tanya Materi Kuliah**
• Kirim langsung file **PDF** materi dosen ke sini.
• Setelah kesimpan, bebas tanya apa aja: `Jelasin inti materi pertemuan 4 dong`

⏰ **5. Alarm & Briefing Otomatis**
• **Morning Briefing:** Ringkasan jadwal kelas & tugas tiap jam **06.00 WIB**.
• **Alert H-1:** Pengingat tiap jam kalau deadline sisa **≤ 24 jam**."""

TASK_FORMAT_GUIDE = """✍️ **Biar nggak salah jadwal, lengkapin dikit yuk!**

Sebutin minimal **nama tugas** sama **deadlinenya** ya biar alarmnya pas.

**Contoh gampangnya:**
• `Catat tugas Algoritma bikin matriks, deadline Jumat jam 23.59`
• `Tugas Logika Matematika hal 45, deadline besok jam 8 malam, catatan: tulis tangan`

Atau tinggal salin & isi ini:
`Catat tugas [Nama Tugas] matkul [Nama Matkul], deadline [Hari & Jam], catatan: [Opsional]`"""

def register_telegram_commands():
    """Mendaftarkan tombol menu command otomatis di samping kolom ketik Telegram."""
    if not TELEGRAM_TOKEN:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/setMyCommands"
    commands = [
        {"command": "tugas", "description": "Cek daftar tugas & deadline aktif"},
        {"command": "jadwal", "description": "Lihat jadwal kuliah mingguan (KRS)"},
        {"command": "help", "description": "Lihat cara pakai & fitur bot"},
        {"command": "start", "description": "Sapa bot"}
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

def format_weekly_schedule(schedules: list[dict], target_day: str = None) -> str:
    if not schedules:
        return (
            "📅 **Belum ada jadwal kuliah tersimpan.**\n\n"
            "Kirim **screenshot** atau **PDF KRS** kamu (kasih caption `jadwal KRS`) biar langsung kucatat otomatis!"
        )

    def render_class_card(item: dict) -> str:
        room = item.get("room", "-")
        lecturer = item.get("lecturer", "-")
        card_lines = [
            f"🕒 `{item['start_time']} – {item['end_time']} WIB`",
            f"📘 **{item['course']}**"
        ]
        if room and room != "-":
            card_lines.append(f"📍 {room}")
        if lecturer and lecturer != "-":
            card_lines.append(f"👨‍🏫 _{lecturer}_")
        return "\n".join(card_lines)

    # Jika menanyakan hari tertentu (misal: "Besok ada matkul apa?")
    if target_day:
        filtered = [s for s in schedules if s.get("day") == target_day]
        if not filtered:
            return f"🎉 Hari **{target_day}** nggak ada jadwal kuliah! Bisa dipakai nugas atau istirahat~"
        
        lines = [
            f"🗓️ **JADWAL KULIAH — {target_day.upper()}**",
            f"Total: **{len(filtered)} kelas**\n",
            "━━━━━━━━━━━━━━━━━━"
        ]
        for idx, item in enumerate(filtered):
            lines.append(render_class_card(item))
            if idx < len(filtered) - 1:
                lines.append("")
        return "\n".join(lines)

    # Jika menampilkan seluruh jadwal mingguan (/jadwal)
    grouped = {}
    for s in schedules:
        grouped.setdefault(s["day"], []).append(s)

    lines = [
        "🗓️ **JADWAL KULIAH MINGGUAN**",
        f"Total: **{len(schedules)} kelas aktif**\n"
    ]
    for day, items in grouped.items():
        lines.append("━━━━━━━━━━━━━━━━━━")
        lines.append(f"📌 **{day.upper()}** ({len(items)} Kelas)")
        lines.append("━━━━━━━━━━━━━━━━━━")
        for idx, item in enumerate(items):
            lines.append(render_class_card(item))
            if idx < len(items) - 1:
                lines.append("")
        lines.append("")

    return "\n".join(lines).strip()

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
        # 1A. Jika user mengirim GAMBAR / SCREENSHOT (Jadwal KRS)
        if "photo" in message:
            send_chat_action(chat_id, "typing")
            send_telegram_message(chat_id, "⏳ Lagi baca gambar KRS & nyusun jadwal kuliahmu...")

            largest_photo = message["photo"][-1]
            file_info = requests.get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getFile?file_id={largest_photo['file_id']}").json()
            file_path = file_info["result"]["file_path"]
            img_bytes = requests.get(f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_path}").content

            schedules = extract_schedule_from_file(img_bytes, "image/jpeg")
            if schedules:
                save_course_schedules(schedules, replace_all=True)
                send_telegram_message(
                    chat_id,
                    f"✅ Mantap! Berhasil ekstrak **{len(schedules)} mata kuliah** dari screenshot KRS!\n\n"
                    + format_weekly_schedule(get_all_schedules())
                )
            else:
                send_telegram_message(chat_id, "😅 Hmm, tabel jadwal kuliahnya kurang terbaca di gambar ini. Coba kirim screenshot yang lebih jelas atau langsung file PDF KRS-nya ya!")
            return {"ok": True}

        # 1B. Jika user mengirim file PDF (Bisa KRS atau Materi Kuliah)
        if "document" in message:
            doc = message["document"]
            caption = message.get("caption", "").lower()
            if doc.get("mime_type") == "application/pdf":
                filename = doc.get("file_name", "materi.pdf")
                file_info = requests.get(f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/getFile?file_id={doc['file_id']}").json()
                file_path = file_info["result"]["file_path"]
                pdf_bytes = requests.get(f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{file_path}").content

                # Cek apakah ini file KRS / Jadwal Kuliah
                if any(k in caption or k in filename.lower() for k in ["krs", "jadwal", "schedule"]):
                    send_chat_action(chat_id, "typing")
                    send_telegram_message(chat_id, f"⏳ Lagi baca jadwal kuliah dari **{filename}**...")
                    schedules = extract_schedule_from_file(pdf_bytes, "application/pdf")
                    if schedules:
                        save_course_schedules(schedules, replace_all=True)
                        send_telegram_message(
                            chat_id,
                            f"✅ Beres! Berhasil simpan **{len(schedules)} mata kuliah** dari **{filename}**!\n\n"
                            + format_weekly_schedule(get_all_schedules())
                        )
                    else:
                        send_telegram_message(chat_id, "😅 Nggak nemu tabel jadwal di PDF ini. Pastikan file PDF-nya berisi jadwal KRS ya.")
                    return {"ok": True}

                # Jika bukan KRS, simpan sebagai Materi Kuliah (RAG)
                send_chat_action(chat_id, "typing")
                send_telegram_message(chat_id, f"⏳ Sip, lagi kubaca & simpan **{filename}** ke catatan...")
                
                send_chat_action(chat_id, "typing")
                chunks = extract_and_chunk_pdf(pdf_bytes)
                for chunk in chunks:
                    send_chat_action(chat_id, "typing")
                    emb = get_embedding(chunk)
                    save_material_chunk(filename, chunk, emb)
                    
                send_telegram_message(chat_id, f"✅ Beres! **{filename}** ({len(chunks)} bagian) udah masuk memori.\nMau tanya-tanya atau minta rangkumin isinya? Gas langsung tanya aja!")
            else:
                send_telegram_message(chat_id, "😅 Untuk dokumen, kirim format **PDF** ya (atau kirim sebagai foto biasa kalau bentuknya screenshot).")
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

        if user_text == "/jadwal":
            schedules = get_all_schedules()
            send_telegram_message(chat_id, format_weekly_schedule(schedules))
            return {"ok": True}

        active_tasks = get_pending_tasks()

        if user_text == "/tugas":
            if not active_tasks:
                send_telegram_message(chat_id, "🎉 Aman terkendali! Belum ada tanggungan tugas saat ini. Santai dulu~")
            else:
                lines = ["📋 **Daftar Tugas Kamu:**\n"]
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
                f"📌 **Siap, Tugas Dicatat!**\n\n"
                f"• **Tugas:** {action.task_title}\n"
                f"• **Matkul:** {course_name}\n"
                f"• **Deadline:** {tgl_rapi}{catatan_str}\n\n"
                f"_Tenang, nanti H-1 aku ingetin!_"
            )

        elif action.intent == "incomplete_task":
            send_telegram_message(chat_id, TASK_FORMAT_GUIDE)

        elif action.intent == "list_tasks":
            if not active_tasks:
                send_telegram_message(chat_id, "🎉 Aman terkendali! Belum ada tanggungan tugas saat ini. Santai dulu~")
            else:
                lines = ["📋 **Daftar Tugas Kamu:**\n"]
                for i, t in enumerate(active_tasks, 1):
                    tgl_rapi = format_deadline_id(t['deadline'])
                    note_line = f"\n   📝 _{t['notes']}_" if t.get('notes') and t['notes'] != "-" else ""
                    lines.append(f"{i}. **{t['title']}** ({t['course']})\n   ⏰ {tgl_rapi}{note_line}")
                send_telegram_message(chat_id, "\n".join(lines))

        elif action.intent == "complete_task":
            targets = [t for t in active_tasks if t["id"] in action.target_task_ids]
            if targets:
                for t in targets:
                    mark_task_done(t["id"])
                if len(targets) == 1:
                    send_telegram_message(chat_id, f"✅ Mantap jiwa! Tugas **{targets[0]['title']}** udah ditandai selesai. Satu beban berkurang!")
                else:
                    daftar = "\n".join([f"• **{t['title']}** ({t['course']})" for t in targets])
                    send_telegram_message(chat_id, f"✅ Keren! **{len(targets)} tugas** sekaligus beres:\n\n{daftar}")
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Hmm, nggak nemu tugas yang dimaksud. Coba cek `/tugas` dulu ya.")

        elif action.intent == "edit_task":
            target = next((t for t in active_tasks if t["id"] in action.target_task_ids), None)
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
                    f"✏️ **Oke, Jadwal Tugas Diupdate!**\n\n"
                    f"• **Tugas:** {updated_title}\n"
                    f"• **Matkul:** {updated_course}\n"
                    f"• **Deadline Baru:** {updated_deadline}"
                )
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Tugas yang mau diedit nggak ketemu. Cek nomornya di `/tugas` ya.")

        elif action.intent == "delete_task":
            targets = [t for t in active_tasks if t["id"] in action.target_task_ids]
            if targets:
                for t in targets:
                    delete_task(t["id"])
                if len(targets) == 1:
                    send_telegram_message(chat_id, f"🗑️ Sip, tugas **{targets[0]['title']}** ({targets[0]['course']}) udah kuhapus.")
                else:
                    daftar = "\n".join([f"• **{t['title']}** ({t['course']})" for t in targets])
                    send_telegram_message(chat_id, f"🗑️ Beres! **{len(targets)} tugas** udah dihapus:\n\n{daftar}")
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Tugas yang mau dihapus nggak ketemu. Cek `/tugas` dulu ya.")

        elif action.intent == "view_schedule":
            schedules = get_all_schedules()
            send_telegram_message(chat_id, format_weekly_schedule(schedules, action.target_day))

        elif action.intent == "ask_material":
            send_chat_action(chat_id, "typing")
            q_emb = get_embedding(user_text)
            context = search_similar_materials(q_emb)
            send_chat_action(chat_id, "typing")
            answer = answer_with_rag(user_text, context)
            send_telegram_message(chat_id, answer)

        else:
            send_telegram_message(chat_id, action.reply_message or "Siap! Ada tugas baru atau materi yang mau dibahas? Ketik `/help` buat lihat panduan.")

    except Exception as e:
        print(f"❌ Error memproses pesan: {e}")
        send_telegram_message(chat_id, "😅 Waduh, server AI lagi agak padat nih. Coba kirim ulang sebentar lagi ya!")

    return {"ok": True}