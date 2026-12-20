"""Business rules around AI plans: who may plan, approvals, notifications, undo."""
import copy
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import select

from app.agent import plan_logic as L
from app.agent.models import AiPlans
from app.agent.plan_executor import execute_plan, undo_created
from app.agent.plan_schemas import PlanRequest
from app.agent.planner import draft_plan
from app.auth.models import Users
from app.notifications.services import notify
from app.projects.models import Project_members, Projects

log = logging.getLogger(__name__)
PRIVILEGED_ROLES = (1, 3)   # 1 = Project Manager, 3 = Admin


class PlanForbidden(Exception):
    pass


def is_privileged(user: dict) -> bool:
    return user.get("role_id") in PRIVILEGED_ROLES


def _uid(user: dict) -> uuid.UUID:
    return uuid.UUID(str(user["id"]))


def _is_member(db, user_id, project_id) -> bool:
    return bool(db.scalar(select(Project_members.id).where(
        Project_members.user_id == user_id, Project_members.project_id == project_id,
        Project_members.is_active.is_(True))) or db.scalar(select(Projects.id).where(
            Projects.id == project_id, Projects.owner_id == user_id)))


def can_manage_project(db, user: dict, project_id) -> bool:
    """PM must belong to the project; Admins may manage any project."""
    if user.get("role_id") == 3:
        return True
    return user.get("role_id") == 1 and _is_member(db, _uid(user), project_id)


def find_approvers(db, requester_id, project_id=None) -> list:
    """Admins + Project Managers (for an existing project: its PMs only), excluding the requester."""
    q = select(Users).where(Users.is_active.is_(True), Users.is_deleted.is_(False), Users.id != requester_id)
    users = db.scalars(q.where(Users.role_id.in_(PRIVILEGED_ROLES))).all()
    if project_id:
        users = [u for u in users if u.role_id == 3 or _is_member(db, u.id, project_id)]
    return users


def user_name(db, uid) -> str:
    return db.scalar(select(Users.user_name).where(Users.id == uid)) or "someone"


# ------------------------------------------------------------------ request a plan
def request_plan(db, user: dict, req: PlanRequest) -> dict:
    """Draft a plan. PM/Admin: create it right away. Anyone else: park it for approval."""
    uid = _uid(user)
    target = req.existing_project_id
    if target:
        if is_privileged(user):
            if not can_manage_project(db, user, uuid.UUID(target)):
                raise PlanForbidden("You can only plan work in projects you belong to.")
        elif not _is_member(db, uid, uuid.UUID(target)):
            raise PlanForbidden("You can only request plans for projects you belong to.")
    elif req.project_name and db.scalar(select(Projects.id).where(Projects.name == req.project_name.strip())):
        raise L.PlanError([f'a project named "{req.project_name}" already exists - choose another name'])

    direct = is_privileged(user)
    approvers = [] if direct else find_approvers(db, uid, target)
    if not direct and not approvers:
        raise PlanForbidden("There is no Project Manager or Admin available to approve plans right now.")

    plan = draft_plan(db, req)
    title = (plan["project"]["name"] if plan.get("project") else
             db.scalar(select(Projects.name).where(Projects.id == uuid.UUID(plan["project_id"])))) or "Project plan"
    row = AiPlans(requested_by=uid, project_id=uuid.UUID(target) if target else None, title=f"Plan: {title}"[:225],
                  requires_approval=not direct, status="pending_approval",
                  request_payload=req.model_dump(), plan_payload=plan)
    db.add(row)
    db.commit()
    db.refresh(row)

    if direct:
        row = _execute(db, row, uid, approver_id=None)
        return {"plan": row, "approvers": 0}

    s = L.summarize_plan(plan)
    notify(db, [a.id for a in approvers], "plan_approval_request",
           f"Approval needed: {title}",
           f'{user_name(db, uid)} asked April to plan "{title}": {s["epics"]} epics, {s["stories"]} stories, '
           f'{s["tasks"]} tasks, {s["sprints"]} sprints.', {"plan_id": str(row.id)})
    return {"plan": row, "approvers": len(approvers)}


def _execute(db, row: AiPlans, requester_id, approver_id):
    plan = copy.deepcopy(row.plan_payload)
    try:
        created = execute_plan(db, plan, requester_id, approver_id)
        row = db.get(AiPlans, row.id)
        row.status, row.created_ids, row.error = "created", created, None
        row.project_id = uuid.UUID(created["project_id"])
        row.plan_payload = plan   # execute_plan may have renamed clashing titles
    except Exception as exc:
        log.exception("plan execution failed")
        db.rollback()
        row = db.get(AiPlans, row.id)
        row.status, row.error = "failed", str(exc)[:500]
    db.commit()
    db.refresh(row)
    return row


