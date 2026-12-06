from dotenv import load_dotenv
load_dotenv()

import os
from datetime import datetime, timezone, timedelta
from typing import Literal, Optional
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from groq import Groq

gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
groq_client = Groq(api_key=os.getenv("GROQ_API_KEY")) if os.getenv("GROQ_API_KEY") else None

class AgentAction(BaseModel):
    intent: Literal[
        "add_task", "incomplete_task", "list_tasks",
        "complete_task", "edit_task", "delete_task",
        "view_schedule", "list_materials", "delete_material",
        "generate_quiz", "ask_material", "general_chat"
    ] = Field(description="Jenis niat pengguna berdasarkan pesan.")
    target_task_ids: list[str] = Field(
        default_factory=list,
        description="Daftar ID tugas dari daftar aktif (bisa 1 atau lebih) untuk intent complete_task, edit_task, atau delete_task"
    )
    task_title: Optional[str] = Field(None, description="Judul tugas baru (untuk add_task atau edit_task)")
    course: Optional[str] = Field(None, description="Nama mata kuliah")
    deadline_iso: Optional[str] = Field(None, description="Format ISO 8601 lengkap +07:00 (WIB), misal 2026-12-10T23:59:00+07:00")
    notes: Optional[str] = Field(None, description="Catatan tambahan tugas")
    target_day: Optional[Literal["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]] = Field(
        None,
        description="Hari spesifik jika user menanyakan jadwal kuliah hari tertentu (untuk intent view_schedule)"
    )
    material_keyword: Optional[str] = Field(
        None,
        description="Kata kunci nama file PDF yang ingin dihapus (untuk delete_material) atau topik kuis (untuk generate_quiz)"
    )
    quiz_count: int = Field(default=5, description="Jumlah soal latihan yang diminta (default 5, maksimal 10)")
    reply_message: Optional[str] = Field(None, description="Balasan santai & ramah jika intent general_chat atau target tidak ditemukan")

class CourseScheduleItem(BaseModel):
    day: Literal["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"] = Field(description="Hari kuliah dalam Bahasa Indonesia")
    course: str = Field(description="Nama mata kuliah")
    start_time: str = Field(description="Jam mulai format 24 jam HH:MM, misal 08:00")
    end_time: str = Field(description="Jam selesai format 24 jam HH:MM, misal 10:30")
    room: str = Field(default="-", description="Ruang kelas, gedung, atau lab jika tertera")
    lecturer: str = Field(default="-", description="Nama dosen pengampu jika tertera")

class ExtractedKRS(BaseModel):
    schedules: list[CourseScheduleItem] = Field(default_factory=list)

def get_wib_now() -> str:
    wib = timezone(timedelta(hours=7))
    return datetime.now(wib).strftime("%Y-%m-%d %H:%M:%S %A")

def decide_action(user_text: str, active_tasks: list[dict] = None, chat_history: str = "") -> AgentAction:
    tasks_context = "Belum ada tugas aktif."
    if active_tasks:
        lines = []
        for idx, t in enumerate(active_tasks, 1):
            lines.append(f"- No.{idx} | ID: {t['id']} | Judul: {t['title']} | Matkul: {t['course']} | Deadline: {t['deadline']} | Catatan: {t.get('notes', '-')}")
        tasks_context = "\n".join(lines)

    prompt = f"""
    Waktu saat ini (WIB): {get_wib_now()}

    === RIWAYAT PERCAKAPAN TERAKHIR ===
    {chat_history}

    === DAFTAR TUGAS AKTIF SAAT INI ===
    {tasks_context}

    Kamu adalah Aca, asisten pribadi mahasiswa yang asik, santai, suportif, dan nggak kaku (pakai bahasa Indonesia kasual 'aku-kamu', seperti teman seperjuangan kuliah yang sigap).
    Analisis pesan berikut (perhatikan juga konteks RIWAYAT PERCAKAPAN TERAKHIR jika user bertanya lanjutan) dan tentukan tindakan dalam format JSON:
    1. 'add_task': Ingin mencatat tugas baru DAN sudah menyebutkan nama tugas serta waktu deadline. Ekstrak task_title, course (default 'Umum'), notes (opsional), dan deadline_iso (ISO 8601 +07:00, default jam 23:59:00 jika jam tidak disebut).
    2. 'incomplete_task': Ingin mencatat tugas TAPI belum menyebut judul tugas atau belum menyebut deadline.
    3. 'list_tasks': Ingin melihat daftar tugas/deadline.
    4. 'complete_task': Bilang satu atau beberapa tugas sudah selesai/beres. Cocokkan dengan DAFTAR TUGAS AKTIF dan masukkan semua ID yang cocok ke target_task_ids.
    5. 'edit_task': Ingin mengubah/mengundur/revisi deadline, judul, matkul, atau catatan tugas yang ada di DAFTAR TUGAS AKTIF. Masukkan ID tugas ke target_task_ids, dan isi field yang berubah saja (task_title, course, deadline_iso, notes).
    6. 'delete_task': Ingin menghapus/membatalkan satu, beberapa, atau semua tugas dari DAFTAR TUGAS AKTIF. Masukkan SEMUA ID yang cocok ke target_task_ids.
    7. 'view_schedule': Ingin mengecek jadwal kuliah/matkul/kelas. Jika menyebut hari tertentu (atau hari ini/besok), konversi ke nama hari Indonesia baku di target_day; jika minta semua jadwal mingguan, biarkan target_day null.
    8. 'list_materials': Ingin melihat daftar file PDF materi kuliah yang tersimpan di memori.
    9. 'delete_material': Ingin menghapus file PDF materi kuliah tertentu dari memori. Ekstrak kata kunci nama filenya ke material_keyword.
    10. 'generate_quiz': Minta dibuatkan latihan soal, kuis, pilihan ganda, atau flashcard dari materi kuliah untuk belajar UTS/UAS. Ekstrak topik ke material_keyword dan jumlah soal ke quiz_count (default 5).
    11. 'ask_material': Bertanya tentang materi kuliah, konsep, coding, rangkuman PDF, atau pertanyaan lanjutan dari penjelasan materi sebelumnya.
    12. 'general_chat': Menyapa, curhat capek kuliah, atau obrolan umum. Isi reply_message dengan balasan yang hangat, natural, nggak kaku, dan sesekali beri semangat.

    Jika user merujuk tugas untuk complete/edit/delete tetapi tidak ada yang cocok di DAFTAR TUGAS AKTIF, biarkan target_task_ids kosong [] dan beri respon ramah di reply_message.

    Schema JSON wajib:
    {{"intent": "...", "target_task_ids": [], "task_title": null, "course": null, "deadline_iso": null, "notes": null, "target_day": null, "material_keyword": null, "quiz_count": 5, "reply_message": null}}

    Pesan user: "{user_text}"
    """
    try:
        response = gemini_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AgentAction,
                temperature=0.2
            )
        )
        return AgentAction.model_validate_json(response.text)
    except Exception as e:
        print(f"⚠️ Gemini sibuk ({e}), beralih ke Groq...")

    if groq_client:
        chat_completion = groq_client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model="llama-3.3-70b-versatile",
            response_format={"type": "json_object"},
            temperature=0.2
        )
        return AgentAction.model_validate_json(chat_completion.choices[0].message.content)

    raise RuntimeError("Gemini sedang sibuk dan GROQ_API_KEY belum diatur.")

