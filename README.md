# InvoiceAI – AI-Powered Invoice & Document Intelligence Chatbot

Flask web app that reads invoices (PDF, scanned PDF, DOCX, XLSX, CSV, JPG/PNG), lets you review and correct the
extracted data, stores it, shows a Chart.js dashboard, answers questions in a chatbot, generates invoice PDFs and
exports Excel / Word / PDF reports.

## 1. Setup in VS Code (Windows / macOS / Linux)

1. Unzip, then **File → Open Folder…** and choose `invoice_chatbot`.
2. Open a terminal (**Terminal → New Terminal**) and create a virtual environment:
   ```bash
   python -m venv venv
   venv\Scripts\activate          # Windows (PowerShell: venv\Scripts\Activate.ps1)
   source venv/bin/activate       # macOS / Linux
   pip install -r requirements.txt
   ```
3. VS Code: press **Ctrl+Shift+P → Python: Select Interpreter →** pick the `venv` one.
4. Copy `.env.example` to `.env` and edit at least `SECRET_KEY`.
5. Install **Tesseract OCR** (needed only for scanned PDFs and images):
   - Windows: <https://github.com/UB-Mannheim/tesseract/wiki> then set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `.env`
   - macOS: `brew install tesseract`   ·   Ubuntu: `sudo apt install tesseract-ocr`
6. Run: `python run.py` (or press **F5** in VS Code) and open <http://127.0.0.1:5000>.
7. Optional sample data: `python seed_demo.py` → login `demo@example.com / Demo@12345`.

First admin login (created automatically): the `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`
(default `admin@example.com` / `Admin@12345`). **Change it before deploying.**

## 2. Chatbot and the LLM

* **Numbers never come from the LLM.** Questions about totals, unpaid/overdue invoices, GST, months, amounts,
  customers, products, comparisons, summaries and PDF downloads are answered by database queries
  (`app/services/chatbot.py`). If data is missing the bot says so.
* Questions about document *content* use RAG: the user's own document chunks are ranked (TF-IDF style) and, if an LLM is
  configured, passed to it with a strict "answer only from context, otherwise say not found" prompt.
  Without an LLM key you still get the matching passages.
* Any OpenAI-compatible API works – set `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` in `.env`
  (OpenAI, Groq, OpenRouter, Ollama – see `.env.example`).
* Follow-ups work: after talking about an invoice you can ask "what is its GST?" or "download it as PDF".
* "Generate an invoice for ABC Company" opens a pre-filled invoice form (it will not invent items or amounts).
* On the Documents page, the chat icon on a file opens the chatbot restricted to that document.

## 3. MySQL for production

```
pip install PyMySQL cryptography   # already in requirements.txt
DATABASE_URL=mysql+pymysql://user:password@localhost:3306/invoice_ai?charset=utf8mb4
```
Create the empty database first (`CREATE DATABASE invoice_ai CHARACTER SET utf8mb4;`); tables are created on start.
Run behind a real server, e.g. `pip install waitress` then `waitress-serve --port=8000 run:app`, set a strong
`SECRET_KEY`, and serve over HTTPS.

## 4. Project layout

```
run.py                  entry point            config.py   settings from .env
seed_demo.py            demo data              tests/      parser unit tests
app/
  __init__.py           app factory, CSRF, login manager, admin seeding
  models.py             User, Document, DocChunk, Invoice, LineItem, ChatMessage
  auth.py               register / login / logout / forgot + reset password
  main.py               pages, profile, admin dashboard
  api.py                REST API: upload, documents, invoices, dashboard, chat, reports
  services/
    extractor.py        PyMuPDF, python-docx, pandas/openpyxl, Tesseract OCR, chunking
    parser.py           field extraction, document-type detection, normalising, validation
    chatbot.py          intent handlers (SQL), RAG retrieval, LLM call
    generator.py        ReportLab invoice PDF, Excel/Word/PDF reports, chat export
    stats.py            dashboard aggregations      llm.py  OpenAI-compatible client
  templates/ static/    Bootstrap 5 UI, Chart.js dashboard, JS per page
```

## 5. Notes

* Every query is filtered by the logged-in user's id; admins manage users but the dashboard shows only their own data.
* Invoice **type** (Sales vs Expense) is chosen in the review form: revenue/GST collected come from sales, expenses/GST paid
  from expense bills. "Overdue" is derived: unpaid and past the due date.
* Extraction is rule-based and tuned for common Indian GST invoice layouts. Always check the review screen; unusual
  layouts may need manual correction (that is what the editable review step is for).
* Uploads are stored in `uploads/` (git-ignored). Max size is `MAX_UPLOAD_MB`.
* Generated PDFs use "Rs." because the built-in PDF fonts have no ₹ glyph; Excel/Word/web use ₹.
