# -*- coding: utf-8 -*-
from __future__ import annotations

import csv
import json
import tempfile
import zipfile
import re
from xml.etree import ElementTree
from pathlib import Path


TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log"}
SUPPORTED_EXTS = TEXT_EXTS | {".docx", ".pdf", ".xlsx", ".pptx", ".odt", ".ods", ".odp"}


def _read_xml_office(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        names = ([n for n in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
                 if path.suffix.lower() == ".pptx" else ["content.xml"])
        names.sort(key=lambda n: int(re.search(r"slide(\d+)", n).group(1)) if "slide" in n else 0)
        blocks = []
        for index, name in enumerate(names, 1):
            if archive.getinfo(name).file_size > 20 * 1024 * 1024:
                raise ValueError("文件解压内容过大，无法自动读取")
            root = ElementTree.fromstring(archive.read(name))
            texts = [node.text for node in root.iter() if node.text and node.text.strip()]
            blocks.append(f"【第 {index} 部分】\n" + "\n".join(texts))
        return "\n\n".join(blocks)


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n\n【文件内容较长，已读取前 {limit} 个字符】"


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8", errors="replace")


def _read_docx(path: Path) -> str:
    from docx import Document
    doc = Document(path)
    blocks = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    for index, table in enumerate(doc.tables, 1):
        blocks.append(f"【表格 {index}】")
        for row in table.rows:
            blocks.append(" | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells))
    return "\n".join(blocks)


def _read_xlsx(path: Path) -> str:
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    blocks = []
    for sheet in book.worksheets[:12]:
        blocks.append(f"【工作表：{sheet.title}】")
        for row in sheet.iter_rows(min_row=1, max_row=min(sheet.max_row, 1000), values_only=True):
            values = ["" if value is None else str(value) for value in row]
            if any(values): blocks.append(" | ".join(values))
    book.close()
    return "\n".join(blocks)


def _read_pdf(path: Path, vision_callback=None) -> str:
    from pypdf import PdfReader
    reader = PdfReader(path)
    pages = []
    for index, page in enumerate(reader.pages[:80], 1):
        value = (page.extract_text() or "").strip()
        if value: pages.append(f"【第 {index} 页】\n{value}")
    text = "\n\n".join(pages)
    if len(text) >= 80 or vision_callback is None:
        return text
    # 扫描版 PDF：最多识别前 6 页，避免一次文件产生无限费用。
    import fitz
    doc = fitz.open(path)
    visual = []
    with tempfile.TemporaryDirectory(prefix="lora-pdf-") as temp:
        for index in range(min(len(doc), 6)):
            png = Path(temp) / f"page-{index + 1}.png"
            doc[index].get_pixmap(matrix=fitz.Matrix(1.6, 1.6), alpha=False).save(png)
            visual.append(f"【扫描页 {index + 1}】\n{vision_callback(png)}")
    doc.close()
    return "\n\n".join(visual)


def read_document(path: str | Path, max_chars: int = 30000, vision_callback=None) -> str:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTS:
        return f"此文件格式暂不自动解析（{suffix or '无扩展名'}），文件已安全保存。"
    if path.stat().st_size > 50 * 1024 * 1024:
        return "文件超过 50MB，已保存但没有自动解析。"
    if suffix in TEXT_EXTS:
        text = _read_text(path)
    elif suffix == ".docx":
        text = _read_docx(path)
    elif suffix == ".xlsx":
        text = _read_xlsx(path)
    elif suffix in {".pptx", ".odt", ".ods", ".odp"}:
        text = _read_xml_office(path)
    else:
        text = _read_pdf(path, vision_callback=vision_callback)
    return _clip(text or "没有提取到可读内容。", max(1000, int(max_chars)))
