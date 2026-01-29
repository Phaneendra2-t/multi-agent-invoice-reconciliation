from __future__ import annotations

import os
import re
from typing import List, Tuple

import numpy as np

from agents.base import BaseAgent
from core.models import AgentTraceEvent, InvoiceData, InvoiceLine, PurchaseOrder, ReconciliationContext, RulesConfig

try:
    import fitz  # PyMuPDF
except Exception:  # pragma: no cover
    fitz = None

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

try:
    import pytesseract
except Exception:  # pragma: no cover
    pytesseract = None


class DocumentIntelligenceAgent(BaseAgent):
    name = "document_intelligence"

    def run(self, ctx: ReconciliationContext, rules: RulesConfig, po_db: List[PurchaseOrder]) -> None:  # noqa: ARG002
        path = ctx.invoice_path
        text = ""
        ocr_used = False
        errors: List[str] = []

        ext = os.path.splitext(path)[1].lower()

        try:
            if ext == ".pdf" and fitz is not None:
                text, ocr_used = self._extract_from_pdf(path)
            elif ext in {".png", ".jpg", ".jpeg", ".tif", ".tiff"}:
                text, ocr_used = self._extract_from_image_file(path)
            else:
                if fitz is not None:
                    text, ocr_used = self._extract_from_pdf(path)
                else:
                    text, ocr_used = self._extract_from_image_file(path)
        except Exception as exc:  # pragma: no cover
            errors.append(str(exc))

        if not text.strip():
            ctx.invoice_data = InvoiceData(raw_text="", ocr_used=ocr_used)
            ctx.document_confidence = 0.1
            ctx.trace.append(
                AgentTraceEvent(
                    agent=self.name,
                    step="extraction_failed",
                    confidence=0.1,
                    details={"errors": errors or ["no text extracted"], "ocr_used": ocr_used},
                )
            )
            return

        invoice_data, confidence = self._parse_invoice_text(text, ocr_used)
        ctx.invoice_data = invoice_data
        ctx.document_confidence = confidence
        ctx.trace.append(
            AgentTraceEvent(
                agent=self.name,
                step="parsed_invoice",
                confidence=confidence,
                details={
                    "supplier_name": invoice_data.supplier_name,
                    "invoice_number": invoice_data.invoice_number,
                    "po_number": invoice_data.po_number,
                    "num_lines": len(invoice_data.lines),
                    "ocr_used": ocr_used,
                },
            )
        )

    def _extract_from_pdf(self, path: str) -> Tuple[str, bool]:
        if fitz is None:
            return "", False

        text_parts: List[str] = []
        ocr_used_any = False

        with fitz.open(path) as doc:  # type: ignore[call-arg]
            for page in doc:
                page_text = page.get_text("text") or ""
                if page_text.strip():
                    text_parts.append(page_text)
                    continue

                img = self._page_to_image(page)
                if img is not None:
                    ocr_text, _ = self._extract_text_with_ocr(img)
                    if ocr_text.strip():
                        text_parts.append(ocr_text)
                        ocr_used_any = True

        return "\n".join(text_parts), ocr_used_any

    def _page_to_image(self, page):
        if Image is None:
            return None
        pix = page.get_pixmap()
        mode = "RGBA" if pix.alpha else "RGB"
        return Image.frombytes(mode, [pix.width, pix.height], pix.samples)

    def _extract_from_image_file(self, path: str) -> Tuple[str, bool]:
        if Image is None:
            return "", False
        img = Image.open(path)
        return self._extract_text_with_ocr(img)

    def _extract_text_with_ocr(self, img):
        if pytesseract is None:
            return "", False

        if cv2 is not None:
            cv_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
            try:
                osd = pytesseract.image_to_osd(cv_img)
                rotation_match = re.search(r"Rotate: (\d+)", osd)
                if rotation_match:
                    angle = int(rotation_match.group(1))
                    if angle == 90:
                        cv_img = cv2.rotate(cv_img, cv2.ROTATE_90_COUNTERCLOCKWISE)
                    elif angle == 270:
                        cv_img = cv2.rotate(cv_img, cv2.ROTATE_90_CLOCKWISE)
                    elif angle == 180:
                        cv_img = cv2.rotate(cv_img, cv2.ROTATE_180)
            except Exception:
                pass

            img = Image.fromarray(cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB))

        text = pytesseract.image_to_string(img)
        return text, True

    def _parse_invoice_text(self, text: str, ocr_used: bool) -> Tuple[InvoiceData, float]:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

        supplier_name = self._guess_supplier_name(lines)
        invoice_number = self._find_pattern(text, r"invoice\s*(number|no\.?|#)?\s*[:\-]?\s*([A-Za-z0-9\-\/]+)")
        po_number = self._find_pattern(text, r"(po|purchase order)\s*(number|no\.?|#)?\s*[:\-]?\s*([A-Za-z0-9\-\/]+)")
        total_amount = self._guess_total_amount(lines)
        currency = self._guess_currency(text)
        item_lines = self._extract_item_lines(lines)

        invoice_lines: List[InvoiceLine] = []
        for desc, qty, price, total in item_lines:
            invoice_lines.append(
                InvoiceLine(
                    description=desc,
                    quantity=qty,
                    unit_price=price,
                    line_total=total,
                    currency=currency,
                    raw_text=desc,
                )
            )

        invoice_data = InvoiceData(
            supplier_name=supplier_name,
            invoice_number=invoice_number,
            po_number=po_number,
            currency=currency,
            total_amount=total_amount,
            lines=invoice_lines,
            raw_text=text,
            ocr_used=ocr_used,
        )

        score = 0
        total = 4
        if supplier_name:
            score += 1
        if invoice_number:
            score += 1
        if total_amount is not None:
            score += 1
        if invoice_lines:
            score += 1
        confidence = score / max(total, 1)
        if ocr_used:
            confidence *= 0.9
        confidence = max(0.1, min(1.0, confidence))

        return invoice_data, confidence

    def _guess_supplier_name(self, lines: List[str]) -> str:
        for line in lines[:10]:
            if not re.search(r"[A-Za-z]", line):
                continue
            if re.search(r"invoice|purchase order|tax|gst|bill to|ship to", line, re.IGNORECASE):
                continue
            return line.strip()
        return ""

    def _find_pattern(self, text: str, pattern: str) -> str:
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            return ""
        return match.group(match.lastindex).strip() if match.lastindex else match.group(0).strip()

    def _guess_currency(self, text: str) -> str:
        if re.search(r"\bUSD\b|\$", text):
            return "USD"
        if re.search(r"\bEUR\b|€", text):
            return "EUR"
        if re.search(r"\bINR\b|₹", text):
            return "INR"
        return ""

    def _parse_number(self, token: str) -> float:
        token = token.replace(",", "").strip()
        try:
            return float(token)
        except ValueError:
            return 0.0

    def _guess_total_amount(self, lines: List[str]):
        for line in reversed(lines[-15:]):
            if re.search(r"total", line, re.IGNORECASE):
                nums = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", line)
                if nums:
                    return self._parse_number(nums[-1])
        return None

    def _extract_item_lines(self, lines: List[str]) -> List[Tuple[str, float, float, float]]:
        items: List[Tuple[str, float, float, float]] = []
        for line in lines:
            nums = re.findall(r"[-+]?\d[\d,]*(?:\.\d+)?", line)
            if len(nums) < 2:
                continue
            if re.search(r"street|road|phone|tel|gst|pan", line, re.IGNORECASE):
                continue

            qty = self._parse_number(nums[0])
            price = self._parse_number(nums[1])
            total = self._parse_number(nums[2]) if len(nums) >= 3 else qty * price

            desc = re.sub(r"[-+]?\d[\d,]*(?:\.\d+)?", " ", line)
            desc = re.sub(r"\s+", " ", desc).strip(" -:")
            if not desc:
                continue

            items.append((desc, qty, price, total))

        return items
