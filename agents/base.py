from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from core.models import PurchaseOrder, ReconciliationContext, RulesConfig


class BaseAgent(ABC):
    name: str = "base_agent"

    @abstractmethod
    def run(self, ctx: ReconciliationContext, rules: RulesConfig, po_db: List[PurchaseOrder]) -> None:
        raise NotImplementedError
