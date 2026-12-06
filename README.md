<div align="center">

<!-- Header / Banner Placeholder -->
<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0f172a,50:1e1b4b,100:312e81&height=220&section=header&text=Aca%20%E2%80%94%20Academic%20AI&fontSize=46&fontColor=38bdf8&fontAlignY=38&desc=Personal%20Academic%20AI%20Companion%20%26%20Proactive%20Deadline%20Manager&descAlignY=58&descSize=16&descColor=cbd5e1" width="100%" alt="Aca Academic AI Banner"/>

<!-- Status & Tech Stack Badges -->
<p align="center">
  <img src="https://img.shields.io/badge/Status-Active_Development_🚀-10b981?style=for-the-badge" alt="Active Development"/>
  <img src="https://img.shields.io/badge/Python-3.11+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python"/>
  <img src="https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/Google_Gemini-8E75B2?style=for-the-badge&logo=googlegemini&logoColor=white" alt="Google Gemini"/>
  <img src="https://img.shields.io/badge/Groq_Llama_3.3-F55036?style=for-the-badge&logo=meta&logoColor=white" alt="Groq"/>
  <img src="https://img.shields.io/badge/Firebase_Firestore-FFCA28?style=for-the-badge&logo=firebase&logoColor=black" alt="Firebase"/>
  <img src="https://img.shields.io/badge/Vercel-000000?style=for-the-badge&logo=vercel&logoColor=white" alt="Vercel"/>
  <img src="https://img.shields.io/badge/Telegram_Bot-26A5E4?style=for-the-badge&logo=telegram&logoColor=white" alt="Telegram"/>
</p>

<p align="center">
  <i>Asisten akademik pribadi berbasis AI yang menggabungkan Natural Language Task Management, RAG (Retrieval-Augmented Generation) untuk materi kuliah PDF, serta pengingat deadline otomatis H-1 langsung melalui Telegram.</i>
</p>

</div>

---

## ✨ Tentang Proyek

**Aca (Academic AI)** adalah asisten produktivitas kuliah pribadi yang dirancang untuk menyelesaikan dua masalah klasik mahasiswa: **lupa deadline tugas** dan **kesulitan mencari ulang materi dari tumpukan file PDF dosen**.

Dibangun di atas arsitektur *serverless* 100% gratis dengan integrasi **Google Gemini**, **Groq (Fallback Engine)**, **Firebase Firestore Vector Search**, **Vercel**, dan **GitHub Actions**, bot ini hadir dengan persona teman belajar yang santai, responsif, dan proaktif.

