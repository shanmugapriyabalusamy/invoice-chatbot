"""Text extraction for PDF, DOCX, XLSX/XLS, CSV and images (with Tesseract OCR fallback)."""
import io
import os
from flask import current_app

MAX_CHARS = 200_000


def _ocr(img):
    import pytesseract
    cmd = current_app.config.get("TESSERACT_CMD")
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd
    return pytesseract.image_to_string(img)


def _df_to_rows(df):
    df = df.dropna(how="all").dropna(axis=1, how="all")
    df.columns = [str(c) for c in df.columns]
    return df.to_dict("records")


def extract(path, ext):
    """Return dict(text, method, rows, warnings)."""
    ext = ext.lower().lstrip(".")
    text, method, rows, warnings = "", ext, [], []
    try:
        if ext == "pdf":
            text, method = _pdf(path, warnings)
        elif ext == "docx":
            text, rows = _docx(path)
            method = "docx"
        elif ext in ("xlsx", "xls"):
            import pandas as pd
            sheets = pd.read_excel(path, sheet_name=None)
            parts = []
            for name, df in sheets.items():
                df = df.dropna(how="all").dropna(axis=1, how="all")
                parts.append(f"[Sheet: {name}]\n{df.to_string(index=False)}")
                if not rows:
                    rows = _df_to_rows(df)
            text, method = "\n\n".join(parts), "excel"
        elif ext == "csv":
            import pandas as pd
            try:
                df = pd.read_csv(path)
            except UnicodeDecodeError:
                df = pd.read_csv(path, encoding="latin-1")
            df = df.dropna(how="all")
            text, rows, method = df.to_string(index=False), _df_to_rows(df), "csv"
        elif ext in ("jpg", "jpeg", "png"):
            from PIL import Image
            text, method = _ocr(Image.open(path)), "ocr"
        else:
            warnings.append("Unsupported file type.")
    except Exception as e:  # keep the upload usable even if extraction fails
        name = type(e).__name__
        if name == "TesseractNotFoundError":
            warnings.append("Tesseract OCR is not installed or not on PATH, so scanned content could not be read. "
                            "See README (set TESSERACT_CMD in .env).")
        else:
            warnings.append(f"Could not fully read the file ({name}: {e}).")
    text = (text or "").strip()[:MAX_CHARS]
    if not text:
        warnings.append("No text could be extracted. You can still enter the details manually.")
    return {"text": text, "method": method, "rows": rows, "warnings": warnings}


def _pdf(path, warnings):
    import fitz  # PyMuPDF
    from PIL import Image
    doc = fitz.open(path)
    pages, used_ocr = [], False
    for page in doc:
        t = page.get_text().strip()
        if len(t) < 40:  # scanned page -> OCR
            try:
                pix = page.get_pixmap(dpi=200)
                t = _ocr(Image.open(io.BytesIO(pix.tobytes("png")))).strip()
                used_ocr = True
            except Exception as e:
                if type(e).__name__ == "TesseractNotFoundError":
                    warnings.append("Scanned page found but Tesseract OCR is not installed.")
                else:
                    warnings.append(f"OCR failed on a page ({type(e).__name__}).")
        pages.append(t)
    doc.close()
    return "\n\n".join(pages), ("pdf+ocr" if used_ocr else "pdf")


def _docx(path):
    import docx
    d = docx.Document(path)
    lines = [p.text for p in d.paragraphs if p.text.strip()]
    rows = []
    for tbl in d.tables:
        data = [[c.text.strip() for c in r.cells] for r in tbl.rows]
        for r in data:
            lines.append("   ".join(r))
        if len(data) > 1 and not rows:
            hdr = data[0]
            rows = [dict(zip(hdr, r)) for r in data[1:]]
    return "\n".join(lines), rows


def chunk_text(text, size=900, overlap=120):
    paras = [p.strip() for p in text.replace("\r", "").split("\n") if p.strip()]
    chunks, cur = [], ""
    for p in paras:
        if len(cur) + len(p) + 1 <= size:
            cur = f"{cur}\n{p}" if cur else p
        else:
            if cur:
                chunks.append(cur)
            while len(p) > size:
                chunks.append(p[:size])
                p = p[size - overlap:]
            cur = p
    if cur:
        chunks.append(cur)
    return chunks


def safe_remove(folder, name):
    try:
        os.remove(os.path.join(folder, name))
    except OSError:
        pass
