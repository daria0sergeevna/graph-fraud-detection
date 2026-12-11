
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .detector import RuleBasedDetector
from .rules import AMOUNT_THRESHOLD, RULES
from .types import TransactionLike


@dataclass(frozen=True)
class AmountThresholdPredictor:
    minimum: float = AMOUNT_THRESHOLD

    def push(self, event: TransactionLike) -> set[int]:
        return {event["id"]} if event["amount"] >= self.minimum else set()


class PredictorFactory:


    @staticmethod
    def create(mode: str, window: float, enabled=RULES) -> Callable[[TransactionLike], set[int]]:
        if mode == "amount":
            return AmountThresholdPredictor().push
        if mode not in {"temporal", "structural", "individual"}:
            raise ValueError(f"Unknown mode: {mode}")
        return RuleBasedDetector(
            window, ordered=(mode != "structural"), enabled=enabled
        ).push
