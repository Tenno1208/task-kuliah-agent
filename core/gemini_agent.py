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
        "ask_material", "general_chat"
    ] = Field(description="Jenis niat pengguna berdasarkan pesan.")
    target_task_id: Optional[str] = Field(None, description="ID tugas dari daftar aktif jika intent complete_task, edit_task, atau delete_task")
    task_title: Optional[str] = Field(None, description="Judul tugas baru (untuk add_task atau edit_task)")
    course: Optional[str] = Field(None, description="Nama mata kuliah")
    deadline_iso: Optional[str] = Field(None, description="Format ISO 8601 lengkap +07:00 (WIB), misal 2026-12-10T23:59:00+07:00")
    notes: Optional[str] = Field(None, description="Catatan tambahan tugas")
    reply_message: Optional[str] = Field(None, description="Balasan langsung jika intent general_chat atau tugas target tidak ditemukan")

def get_wib_now() -> str:
    wib = timezone(timedelta(hours=7))
    return datetime.now(wib).strftime("%Y-%m-%d %H:%M:%S %A")

def decide_action(user_text: str, active_tasks: list[dict] = None) -> AgentAction:
    tasks_context = "Belum ada tugas aktif."
    if active_tasks:
        lines = []
        for idx, t in enumerate(active_tasks, 1):
            lines.append(f"- No.{idx} | ID: {t['id']} | Judul: {t['title']} | Matkul: {t['course']} | Deadline: {t['deadline']} | Catatan: {t.get('notes', '-')}")
        tasks_context = "\n".join(lines)

    prompt = f"""
    Waktu saat ini (WIB): {get_wib_now()}

    === DAFTAR TUGAS AKTIF SAAT INI ===
    {tasks_context}

    Analisis pesan mahasiswa berikut dan tentukan tindakan dalam format JSON:
    1. 'add_task': Ingin mencatat tugas baru DAN sudah menyebutkan nama tugas serta waktu deadline. Ekstrak task_title, course (default 'Umum'), notes (opsional), dan deadline_iso (ISO 8601 +07:00, default jam 23:59:00 jika jam tidak disebut).
    2. 'incomplete_task': Ingin mencatat tugas TAPI belum menyebut judul tugas atau belum menyebut deadline.
    3. 'list_tasks': Ingin melihat daftar tugas/deadline.
    4. 'complete_task': Bilang tugas sudah selesai/beres. Cocokkan dengan DAFTAR TUGAS AKTIF dan isi target_task_id.
    5. 'edit_task': Ingin mengubah/mengundur/revisi deadline, judul, matkul, atau catatan tugas yang ada di DAFTAR TUGAS AKTIF. Isi target_task_id, dan isi field yang berubah saja (task_title, course, deadline_iso, notes).
    6. 'delete_task': Ingin menghapus/membatalkan tugas dari DAFTAR TUGAS AKTIF. Cocokkan dan isi target_task_id.
    7. 'ask_material': Bertanya tentang materi kuliah, konsep, atau rangkuman PDF.
    8. 'general_chat': Menyapa atau obrolan umum.

    Jika user merujuk tugas untuk complete/edit/delete tetapi tugasnya tidak ada di DAFTAR TUGAS AKTIF, set target_task_id ke null dan jelaskan di reply_message.

    Schema JSON wajib:
    {{"intent": "...", "target_task_id": null, "task_title": null, "course": null, "deadline_iso": null, "notes": null, "reply_message": null}}

    Pesan user: "{user_text}"
    """
    # 1. Coba Gemini 3.5 Flash-Lite dulu
    try:
        response = gemini_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=AgentAction,
                temperature=0.1
            )
        )
        return AgentAction.model_validate_json(response.text)
    except Exception as e:
        print(f"⚠️ Gemini sibuk ({e}), beralih ke Groq...")

    # 2. Fallback ke Groq (Llama 3.3 70B)
    if groq_client:
        chat_completion = groq_client.chat.completions.create(
            messages=[{"role": "user", "content": prompt}],
            model="llama-3.3-70b-versatile",
            response_format={"type": "json_object"},
            temperature=0.1
        )
        return AgentAction.model_validate_json(chat_completion.choices[0].message.content)

    raise RuntimeError("Gemini sedang sibuk dan GROQ_API_KEY belum diatur.")

def get_embedding(text: str) -> list[float]:
    res = gemini_client.models.embed_content(
        model="gemini-embedding-001",
        contents=text,
        config=types.EmbedContentConfig(output_dimensionality=768)
    )
    return res.embeddings[0].values

def answer_with_rag(question: str, context: str) -> str:
    prompt = f"""
    Kamu adalah asisten akademik pribadi mahasiswa. Jawab pertanyaan berdasarkan potongan materi kuliah berikut.
    Gunakan format yang rapi, ringkas, dan mudah dibaca di layar HP (gunakan poin-poin dengan bold pada istilah penting, hindari tabel lebar).
    Jika jawaban tidak ada di materi, katakan dengan jujur bahwa materi tersebut belum di-upload, lalu bantu jelaskan secara singkat berdasarkan pengetahuan umum.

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