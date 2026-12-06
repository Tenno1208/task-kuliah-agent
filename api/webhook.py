import os
import re
import requests
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Request
from core.firebase_client import (
    add_task, get_pending_tasks, mark_task_done,
    update_task, delete_task,
    save_material_chunk, search_similar_materials,
    get_uploaded_materials, delete_material_by_name,
    save_course_schedules, get_all_schedules,
    save_chat_message, get_recent_chat_history,
    get_attendance_log, update_attendance_log, get_all_attendance_logs
)
from core.gemini_agent import (
    decide_action, get_embedding, answer_with_rag,
    extract_schedule_from_file, generate_quiz_from_rag
)
from core.pdf_parser import extract_and_chunk_pdf

app = FastAPI()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ALLOWED_CHAT_ID = str(os.getenv("TELEGRAM_CHAT_ID"))

HELP_TEXT = """👋 **Halo! Aku Aca, asisten kuliah pribadimu.**

Biar urusan tugas, jadwal, & materi kuliah makin santai, ini yang bisa aku bantu:

📌 **1. Catat & Atur Tugas**
- **Catat:** `Catat tugas Algoritma array 2D, deadline besok jam 20.00, kumpul di LMS`
- **Cek list:** `/tugas` atau `Ada tugas apa aja?`
- **Edit / Selesai / Hapus:** `Undur deadline tugas array 2D jadi Rabu jam 23.59`, `Tugas array 2D udah kelar`, atau `Hapus tugas nomor 1 dan 2`

🗓️ **2. Jadwal Kuliah & Presensi**
- Kirim **screenshot KRS** atau file **PDF KRS** (kasih caption `jadwal KRS`).
- Cek jadwal: `/jadwal` atau tanya `Besok ada matkul apa?`
- **Pengingat Absen Otomatis:** 15 menit sebelum masuk kelas, Aca kirim tombol konfirmasi absen & rekap persentasenya lewat `/absen`.

📚 **3. Materi Kuliah, Memory & Auto-Quiz**
- Kirim file **PDF** materi dosen ke sini.
- Cek daftar file tersimpan: `/materi` (bisa dihapus juga: `Hapus materi pertemuan 2`)
- Tanya konsep & follow-up: `Jelasin inti materi pertemuan 4` lalu `Kasih contoh kodenya dong`
- Bikin latihan ujian: `Buatin 5 soal latihan tentang pointer`

⏰ **4. Alarm & Briefing Otomatis**
- **Morning Briefing:** Ringkasan jadwal kelas & tugas tiap jam **06.00 WIB**.
- **Alert H-1:** Pengingat tiap jam kalau deadline sisa **≤ 24 jam**."""