def extract_schedule_from_file(file_bytes: bytes, mime_type: str) -> list[dict]:
    """Membaca PDF atau Screenshot KRS menggunakan Gemini Multimodal dan mengekstrak jadwal kuliah."""
    prompt = """
    Ekstrak seluruh jadwal mata kuliah dari dokumen atau screenshot KRS ini.
    Aturan penting:
    - Konversi nama hari ke Bahasa Indonesia baku: Senin, Selasa, Rabu, Kamis, Jumat, Sabtu, atau Minggu.
    - Format jam wajib 24 jam (HH:MM), misalnya 08:00 dan 10:30.
    - Jika ruang kelas atau dosen tidak tercantum, isi dengan "-".
    - Pastikan semua mata kuliah yang ada di tabel/gambar terekstrak lengkap tanpa terlewat.
    """
    response = gemini_client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            types.Part.from_bytes(data=file_bytes, mime_type=mime_type),
            prompt
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ExtractedKRS,
            temperature=0.1
        )
    )
    parsed = ExtractedKRS.model_validate_json(response.text)
    return [item.model_dump() for item in parsed.schedules]

def get_embedding(text: str) -> list[float]:
    res = gemini_client.models.embed_content(
        model="gemini-embedding-001",
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=768)
    )
    return res.embeddings[0].values

