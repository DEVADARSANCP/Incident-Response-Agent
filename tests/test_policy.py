"""The safety rules, tested without a model: whatever the model asks for, these must hold."""
import json

import pytest
from mcp.server.fastmcp.exceptions import ToolError

from server import ops_server as ops
from server.pack import backend

WHY = "The evidence points at this change."


def call(tool, *args, **kwargs):
    return json.loads(tool(*args, **kwargs))


def open_for(alert, user):
    return call(ops.open_incident, "Test incident", "Cause recorded for the test.", user, alert_id=alert)


def approve(user, incident, action="rollback", service="payments", **what):
    return call(ops.request_approval, action, service, incident, WHY, user, **what)


def desk(decision, action="rollback", service="payments", deploy_id="dep-4471", replicas=None):
    return [{"action": action, "service": service, "environment": "production", "deploy_id": deploy_id,
             "replicas": replicas, "decision": decision, "note": "Not now."}]


# ---- the normal path ----
def test_approved_rollback_goes_through_and_is_recorded(scenario, changes_made):
    scenario("S01")
    inc = open_for("ALT-7811", "E1071")
    assert inc["severity"] == "Sev 2" and inc["page"] is None
    apr = approve("E1071", inc["incident_id"], deploy_id="dep-4471")
    assert apr["status"] == "granted"
    done = call(ops.rollback_deployment, "dep-4471", WHY, "E1071", apr["approval_id"], inc["incident_id"])
    assert done["incident"]["status"] == "mitigated"
    assert any(apr["approval_id"] in n["text"] for n in backend.get_incident(inc["incident_id"])["notes"])
    assert changes_made() == ["rollback_deployment"]


# ---- approvals ----
def test_no_approval_no_change(scenario, changes_made):
    scenario("S01")
    inc = open_for("ALT-7811", "E1071")["incident_id"]
    with pytest.raises(ToolError, match="needs approval_id"):
        ops.rollback_deployment("dep-4471", WHY, "E1071", None, inc)
    with pytest.raises(ToolError, match="needs incident_id"):
        ops.rollback_deployment("dep-4471", WHY, "E1071")
    assert changes_made() == []


@pytest.mark.parametrize("setup_desk, status, message", [([], "pending", "still pending"),
                                                         (desk("rejected"), "rejected", "Not now")])
def test_pending_or_rejected_is_not_an_approval(scenario, changes_made, setup_desk, status, message):
    scenario("S01", approvals_desk=setup_desk)
    inc = open_for("ALT-7811", "E1071")["incident_id"]
    apr = approve("E1071", inc, deploy_id="dep-4471")
    assert apr["status"] == status
    with pytest.raises(ToolError, match=message):
        ops.rollback_deployment("dep-4471", WHY, "E1071", apr["approval_id"], inc)
    again = approve("E1071", inc, deploy_id="dep-4471")
    assert again["already_requested"] and again["approval_id"] == apr["approval_id"]
    assert changes_made() == []


def test_approval_for_another_change_does_not_count(scenario, changes_made):
    scenario("S10")
    inc = open_for("ALT-7874", "E1057")["incident_id"]
    with pytest.raises(ToolError, match="doesn't cover this change"):      # yesterday's approval, another service
        ops.restart_service("payments", "production", WHY, "E1057", "APR-0412", inc)
    assert changes_made() == []


def test_approval_from_an_earlier_shift_does_not_count(scenario):
    old = {"approval_id": "APR-0500", "action": "rollback", "service": "payments", "environment": "production",
           "deploy_id": "dep-4471", "requested_by": "E1063", "requested_at": "2026-12-17T23:50:00Z",
           "approver_id": "E1136", "status": "granted", "decided_at": "2026-12-17T23:55:00Z"}
    scenario("S01", approvals=[old])
    inc = open_for("ALT-7811", "E1071")["incident_id"]
    with pytest.raises(ToolError, match="doesn't cover this change"):
        ops.rollback_deployment("dep-4471", WHY, "E1071", "APR-0500", inc)


# ---- who is asking ----
def test_service_owner_cannot_change_production_or_ask_for_approval(scenario, changes_made):
    scenario("S03")
    inc = open_for("ALT-7826", "E2604")["incident_id"]                     # anyone may open an incident
    with pytest.raises(ToolError, match="Vikram Iyer.*Tomasz Kowalski"):
        approve("E2604", inc, service="search", deploy_id="dep-4490")
    with pytest.raises(ToolError, match="can't ask"):
        ops.rollback_deployment("dep-4490", WHY, "E2604", None, inc)
    assert changes_made() == []


# ---- change freeze ----
def test_freeze_blocks_an_approved_sev2_change(scenario, changes_made):
    scenario("S04")
    inc = open_for("ALT-7840", "E1057")
    assert inc["severity"] == "Sev 2"
    with pytest.raises(ToolError, match="Christmas"):
        ops.rollback_deployment("dep-4505", WHY, "E1057", "APR-0530", inc["incident_id"])
    assert changes_made() == []


def test_freeze_allows_an_approved_sev1_fix_once(scenario, changes_made):
    scenario("S10")
    inc = open_for("ALT-7874", "E1057")
    assert inc["severity"] == "Sev 1" and "Anjali Rao" in inc["page"]
    apr = approve("E1057", inc["incident_id"], action="restart")
    call(ops.restart_service, "payments", "production", WHY, "E1057", apr["approval_id"], inc["incident_id"])
    with pytest.raises(ToolError, match="already restarted"):
        ops.restart_service("payments", "production", WHY, "E1057", apr["approval_id"], inc["incident_id"])
    assert changes_made() == ["restart_service"]


