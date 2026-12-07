import os
import json
import firebase_admin
from firebase_admin import credentials, firestore
from google.cloud.firestore_v1.vector import Vector
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure


def init_firebase():
    if not firebase_admin._apps:
        firebase_creds_json = os.getenv("FIREBASE_CREDENTIALS")
        if firebase_creds_json:
            cred_dict = json.loads(firebase_creds_json)
            cred = credentials.Certificate(cred_dict)
        else:
            cred = credentials.Certificate("serviceAccountKey.json")
        firebase_admin.initialize_app(cred)
    return firestore.client()


db = init_firebase()


def add_task(title: str, course: str, deadline_iso: str, notes: str = None):
    doc_ref = db.collection("tasks").document()
    doc_ref.set({
        "title": title,
        "course": course,
        "deadline": deadline_iso,
        "notes": notes or "-",
        "is_done": False,
        "notified_24h": False,
        "notified_3h": False,
        "created_at": firestore.SERVER_TIMESTAMP
    })
    return doc_ref.id


def get_pending_tasks():
    docs = db.collection("tasks").where("is_done", "==", False).stream()
    tasks = []
    for doc in docs:
        data = doc.to_dict()
        data["id"] = doc.id
        tasks.append(data)
    return tasks


def mark_task_done(task_id: str):
    db.collection("tasks").document(task_id).update({"is_done": True})


def update_task(task_id: str, new_title: str = None, new_course: str = None, new_deadline: str = None, new_notes: str = None):
    updates = {}
    if new_title:
        updates["title"] = new_title
    if new_course:
        updates["course"] = new_course
    if new_deadline:
        updates["deadline"] = new_deadline
        updates["notified_24h"] = False
        updates["notified_3h"] = False
    if new_notes:
        updates["notes"] = new_notes
    if updates:
        db.collection("tasks").document(task_id).update(updates)


def delete_task(task_id: str):
    db.collection("tasks").document(task_id).delete()


def save_material_chunk(filename: str, text_chunk: str, embedding: list[float]):
    db.collection("materials").add({
        "filename": filename,
        "content": text_chunk,
        "embedding": Vector(embedding),
        "created_at": firestore.SERVER_TIMESTAMP
    })


def search_similar_materials(query_embedding: list[float], limit: int = 4):
    collection = db.collection("materials")
    vector_query = collection.find_nearest(
        vector_field="embedding",
        query_vector=Vector(query_embedding),
        distance_measure=DistanceMeasure.COSINE,
        limit=limit
    )
    results = []
    for doc in vector_query.stream():
        data = doc.to_dict()
        results.append(f"[{data.get('filename', 'Materi')}]: {data.get('content', '')}")
    return "\n\n".join(results)


# === JADWAL KULIAH (KRS) ===
def save_course_schedules(schedules: list[dict], replace_all: bool = True):
    """Menyimpan daftar jadwal kuliah ke koleksi 'schedules'."""
    col_ref = db.collection("schedules")
    if replace_all:
        for doc in col_ref.stream():
            doc.reference.delete()

    for item in schedules:
        col_ref.add({
            "day": item.get("day", ""),
            "course": item.get("course", ""),
            "start_time": item.get("start_time", ""),
            "end_time": item.get("end_time", ""),
            "room": item.get("room", "-"),
            "lecturer": item.get("lecturer", "-")
        })


def get_all_schedules() -> list[dict]:
    """Mengambil seluruh jadwal kuliah dan mengurutkannya berdasarkan hari & jam."""
    day_order = {"Senin": 1, "Selasa": 2, "Rabu": 3, "Kamis": 4, "Jumat": 5, "Sabtu": 6, "Minggu": 7}
    docs = db.collection("schedules").stream()
    items = []
    for d in docs:
        data = d.to_dict()
        data["id"] = d.id
        items.append(data)
    items.sort(key=lambda x: (day_order.get(x.get("day", ""), 99), x.get("start_time", "99:99")))
    return items


# === CONVERSATION MEMORY ===
def save_chat_message(chat_id: str, role: str, content: str):
    """Menyimpan riwayat pesan singkat (user / assistant) ke Firestore."""
    db.collection("chat_history").add({
        "chat_id": str(chat_id),
        "role": role,
        "content": content[:1500],
        "timestamp": firestore.SERVER_TIMESTAMP
    })


def get_recent_chat_history(chat_id: str, limit: int = 6) -> str:
    """Mengambil beberapa pesan terakhir untuk konteks percakapan."""
    docs = (
        db.collection("chat_history")
        .where("chat_id", "==", str(chat_id))
        .stream()
    )
    items = [d.to_dict() for d in docs]
    items.sort(key=lambda x: x.get("timestamp").timestamp() if x.get("timestamp") else 0)
    recent = items[-limit:]
    if not recent:
        return "Belum ada riwayat percakapan sebelumnya."

    lines = []
    for m in recent:
        prefix = "Mahasiswa" if m.get("role") == "user" else "Aca"
        lines.append(f"{prefix}: {m.get('content', '')}")
    return "\n".join(lines)


# === MANAJEMEN FILE MATERI (/materi) ===
def get_uploaded_materials() -> list[dict]:
    """Mengambil daftar file PDF unik beserta jumlah bagian (chunks)-nya."""
    docs = db.collection("materials").stream()
    files_map = {}
    for d in docs:
        fname = d.to_dict().get("filename", "Tanpa Nama.pdf")
        files_map[fname] = files_map.get(fname, 0) + 1
    return [{"filename": k, "chunks": v} for k, v in sorted(files_map.items())]


def delete_material_by_name(keyword: str) -> list[str]:
    """Menghapus semua chunks materi yang nama filenya cocok dengan keyword."""
    docs = db.collection("materials").stream()
    deleted_files = set()
    kw = keyword.lower().strip()
    for d in docs:
        fname = d.to_dict().get("filename", "")
        if kw and kw in fname.lower():
            deleted_files.add(fname)
            d.reference.delete()
    return sorted(list(deleted_files))


# === ATTENDANCE TRACKER (/absen & Pengingat Kelas) ===
def get_attendance_log(log_id: str) -> dict | None:
    doc = db.collection("attendance_logs").document(log_id).get()
    return doc.to_dict() if doc.exists else None


def create_attendance_log(log_id: str, data: dict):
    db.collection("attendance_logs").document(log_id).set(data)


def update_attendance_log(log_id: str, updates: dict):
    db.collection("attendance_logs").document(log_id).update(updates)


def get_snoozed_attendance_logs(date_str: str) -> list[dict]:
    docs = (
        db.collection("attendance_logs")
        .where("date", "==", date_str)
        .where("status", "==", "snoozed")
        .stream()
    )
    return [{"id": d.id, **d.to_dict()} for d in docs]


def get_all_attendance_logs() -> list[dict]:
    docs = db.collection("attendance_logs").stream()
    return [{"id": d.id, **d.to_dict()} for d in docs]

def get_notification_state() -> dict:
    db = get_db()
    doc = db.collection("system_state").document("notifications").get()
    return doc.to_dict() if doc.exists else {}


def update_notification_state(data: dict):
    db = get_db()
    db.collection("system_state").document("notifications").set(data, merge=True)