> **🚧 Catatan Pengembangan (Continuous Updates):**
> Proyek ini bersifat **aktif dan terus dikembangkan (*living project*)**. Fitur-fitur baru, peningkatan akurasi *parsing* jadwal, serta integrasi ekosistem belajar tambahan akan terus diperbarui secara berkala. Lihat bagian [Roadmap & Rencana Pengembangan](#-roadmap--rencana-pengembangan) di bawah untuk detail fitur mendatang.

---

## 🚀 Fitur Unggulan

### 1. 🗂️ Smart Task & Deadline Manager (Natural Language CRUD)
* **Ekstraksi Bahasa Alami:** Cukup ketik santai seperti *"Catat tugas Algoritma array 2D, deadline besok jam 20.00, kumpul di LMS"* — AI otomatis mengekstrak judul, mata kuliah, catatan, dan mengonversi waktu relatif menjadi format ISO-8601 (`WIB / UTC+7`).
* **Manajemen Massal (*Bulk Operations*):** Mendukung pengecekan daftar (`/tugas`), pengunduran jadwal (*reschedule*), penandaan selesai banyak tugas sekaligus, hingga penghapusan massal (*"Hapus semua tugas tes"* atau *"Hapus tugas nomor 1 dan 2"*).

### 2. 📚 Asisten Materi Kuliah Berbasis RAG (PDF Knowledge Base)
* **Ingest Dokumen Otomatis:** Kirim langsung file **PDF** (slide kuliah, modul praktikum, atau jurnal) ke chat Telegram. Sistem akan mengekstrak teks, memecahnya menjadi *chunks*, membuat *768-dimensional vector embeddings* (`gemini-embedding-001`), dan menyimpannya ke Firestore.
* **Tanya Jawab Kontekstual:** Tanyakan konsep, rangkuman, atau definisi dari materi yang sudah diunggah. Bot akan mencari potongan materi paling relevan menggunakan **Firestore Vector Search** sebelum menyusun jawaban yang ringkas dan nyaman dibaca di layar ponsel.

### 3. ⏰ Proactive H-1 Hourly Deadline Reminder
* **Otomatisasi Tanpa Server Hidup 24 Jam:** Ditenagai oleh **GitHub Actions Cron Job** yang berjalan setiap jam untuk memindai seluruh tugas berstatus `pending`.
* **Hitung Mundur Real-Time:** Ketika tenggat waktu tersisa **$\le 24\text{ jam}$**, bot otomatis mengirimkan notifikasi peringatan lengkap dengan sisa waktu akurat (*contoh: `Sisa 14 jam 25 menit`*).

### 4. 🛡️ Dual-LLM High Availability & Student Persona
* **Smart Model Routing:** Menggunakan **Gemini 3.5 Flash-Lite** sebagai mesin utama (*Structured Output JSON* & RAG), dengan *automatic fallback* ke **Groq (`llama-3.3-70b-versatile`)** apabila terjadi lonjakan trafik atau *rate limit*.
* **UX Ramah Pengguna:** Dilengkapi indikator mengetik (`sendChatAction`), menu perintah cepat (`/start`, `/tugas`, `/help`), konversi Markdown ke Telegram HTML yang rapi, serta gaya bahasa *student-companion* yang hangat dan tidak kaku.

---

## 🏗️ Arsitektur Sistem

```mermaid
flowchart TD
    User([👨‍🎓 Mahasiswa via Telegram]) <-->|Webhook HTTPS| Vercel[⚡ FastAPI on Vercel]
    
    subgraph AI_Engine [🧠 Dual-LLM & Embedding Engine]
        Vercel -->|Primary Intent & RAG| Gemini[✨ Google Gemini 3.5 Flash-Lite]
        Vercel -.->|Auto Fallback| Groq[🚀 Groq Llama 3.3 70B]
        Vercel -->|768-d Vector| Embed[🔢 gemini-embedding-001]
    end

    subgraph Storage [☁️ Cloud Database]
        Vercel <-->|Task CRUD| Firestore[(🔥 Firebase Firestore)]
        Embed -->|Store Vectors| VectorDB[(🔍 Firestore Vector Index)]
        VectorDB -->|Cosine Similarity| Vercel
    end

    subgraph Automation [⏰ Background Scheduler]
        GHA[⚙️ GitHub Actions Hourly Cron] -->|Query Deadlines <= 24h| Firestore
        GHA -->|Send H-1 Alert| User
    end
```

---

## 🛠️ Tech Stack

| Komponen | Teknologi | Peran dalam Sistem |
| :--- | :--- | :--- |
| **Backend & Webhook** | Python, FastAPI, Pydantic | *Routing* pesan Telegram, validasi skema JSON AI, dan pemrosesan PDF. |
| **Primary AI & Embedding** | Google GenAI SDK (`gemini-3.5-flash-lite`, `gemini-embedding-001`) | Klasifikasi *intent*, ekstraksi tanggal WIB, jawaban RAG, dan pembuatan vektor 768-dimensi. |
| **Fallback AI** | Groq Cloud (`llama-3.3-70b-versatile`) | Penanganan cadangan berkecepatan tinggi saat API utama mengalami *rate limit*. |
| **Database & Vector Store** | Firebase Firestore | Penyimpanan dokumen tugas terstruktur serta pencarian semantik berbasis *vector embeddings*. |
| **PDF Processing** | `pypdf` | Ekstraksi teks dan *chunking* otomatis dari file materi kuliah berformat PDF. |
| **Serverless Hosting** | Vercel | Deployment webhook publik berlatensi rendah secara gratis. |
| **Scheduled Worker** | GitHub Actions | Eksekusi skrip pengecekan *deadline* otomatis setiap jam (`0 * * * *`). |

---

## 📂 Struktur Proyek

```text
academic-ai-agent/
├── api/
│   └── webhook.py              # Endpoint utama FastAPI untuk Telegram Webhook & UX handler
├── core/
│   ├── firebase_client.py      # Operasi CRUD Firestore & Vector Similarity Search
│   ├── gemini_agent.py         # Intent router, structured output, RAG engine & Groq fallback
│   └── pdf_parser.py           # Ekstraksi teks PDF & text chunking
├── scripts/
│   └── check_deadlines.py      # Skrip background untuk pengingat deadline H-1 otomatis
├── .github/
│   └── workflows/
│       └── deadline_cron.yml   # Konfigurasi jadwal eksekusi per jam via GitHub Actions
├── pyproject.toml              # Manajemen dependensi & konfigurasi build Vercel
├── .env.example                # Template environment variables
└── README.md                   # Dokumentasi proyek
```

---

## ⚙️ Panduan Instalasi & Deployment

### 1. Prasyarat
Pastikan Anda memiliki akun/kunci API berikut (seluruhnya tersedia pada paket gratis):
* **Telegram Bot Token** dari `@BotFather` & **Chat ID** pribadi dari `@userinfobot`.
* **Google Gemini API Key** dari Google AI Studio.
* **Groq API Key** dari Groq Console *(opsional, sangat disarankan untuk fallback)*.
* **Firebase Project** dengan **Firestore Database** aktif & file *Service Account JSON*.

### 2. Setup Lokal
```bash
# Clone repositori
git clone https://github.com/username-anda/academic-ai-agent.git
cd academic-ai-agent

# Buat virtual environment & install dependensi
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install fastapi uvicorn pydantic google-genai groq firebase-admin pypdf requests python-dotenv
```

Salin `.env.example` menjadi `.env` dan isi kredensial Anda:
```env
TELEGRAM_BOT_TOKEN=your_telegram_bot_token
TELEGRAM_CHAT_ID=your_personal_chat_id
GEMINI_API_KEY=your_gemini_api_key
GROQ_API_KEY=your_groq_api_key
FIREBASE_CREDENTIALS_JSON={"type":"service_account", ...}
```

### 3. Konfigurasi Firestore Vector Index
Aktifkan pencarian vektor pada koleksi `materials` melalui Google Cloud CLI / Cloud Shell:
```bash
gcloud firestore indexes composite create \
  --collection-group=materials \
  --query-scope=COLLECTION \
  --field-config field-path=embedding,vector-config='{"dimension":"768","flat": "{}"}' \
  --database="(default)"
```

### 4. Deploy ke Vercel & Hubungkan Webhook
1. *Push* repositori ke GitHub, lalu impor proyek di **Vercel**.
2. Masukkan seluruh variabel dari `.env` ke menu **Settings $\rightarrow$ Environment Variables** di Vercel.
3. Daftarkan URL Vercel Anda sebagai webhook Telegram:
   ```bash
   curl -F "url=https://nama-project-anda.vercel.app/api/webhook" \
        https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook
   ```
4. Tambahkan variabel yang sama ke **GitHub Repository Settings $\rightarrow$ Secrets and variables $\rightarrow$ Actions** agar pengingat otomatis berjalan setiap jam.

---

## 🗺️ Roadmap & Rencana Pengembangan

Proyek ini terus berevolusi untuk menjadi asisten belajar yang semakin cerdas dan menyeluruh. Berikut adalah pembaruan yang sedang dan akan dikerjakan:

- [x] Natural Language Task CRUD (Tambah, Lihat, Edit, Selesai, & Hapus Massal)
- [x] RAG Materi Kuliah berbasis PDF & Firestore Vector Search
- [x] Pengingat Otomatis H-1 per Jam via GitHub Actions
- [x] Dual-LLM Routing (Gemini 3.5 Flash-Lite + Groq Llama 3.3 Fallback)
- [x] Kustomisasi Persona Interaktif & Profil Bot Telegram
- [ ] **Manajemen Materi Terstruktur:** Perintah `/materi` untuk melihat daftar file PDF yang tersimpan beserta opsi hapus dokumen tertentu.
- [ ] **Jadwal Kuliah Mingguan & KRS:** Pengingat jadwal kelas harian pagi hari beserta ruang kelas/link kuliah daring.
- [ ] **Smart Quiz & Flashcard Generator:** Membuat latihan soal pilihan ganda atau *flashcard* otomatis dari file PDF materi yang diunggah untuk persiapan UTS/UAS.
- [ ] **Voice Note Support:** Mencatat tugas atau bertanya materi cukup dengan mengirim pesan suara (*speech-to-text*).
- [ ] **Google Calendar Two-Way Sync:** Sinkronisasi otomatis setiap tugas baru ke kalender akademik pribadi.

---

## 🤝 Kontribusi & Umpan Balik

Saran fitur, laporan *bug*, atau ide pengembangan baru sangat terbuka! Silakan buat *Issue* baru atau ajukan *Pull Request* pada repositori ini.

<div align="center">
  <sub>Dibangun dengan ☕ dan semangat menyelesaikan deadline kuliah tepat waktu.</sub>
</div>