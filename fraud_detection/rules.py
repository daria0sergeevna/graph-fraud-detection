from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .types import DetectionRule, Match, TransactionLike, WindowReader

AMOUNT_THRESHOLD = 1500
MAX_CHAIN_AMOUNT_RATIO = 1.1
CORE_RULES = ("cycle", "chain", "group")
RULES = (*CORE_RULES, "split", "collect")


@dataclass(frozen=True)
class CycleRule:
    name: str = "cycle"
    stage: str = "before"

    def find(self, transaction: TransactionLike, window: WindowReader, *,
             ordered: bool, max_hops: int) -> Iterable[Match]:
        for endpoint, path in window.paths(
            transaction["dst"], backwards=False, ordered=ordered, max_hops=max_hops
        ):
            if len(path) == 2 and endpoint == transaction["src"]:
                yield path + [transaction]


@dataclass(frozen=True)
class ChainRule:
    name: str = "chain"
    stage: str = "before"

    def find(self, transaction: TransactionLike, window: WindowReader, *,
             ordered: bool, max_hops: int) -> Iterable[Match]:
        for _, path in window.paths(
            transaction["src"], backwards=True, ordered=ordered, max_hops=max_hops
        ):
            if len(path) != 2 or transaction["dst"] in {edge["src"] for edge in path}:
                continue
            chain = path + [transaction]
            amounts = [edge["amount"] for edge in chain]
            if max(amounts) / min(amounts) <= MAX_CHAIN_AMOUNT_RATIO:
                yield chain


@dataclass(frozen=True)
class DenseGroupRule:
    name: str = "group"
    stage: str = "after"

    def find(self, transaction: TransactionLike, window: WindowReader, *,
             ordered: bool, max_hops: int) -> Iterable[Match]:
        for anchor in (transaction["src"], transaction["dst"]):
            members = {anchor} | {
                edge["dst"] for edge in window.outgoing_by_account[anchor].values()
            }
            members.update(
                edge["src"] for edge in window.incoming_by_account[anchor].values()
            )
            if len(members) != 4:
                continue
            internal = [
                edge
                for member in members
                for edge in window.outgoing_by_account[member].values()
                if edge["dst"] in members
            ]
            directions = {(edge["src"], edge["dst"]) for edge in internal}
            if len(directions) >= 6:
                yield internal


@dataclass(frozen=True)
class StarRule:


    name: str
    incoming: bool
    stage: str = "after"

    def find(self, transaction: TransactionLike, window: WindowReader, *,
             ordered: bool, max_hops: int) -> Iterable[Match]:
        adjacency = (window.incoming_by_account if self.incoming
                     else window.outgoing_by_account)
        anchor = transaction["dst"] if self.incoming else transaction["src"]
        counterparty = "src" if self.incoming else "dst"
        small = [
            edge for edge in adjacency[anchor].values()
            if 0 < edge["amount"] < AMOUNT_THRESHOLD
        ]
        distinct_parties = {edge[counterparty] for edge in small}
        if len(distinct_parties) >= 3 and sum(edge["amount"] for edge in small) >= AMOUNT_THRESHOLD:
            yield small


def default_rules() -> tuple[DetectionRule, ...]:

    return (
        CycleRule(), ChainRule(), DenseGroupRule(),
        StarRule(name="split", incoming=False),
        StarRule(name="collect", incoming=True),
    )
