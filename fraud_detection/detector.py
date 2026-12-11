from __future__ import annotations

from collections.abc import Iterable

from .rules import RULES, default_rules
from .types import DetectionRule, TransactionLike, WindowStore
from .window import SlidingWindow


class RuleBasedDetector:


    def __init__(
        self, size: float = 60, *, ordered: bool = True,
        enabled: Iterable[str] = RULES, max_hops: int = 2,
        rules: Iterable[DetectionRule] | None = None,
        storage: WindowStore | None = None,
    ) -> None:
        self.window = size
        self.ordered = ordered
        self.max_hops = max_hops
        self.enabled = set(enabled)
        registered = tuple(default_rules() if rules is None else rules)
        names = [rule.name for rule in registered]
        if len(names) != len(set(names)):
            raise ValueError("Rule names must be unique")
        unknown = self.enabled.difference(names)
        if unknown:
            raise ValueError(f"Unknown rules: {sorted(unknown)}")
        if any(rule.stage not in ("before", "after") for rule in registered):
            raise ValueError("Rule stage must be 'before' or 'after'")
        self.rules = tuple(rule for rule in registered if rule.name in self.enabled)
        self.storage = SlidingWindow(size) if storage is None else storage

    def _matches(self, event: TransactionLike):
        self.storage.expire(event["t"])
        for rule in self.rules:
            if rule.stage == "before":
                for edges in rule.find(event, self.storage,
                                       ordered=self.ordered, max_hops=self.max_hops):
                    yield rule.name, edges
        self.storage.add(event)
        for rule in self.rules:
            if rule.stage == "after":
                for edges in rule.find(event, self.storage,
                                       ordered=self.ordered, max_hops=self.max_hops):
                    yield rule.name, edges

    def push(self, event: TransactionLike) -> set[int]:
        return {edge["id"] for _, edges in self._matches(event) for edge in edges}

    def push_structures(self, event: TransactionLike) -> dict[str, set[tuple[int, ...]]]:
        matched = {rule: set() for rule in RULES}
        # A custom strategy is also supported, without touching this class.
        for rule, edges in self._matches(event):
            matched.setdefault(rule, set()).add(tuple(sorted(edge["id"] for edge in edges)))
        return matched