TASK_FORMAT_GUIDE = """✍️ **Biar nggak salah jadwal, lengkapin dikit yuk!**

Sebutin minimal **nama tugas** sama **deadlinenya** ya biar alarmnya pas.

**Contoh gampangnya:**
- `Catat tugas Algoritma bikin matriks, deadline Jumat jam 23.59`
- `Tugas Logika Matematika hal 45, deadline besok jam 8 malam, catatan: tulis tangan`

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
        {"command": "absen", "description": "Cek rekap persentase kehadiran matkul"},
        {"command": "materi", "description": "Lihat daftar PDF materi kuliah tersimpan"},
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


def format_materials_list(materials: list[dict]) -> str:
    if not materials:
        return (
            "📂 **Memori materi masih kosong nih.**\n\n"
            "Kirim file **PDF** slide atau modul kuliah ke chat ini biar aku pelajari!"
        )
    lines = [
        "📚 **DAFTAR MATERI KULIAH TERSIMPAN**",
        f"Total: **{len(materials)} dokumen**\n"
    ]
    for idx, m in enumerate(materials, 1):
        lines.append(f"{idx}. 📄 **{m['filename']}** (`{m['chunks']} bagian`)")
    lines.append("\n💡 _Mau hapus salah satu? Ketik aja:_ `Hapus materi [nama file]`")
    return "\n".join(lines)


def markdown_to_telegram_html(text: str) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r'^#{1,6}\s+(.+)$', r'<b>\1</b>', text, flags=re.MULTILINE)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)', r'<i>\1</i>', text)
    text = re.sub(r'_(.+?)_', r'<i>\1</i>', text)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    text = re.sub(r'^\s*[\*\-]\s+', '• ', text, flags=re.MULTILINE)
    return text


def send_telegram_message(chat_id: str, text: str, save_to_memory: bool = False):
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    html_text = markdown_to_telegram_html(text)
    res = requests.post(url, json={"chat_id": chat_id, "text": html_text, "parse_mode": "HTML"})
    if not res.ok:
        print(f"⚠️ HTML gagal ({res.text}), mengirim sebagai teks biasa...")
        requests.post(url, json={"chat_id": chat_id, "text": text})
    if save_to_memory:
        try:
            save_chat_message(chat_id, "assistant", text)
        except Exception:
            pass


@app.get("/")
@app.get("/api")
def health_check():
    return {"status": "Academic AI Agent is running!"}


@app.post("/webhook")
@app.post("/api/webhook")
async def telegram_webhook(request: Request):
    data = await request.json()

    # 0. Tangani klik tombol inline (Pengingat Absen Kuliah)
    callback_query = data.get("callback_query")
    if callback_query:
        cb_id = callback_query["id"]
        cb_chat_id = str(callback_query["message"]["chat"]["id"])
        cb_msg_id = callback_query["message"]["message_id"]
        cb_data = callback_query.get("data", "")

        if ALLOWED_CHAT_ID and cb_chat_id != ALLOWED_CHAT_ID:
            return {"ok": True}

        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/answerCallbackQuery",
            json={"callback_query_id": cb_id},
            timeout=5,
        )

        if cb_data.startswith("absen:"):
            _, action_type, log_id = cb_data.split(":", 2)
            wib = timezone(timedelta(hours=7))
            now = datetime.now(wib)
            log_item = get_attendance_log(log_id)

            if log_item:
                course_name = log_item.get("course", "Mata Kuliah")
                if action_type == "hadir":
                    update_attendance_log(log_id, {"status": "hadir", "updated_at": now.isoformat()})
                    new_text = (
                        f"✅ <b>Tercatat Hadir!</b>\n"
                        f"📘 {course_name}\n"
                        f"🕒 Dikonfirmasi pukul <code>{now.strftime('%H:%M')} WIB</code>"
                    )
                elif action_type == "snooze":
                    next_dt = now + timedelta(minutes=15)
                    update_attendance_log(log_id, {
                        "status": "snoozed",
                        "snooze_until": next_dt.isoformat(),
                        "updated_at": now.isoformat(),
                    })
                    new_text = (
                        f"⏰ <b>Di-snooze!</b>\n"
                        f"Aca bakal ingetin absen <b>{course_name}</b> lagi sekitar pukul <code>{next_dt.strftime('%H:%M')} WIB</code>."
                    )
                elif action_type == "libur":
                    update_attendance_log(log_id, {"status": "libur", "updated_at": now.isoformat()})
                    new_text = (
                        f"🚫 <b>Ditandai Libur / Online</b>\n"
                        f"📘 {course_name} hari ini tidak mengurangi persentase kehadiran."
                    )
                else:
                    new_text = "Status presensi diperbarui."

                requests.post(
                    f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/editMessageText",
                    json={
                        "chat_id": cb_chat_id,
                        "message_id": cb_msg_id,
                        "text": new_text,
                        "parse_mode": "HTML",
                    },
                    timeout=5,
                )
        return {"ok": True}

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

                send_chat_action(chat_id, "typing")
                send_telegram_message(chat_id, f"⏳ Sip, lagi kubaca & simpan **{filename}** ke catatan...")

                send_chat_action(chat_id, "typing")
                chunks = extract_and_chunk_pdf(pdf_bytes)
                for chunk in chunks:
                    send_chat_action(chat_id, "typing")
                    emb = get_embedding(chunk)
                    save_material_chunk(filename, chunk, emb)

                send_telegram_message(chat_id, f"✅ Beres! **{filename}** ({len(chunks)} bagian) udah masuk memori.\nMau tanya-tanya, minta rangkumin, atau dibuatin soal latihan? Gas langsung ketik aja!")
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

        if user_text == "/materi":
            materials = get_uploaded_materials()
            send_telegram_message(chat_id, format_materials_list(materials))
            return {"ok": True}

        if user_text == "/absen":
            logs = get_all_attendance_logs()
            stats = {}
            for item in logs:
                st = item.get("status")
                if st == "libur":
                    continue
                c_name = item.get("course", "Umum")
                stats.setdefault(c_name, {"hadir": 0, "total": 0})
                stats[c_name]["total"] += 1
                if st == "hadir":
                    stats[c_name]["hadir"] += 1

            if not stats:
                send_telegram_message(chat_id, "📊 Belum ada catatan presensi kuliah yang terekam.")
            else:
                lines = ["📊 **REKAP KEHADIRAN PERKULIAHAN**\n"]
                for c_name, val in sorted(stats.items()):
                    pct = (val["hadir"] / val["total"]) * 100 if val["total"] > 0 else 0
                    icon = "🟢" if pct >= 75 else "🔴"
                    lines.append(f"{icon} **{c_name}**: {val['hadir']}/{val['total']} pertemuan (`{pct:.0f}%`)")
                lines.append("\n_Target aman syarat UAS minimal 75%._")
                send_telegram_message(chat_id, "\n".join(lines))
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

        # Ambil riwayat obrolan terakhir untuk Conversation Memory
        chat_history = get_recent_chat_history(chat_id, limit=6)
        save_chat_message(chat_id, "user", user_text)

        action = decide_action(user_text, active_tasks, chat_history)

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
                f"_Tenang, nanti H-1 aku ingetin!_",
                save_to_memory=True
            )

        elif action.intent == "incomplete_task":
            send_telegram_message(chat_id, TASK_FORMAT_GUIDE, save_to_memory=True)

        elif action.intent == "list_tasks":
            if not active_tasks:
                send_telegram_message(chat_id, "🎉 Aman terkendali! Belum ada tanggungan tugas saat ini. Santai dulu~", save_to_memory=True)
            else:
                lines = ["📋 **Daftar Tugas Kamu:**\n"]
                for i, t in enumerate(active_tasks, 1):
                    tgl_rapi = format_deadline_id(t['deadline'])
                    note_line = f"\n   📝 _{t['notes']}_" if t.get('notes') and t['notes'] != "-" else ""
                    lines.append(f"{i}. **{t['title']}** ({t['course']})\n   ⏰ {tgl_rapi}{note_line}")
                send_telegram_message(chat_id, "\n".join(lines), save_to_memory=True)

        elif action.intent == "complete_task":
            targets = [t for t in active_tasks if t["id"] in action.target_task_ids]
            if targets:
                for t in targets:
                    mark_task_done(t["id"])
                if len(targets) == 1:
                    send_telegram_message(chat_id, f"✅ Mantap jiwa! Tugas **{targets[0]['title']}** udah ditandai selesai. Satu beban berkurang!", save_to_memory=True)
                else:
                    daftar = "\n".join([f"• **{t['title']}** ({t['course']})" for t in targets])
                    send_telegram_message(chat_id, f"✅ Keren! **{len(targets)} tugas** sekaligus beres:\n\n{daftar}", save_to_memory=True)
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Hmm, nggak nemu tugas yang dimaksud. Coba cek `/tugas` dulu ya.", save_to_memory=True)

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
                    f"• **Deadline Baru:** {updated_deadline}",
                    save_to_memory=True
                )
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Tugas yang mau diedit nggak ketemu. Cek nomornya di `/tugas` ya.", save_to_memory=True)

        elif action.intent == "delete_task":
            targets = [t for t in active_tasks if t["id"] in action.target_task_ids]
            if targets:
                for t in targets:
                    delete_task(t["id"])
                if len(targets) == 1:
                    send_telegram_message(chat_id, f"🗑️ Sip, tugas **{targets[0]['title']}** ({targets[0]['course']}) udah kuhapus.", save_to_memory=True)
                else:
                    daftar = "\n".join([f"• **{t['title']}** ({t['course']})" for t in targets])
                    send_telegram_message(chat_id, f"🗑️ Beres! **{len(targets)} tugas** udah dihapus:\n\n{daftar}", save_to_memory=True)
            else:
                send_telegram_message(chat_id, action.reply_message or "🤔 Tugas yang mau dihapus nggak ketemu. Cek `/tugas` dulu ya.", save_to_memory=True)

        elif action.intent == "view_schedule":
            schedules = get_all_schedules()
            send_telegram_message(chat_id, format_weekly_schedule(schedules, action.target_day), save_to_memory=True)

        elif action.intent == "list_materials":
            materials = get_uploaded_materials()
            send_telegram_message(chat_id, format_materials_list(materials), save_to_memory=True)

        elif action.intent == "delete_material":
            if action.material_keyword:
                deleted = delete_material_by_name(action.material_keyword)
                if deleted:
                    daftar = "\n".join([f"• **{f}**" for f in deleted])
                    send_telegram_message(chat_id, f"🗑️ Sip, materi berikut udah dihapus dari memori:\n\n{daftar}", save_to_memory=True)
                else:
                    send_telegram_message(chat_id, f"🤔 Nggak nemu file PDF yang cocok dengan `{action.material_keyword}`. Cek daftar lengkapnya di `/materi` ya.", save_to_memory=True)
            else:
                send_telegram_message(chat_id, "🤔 Sebutin nama file materi yang mau dihapus ya, contoh: `Hapus materi pertemuan 2`.", save_to_memory=True)

        elif action.intent == "generate_quiz":
            send_chat_action(chat_id, "typing")
            topic = action.material_keyword or user_text
            q_emb = get_embedding(topic)
            context = search_similar_materials(q_emb, limit=6)
            send_chat_action(chat_id, "typing")
            quiz_text = generate_quiz_from_rag(topic, context, action.quiz_count)
            send_telegram_message(chat_id, quiz_text, save_to_memory=True)

        elif action.intent == "ask_material":
            send_chat_action(chat_id, "typing")
            q_emb = get_embedding(user_text)
            context = search_similar_materials(q_emb)
            send_chat_action(chat_id, "typing")
            answer = answer_with_rag(user_text, context, chat_history)
            send_telegram_message(chat_id, answer, save_to_memory=True)

        else:
            send_telegram_message(chat_id, action.reply_message or "Siap! Ada tugas baru atau materi yang mau dibahas? Ketik `/help` buat lihat panduan.", save_to_memory=True)

    except Exception as e:
        print(f"❌ Error memproses pesan: {e}")
        send_telegram_message(chat_id, "😅 Waduh, server AI lagi agak padat nih. Coba kirim ulang sebentar lagi ya!")

    return {"ok": True}