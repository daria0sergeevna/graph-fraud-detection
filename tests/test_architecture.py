
import unittest
from dataclasses import dataclass

from fraud_detection.detector import RuleBasedDetector
from fraud_detection.factory import PredictorFactory
from fraud_detection.neo4j_queries import QUERIES, build_detection_query
from fraud_detection.rules import RULES, default_rules
from fraud_detection.window import SlidingWindow
from neo4j_stream_detector import Neo4jStreamDetector
from unified_experiment import UnifiedDetector


def event(i, source, target, time, amount=600, label=0):
    return dict(
        id=i, src=source, dst=target,
        t=time, amount=amount, label=label
    )


class RuleStrategyTests(unittest.TestCase):
    def test_strategy_registry_has_five_rules(self):
        rules = default_rules()
        self.assertEqual(tuple(rule.name for rule in rules), RULES)
        self.assertEqual(
            [rule.stage for rule in rules],
            ["before", "before", "after", "after", "after"]
        )

    def test_window_boundary_inclusive(self):
        window = SlidingWindow(60)
        window.add(event(1, 0, 1, 0))
        window.expire(60)
        self.assertEqual(len(window.active_transfers), 1)
        window.expire(61)
        self.assertEqual(len(window.active_transfers), 0)

    def test_original_class_facade(self):
        old_interface = UnifiedDetector(60)
        new_interface = RuleBasedDetector(60)
        sequence = [
            event(1, 0, 1, 0),
            event(2, 1, 2, 3),
            event(3, 2, 0, 6)
        ]
        for transfer in sequence:
            self.assertEqual(
                old_interface.push(transfer),
                new_interface.push(transfer)
            )

    def test_custom_rule_without_editing_detection_engine(self):
        @dataclass(frozen=True)
        class LargeTransfer:
            name: str = "large"
            stage: str = "after"

            def find(self, transaction, window, *, ordered, max_hops):
                if transaction["amount"] > 1000:
                    yield [transaction]

        detector = RuleBasedDetector(
            60, enabled=("large",), rules=(LargeTransfer(),)
        )
        self.assertEqual(
            detector.push(event(1, 0, 1, 0, 1500)), {1}
        )
        self.assertEqual(
            detector.push(event(2, 0, 2, 3, 500)), set()
        )

    def test_inject_storage(self):
        custom_window = SlidingWindow(60)
        detector = RuleBasedDetector(
            60, enabled=(), storage=custom_window
        )
        self.assertEqual(detector.push(event(1, 0, 1, 0)), set())
        self.assertEqual(len(custom_window.active_transfers), 1)

    def test_prediction_factory(self):
        self.assertEqual(
            PredictorFactory.create("amount", 60)(
                event(1, 0, 1, 0, 2000)
            ),
            {1}
        )
        self.assertEqual(
            PredictorFactory.create(
                "individual", 60, enabled=("cycle",)
            )(event(2, 0, 1, 0)),
            set()
        )
        with self.assertRaises(ValueError):
            PredictorFactory.create("unknown", 60)

    def test_labels_do_not_affect_rule_results(self):
        a, b = RuleBasedDetector(60), RuleBasedDetector(60)
        sequence = [
            event(1, 0, 1, 0),
            event(2, 1, 2, 3),
            event(3, 2, 0, 6)
        ]
        for transfer in sequence:
            self.assertEqual(
                a.push(transfer),
                b.push(dict(transfer, label=1))
            )


class _Response:
    def consume(self):
        pass


class _Session:
    def __init__(self):
        self.queries = []
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def run(self, query, *_args, **_kwargs):
        self.queries.append(query)
        return _Response()

    def execute_write(self, callback, params):
        class Transaction:
            def run(self, *_args, **_kwargs):
                return []
        return callback(Transaction(), params)

    def close(self):
        self.closed = True


class _Driver:
    def __init__(self):
        self.sessions = []
        self.closed = False

    def verify_connectivity(self):
        pass

    def session(self, **_kwargs):
        session = _Session()
        self.sessions.append(session)
        return session

    def close(self):
        self.closed = True


class Neo4jAdapterTests(unittest.TestCase):
    def test_cypher_builder_rules(self):
        query = build_detection_query(RULES)
        for rule in RULES:
            self.assertIn(f"'{rule}' AS rule", query)
            self.assertIn("RETURN ", QUERIES[rule])
        with self.assertRaises(ValueError):
            build_detection_query(["other"])

    def test_neo4j_driver_is_injectable_and_closed(self):
        driver = _Driver()
        with Neo4jStreamDetector(
            connection_factory=lambda: (driver, "neo4j")
        ) as detector:
            self.assertEqual(
                detector.push(event(1, 0, 1, 0)),
                {key: set() for key in RULES}
            )
            self.assertEqual(detector.seq, 1)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                detector.push(event(1, 0, 1, 0))

        self.assertTrue(driver.closed)
        self.assertTrue(driver.sessions[-1].closed)


if __name__ == "__main__":
    unittest.main()
