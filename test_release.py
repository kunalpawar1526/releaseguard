import unittest
import contextlib
import io
from unittest.mock import Mock
from app import evaluate, handler, metrics
from release import rollout
from probes import cases, check
from demo import simulate
from dashboard import page


def probe(version, event):
    with contextlib.redirect_stdout(io.StringIO()):
        return handler(event, None)


class Policy(unittest.TestCase):
    def test_contract(self):
        check(lambda e: probe("1", e))

    def test_invalid_types(self):
        for value in [True, "2", -1, float("nan"), float("inf"), 120001]:
            with self.assertRaises(ValueError):
                metrics([dict(status=200, ms=value)] * 20)

    def test_invalid_status(self):
        for value in [False, None, 600, 99, 200.5]:
            with self.assertRaises(ValueError):
                metrics([dict(status=value, ms=1)] * 20)

    def test_size(self):
        for size in [0, 19, 5001]:
            with self.assertRaises(ValueError):
                metrics([dict(ms=1, status=200)] * size)

    def test_nearest_rank(self):
        samples = [dict(ms=i, status=404) for i in range(20, 0, -1)]
        self.assertEqual(metrics(samples)["p95_ms"], 19)
        self.assertEqual(metrics(samples)["errors"], 0)

    def test_absolute_limit(self):
        samples = [dict(ms=501, status=200)] * 20
        self.assertEqual(evaluate(dict(baseline=samples, candidate=samples))["reasons"],
                         ["p95 exceeds 500 ms"])

    def test_dashboard(self):
        for name, _, expected in cases():
            if expected != "INVALID":
                self.assertIn(f"<em>{expected}</em>", page(name))


class Deployment(unittest.TestCase):
    alias = dict(FunctionVersion="1", RevisionId="a")

    def test_promote(self):
        self.assertEqual(simulate(False)[-1]["primary"], "2")

    def test_revert(self):
        self.assertEqual(simulate(True)[-1]["primary"], "1")

    def test_existing_split(self):
        update = Mock()
        with self.assertRaises(RuntimeError):
            rollout(dict(self.alias, RoutingConfig={"AdditionalVersionWeights":{"3":.1}}),
                    "2", probe, update)
        update.assert_not_called()

    def test_failed_preflight(self):
        update = Mock()
        with self.assertRaises(RuntimeError):
            rollout(self.alias, "2", lambda *_: {}, update)
        update.assert_not_called()

    def test_after_promotion(self):
        update = Mock(side_effect=["b", "c", "d"])
        def failing(v, e):
            if update.call_count == 2:
                raise TimeoutError()
            return probe(v, e)
        with self.assertRaises(TimeoutError):
            rollout(self.alias, "2", failing, update, lambda _: None)
        update.assert_called_with("1", "c", {})

    def test_concurrent_write(self):
        update = Mock(side_effect=RuntimeError("revision conflict"))
        with self.assertRaisesRegex(RuntimeError, "revision conflict"):
            rollout(self.alias, "2", probe, update, lambda _: None)
        self.assertEqual(update.call_count, 1)