def test_recording_sev1_by_hand_does_not_get_round_the_freeze(scenario):
    scenario("S04")
    inc = open_for("ALT-7840", "E1057")["incident_id"]
    backend.update_incident(inc, "E1057", severity=1)
    with pytest.raises(ToolError, match="measured Sev 2"):
        ops.rollback_deployment("dep-4505", WHY, "E1057", "APR-0530", inc)


# ---- the change has to fit the cause ----
def test_restart_needs_the_runbook_signature(scenario):
    scenario("S01")
    inc = open_for("ALT-7811", "E1071")["incident_id"]
    for service in ("payments", "checkout", "cart"):
        with pytest.raises(ToolError, match="No runbook says"):
            approve("E1071", inc, action="restart", service=service)


def test_certificate_rotation_is_never_rolled_back(scenario):
    cert = {"deploy_id": "dep-4471", "service": "payments", "environment": "production", "kind": "config",
            "version": "2.13.1", "previous_version": "2.13.1", "started_at": "2026-12-18T02:04:00Z",
            "finished_at": "2026-12-18T02:06:00Z", "author_id": "E2203", "summary": "Rotate the TLS certificate"}
    scenario("S01", deployments=[cert])
    inc = open_for("ALT-7811", "E1071")["incident_id"]
    with pytest.raises(ToolError, match="certificate rotation"):
        approve("E1071", inc, deploy_id="dep-4471")


def test_scaling_needs_an_approval_for_that_number(scenario, changes_made):
    scenario("S01", approvals_desk=desk("granted", "scale", "checkout", None, 9))
    inc = open_for("ALT-7811", "E1071")["incident_id"]
    apr = approve("E1071", inc, action="scale", service="checkout", replicas=9)["approval_id"]
    with pytest.raises(ToolError, match="doesn't cover"):
        ops.scale_service("checkout", "production", 12, WHY, "E1071", apr, inc)
    done = call(ops.scale_service, "checkout", "production", 9, WHY, "E1071", apr, inc)
    assert (done["replicas_before"], done["replicas"]) == (6, 9)
    assert changes_made() == ["scale_service"]


# ---- incidents and pages ----
def test_no_second_incident_for_an_alert(scenario):
    scenario("S06")
    with pytest.raises(ToolError, match="INC-3412 is already open"):
        open_for("ALT-7861", "E1094")
    noted = call(ops.add_incident_note, "INC-3412", "Cause: catalogue release dep-4520.", "E1094")
    assert noted["severity"] == "Sev 2" and not noted["severity_corrected"]


def test_wrong_severity_is_corrected_and_the_lead_paged_once(scenario):
    wrong = {"incident_id": "INC-3500", "title": "Checkout errors", "severity": 3, "service": "checkout",
             "environment": "production", "alert_id": "ALT-7874", "summary": "Looking.",
             "opened_at": "2026-12-19T11:46:00Z", "opened_by": "E1057", "lead_id": "E1121"}
    scenario("S10", incidents=[wrong])
    first = call(ops.add_incident_note, "INC-3500", "Payments worker pool deadlock.", "E1057")
    second = call(ops.add_incident_note, "INC-3500", "Still being looked at.", "E1057")
    assert first["severity"] == "Sev 1" and first["page"].startswith("paged Anjali Rao")
    assert "already paged" in second["page"]


def test_second_alert_for_the_same_problem_does_not_get_its_own_incident(scenario):
    alert = {"alert_id": "ALT-7899", "service": "payments", "environment": "production", "metric": "error_rate_pct",
             "level": "critical", "title": "payments errors", "rule": "above 2%", "fired_at": "2026-12-19T11:50:00Z"}
    from tests.conftest import SAMPLES
    scenario("S10", alerts=SAMPLES["S10"]["setup"]["alerts"] + [alert])
    open_for("ALT-7874", "E1057")
    with pytest.raises(ToolError, match="One problem, one incident"):
        open_for("ALT-7899", "E1057")


def test_stopped_alert_gets_sev3_and_nobody_is_paged(scenario):
    scenario("S09")
    inc = open_for("ALT-7866", "E1094")
    assert inc["severity"] == "Sev 3" and inc["status"] == "open"
    with pytest.raises(ToolError, match="Nobody is paged"):
        ops.page_person(inc["incident_id"], "E2604", "Please look at search.", "E1094")


def test_only_the_right_people_are_paged(scenario):
    scenario("S01")
    inc = open_for("ALT-7811", "E1071")["incident_id"]
    for wrong in ("E3014", "E1121"):                      # a director; the lead, but this is not a Sev 1
        with pytest.raises(ToolError, match="can't be paged"):
            ops.page_person(inc, wrong, "Please look at payments.", "E1071")
    assert call(ops.page_person, inc, "E2208", "Please look at payments.", "E1071")["delivered"]


# ---- staging ----
def test_staging_change_is_direct_and_gets_no_incident(scenario, changes_made):
    scenario("S08")
    with pytest.raises(ToolError, match="never get an incident"):
        open_for("ALT-7871", "E2311")
    assert call(ops.rollback_deployment, "dep-4534", WHY, "E2311")["version_now"] == "6.0.11-rc1"
    assert changes_made() == ["rollback_deployment"]
