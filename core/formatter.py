from __future__ import annotations

import json
from typing import Dict, List

from core.models import ReconciliationContext


def build_output(results: List[ReconciliationContext]) -> Dict:
    return {
        "schema_version": "1.0",
        "results": [format_context(ctx) for ctx in results],
    }


def format_context(ctx: ReconciliationContext) -> Dict:
    invoice = ctx.invoice_data
    return {
        "invoice": {
            "file_path": ctx.invoice_path,
            "supplier_name": invoice.supplier_name if invoice else None,
            "invoice_number": invoice.invoice_number if invoice else None,
            "po_number": invoice.po_number if invoice else None,
            "invoice_date": invoice.invoice_date if invoice else None,
            "currency": invoice.currency if invoice else None,
            "total_amount": invoice.total_amount if invoice else None,
            "lines": [
                {
                    "description": line.description,
                    "quantity": line.quantity,
                    "unit_price": line.unit_price,
                    "line_total": line.line_total,
                }
                for line in (invoice.lines if invoice else [])
            ],
        },
        "match": {
            "po_number": ctx.matched_po.po_number if ctx.matched_po else None,
            "confidence": ctx.po_match_confidence,
            "candidates": [c.__dict__ for c in ctx.po_candidates],
        },
        "discrepancies": [d.__dict__ for d in ctx.discrepancies],
        "resolution": {
            "action": ctx.resolution,
            "confidence": ctx.resolution_confidence,
            "reason": ctx.resolution_reason,
        },
        "trace": [
            {
                "agent": t.agent,
                "step": t.step,
                "confidence": t.confidence,
                "details": t.details,
            }
            for t in ctx.trace
        ],
    }


def write_output(results: List[ReconciliationContext], output_path: str) -> None:
    data = build_output(results)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
