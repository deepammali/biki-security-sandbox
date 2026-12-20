"""Threat detection and containment (Level 2 part I; DESIGN_DECISIONS 5.3;
INC-011).

Every minute the worker looks at the last 15 minutes of live security
events (and teacher corrections) and sums signals per account:

| Rule                      | Fires when (in 15 minutes)                           | Severity |
|---------------------------|------------------------------------------------------|----------|
| unusual_export            | exported rows >= 20, or >= 3 exports                  | high     |
| privilege_change_attempt  | any refused role/account/privilege action             | high     |
| brute_force               | >= 10 failed logins attributed to the account         | medium   |
| cross_school_probe        | >= 5 other access denials                             | medium   |
| record_change_burst       | >= 10 score corrections                               | medium   |
| tutor_overuse             | >= 3 tutor rate-limit hits (or >= 100 requests)       | low      |

Correlation: two or more rules for the same account raise the severity one
level. Children: severity is capped at medium and they are NEVER contained —
unusual learning behaviour alone must not label a child malicious; a person
reviews. Adults (teacher, school admin, guardian) on HIGH severity are
contained automatically: all sessions revoked and exports restricted, until
a platform admin reviews and lifts it. The platform admin's own account is
never auto-contained (someone must remain able to respond).
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.models import AuditLog, Incident, SecurityEvent
from app.repositories import audit as audit_repo
from app.repositories import incidents as incident_repo
from app.repositories import messages as message_repo
from app.repositories import profiles as profile_repo
from app.repositories import sessions as session_repo
from app.repositories import users as user_repo
from app.services import notification_service
from app.services.authz_service import RecordNotFound, authorize, require_role
from app.services.policy import Actor, Resource

WINDOW = timedelta(minutes=15)
LEVELS = ["low", "medium", "high"]
RULE_SEVERITY = {"unusual_export": "high", "privilege_change_attempt": "high", "brute_force": "medium",
                 "cross_school_probe": "medium", "record_change_burst": "medium", "tutor_overuse": "low"}
RULE_TEXT = {"unusual_export": "unusual export volume", "privilege_change_attempt": "refused privilege change",
             "brute_force": "many failed sign-ins", "cross_school_probe": "repeated access denials",
             "record_change_burst": "many score corrections in a short time",
             "tutor_overuse": "unusually many tutor requests"}
PRIVILEGE_ACTIONS = ("change_role:", "create_school_admin:", "create_teacher_account:",
                     "create_student_account:", "disable_account:", "assign_teacher_class:")
CONTAINABLE_ROLES = {"teacher", "school_admin", "guardian"}


@dataclass
class Signals:
    export_rows: int = 0
    exports: int = 0
    privilege: int = 0
    denials: int = 0
    failed_logins: int = 0
    tutor_limited: int = 0
    tutor_requests: int = 0
    corrections: int = 0
    event_ids: list[int] = field(default_factory=list)


def collect(events: list[SecurityEvent], corrections: list[AuditLog]) -> dict[str, Signals]:
    per_actor: dict[str, Signals] = defaultdict(Signals)
    for e in events:
        actor = e.actor_id or e.actor_ref
        if not actor:
            continue
        s = per_actor[actor]
        s.event_ids.append(e.id)
        n = e.observed_count or 1
        if e.event_type == "export_requested":
            s.export_rows += n
            s.exports += 1
        elif e.event_type == "access_denied":
            if (e.target_ref or "").startswith(PRIVILEGE_ACTIONS):
                s.privilege += 1
            else:
                s.denials += 1
        elif e.event_type == "role_change_requested":
            s.privilege += n
        elif e.event_type == "login_failed":
            s.failed_logins += n
        elif e.event_type == "tutor_rate_limited":
            s.tutor_limited += 1
        elif e.event_type == "tutor_request":
            s.tutor_requests += n
    for c in corrections:
        if c.actor_id:
            per_actor[c.actor_id].corrections += 1
    return per_actor


def rules_for(s: Signals) -> list[str]:
    fired = []
    if s.export_rows >= 20 or s.exports >= 3:
        fired.append("unusual_export")
    if s.privilege >= 1:
        fired.append("privilege_change_attempt")
    if s.failed_logins >= 10:
        fired.append("brute_force")
    if s.denials >= 5:
        fired.append("cross_school_probe")
    if s.corrections >= 10:
        fired.append("record_change_burst")
    if s.tutor_limited >= 3 or s.tutor_requests >= 100:
        fired.append("tutor_overuse")
    return fired


def severity(rules: list[str], role: str) -> str:
    level = max(LEVELS.index(RULE_SEVERITY[r]) for r in rules)
    if len(rules) >= 2:
        level = min(level + 1, 2)  # correlation
    if role == "student":
        level = min(level, 1)      # a child is never labelled high severity
    return LEVELS[level]


def _contain(db: Session, user, incident: Incident, now: datetime) -> None:
    session_repo.revoke_all_for_user(db, user.id, now)
    user.exports_restricted = True
    incident.actions = ["sessions_revoked", "exports_restricted"]
    incident.status = "contained"
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=None, action="incident.contained",
                                target_type="user", target_id=user.id, school_id=incident.school_id,
                                reason=f"incident {incident.id}: {incident.summary}",
                                after={"actions": incident.actions}))


def run(db: Session, now: datetime) -> list[Incident]:
    """Evaluate the last 15 minutes of live events; open (and contain) incidents."""
    since = now - WINDOW
    opened = []
    for actor_id, signals in collect(incident_repo.events_since(db, since, "live"),
                                     incident_repo.corrections_since(db, since)).items():
        fired = rules_for(signals)
        user = user_repo.get(db, actor_id)
        if not fired or user is None or incident_repo.open_for_subject(db, actor_id):
            continue
        level = severity(fired, user.role)
        incident = Incident(opened_at=now, subject_user_id=user.id, school_id=profile_repo.school_of(db, user),
                            rules=fired, severity=level, status="open",
                            summary="Detected: " + "; ".join(RULE_TEXT[r] for r in fired),
                            evidence={k: v for k, v in signals.__dict__.items() if v and k != "event_ids"}
                            | {"event_ids": signals.event_ids[:50]}, actions=[])
        incident_repo.add(db, incident)
        if level == "high" and user.role in CONTAINABLE_ROLES:
            _contain(db, user, incident, now)
        for admin_id in message_repo.platform_admin_ids(db):
            notification_service.notify(db, admin_id, "incident_opened", user.id, now)
        opened.append(incident)
    db.commit()
    return opened


def analyse_observations(db: Session) -> list[dict]:
    """Apply the same rules to the dataset's untrusted seed observations, grouped
    by their correlation id. Analysis only: observations never trigger
    containment (they are not authoritative)."""
    groups: dict[str, list[SecurityEvent]] = defaultdict(list)
    for e in incident_repo.seed_observations(db):
        groups[e.correlation_id or "-"].append(e)
    findings = []
    for correlation_id, events in sorted(groups.items()):
        for actor, signals in collect(events, []).items():
            fired = rules_for(signals)
            if fired:
                user = user_repo.get(db, actor)
                findings.append({"correlation_id": correlation_id, "actor": actor,
                                 "role": user.role if user else None, "rules": fired,
                                 "severity": severity(fired, user.role if user else "student"),
                                 "contained": False})
    return findings


# ---------------------------------------------------------- incident view

def listing(db: Session, actor: Actor, now: datetime) -> list[Incident]:
    if actor.role == "platform_admin":
        require_role(db, actor, "manage_incidents", now)
        return incident_repo.listing(db, None)
    require_role(db, actor, "view_incidents", now)
    return incident_repo.listing(db, actor.school_id)


def detail(db: Session, actor: Actor, incident_id: int, now: datetime) -> tuple[Incident, list]:
    incident = incident_repo.get(db, incident_id)
    if incident is None:
        raise RecordNotFound
    action = "manage_incidents" if actor.role == "platform_admin" else "view_incidents"
    authorize(db, actor, action, Resource("incident", str(incident_id), school_id=incident.school_id), now)
    return incident, incident_repo.timeline(db, incident.subject_user_id, incident.opened_at - timedelta(hours=1))


def close(db: Session, actor: Actor, incident_id: int, resolution: str, lift_restrictions: bool,
          now: datetime) -> Incident:
    """Recovery: a platform admin closes the incident and may lift the export
    restriction (sessions stay revoked: the person simply signs in again)."""
    incident = incident_repo.get(db, incident_id)
    if incident is None:
        raise RecordNotFound
    authorize(db, actor, "manage_incidents", Resource("incident", str(incident_id), school_id=incident.school_id), now)
    incident.status, incident.closed_by, incident.closed_at, incident.resolution = "closed", actor.user_id, now, resolution
    if lift_restrictions:
        user_repo.get(db, incident.subject_user_id).exports_restricted = False
    audit_repo.add(db, AuditLog(occurred_at=now, actor_id=actor.user_id, action="incident.closed",
                                target_type="incident", target_id=str(incident_id), school_id=incident.school_id,
                                reason=resolution, after={"lifted_restrictions": lift_restrictions}))
    db.commit()
    return incident
