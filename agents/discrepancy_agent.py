from __future__ import annotations

from typing import List, Optional, Tuple

from rapidfuzz import fuzz

from agents.base import BaseAgent
from core.models import (
    AgentTraceEvent,
    DiscrepancySummary,
    LineDiscrepancy,
    PurchaseOrder,
    ReconciliationContext,
    RulesConfig,
)


class DiscrepancyDetectionAgent(BaseAgent):
    name = "discrepancy_detection"

    def run(self, ctx: ReconciliationContext, rules: RulesConfig, po_db: List[PurchaseOrder]) -> None:  # noqa: ARG002
        invoice = ctx.invoice_data
        po = ctx.matched_po
        if invoice is None or po is None:
            ctx.trace.append(
                AgentTraceEvent(
                    agent=self.name,
                    step="missing_invoice_or_po",
                    confidence=0.2,
                    details={"has_invoice": invoice is not None, "has_po": po is not None},
                )
            )
            return

        discrepancies: List[LineDiscrepancy] = []

        for idx, line in enumerate(invoice.lines):
            best_po_index, best_score = self._best_po_item_match(line.description, po)
            if best_po_index is None or best_score < 0.4:
                continue

            po_item = po.items[best_po_index]
            line.matched_po_item_index = best_po_index

            if line.quantity is not None and po_item.quantity:
                dq = line.quantity - po_item.quantity
                dq_pct = (dq / po_item.quantity) * 100 if po_item.quantity else None
                if dq_pct is not None and abs(dq_pct) > rules.quantity_tolerance_pct:
                    discrepancies.append(
                        LineDiscrepancy(
                            field="quantity",
                            invoice_value=line.quantity,
                            po_value=po_item.quantity,
                            diff=dq,
                            diff_pct=dq_pct,
                            severity=self._severity_from_pct(abs(dq_pct), rules),
                            line_index=idx,
                        )
                    )

            if line.unit_price is not None and po_item.unit_price:
                dp = line.unit_price - po_item.unit_price
                dp_pct = (dp / po_item.unit_price) * 100 if po_item.unit_price else None
                if dp_pct is not None and abs(dp_pct) > rules.price_tolerance_pct:
                    discrepancies.append(
                        LineDiscrepancy(
                            field="unit_price",
                            invoice_value=line.unit_price,
                            po_value=po_item.unit_price,
                            diff=dp,
                            diff_pct=dp_pct,
                            severity=self._severity_from_pct(abs(dp_pct), rules),
                            line_index=idx,
                        )
                    )

            if line.line_total is not None:
                po_line_total = po_item.quantity * po_item.unit_price
                dt = line.line_total - po_line_total
                dt_pct = (dt / po_line_total) * 100 if po_line_total else None
                if dt_pct is not None and abs(dt_pct) > rules.total_tolerance_pct:
                    discrepancies.append(
                        LineDiscrepancy(
                            field="line_total",
                            invoice_value=line.line_total,
                            po_value=po_line_total,
                            diff=dt,
                            diff_pct=dt_pct,
                            severity=self._severity_from_pct(abs(dt_pct), rules),
                            line_index=idx,
                        )
                    )

        if invoice.total_amount is not None:
            po_total = po.total_amount
            dt = invoice.total_amount - po_total
            dt_pct = (dt / po_total) * 100 if po_total else None
            if dt_pct is not None and abs(dt_pct) > rules.total_tolerance_pct:
                discrepancies.append(
                    LineDiscrepancy(
                        field="total",
                        invoice_value=invoice.total_amount,
                        po_value=po_total,
                        diff=dt,
                        diff_pct=dt_pct,
                        severity=self._severity_from_pct(abs(dt_pct), rules),
                        line_index=None,
                    )
                )

        ctx.discrepancies = discrepancies
        ctx.discrepancy_summary = self._build_summary(discrepancies, rules)

        matched_lines = {d.line_index for d in discrepancies if d.line_index is not None}
        coverage = len(matched_lines) / max(len(invoice.lines), 1)
        confidence = max(0.3, min(1.0, 0.5 + coverage / 2))

        ctx.trace.append(
            AgentTraceEvent(
                agent=self.name,
                step="computed_discrepancies",
                confidence=confidence,
                details={
                    "num_discrepancies": ctx.discrepancy_summary.num_discrepancies,
                    "max_severity": ctx.discrepancy_summary.max_severity,
                    "price_issues": ctx.discrepancy_summary.price_issues,
                    "quantity_issues": ctx.discrepancy_summary.quantity_issues,
                    "total_issues": ctx.discrepancy_summary.total_issues,
                },
            )
        )

    def _best_po_item_match(self, description: str, po: PurchaseOrder) -> Tuple[Optional[int], float]:
        if not description:
            return None, 0.0
        best_index: Optional[int] = None
        best_score = 0.0
        for idx, item in enumerate(po.items):
            if not item.description:
                continue
            score = fuzz.token_sort_ratio(description, item.description) / 100.0
            if score > best_score:
                best_score = score
                best_index = idx
        return best_index, best_score

    def _severity_from_pct(self, pct: float, rules: RulesConfig) -> str:
        if pct <= max(rules.price_tolerance_pct, rules.quantity_tolerance_pct, rules.total_tolerance_pct):
            return "low"
        if pct <= 5:
            return "medium"
        if pct <= 10:
            return "high"
        return "critical"

    def _build_summary(self, discrepancies: List[LineDiscrepancy], rules: RulesConfig) -> DiscrepancySummary:
        if not discrepancies:
            return DiscrepancySummary(max_severity="none", num_discrepancies=0)

        max_rank = -1
        price_issues = quantity_issues = total_issues = 0
        for d in discrepancies:
            r = rules.rank_severity(d.severity)
            if r > max_rank:
                max_rank = r
            if d.field == "unit_price":
                price_issues += 1
            elif d.field == "quantity":
                quantity_issues += 1
            elif d.field in {"total", "line_total"}:
                total_issues += 1

        max_severity = rules.severity_scale[max_rank] if 0 <= max_rank < len(rules.severity_scale) else "high"
        return DiscrepancySummary(
            max_severity=max_severity,
            num_discrepancies=len(discrepancies),
            price_issues=price_issues,
            quantity_issues=quantity_issues,
            total_issues=total_issues,
        )
