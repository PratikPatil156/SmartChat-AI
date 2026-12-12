# 🧠 SmartChat AI

**🚀 Live App:** **[https://smartchat-ai-jxzn.onrender.com](https://smartchat-ai-jxzn.onrender.com)**

**SmartChat AI** is a full-stack conversational AI assistant built with **FastAPI**, **LangGraph**, **React**, **Tailwind CSS**, and **Groq** — featuring secure JWT authentication with 6-digit Email OTP verification & password reset, persistent **PostgreSQL (Neon) / SQLite** memory, document RAG, vision & voice support, and live MCP plugin integrations.

---

## ✨ Features

### 🔐 Authentication & Security
- **JWT + bcrypt Auth:** Stateless 7-day Bearer JWT sessions (`HS256`) with bcrypt password hashing and strict per-user conversation isolation (`thread_owners`).
- **6-Digit Email OTP Verification:** New accounts require email verification (`is_verified = 1`, 10-minute OTP expiry) via **Brevo HTTPS API**, **Resend API**, or **Gmail SMTP** before signing in.
- **Forgot & Reset Password:** Dedicated 6-digit reset OTP workflow (`POST /api/auth/forgot-password` & `/api/auth/reset-password`) with resend cooldown.

### 💬 ChatGPT-Style React + Tailwind Interface
- **Left/Right Chat Alignment:** Assistant answers aligned left (`🧠`) with clean GFM Markdown tables, code blocks with copy button, and safe line-break rendering; user messages aligned right (`🧑‍💻`).
- **Rich Message Controls:** Real-time SSE streaming with **Stop Generating** (`AbortController`), **Copy Answer**, **Read Aloud** (Hindi/English TTS), **Regenerate**, and **Edit & Resend Question**.
- **Sidebar Thread Management:** Search conversations, create new chats, **Pin / Unpin**, **Rename**, and **Delete** chats via the `...` menu, plus **Dark / Light Mode** toggle and user profile footer.

### 🤖 AI Engine, RAG, Vision & Voice
- **Automatic Groq Fallback Chain:** Routes chat turns through `openai/gpt-oss-120b` → `openai/gpt-oss-20b` → `qwen/qwen3.8-27b` on rate limits or TPM spikes.
- **Smart Document Search (RAG):** Upload PDFs, Markdown, CSV, JSON, code, or text files (`rag_utils.py`); chunks are stored per thread in PostgreSQL/SQLite and retrieved via TF-IDF cosine similarity (`search_uploaded_documents`).
- **Vision & Voice:** Analyze uploaded images (`png`, `jpg`, `jpeg`, `webp`) via Groq Vision (`qwen/qwen3.8-27b`) and transcribe microphone recordings via Groq Whisper (`whisper-large-v3-turbo` → `whisper-large-v3`).

### 🧰 Tools & MCP Plugins Directory
- **Local Tools (Toggleable):** Web & News Search (`ddgs`), Stock Price (`Alpha Vantage`), Calculator, and Document Search (`search_uploaded_documents`).
- **MCP Servers (Toggleable):**
  - **Time & Timezone (`mcp-server-time`):** Live time & timezone conversion (`Asia/Kolkata` default).
  - **Canva (`mcp-remote` OAuth):** Create, search, and export Canva designs with inline image preview & download card.

---

## 🗺️ Architecture Diagram

### System Architecture
![SmartChat AI System Architecture](docs/architecture.png)

### Compiled LangGraph Agent Flow
![Compiled LangGraph Agent Flow](docs/langgraph_flow.png)

---

## 📁 Project Structure

```text
SmartChat-AI/
├── .env                     # Environment variables (GROQ_API_KEY, SMTP / Resend, etc.)
├── .gitignore
├── README.md
├── docs/
│   ├── architecture.png     # Full system architecture diagram
│   ├── architecture.svg     # Vector architecture diagram
│   └── langgraph_flow.png   # Compiled LangGraph agent graph
├── backend/
│   ├── main.py              # FastAPI entrypoint, CORS, router mounting & React dist serving
│   ├── rag_utils.py         # TF-IDF document chunking/search & image preview preparation
│   ├── requirements.txt     # Python dependencies
│   ├── ai/
│   │   ├── runtime.py       # Background asyncio loop, AsyncSqliteSaver checkpointer & shutdown
│   │   ├── media.py         # Groq LLM fallback chain, Whisper STT & Vision image analysis
│   │   ├── local_tools.py   # DuckDuckGo search, calculator, stock price & RAG search tool
│   │   ├── mcp_manager.py   # Persistent MCP sessions, Canva OAuth & async polling wrapper
│   │   └── graph.py         # LangGraph StateGraph, streaming, rollback & turn editing
│   ├── core/
│   │   ├── config.py        # Environment loading, root paths, CORS & JWT/OTP settings
│   │   └── security.py      # bcrypt hashing, OTP codes, JWT creation & get_current_user
│   ├── db/
│   │   ├── database.py      # SQLite connection context manager, schema setup & migrations
│   │   ├── users.py         # User lookup, pending OTP updates & legacy thread claiming
│   │   └── threads.py       # Thread ownership checks, titles, pins, images & deletion
│   ├── schemas/
│   │   ├── auth.py          # Register, Login, OTP & Password Reset Pydantic schemas
│   │   ├── chat.py          # ToolsSelection, Regenerate & EditTurn schemas
│   │   └── threads.py       # PinThread & RenameThread schemas
│   ├── services/
│   │   ├── auth.py          # Email dispatch (SMTP/Resend), OTP verification & password reset
│   │   ├── threads.py       # Thread listing, UI history formatting & LLM title generation
│   │   ├── tools.py         # Local & MCP catalog state and selection helpers
│   │   └── streaming.py     # SSE queue wrapper, attachment ingestion & graph streaming
│   └── routers/
│       ├── auth.py          # /api/auth/*
│       ├── tools.py         # /api/tools/*
│       ├── threads.py       # /api/threads/*
│       ├── chat.py          # /api/chat/*
│       └── audio.py         # /api/audio/*
└── frontend/                # React 19 + Vite + Tailwind CSS v4 SPA
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── api.js
        ├── index.css
        └── components/
            ├── AuthPage.jsx
            ├── ChatInput.jsx
            ├── ChatMessage.jsx
            ├── Sidebar.jsx
            └── ToolsPage.jsx
```

---

## ⚙️ Setup Instructions

### 1. Clone the repository
```bash
git clone https://github.com/PratikPatil156/SmartChat-AI.git
cd SmartChat-AI
```

### 2. Install Python dependencies
```bash
pip install -r backend/requirements.txt
```
*(Optional for Canva MCP plugin: **Node.js / `npx`** must be installed on PATH.)*

### 3. Configure `.env`
Create a `.env` file in the project root (`d:\chatbot\.env` / `SmartChat-AI/.env`):

```env
GROQ_API_KEY=your_groq_api_key_here

# Database (Optional locally — defaults to chatbot.db SQLite; required in cloud)
# DATABASE_URL=postgresql://user:password@host/dbname?sslmode=require

# Email OTP Verification & Password Reset
# Local dev: Gmail SMTP works directly
SMTP_EMAIL=your_gmail@gmail.com
SMTP_APP_PASSWORD=your_16_char_gmail_app_password_without_spaces
# Cloud (Render Free Tier blocks SMTP ports 465/587 — use HTTPS API):
# BREVO_API_KEY=xkeysib-xxxxxxxxxxxxx
# BREVO_SENDER_EMAIL=your_verified_sender@gmail.com
# OR:
# RESEND_API_KEY=re_xxxxxxxxxxxxx
# RESEND_FROM_EMAIL=SmartChat AI <onboarding@resend.dev>

# Optional: Custom JWT Secret (auto-generated if omitted)
# JWT_SECRET_KEY=your_long_random_secret

# Optional: LangSmith Observability
# LANGCHAIN_TRACING_V2=true
# LANGCHAIN_API_KEY=your_langsmith_api_key_here
# LANGCHAIN_PROJECT=SmartChat-AI
```

### 4. Build the React frontend & run locally
```bash
cd frontend
npm install
npm run build
cd ..
python -m uvicorn main:app --app-dir backend --host 0.0.0.0 --port 8000
```

Open **`http://localhost:8000`** in your browser.
*(For frontend development hot-reload, run `npm run dev` inside `frontend/` on `http://localhost:5173`, which proxies `/api` to `http://127.0.0.1:8000`.)*

---

## ☁️ Free Cloud Deployment (Render + Neon PostgreSQL)

1. **Neon Database:** Create a free PostgreSQL project on https://neon.tech and copy its `DATABASE_URL`.
2. **Email API (HTTPS):** Render Free Tier blocks outbound SMTP ports (`465`/`587`). Create a free API key on **Brevo** (`BREVO_API_KEY` + verified `BREVO_SENDER_EMAIL`) or **Resend** (`RESEND_API_KEY`).
3. **Render Web Service:**
   - Connect this GitHub repository on https://render.com (**Web Service → Language: Docker → Instance Type: Free**).
   - Set **Health Check Path** to `/api/health`.
   - Add Environment Variables: `GROQ_API_KEY`, `DATABASE_URL`, `JWT_SECRET_KEY`, `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, and optional LangSmith variables.

