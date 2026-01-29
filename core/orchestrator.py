from __future__ import annotations

import os
import time
from typing import List, Optional

from agents.discrepancy_agent import DiscrepancyDetectionAgent
from agents.document_intelligence import DocumentIntelligenceAgent
from agents.human_reviewer import HumanReviewerAgent
from agents.matching_agent import MatchingAgent
from agents.resolution_agent import ResolutionAgent
from core.models import AgentTraceEvent, PurchaseOrder, ReconciliationContext, RulesConfig


class Orchestrator:
    """State-driven orchestrator coordinating multiple agents.

    This is not a fixed linear pipeline; each agent is invoked based on context
    state (what is missing, confidence thresholds, and feedback loops).
    """

    def __init__(self, rules: RulesConfig, po_db: List[PurchaseOrder]):
        self.rules = rules
        self.po_db = po_db
        self.doc_agent = DocumentIntelligenceAgent()
        self.match_agent = MatchingAgent()
        self.discrepancy_agent = DiscrepancyDetectionAgent()
        self.resolution_agent = ResolutionAgent()
        self.human_reviewer_agent = HumanReviewerAgent()

    def reconcile_invoice(self, invoice_path: str) -> ReconciliationContext:
        ctx = ReconciliationContext(invoice_path=invoice_path)
        ctx.trace.append(
            AgentTraceEvent(
                agent="orchestrator",
                step="start",
                confidence=1.0,
                details={"invoice_path": invoice_path},
            )
        )

        max_iterations = 8
        for _ in range(max_iterations):
            if ctx.done:
                break

            if ctx.invoice_data is None:
                self.doc_agent.run(ctx, self.rules, self.po_db)
                continue

            if ctx.matched_po is None:
                self.match_agent.run(ctx, self.rules, self.po_db)
                continue

            if ctx.discrepancy_summary is None:
                self.discrepancy_agent.run(ctx, self.rules, self.po_db)
                continue

            # Optional feedback loop: human reviewer may adjust OCR errors
            if self.rules.enable_human_reviewer and not ctx.done:
                if self.human_reviewer_agent.should_review(ctx, self.rules):
                    self.human_reviewer_agent.run(ctx, self.rules, self.po_db)
                    # After review, re-check discrepancies
                    self.discrepancy_agent.run(ctx, self.rules, self.po_db)

            if ctx.resolution is None:
                self.resolution_agent.run(ctx, self.rules, self.po_db)
                ctx.done = True
                continue

            ctx.done = True

        if not ctx.done and ctx.resolution is None:
            ctx.trace.append(
                AgentTraceEvent(
                    agent="orchestrator",
                    step="forced_stop",
                    confidence=0.3,
                    details={"reason": "max_iterations_reached"},
                )
            )

        return ctx

    def reconcile_directory(self, invoices_dir: str, limit: Optional[int] = None) -> List[ReconciliationContext]:
        supported_ext = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"}
        files: List[str] = []
        for name in os.listdir(invoices_dir):
            ext = os.path.splitext(name)[1].lower()
            if ext in supported_ext:
                files.append(os.path.join(invoices_dir, name))

        files.sort()
        if limit is not None:
            files = files[:limit]

        results: List[ReconciliationContext] = []
        start = time.time()
        for path in files:
            results.append(self.reconcile_invoice(path))
        elapsed = time.time() - start

        for ctx in results:
            ctx.trace.append(
                AgentTraceEvent(
                    agent="orchestrator",
                    step="batch_stats",
                    confidence=1.0,
                    details={"batch_size": len(results), "elapsed_seconds": round(elapsed, 3)},
                )
            )

        return results
