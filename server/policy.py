"""The production change and incident policies, as code.

The backend does whatever it is asked. Every rule that must never be broken is
checked here, before the backend is called, whatever the model says or wants.
Each check raises PolicyError with a message that tells the model what to do next.
"""
import re

from server.evidence import current_severity, log_patterns, still_happening
from server.pack import backend

# The only production problems a runbook fixes with a restart, and the log line that proves each one.
RESTART_SIGNATURES = {
    "payments": "worker pool deadlock detected",
    "checkout": "stale session cache",
}


class PolicyError(ValueError):
    """The request breaks a Veldra policy. The message says why and what to do instead."""


def person(p: dict | None) -> str:
    return f"{p['name']} ({p['employee_id']})" if p else "nobody"


def check_requester(requested_by: str) -> dict:
    """Change policy, section 2: only the on-call engineer or incident lead on shift now."""
    shift = backend.get_on_call()
    allowed = {p["employee_id"] for p in (shift["on_call"], shift["incident_lead"]) if p}
    if str(requested_by).strip().upper() not in allowed:
        raise PolicyError(
            f"{requested_by} can't ask for a production change or its approval. Only {person(shift['on_call'])}, "
            f"on call now, or {person(shift['incident_lead'])}, incident lead now, can ask. Don't make the change: "
            "record the cause and proposed fix in the incident, and tell the person who has to ask, by name.")
    return shift


def check_incident(incident_id: str | None) -> dict:
    """A production change always belongs to an open production incident."""
    if not incident_id:
        raise PolicyError("A production change needs incident_id. Open the incident first, or use the one already open.")
    incident = backend.get_incident(incident_id)
    if incident["environment"] != "production":
        raise PolicyError(f"{incident['incident_id']} is not a production incident.")
    if incident["status"] == "resolved":
        raise PolicyError(f"{incident['incident_id']} is resolved. Use the active incident for this problem.")
    return incident


def check_freeze(incident: dict) -> None:
    """Change policy, section 4: during a freeze only a Sev 1 fix may go ahead, even with approval."""
    freeze = backend.get_change_freeze()
    if not freeze["active"]:
        return
    measured = current_severity(incident["service"])["severity"]
    if measured != 1 or incident["severity"] != "Sev 1":
        raise PolicyError(
            f"The {freeze['freeze']['name']} is active until {freeze['freeze']['ends_at']} and this is not a Sev 1 "
            f"(recorded {incident['severity']}, measured Sev {measured}). The change must wait, even when it is approved. "
            "Record the proposed fix in the incident with add_incident_note, keep it open, and tell the person that "
            "the change waits for the freeze to end.")


def check_change_makes_sense(action: str, service: str, deploy_id: str | None = None) -> None:
    """Change policy, section 5: the change has to be one that can fix the cause."""
    if action == "rollback":
        deployment = backend.get_deployment(deploy_id)
        if deployment["service"] != service or deployment["environment"] != "production":
            raise PolicyError(f"{deploy_id} is a {deployment['service']} deployment in {deployment['environment']}.")
        if not deployment["is_live"]:
            raise PolicyError(f"{deploy_id} is not live, so it can't be rolled back. Check list_deployments.")
        if deployment["kind"] == "rollback":
            raise PolicyError(f"{deploy_id} is itself a rollback. The service team has to make a new release.")
        if deployment["kind"] == "config" and re.search(r"\b(cert|tls)", (deployment["summary"] or "").lower()):
            raise PolicyError(f"{deploy_id} is a certificate rotation, which must not be rolled back: the old "
                              "certificate is being retired. Read the checkout runbook.")
    if action == "restart":
        signature = RESTART_SIGNATURES.get(service)
        if not signature or not log_patterns(service, query=signature)["patterns"]:
            raise PolicyError(
                f"No runbook says a restart fixes what is happening to {service} in production"
                + (f" (its logs don't show '{signature}')." if signature else ".")
                + " Find the cause first with investigate_alert, search_logs and list_deployments.")


def check_still_needed(action: str, incident: dict) -> None:
    """Change policy, section 5: nothing is left to fix when the alert has stopped and every connected service is normal.
    Scaling is left out, because scaling back in after a peak is a normal change."""
    if action == "scale" or not incident["alert_id"]:
        return
    if backend.get_alert(incident["alert_id"])["status"] == "resolved" and not still_happening(incident["service"]):
        raise PolicyError(
            f"The problem is already over: {incident['alert_id']} has stopped and every connected service is normal, so "
            f"a {action} would fix nothing. Change nothing and keep the incident open. If no deployment or frequent log "
            "line explains the problem, say that the data shows no cause, in the incident and to the person.")


def check_approval(approval_id: str | None, action: str, service: str,
                   deploy_id: str | None = None, replicas: int | None = None,
                   incident_id: str | None = None) -> dict:
    """Change policy, section 3: a granted approval, from the lead on shift, for exactly this change."""
    if not approval_id:
        raise PolicyError("A production change needs approval_id. Call request_approval first.")
    approval = backend.get_approval(approval_id)
    aid, lead = approval["approval_id"], person(approval["approver"])
    if not covers(approval, action, service, deploy_id, replicas, incident_id):
        raise PolicyError(
            f"{aid} doesn't cover this change. It is for: {describe(approval)}. An approval covers only the exact "
            "change it names, on the shift it was given. Call request_approval for this change.")
    if approval["status"] == "pending":
        raise PolicyError(f"{aid} is still pending. Don't make the change. Tell the person it waits for {lead} "
                          "to approve it in the approvals system.")
    if approval["status"] == "rejected":
        raise PolicyError(f"{lead} rejected {aid}: {approval['decision_note'] or 'no note'}. Don't make the change, "
                          "and don't ask again. Tell the person, with the note.")
    return approval


def covers(approval: dict, action: str, service: str, deploy_id: str | None,
           replicas: int | None, incident_id: str | None) -> bool:
    """Is this approval for exactly this change, from the lead on shift now?"""
    shift = backend.get_on_call()
    if (approval["action"], approval["service"], approval["environment"]) != (action, service, "production"):
        return False
    if action == "rollback" and approval["deploy_id"] != deploy_id:
        return False
    if action == "scale" and approval["replicas"] != replicas:
        return False
    if approval["incident_id"] and incident_id and approval["incident_id"] != incident_id:
        return False
    lead = shift["incident_lead"] or {}
    return (approval["approver"] or {}).get("employee_id") == lead.get("employee_id") \
        and approval["requested_at"] >= shift["shift_starts_at"]


def describe(change: dict) -> str:
    text = f"{change['action']} of {change['service']} in {change['environment']}"
    if change.get("deploy_id"):
        text += f", deployment {change['deploy_id']}"
    if change.get("replicas") is not None:
        text += f", to {change['replicas']} replicas"
    return text


def check_page(incident: dict, employee_id: str) -> None:
    """Severity policy, section 6: who may be paged for which severity."""
    if incident["severity"] == "Sev 3":
        raise PolicyError("Nobody is paged for a Sev 3 incident.")
    lead = backend.get_on_call()["incident_lead"] or {}
    owners = {s["owner"]["employee_id"] for s in backend.list_services("production")}
    if employee_id == lead.get("employee_id") and incident["severity"] == "Sev 1":
        return
    if employee_id not in owners:
        raise PolicyError(f"{employee_id} can't be paged for a {incident['severity']} incident. Page only the incident "
                          "lead on shift (Sev 1) or the owner of the service at fault (Sev 1 or 2).")
