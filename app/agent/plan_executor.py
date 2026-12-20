"""Writes an approved plan to PostgreSQL in ONE transaction, then queues embeddings."""
import logging
import uuid
from datetime import date

from sqlalchemy import delete, select

from app.agent import plan_logic as L
from app.auth.models import Roles, Users
from app.epics.models import Epics, Tasks, UserStories
from app.projects.models import Project_members, Projects
from app.sprints.models import SprintItems, Sprints
from app.workers.tasks import queue_embedding_delete, queue_embeddings_many

log = logging.getLogger(__name__)


def execute_plan(db, plan: dict, requester_id, approver_id=None) -> dict:
    """Create everything. `requester_id` authored the request; the project owner is the approver
    (a PM/Admin) when one approved, otherwise the requester themself. Returns created ids.
    Rolls back and re-raises on any failure."""
    requester_id = uuid.UUID(str(requester_id))
    owner_id = uuid.UUID(str(approver_id)) if approver_id else requester_id
    try:
        created = {"project_created": False, "project_id": None, "epics": [], "stories": [], "tasks": [], "sprints": []}
        if plan.get("project"):
            p = plan["project"]
            if db.scalar(select(Projects.id).where(Projects.name == p["name"])):
                raise L.PlanError([f'a project named "{p["name"]}" already exists'])
            project = Projects(name=p["name"], description=p["description"], goal=p["goal"], status=p["status"],
                               start_date=date.fromisoformat(p["start_date"]), end_date=date.fromisoformat(p["end_date"]),
                               owner_id=owner_id)
            db.add(project)
            db.flush()
            db.add(Project_members(project_id=project.id, user_id=owner_id, project_role="Project Manager"))
            if requester_id != owner_id:
                role = db.scalar(select(Roles.name).join(Users, Users.role_id == Roles.id).where(Users.id == requester_id))
                db.add(Project_members(project_id=project.id, user_id=requester_id, project_role=role or "Member"))
            project_id = project.id
            created["project_created"] = True
        else:
            project_id = uuid.UUID(plan["project_id"])
            if not db.scalar(select(Projects.id).where(Projects.id == project_id)):
                raise L.PlanError(["the target project no longer exists"])
            # titles may have been taken since the draft was made
            existing_epics = db.scalars(select(Epics.title).where(Epics.project_id == project_id)).all()
            existing_tasks = db.scalars(select(Tasks.title).where(Tasks.project_id == project_id)).all()
            existing_sprints = db.scalars(select(Sprints.name).where(Sprints.project_id == project_id)).all()
            plan["warnings"] = plan.get("warnings", []) + L.dedupe_titles(plan, existing_epics, existing_tasks, existing_sprints)
        created["project_id"] = str(project_id)

        story_rows, task_rows = {}, {}
        for ei, e in enumerate(plan["epics"]):
            epic = Epics(project_id=project_id, title=e["title"], description=e["description"], status=e["status"],
                         priority=e["priority"], created_by=requester_id)
            db.add(epic)
            db.flush()
            created["epics"].append(str(epic.id))
            for si, s in enumerate(e["stories"]):
                story = UserStories(epic_id=epic.id, title=s["title"], description=s["description"],
                                    acceptance_criteria=s["acceptance_criteria"], priority=s["priority"],
                                    story_points=s["story_points"], status=s["status"], created_by=requester_id)
                db.add(story)
                db.flush()
                created["stories"].append(str(story.id))
                story_rows[(ei, si)] = story
                task_rows[(ei, si)] = []

        due_by_story = {}
        for sp in plan["sprints"]:
            for ei, si in sp["stories"]:
                due_by_story[(ei, si)] = date.fromisoformat(sp["end_date"])
        backlog_due = date.fromisoformat(plan.get("backlog_due") or plan["sprints"][-1]["end_date"])

        for (ei, si), story in story_rows.items():
            for t in plan["epics"][ei]["stories"][si]["tasks"]:
                task = Tasks(user_story_id=story.id, project_id=project_id, title=t["title"], description=t["description"],
                             priority=t["priority"], status="todo", assigned_to=None, created_by=requester_id,
                             estimated_hours=t["estimated_hours"], actual_hours=0,
                             due_date=due_by_story.get((ei, si), backlog_due))
                db.add(task)
                db.flush()
                created["tasks"].append(str(task.id))
                task_rows[(ei, si)].append(task)

        for sp in plan["sprints"]:
            sprint = Sprints(project_id=project_id, name=sp["name"], goal=sp["goal"], status=sp["status"],
                             start_date=date.fromisoformat(sp["start_date"]), end_date=date.fromisoformat(sp["end_date"]),
                             created_by=requester_id)
            db.add(sprint)
            db.flush()
            created["sprints"].append(str(sprint.id))
            for key in map(tuple, sp["stories"]):
                for task in task_rows[key]:
                    db.add(SprintItems(sprint_id=sprint.id, task_id=task.id))
        db.commit()
    except Exception:
        db.rollback()
        raise

    items = ([("project", created["project_id"])] if created["project_created"] else [])
    items += [("epic", i) for i in created["epics"]] + [("story", i) for i in created["stories"]]
    items += [("task", i) for i in created["tasks"]] + [("sprint", i) for i in created["sprints"]]
    queue_embeddings_many(items)
    return created


def undo_created(db, created: dict) -> None:
    """Delete exactly what a plan created (new project => the whole project)."""
    try:
        if created.get("project_created"):
            db.execute(delete(Projects).where(Projects.id == uuid.UUID(created["project_id"])))
        else:
            for sid in created.get("sprints", []):
                db.execute(delete(Sprints).where(Sprints.id == uuid.UUID(sid)))
            for eid in created.get("epics", []):
                db.execute(delete(Epics).where(Epics.id == uuid.UUID(eid)))
        db.commit()
    except Exception:
        db.rollback()
        raise
    if created.get("project_created"):
        queue_embedding_delete("project", created["project_id"])
    else:
        for sid in created.get("sprints", []):
            queue_embedding_delete("sprint", sid)
        for eid in created.get("epics", []):
            queue_embedding_delete("epic", eid)