def answer_with_rag(question: str, context: str, chat_history: str = "") -> str:
    prompt = f"""
    Kamu adalah Aca, teman belajar sekaligus asisten kuliah pribadi mahasiswa. Gaya bicaramu santai, jelas, nggak kaku (pakai 'aku-kamu'), dan jago menjelaskan konsep rumit jadi gampang dipahami.
    Perhatikan RIWAYAT PERCAKAPAN TERAKHIR jika mahasiswa mengajukan pertanyaan lanjutan (follow-up).
    Jawab pertanyaan berdasarkan potongan materi kuliah berikut.
    Gunakan format yang enak dibaca di layar HP (poin-poin ringkas, bold di kata kunci penting, hindari tabel lebar).
    Jika jawaban tidak ada di materi, bilang aja secara santai kalau slide/PDF materi itu belum di-upload, lalu bantu jelaskan intinya berdasarkan pengetahuan umum.

    === RIWAYAT PERCAKAPAN TERAKHIR ===
    {chat_history}

    === MATERI KULIAH ===
    {context if context else "Belum ada materi yang cocok."}

    === PERTANYAAN ===
    {question}
    """
    try:
        res = gemini_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt
        )
        return res.text
    except Exception as e:
        print(f"⚠️ Gemini RAG sibuk ({e}), beralih ke Groq...")
        if groq_client:
            chat_completion = groq_client.chat.completions.create(
                messages=[{"role": "user", "content": prompt}],
                model="llama-3.3-70b-versatile",
                temperature=0.3
            )
            return chat_completion.choices[0].message.content
        raise

def generate_quiz_from_rag(topic: str, context: str, count: int = 5) -> str:
    safe_count = max(1, min(count, 10))
    prompt = f"""
    Kamu adalah Aca, teman belajar mahasiswa yang asik dan jago bikin latihan soal ujian.
    Buatkan **{safe_count} soal latihan pilihan ganda (A, B, C, D)** berdasarkan materi kuliah berikut (topik: "{topic}").
    
    Format wajib agar nyaman dibaca di HP:
    - Tulis soal nomor 1 sampai {safe_count} dengan jelas beserta opsi A, B, C, D.
    - Di bagian paling bawah (dipisah garis `━━━━━━━━━━━━━━━━━━`), berikan **Kunci Jawaban & Pembahasan Singkat** untuk setiap nomor agar mahasiswa bisa mengoreksi jawabannya sendiri.
    - Gunakan gaya bahasa santai namun akurat secara akademis.

    === MATERI KULIAH ===
    {context if context else "Materi PDF spesifik belum ditemukan, buatkan soal berkualitas sesuai topik yang diminta."}
    """
    try:
        res = gemini_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt
        )
        return res.text
    except Exception as e:
        print(f"⚠️ Gemini Quiz sibuk ({e}), beralih ke Groq...")
        if groq_client:
            chat_completion = groq_client.chat.completions.create(
                messages=[{"role": "user", "content": prompt}],
                model="llama-3.3-70b-versatile",
                temperature=0.4
            )
            return chat_completion.choices[0].message.content
        raise