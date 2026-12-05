"""Ingestion helpers shared by seeding and the knowledge admin."""

from __future__ import annotations

import logging

from kaam_saathi import models as m
from kaam_saathi.gemini.text import TextModel
from kaam_saathi.knowledge.chunking import pdf_pages

log = logging.getLogger(__name__)

MIN_TEXT_CHARS_PER_PAGE = 40


async def prepare_pdf_text(src: m.Source, text_model: TextModel | None) -> str:
    """Extract a PDF's text layer; scanned PDFs (no text layer) go through Gemini vision."""
    if not src.raw:
        return ""
    pages = pdf_pages(src.raw)
    text = "\n\n".join(pages)
    scanned = len(text.strip()) < MIN_TEXT_CHARS_PER_PAGE * max(len(pages), 1)
    if scanned and text_model is not None and not text_model.is_mock:
        try:
            ocr = await text_model.transcribe_pdf(src.raw)
            if ocr.strip():
                src.meta = {**(src.meta or {}), "ocr": text_model.name}
                return ocr
        except Exception as exc:  # keep the text layer we have
            log.warning("PDF transcription failed for %s: %s", src.id, exc)
    return text
