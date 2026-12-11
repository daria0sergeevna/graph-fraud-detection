
from __future__ import annotations

from collections import defaultdict, deque

from .types import Match, TransactionLike


class SlidingWindow:


    def __init__(self, size: float):
        if size <= 0:
            raise ValueError("Window size must be positive")
        self.size = size
        self.active_transfers: deque[TransactionLike] = deque()
        self.outgoing_by_account = defaultdict(dict)
        self.incoming_by_account = defaultdict(dict)

    def expire(self, now: float) -> None:
        lower_bound = now - self.size
        while self.active_transfers and self.active_transfers[0]["t"] < lower_bound:
            event = self.active_transfers.popleft()
            del self.outgoing_by_account[event["src"]][event["id"]]
            del self.incoming_by_account[event["dst"]][event["id"]]

    def add(self, transaction: TransactionLike) -> None:
        self.active_transfers.append(transaction)
        self.outgoing_by_account[transaction["src"]][transaction["id"]] = transaction
        self.incoming_by_account[transaction["dst"]][transaction["id"]] = transaction

    def paths(
        self, start: object, *, backwards: bool = False,
        ordered: bool = True, max_hops: int = 2,
    ) -> list[tuple[object, Match]]:

        results: list[tuple[object, Match]] = []
        adjacency = self.incoming_by_account if backwards else self.outgoing_by_account
        next_field = "src" if backwards else "dst"

        def visit(account: object, path: Match, visited: set[object]) -> None:
            if len(path) >= max_hops:
                return
            for edge in adjacency.get(account, {}).values():
                destination = edge[next_field]
                if destination in visited:
                    continue
                if path and ordered:
                    last_time = path[-1]["t"]
                    if backwards and edge["t"] > last_time:
                        continue
                    if not backwards and edge["t"] < last_time:
                        continue
                new_path = path + [edge]
                results.append((destination, new_path))
                visit(destination, new_path, visited | {destination})

        visit(start, [], {start})
        return results
