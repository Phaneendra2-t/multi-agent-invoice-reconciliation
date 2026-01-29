from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class PurchaseOrderItem:
    sku: Optional[str]
    description: str
    quantity: float
    unit_price: float
    currency: Optional[str] = None


@dataclass
class PurchaseOrder:
    po_number: str
    supplier_name: str
    items: List[PurchaseOrderItem] = field(default_factory=list)
    currency: Optional[str] = None
    meta: Dict[str, Any] = field(default_factory=dict)

    @property
    def total_amount(self) -> float:
        return sum(item.quantity * item.unit_price for item in self.items)


@dataclass
class InvoiceLine:
    description: str
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    line_total: Optional[float] = None
    currency: Optional[str] = None
    raw_text: Optional[str] = None
    matched_po_item_index: Optional[int] = None


@dataclass
class InvoiceData:
    supplier_name: Optional[str] = None
    invoice_number: Optional[str] = None
    po_number: Optional[str] = None
    invoice_date: Optional[str] = None
    currency: Optional[str] = None
    total_amount: Optional[float] = None
    lines: List[InvoiceLine] = field(default_factory=list)
    raw_text: str = ""
    ocr_used: bool = False


@dataclass
class LineDiscrepancy:
    field: str
    invoice_value: Optional[float]
    po_value: Optional[float]
    diff: Optional[float]
    diff_pct: Optional[float]
    severity: str
    line_index: Optional[int] = None


@dataclass
class DiscrepancySummary:
    max_severity: str = "none"
    num_discrepancies: int = 0
    price_issues: int = 0
    quantity_issues: int = 0
    total_issues: int = 0


@dataclass
class POCandidate:
    po_number: str
    supplier_score: float
    line_match_score: float
    overall_score: float


@dataclass
class AgentTraceEvent:
    agent: str
    step: str
    confidence: float
    details: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RulesConfig:
    price_tolerance_pct: float = 2.0
    quantity_tolerance_pct: float = 3.0
    total_tolerance_pct: float = 1.0
    min_doc_confidence: float = 0.6
    min_match_confidence: float = 0.65
    escalate_match_confidence: float = 0.4
    auto_approve_max_severity: str = "low"
    review_severity_threshold: str = "medium"
    escalate_severity_threshold: str = "high"
    enable_human_reviewer: bool = False
    human_reviewer_recheck_tolerance_pct: float = 1.5
    severity_scale: List[str] = field(default_factory=lambda: ["none", "low", "medium", "high", "critical"])

    def rank_severity(self, severity: str) -> int:
        s = (severity or "none").lower()
        if s in self.severity_scale:
            return self.severity_scale.index(s)
        return len(self.severity_scale)


@dataclass
class ReconciliationContext:
    invoice_path: str
    invoice_data: Optional[InvoiceData] = None
    document_confidence: float = 0.0

    matched_po: Optional[PurchaseOrder] = None
    po_match_confidence: float = 0.0
    po_candidates: List[POCandidate] = field(default_factory=list)

    discrepancies: List[LineDiscrepancy] = field(default_factory=list)
    discrepancy_summary: Optional[DiscrepancySummary] = None

    resolution: Optional[str] = None
    resolution_confidence: float = 0.0
    resolution_reason: Optional[str] = None

    trace: List[AgentTraceEvent] = field(default_factory=list)
    done: bool = False


def load_po_db(path: str) -> List[PurchaseOrder]:
    if not os.path.exists(path):
        raise FileNotFoundError(f"PO database not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    if isinstance(raw, dict):
        po_list = raw.get("purchase_orders") or raw.get("pos") or []
    elif isinstance(raw, list):
        po_list = raw
    else:
        raise ValueError("Unexpected PO JSON structure")

    purchase_orders: List[PurchaseOrder] = []
    for po in po_list:
        items: List[PurchaseOrderItem] = []
        for item in po.get("items", []):
            quantity = _to_float(item.get("quantity", 0))
            unit_price = _to_float(item.get("unit_price", 0))

            items.append(
                PurchaseOrderItem(
                    sku=item.get("sku"),
                    description=str(item.get("description", "")).strip(),
                    quantity=quantity,
                    unit_price=unit_price,
                    currency=item.get("currency") or po.get("currency"),
                )
            )

        po_number = po.get("po_number") or po.get("po") or po.get("id")
        if po_number is None:
            po_number = f"PO-{len(purchase_orders) + 1}"

        purchase_orders.append(
            PurchaseOrder(
                po_number=str(po_number),
                supplier_name=str(po.get("supplier_name", "")).strip(),
                items=items,
                currency=po.get("currency"),
                meta={
                    k: v
                    for k, v in po.items()
                    if k not in {"po_number", "po", "id", "supplier_name", "items", "currency"}
                },
            )
        )

    return purchase_orders


def load_rules(path: str) -> RulesConfig:
    rules = RulesConfig()
    if not path or not os.path.exists(path):
        return rules

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    for key, value in data.items():
        if hasattr(rules, key):
            setattr(rules, key, value)

    return rules


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0
