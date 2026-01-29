from __future__ import annotations

import re
from typing import List

from agents.base import BaseAgent
from core.models import AgentTraceEvent, PurchaseOrder, ReconciliationContext, RulesConfig


class HumanReviewerAgent(BaseAgent):
    name = "human_reviewer"

    def should_review(self, ctx: ReconciliationContext, rules: RulesConfig) -> bool:
        if ctx.invoice_data is None:
            return False
        if ctx.document_confidence < rules.min_doc_confidence:
            return True
        if ctx.discrepancy_summary is None:
            return False
        return ctx.discrepancy_summary.max_severity in {"high", "critical"}

    def run(self, ctx: ReconciliationContext, rules: RulesConfig, po_db: List[PurchaseOrder]) -> None:  # noqa: ARG002
        invoice = ctx.invoice_data
        if invoice is None:
            return

        fixes = []
        for line in invoice.lines:
            if line.unit_price is None:
                continue
            # Example heuristic: OCR sometimes drops decimal points
            if line.unit_price > 1000:
                corrected = line.unit_price / 100
                fixes.append((line.unit_price, corrected))
                line.unit_price = corrected
                if line.line_total is not None and line.quantity:
                    line.line_total = line.quantity * corrected

        if fixes:
            ctx.trace.append(
                AgentTraceEvent(
                    agent=self.name,
                    step="applied_ocr_fixes",
                    confidence=0.6,
                    details={"fixes": fixes},
                )
            )
        else:
            ctx.trace.append(
                AgentTraceEvent(
                    agent=self.name,
                    step="no_fixes_needed",
                    confidence=0.5,
                    details={"reason": "no suspected OCR errors"},
                )
            )
