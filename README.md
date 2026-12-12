# SmartChat AI

SmartChat AI is a conversational interface built on top of LangGraph, FastAPI, React, Tailwind CSS, and Groq. It features stateful conversation memory (via SQLite), custom styling, active thread management, document/image attachment support, and real-time tool execution status indicators.

## Features

- **Modern React + Tailwind UI:** Light & Dark theme toggle, left-right chat alignment (`🧑‍💻` / `🧠`), Outfit/Inter typography, and responsive sidebar navigation.
- **Stateful Memory:** Persists conversation history, titles, pins, and image previews across sessions using SQLite (`AsyncSqliteSaver`) checkpoints.
- **ChatGPT-Style Thread Controls:** Search conversations, create new chats (`Start Chat`), and manage threads via the `...` menu (**Pin/Unpin**, **Rename**, **Delete**).
- **Rich Chat Controls:** Stop streaming (`AbortController`), Copy response, Read Aloud (Hindi/English TTS), Regenerate response, and Edit & Resend earlier questions.
- **Voice & File Attachments:** Speech-to-Text voice input via Groq Whisper (`whisper-large-v3-turbo`), inline image analysis via Groq Vision, and document RAG search (PDF, text, code, CSV) powered by scikit-learn TF-IDF chunking.
- **Tools Directory & MCP Integration:** Dedicated Tools page with per-tool ON/OFF toggles for local tools (Web & News Search via DuckDuckGo, Stock Price, Calculator, Document Search) and MCP servers (Time & Timezone, Canva Free OAuth with inline exported image preview).
- **LangSmith Integration:** Built-in support for LangSmith tracing and observability.

## Setup Instructions

1. **Clone the repository:**
   ```bash
   git clone https://github.com/PratikPatil156/SmartChat-AI.git
   cd SmartChat-AI
   ```

2. **Install requirements:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment:**
   Create a `.env` file in the root folder:
   ```env
   GROQ_API_KEY=your_api_key_here

   # LangSmith Tracing (Optional)
   LANGCHAIN_TRACING_V2=true
   LANGCHAIN_API_KEY=your_langsmith_api_key_here
   LANGCHAIN_PROJECT=SmartChat-AI
   ```

4. **Build the React frontend & run the server:**
   ```bash
   cd frontend
   npm install
   npm run build
   cd ..
   python -m uvicorn api:app --host 0.0.0.0 --port 8000
   ```

   Open `http://localhost:8000` in your browser.