# ------------------------------------------------------------------ approvals
def _locked_plan(db, plan_id) -> AiPlans:
    row = db.scalar(select(AiPlans).where(AiPlans.id == plan_id).with_for_update())
    if not row:
        raise LookupError("Plan not found")
    return row


def _check_decider(db, user: dict, row: AiPlans):
    try:
        _check_decider_rules(db, user, row)
    except PlanForbidden:
        db.rollback()   # release the row lock taken by _locked_plan
        raise


def _check_decider_rules(db, user: dict, row: AiPlans):
    if not is_privileged(user):
        raise PlanForbidden("Only a Project Manager or Admin can decide on plans.")
    if str(row.requested_by) == str(user["id"]):
        raise PlanForbidden("You cannot approve your own request.")
    if row.project_id and row.plan_payload.get("project_id") and not can_manage_project(db, user, row.project_id):
        raise PlanForbidden("You are not a manager of this project.")


def approve_plan(db, user: dict, plan_id) -> AiPlans:
    row = _locked_plan(db, plan_id)
    _check_decider(db, user, row)
    if row.status != "pending_approval":
        db.rollback()
        raise ValueError(f"This plan is already {row.status.replace('_', ' ')}.")
    # claim the plan before executing so a concurrent double-approve is refused
    row.status, row.decided_by, row.decided_at = "creating", _uid(user), datetime.now(timezone.utc)
    db.commit()
    row = _execute(db, row, row.requested_by, approver_id=_uid(user))
    if row.status == "created":
        notify(db, [row.requested_by], "plan_approved", f"Plan approved: {row.title}",
               f"{user['user_name']} approved your plan and it has been created.", {"plan_id": str(row.id)})
    else:
        notify(db, [_uid(user)], "plan_failed", f"Plan failed: {row.title}", row.error or "Unknown error", {"plan_id": str(row.id)})
    _resolve_siblings(db, row)
    return row


def reject_plan(db, user: dict, plan_id, note: str = "") -> AiPlans:
    row = _locked_plan(db, plan_id)
    _check_decider(db, user, row)
    if row.status != "pending_approval":
        db.rollback()
        raise ValueError(f"This plan is already {row.status.replace('_', ' ')}.")
    row.status, row.decided_by, row.decided_at = "rejected", _uid(user), datetime.now(timezone.utc)
    row.decision_note = (note or "").strip()[:500] or None
    db.commit()
    notify(db, [row.requested_by], "plan_rejected", f"Plan rejected: {row.title}",
           f"{user['user_name']} rejected your plan." + (f" Reason: {row.decision_note}" if row.decision_note else ""),
           {"plan_id": str(row.id)})
    _resolve_siblings(db, row)
    return row


def _resolve_siblings(db, row: AiPlans):
    """Approval requests sent to other approvers are no longer actionable: mark them read."""
    from app.notifications.models import Notifications
    for n in db.scalars(select(Notifications).where(Notifications.type == "plan_approval_request",
                                                     Notifications.is_read.is_(False))).all():
        if (n.data or {}).get("plan_id") == str(row.id):
            n.is_read = True
    db.commit()


def undo_plan(db, user: dict, plan_id) -> AiPlans:
    row = _locked_plan(db, plan_id)
    if not is_privileged(user):
        db.rollback()
        raise PlanForbidden("Only a Project Manager or Admin can undo a plan.")
    if row.status != "created" or not row.created_ids:
        db.rollback()
        raise ValueError("Only a created plan can be undone.")
    if str(user["id"]) not in (str(row.requested_by), str(row.decided_by)) and user.get("role_id") != 3:
        db.rollback()
        raise PlanForbidden("Only the person who made or approved the plan (or an Admin) can undo it.")
    undo_created(db, row.created_ids)
    row = db.get(AiPlans, plan_id)
    row.status = "undone"
    db.commit()
    db.refresh(row)
    return row


def get_plan_for(db, user: dict, plan_id) -> AiPlans:
    row = db.get(AiPlans, plan_id)
    if not row:
        raise LookupError("Plan not found")
    if str(row.requested_by) != str(user["id"]) and not is_privileged(user):
        raise PlanForbidden("You cannot view this plan.")
    return row


def plan_view(db, row: AiPlans, user: dict | None = None) -> dict:
    s = L.summarize_plan(row.plan_payload)
    return {"id": row.id, "title": row.title, "status": row.status, "requires_approval": row.requires_approval,
            "requested_by": user_name(db, row.requested_by), "project_id": row.project_id,
            "decision_note": row.decision_note, "error": row.error, "created_at": row.created_at,
            "summary": s,
            "can_decide": bool(user and row.status == "pending_approval" and is_privileged(user)
                               and str(row.requested_by) != str(user["id"])),
            "can_undo": bool(user and row.status == "created" and is_privileged(user))}
