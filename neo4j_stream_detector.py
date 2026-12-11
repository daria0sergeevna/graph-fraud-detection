
from __future__ import annotations

import math
import uuid
from collections.abc import Callable

from check_neo4j import connect
from fraud_detection.neo4j_queries import QUERIES, RULES, build_detection_query


class Neo4jStreamDetector:
    def __init__(
        self, window: float = 60, ordered: bool = True,
        enabled=RULES, *, connection_factory: Callable = connect,
    ) -> None:
        if window <= 0 or not math.isfinite(window):
            raise ValueError("Window must be finite and positive")
        if not set(enabled) <= set(RULES):
            raise ValueError("Unknown rule")
        self.window, self.ordered, self.enabled = window, ordered, tuple(enabled)
        self.query = build_detection_query(self.enabled)
        self.run_id = uuid.uuid4().hex
        self.last_t = float("-inf")
        self.seen: set[int] = set()
        self.seq = 0
        self.driver, self.database = connection_factory()
        try:
            self.driver.verify_connectivity()
            with self.driver.session(database=self.database) as session:
                session.run(
                    "CREATE CONSTRAINT stream_account_key IF NOT EXISTS "
                    "FOR (a:StreamAccount) REQUIRE a.key IS UNIQUE"
                ).consume()
                session.run(
                    "CREATE INDEX stream_transfer_time IF NOT EXISTS "
                    "FOR ()-[r:STREAM_TRANSFER]-() ON (r.run,r.t)"
                ).consume()
            self.session = self.driver.session(database=self.database)
        except Exception:
            self.driver.close()
            raise

    def push(self, event):
        if event["id"] in self.seen:
            raise ValueError("Duplicate event id")
        if not math.isfinite(event["t"]) or event["t"] < self.last_t:
            raise ValueError("Events must arrive in nondecreasing event time")
        if not math.isfinite(event["amount"]) or event["amount"] <= 0:
            raise ValueError("Amount must be positive and finite")
        if event["src"] == event["dst"]:
            raise ValueError("Self transfers are outside this model")

        params = dict(
            run=self.run_id, id=event["id"], t=event["t"],
            amount=float(event["amount"]),
            src=f"{self.run_id}:{event['src']}",
            dst=f"{self.run_id}:{event['dst']}",
            src_id=event["src"], dst_id=event["dst"], seq=self.seq,
            cutoff=event["t"] - self.window, ordered=self.ordered,
        )
        matched = self.session.execute_write(self._process, params)
        self.last_t = event["t"]
        self.seen.add(event["id"])
        self.seq += 1
        return matched

    def _process(self, transaction, params):
        matches = {rule: set() for rule in self.enabled}
        for record in transaction.run(self.query, params):
            if record["rule"] in matches:
                matches[record["rule"]].update(record["ids"])
        return matches

    def close(self) -> None:
        self.session.close()
        self.driver.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()
