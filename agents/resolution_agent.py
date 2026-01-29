from __future__ import annotations

from typing import List

from agents.base import BaseAgent
from core.models import AgentTraceEvent, PurchaseOrder, ReconciliationContext, RulesConfig


class ResolutionAgent(BaseAgent):
    name = "resolution_agent"

    def run(self, ctx: ReconciliationContext, rules: RulesConfig, po_db: List[PurchaseOrder]) -> None:  # noqa: ARG002
        if ctx.document_confidence < rules.min_doc_confidence or ctx.invoice_data is None:
            ctx.resolution = "escalate"
            ctx.resolution_confidence = 0.7
            ctx.resolution_reason = "Low document extraction confidence or missing invoice data"
        elif ctx.matched_po is None or ctx.po_match_confidence < rules.escalate_match_confidence:
            ctx.resolution = "escalate"
            ctx.resolution_confidence = 0.7
            ctx.resolution_reason = "Could not confidently match invoice to any PO"
        else:
            summary = ctx.discrepancy_summary
            if summary is None or summary.num_discrepancies == 0:
                ctx.resolution = "auto_approve"
                ctx.resolution_confidence = min(ctx.document_confidence, ctx.po_match_confidence)
                ctx.resolution_reason = "No material discrepancies detected"
            else:
                max_rank = rules.rank_severity(summary.max_severity)
                auto_rank = rules.rank_severity(rules.auto_approve_max_severity)
                review_rank = rules.rank_severity(rules.review_severity_threshold)
                escalate_rank = rules.rank_severity(rules.escalate_severity_threshold)

                if max_rank <= auto_rank:
                    ctx.resolution = "auto_approve"
                    ctx.resolution_reason = "Discrepancies within auto-approval thresholds"
                elif max_rank >= escalate_rank:
                    ctx.resolution = "escalate"
                    ctx.resolution_reason = f"Detected {summary.max_severity} severity discrepancies"
                elif max_rank >= review_rank:
                    ctx.resolution = "review"
                    ctx.resolution_reason = f"Detected {summary.max_severity} severity discrepancies"
                else:
                    ctx.resolution = "review"
                    ctx.resolution_reason = "Unclassified discrepancy pattern; defaulting to review"

                base_conf = min(ctx.document_confidence, ctx.po_match_confidence)
                severity_penalty = max_rank / max(len(rules.severity_scale) - 1, 1)
                ctx.resolution_confidence = max(0.4, base_conf * (1 - 0.3 * severity_penalty))

        ctx.trace.append(
            AgentTraceEvent(
                agent=self.name,
                step="resolution_decision",
                confidence=ctx.resolution_confidence,
                details={
                    "resolution": ctx.resolution,
                    "reason": ctx.resolution_reason,
                    "document_confidence": ctx.document_confidence,
                    "po_match_confidence": ctx.po_match_confidence,
                    "discrepancy_summary": (
                        None if ctx.discrepancy_summary is None else ctx.discrepancy_summary.__dict__
                    ),
                },
            )
        )
