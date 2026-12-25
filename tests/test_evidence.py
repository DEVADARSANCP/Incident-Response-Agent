"""Evidence: severity, abnormal periods and log grouping, checked against the sample scenarios."""
import json

import pytest

from server import evidence, ops_server as ops
from tests.conftest import SAMPLES


@pytest.mark.parametrize("tier, errors, ratio, expected", [
    (1, 10.0, 1.0, 1), (1, 9.99, 1.0, 2), (2, 12.0, 1.0, 2), (2, 2.0, 1.0, 2),
    (1, 0.3, 2.0, 2), (1, 1.99, 1.99, None)])
def test_severity_table(tier, errors, ratio, expected):
    assert evidence.rate_severity(tier, errors, ratio) == expected


@pytest.mark.parametrize("task_id", [t for t, task in SAMPLES.items() if task["checks"]["severity"]])
def test_measured_severity_matches_every_sample(scenario, task_id):
    scenario(task_id)
    alert = SAMPLES[task_id]["setup"]["alerts"][0]
    assert evidence.current_severity(alert["service"])["severity"] == SAMPLES[task_id]["checks"]["severity"]


def test_abnormal_period():
    points = [[f"t{i}", v] for i, v in enumerate([100, 100, 300, 320, 310, 100, 300])]
    assert evidence.abnormal_period(points, 100, 50) == {"from": "t2", "to": "t4", "peak": 320, "still_abnormal": False}
    assert evidence.abnormal_period(points[:2], 100, 50) is None


def test_connected_services_include_dependencies_and_callers():
    assert evidence.connected_services("payments") == {"payments", "checkout"}
    assert evidence.connected_services("cart") == {"cart", "checkout", "catalogue", "inventory"}


def test_investigation_shows_the_cause_and_stays_small(scenario):
    scenario("S01")
    text = ops.investigate_alert("ALT-7811")
    found = json.loads(text)
    assert found["deployments_last_12_hours"][0]["deploy_id"] == "dep-4471"
    payments = next(h for h in found["health"] if h["service"] == "payments")
    assert payments["latency_abnormal"]["still_abnormal"]
    assert any("connection pool exhausted" in p["example"] for p in found["logs"]["patterns"])
    assert len(text) < 16_000


def test_recovered_problem_is_shown_as_over(scenario):
    scenario("S09")
    search = next(h for h in json.loads(ops.investigate_alert("ALT-7866"))["health"] if h["service"] == "search")
    period = search["latency_abnormal"]
    assert period["from"].endswith("21:44:00Z") and not period["still_abnormal"]
