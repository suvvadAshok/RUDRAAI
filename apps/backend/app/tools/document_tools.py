"""Local Document Reader Tool (PDF, DOCX, XLSX, CSV, Markdown, JSON, TXT) within approved roots."""
from __future__ import annotations

import csv
import io
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from app.observability.redaction import redact_secrets
from app.safety.policy import validate_filesystem_path
from app.tools.file_tools import _resolve_approved_path
from app.tools.registry import tool_registry

MAX_DOCUMENT_BYTES = 15 * 1024 * 1024  # 15 MB cap


def _extract_pdf_text(path: Path, max_chars: int) -> tuple[str, dict[str, Any]]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    total_pages = len(reader.pages)
    chunks: list[str] = []
    pages_read = 0
    total_len = 0
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            block = f"[Page {idx}]\n{txt}"
            chunks.append(block)
            total_len += len(block)
        pages_read = idx
        if total_len >= max_chars:
            break
    return "\n\n".join(chunks)[:max_chars], {"format": "pdf", "total_pages": total_pages, "pages_read": pages_read}


def _extract_docx_text(path: Path, max_chars: int) -> tuple[str, dict[str, Any]]:
    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    paragraphs: list[str] = []
    for p in root.findall(".//w:p", ns):
        texts = [t.text for t in p.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            paragraphs.append(line)
    full = "\n".join(paragraphs)
    return full[:max_chars], {"format": "docx", "paragraphs": len(paragraphs)}


def _extract_xlsx_text(path: Path, max_chars: int) -> tuple[str, dict[str, Any]]:
    with zipfile.ZipFile(path, "r") as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            s_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in s_root.iter():
                if si.tag.endswith("}si") or si.tag == "si":
                    parts = [t.text for t in si.iter() if (t.tag.endswith("}t") or t.tag == "t") and t.text]
                    shared.append("".join(parts))

        sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        sections: list[str] = []
        total_rows = 0
        for s_idx, s_path in enumerate(sheet_names[:4], start=1):
            sh_root = ET.fromstring(zf.read(s_path))
            rows_out: list[str] = []
            for row in sh_root.iter():
                if not (row.tag.endswith("}row") or row.tag == "row"):
                    continue
                vals: list[str] = []
                for cell in row:
                    if not (cell.tag.endswith("}c") or cell.tag == "c"):
                        continue
                    c_type = cell.attrib.get("t", "")
                    v_text = ""
                    for child in cell:
                        if child.tag.endswith("}v") or child.tag == "v":
                            v_text = child.text or ""
                            break
                        if child.tag.endswith("}is") or child.tag == "is":
                            v_text = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t") or t.tag == "t")
                            break
                    if c_type == "s" and v_text.isdigit():
                        s_i = int(v_text)
                        v_text = shared[s_i] if 0 <= s_i < len(shared) else v_text
                    vals.append(v_text.strip())
                if any(vals):
                    rows_out.append(" | ".join(vals[:12]))
                    total_rows += 1
                if len(rows_out) >= 60:
                    break
            if rows_out:
                sections.append(f"[Sheet {s_idx}]\n" + "\n".join(rows_out))
    return "\n\n".join(sections)[:max_chars], {"format": "xlsx", "sheets_found": len(sheet_names), "rows_read": total_rows}


def _extract_csv_text(path: Path, max_chars: int) -> tuple[str, dict[str, Any]]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    reader = csv.reader(io.StringIO(raw))
    rows_out: list[str] = []
    for idx, row in enumerate(reader):
        rows_out.append(" | ".join(col.strip()[:80] for col in row[:15]))
        if idx >= 80:
            break
    return "\n".join(rows_out)[:max_chars], {"format": "csv", "rows_read": len(rows_out)}


@tool_registry.register(
    name="read_document",
    description=(
        "Reads and extracts text from local PDF, DOCX, XLSX, CSV, Markdown, JSON, or TXT documents "
        "within approved folders (supports char_offset and max_chars pagination to read full multi-page documents)."
    ),
)
def read_document(file_path: str, max_chars: int = 12000, char_offset: int = 0) -> dict[str, Any]:
    resolved_input = _resolve_approved_path(file_path, for_write=False)
    ok, path, reason = validate_filesystem_path(resolved_input)
    if not ok or path is None:
        return {"status": "blocked", "error": reason}
    if not path.exists() or not path.is_file():
        return {"status": "error", "error": f"Document not found: {file_path}"}
    size_bytes = path.stat().st_size
    if size_bytes > MAX_DOCUMENT_BYTES:
        return {"status": "blocked", "error": f"Document exceeds max readable size ({MAX_DOCUMENT_BYTES // (1024 * 1024)} MB)."}

    offset = max(0, int(char_offset))
    cap = max(500, min(int(max_chars), 32000))
    extract_limit = min(200_000, offset + cap + 1)
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            full_text, meta = _extract_pdf_text(path, extract_limit)
        elif ext == ".docx":
            full_text, meta = _extract_docx_text(path, extract_limit)
        elif ext == ".xlsx":
            full_text, meta = _extract_xlsx_text(path, extract_limit)
        elif ext == ".csv":
            full_text, meta = _extract_csv_text(path, extract_limit)
        else:
            raw = path.read_text(encoding="utf-8", errors="ignore")
            full_text = raw[:extract_limit]
            meta = {"format": ext.lstrip(".") or "text", "total_chars": len(raw)}
    except Exception as exc:
        return {"status": "error", "file_path": str(path), "error": f"Failed to parse document: {exc}"}

    clean_full = redact_secrets(full_text)
    slice_text = clean_full[offset : offset + cap]
    has_more = (offset + len(slice_text)) < len(clean_full)
    return {
        "status": "success",
        "file_path": str(path),
        "file_name": path.name,
        "size_bytes": size_bytes,
        "char_offset": offset,
        "chars_returned": len(slice_text),
        "has_more": has_more,
        "next_offset": (offset + len(slice_text)) if has_more else None,
        **meta,
        "content": slice_text,
    }
