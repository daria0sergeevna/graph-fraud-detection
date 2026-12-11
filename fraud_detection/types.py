
from __future__ import annotations

from typing import Iterable, Mapping, Protocol, TypedDict


class Transaction(TypedDict):
    id: int
    src: int
    dst: int
    t: float
    amount: float


# Actual experiment records also contain label/scenario; rules never inspect them.
TransactionLike = Mapping[str, object]
Match = list[TransactionLike]


class WindowReader(Protocol):
    outgoing_by_account: Mapping[object, Mapping[object, TransactionLike]]
    incoming_by_account: Mapping[object, Mapping[object, TransactionLike]]

    def paths(
        self, start: object, *, backwards: bool, ordered: bool, max_hops: int
    ) -> list[tuple[object, Match]]: ...


class WindowStore(WindowReader, Protocol):
    def expire(self, now: float) -> None: ...
    def add(self, transaction: TransactionLike) -> None: ...


class DetectionRule(Protocol):


    name: str
    stage: str  # 'before' for paths, 'after' for indexed motifs.

    def find(
        self, transaction: TransactionLike, window: WindowReader, *,
        ordered: bool, max_hops: int,
    ) -> Iterable[Match]: ...
