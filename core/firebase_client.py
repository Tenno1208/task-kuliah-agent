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
        # Reset status notif karena jadwal deadline berubah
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