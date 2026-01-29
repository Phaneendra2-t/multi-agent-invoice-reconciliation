from __future__ import annotations

from typing import List

from rapidfuzz import fuzz

from agents.base import BaseAgent
from core.models import AgentTraceEvent, POCandidate, PurchaseOrder, ReconciliationContext, RulesConfig


class MatchingAgent(BaseAgent):
    name = "matching_agent"

    def run(self, ctx: ReconciliationContext, rules: RulesConfig, po_db: List[PurchaseOrder]) -> None:  # noqa: ARG002
        invoice = ctx.invoice_data
        if invoice is None or not invoice.supplier_name:
            ctx.trace.append(
                AgentTraceEvent(
                    agent=self.name,
                    step="missing_supplier_name",
                    confidence=0.2,
                    details={"reason": "invoice extraction missing supplier"},
                )
            )
            return

        supplier = invoice.supplier_name
        candidates: List[POCandidate] = []

        for po in po_db:
            supplier_score = 0.0
            if po.supplier_name:
                supplier_score = fuzz.token_sort_ratio(supplier, po.supplier_name) / 100.0

            line_match_score = 0.0
            if invoice.lines and po.items:
                scores = []
                for inv_line in invoice.lines:
                    best = 0.0
                    for po_item in po.items:
                        if not inv_line.description or not po_item.description:
                            continue
                        score = fuzz.token_sort_ratio(inv_line.description, po_item.description) / 100.0
                        best = max(best, score)
                    if best > 0:
                        scores.append(best)
                if scores:
                    line_match_score = sum(scores) / len(scores)

            overall = 0.6 * supplier_score + 0.4 * line_match_score
            candidates.append(
                POCandidate(
                    po_number=po.po_number,
                    supplier_score=round(supplier_score, 3),
                    line_match_score=round(line_match_score, 3),
                    overall_score=round(overall, 3),
                )
            )

        candidates.sort(key=lambda c: c.overall_score, reverse=True)
        ctx.po_candidates = candidates

        if not candidates:
            ctx.trace.append(
                AgentTraceEvent(
                    agent=self.name,
                    step="no_po_candidates",
                    confidence=0.1,
                    details={"reason": "empty PO database"},
                )
            )
            return

        best = candidates[0]
        best_po = next((po for po in po_db if po.po_number == best.po_number), None)
        if best_po is None:
            ctx.trace.append(
                AgentTraceEvent(
                    agent=self.name,
                    step="best_po_missing",
                    confidence=0.1,
                    details={"best_candidate": best.po_number},
                )
            )
            return

        ctx.matched_po = best_po
        ctx.po_match_confidence = best.overall_score

        step = "matched_po" if best.overall_score >= rules.min_match_confidence else "low_confidence_match"
        ctx.trace.append(
            AgentTraceEvent(
                agent=self.name,
                step=step,
                confidence=best.overall_score,
                details={
                    "matched_po_number": best_po.po_number,
                    "supplier_score": best.supplier_score,
                    "line_match_score": best.line_match_score,
                    "overall_score": best.overall_score,
                    "top_candidates": [c.__dict__ for c in candidates[:3]],
                },
            )
        )
