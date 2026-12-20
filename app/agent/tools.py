"""Tools April (Gemini) can call. They are built per request so they are bound to
the requesting user's DB session and project access."""
from datetime import date

from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select

from app.agent import plan_logic, plan_service
from app.agent.plan_schemas import PlanRequest, StoryInput
from app.auth.models import Users
from app.epics.models import Epics, Tasks, UserStories
from app.projects.models import Projects
from app.rag.retriever import accessible_project_ids, retrieve
from app.sprints.models import SprintItems, Sprints


def build_tools(db, user: dict, sources: list, focus_project_id: str | None = None, plan_events: list | None = None):
    """Returns (tools, allowed_ids). `sources` is filled with retrieved chunks so the
    API can show citations."""
    user_id = user["id"]
    plan_events = plan_events if plan_events is not None else []
    allowed = accessible_project_ids(db, user_id)
    if focus_project_id not in allowed:
        focus_project_id = None  # never trust a client-sent project the user can't access

    def _denied(project_id: str):
        return project_id not in allowed

    def search_knowledge(query: str, project_id: str = "", entity_type: str = "") -> dict:
        """Semantic search over the user's project knowledge: project descriptions/goals, epics,
        user stories (with acceptance criteria), tasks and sprints. Use for descriptive questions.

        Args:
            query: What to look for, in natural language.
            project_id: Optional project id to restrict the search (from list_my_projects). Leave empty to
                search the user's focused project (or all projects when none is focused).
            entity_type: Optional one of: project, epic, story, task, sprint.
        """
        hits = retrieve(query, allowed, project_id or focus_project_id, entity_type or None, k=6)
        names = {str(p.id): p.name for p in db.scalars(select(Projects).where(Projects.id.in_(allowed))).all()}
        for h in hits:
            h["project"] = names.get(h["project_id"])
            sources.append({"type": h["entity_type"], "name": h["name"], "project": h["project"]})
        return {"results": [{k: h[k] for k in ("entity_type", "name", "project", "text")} for h in hits]
                or "no relevant information found"}

    def list_my_projects() -> dict:
        """List every project the user is a member of, with id, status and dates."""
        projects = db.scalars(select(Projects).where(Projects.id.in_(allowed))).all()
        return {"projects": [{"id": str(p.id), "name": p.name, "status": p.status,
                              "start_date": str(p.start_date), "end_date": str(p.end_date)} for p in projects]}

    def get_project_summary(project_id: str) -> dict:
        """Live progress numbers for one project: tasks by status, epics, stories, sprints, members.

        Args:
            project_id: The project id from list_my_projects.
        """
        if _denied(project_id):
            return {"error": "project not found or you are not a member"}
        p = db.scalar(select(Projects).where(Projects.id == project_id))
        by_status = dict(db.execute(select(Tasks.status, func.count(Tasks.id))
                                    .where(Tasks.project_id == project_id).group_by(Tasks.status)).all())
        epics = db.scalar(select(func.count(Epics.id)).where(Epics.project_id == project_id)) or 0
        stories = db.scalar(select(func.count(UserStories.id)).join(Epics, Epics.id == UserStories.epic_id)
                            .where(Epics.project_id == project_id)) or 0
        sprints = db.scalar(select(func.count(Sprints.id)).where(Sprints.project_id == project_id)) or 0
        owner = db.scalar(select(Users.user_name).where(Users.id == p.owner_id))
        return {"name": p.name, "status": p.status, "goal": p.goal, "owner": owner,
                "start_date": str(p.start_date), "end_date": str(p.end_date),
                "tasks_by_status": by_status, "total_tasks": sum(by_status.values()),
                "epics": epics, "user_stories": stories, "sprints": sprints}

    def list_sprints(project_id: str) -> dict:
        """List the sprints of a project with status, dates, goal and task progress.

        Args:
            project_id: The project id from list_my_projects.
        """
        if _denied(project_id):
            return {"error": "project not found or you are not a member"}
        out = []
        for s in db.scalars(select(Sprints).where(Sprints.project_id == project_id)
                            .order_by(Sprints.start_date)).all():
            counts = dict(db.execute(select(Tasks.status, func.count(Tasks.id))
                                     .join(SprintItems, SprintItems.task_id == Tasks.id)
                                     .where(SprintItems.sprint_id == s.id).group_by(Tasks.status)).all())
            out.append({"id": str(s.id), "name": s.name, "status": s.status, "goal": s.goal,
                        "start_date": str(s.start_date), "end_date": str(s.end_date),
                        "tasks_by_status": counts, "total_tasks": sum(counts.values())})
        return {"sprints": out or "no sprints in this project"}

    def get_sprint_details(sprint_id: str) -> dict:
        """Every task inside one sprint with status, priority, assignee and due date.

        Args:
            sprint_id: The sprint id from list_sprints.
        """
        s = db.scalar(select(Sprints).where(Sprints.id == sprint_id))
        if not s or _denied(str(s.project_id)):
            return {"error": "sprint not found or you are not a member of its project"}
        rows = db.execute(select(Tasks, Users.user_name)
                          .join(SprintItems, SprintItems.task_id == Tasks.id)
                          .outerjoin(Users, Users.id == Tasks.assigned_to)
                          .where(SprintItems.sprint_id == s.id)).all()
        return {"sprint": s.name, "status": s.status, "goal": s.goal,
                "start_date": str(s.start_date), "end_date": str(s.end_date),
                "tasks": [{"title": t.title, "status": t.status, "priority": t.priority,
                           "assigned_to": who or "unassigned", "due_date": str(t.due_date),
                           "estimated_hours": float(t.estimated_hours)} for t, who in rows]}

    def plan_project_work(user_confirmed: bool = False, existing_project: str = "", project_name: str = "",
                          description: str = "", goal: str = "", status: str = "", start_date: str = "",
                          end_date: str = "", sprint_length_weeks: int = 0, team_size: int = 0,
                          velocity_points: int = 0, stories: list[str] = [], notes: str = "") -> dict:  # noqa: B006
        """Plan project work: drafts epics, user stories, tasks and sprints and creates them. Use when the
        user asks to plan/prepare/create a project, sprints, tasks or a backlog. Call it with whatever
        you have so far; it reports what is still missing. Only pass user_confirmed=true AFTER you showed the
        user a summary of the inputs and they said yes.

        Args:
            user_confirmed: True only once the user explicitly agreed to go ahead.
            existing_project: Name of an existing project to ADD the plan to. Leave empty for a new project.
            project_name: New project name (at least 7 characters).
            description: New project description (at least 20 characters).
            goal: Project goal (at least 20 characters).
            status: Project status: planning, active, inactive. Defaults to planning.
            start_date: Start date as YYYY-MM-DD.
            end_date: End date as YYYY-MM-DD.
            sprint_length_weeks: Sprint length in weeks (1-4). Defaults to 2.
            team_size: Number of people on the team, if known.
            velocity_points: Story points the team can finish per sprint, if known.
            stories: User stories the user already has, each formatted "title || description || acceptance criteria"
                (description/criteria optional). Leave empty if the user has none; the AI will draft them.
            notes: Any extra requirements or constraints.
        """
        # --- resolve target project -------------------------------------------------
        target_id = None
        if existing_project.strip():
            q = existing_project.strip().lower()
            rows = db.execute(select(Projects.id, Projects.name).where(Projects.id.in_(allowed))).all()
            hits = [r for r in rows if str(r[0]) == q or r[1].lower() == q] or [r for r in rows if q in r[1].lower()]
            if not hits:
                return {"status": "error", "message": f'No project named "{existing_project}" among the user\'s projects.'}
            if len(hits) > 1:
                return {"status": "error", "message": "More than one project matches: " + ", ".join(h[1] for h in hits)}
            target_id = str(hits[0][0])

        def _date(label, value):
            try:
                return date.fromisoformat(value.strip()) if value.strip() else None
            except ValueError:
                return f"{label} must be a real date formatted YYYY-MM-DD"

        sd, ed = _date("start_date", start_date), _date("end_date", end_date)
        bad = [d for d in (sd, ed) if isinstance(d, str)]
        if bad:
            return {"status": "missing_info", "missing": bad}
        parsed = []
        for line in stories:
            parts = [p.strip() for p in line.split("||")]
            if parts and parts[0]:
                parsed.append(StoryInput(title=parts[0], description=parts[1] if len(parts) > 1 else "",
                                         acceptance_criteria=parts[2] if len(parts) > 2 else ""))

        # --- required information -----------------------------------------------------
        missing = []
        if target_id:
            if not (parsed or notes.strip() or goal.strip()):
                missing.append("what to plan: the user stories, or a short description of the new work")
        else:
            if len(project_name.strip()) < 7:
                missing.append("project_name (at least 7 characters)")
            if len(description.strip()) < 20:
                missing.append("description (at least 20 characters)")
            if len(goal.strip()) < 20:
                missing.append("goal (at least 20 characters)")
            if not sd:
                missing.append("start_date")
            if not ed:
                missing.append("end_date")
            if sd and ed and ed <= sd:
                missing.append("end_date must be after start_date")
        if missing:
            return {"status": "missing_info", "missing": missing,
                    "instruction": "Ask the user for these items only. User stories are optional."}

        direct = plan_service.is_privileged(user)
        if not user_confirmed:
            return {"status": "needs_confirmation",
                    "will_plan": {"project": project_name or existing_project, "adds_to_existing_project": bool(target_id),
                                  "dates": f"{sd or 'project start'} to {ed or 'project end'}",
                                  "sprint_length_weeks": sprint_length_weeks or 2,
                                  "user_stories_provided": len(parsed),
                                  "ai_will_draft_stories": not parsed},
                    "what_happens_next": ("The plan will be created immediately." if direct else
                                          "The plan will be sent to a Project Manager/Admin for approval first."),
                    "instruction": "Summarise this for the user and ask if they want you to proceed."}

        req = PlanRequest(existing_project_id=target_id, project_name=project_name, description=description, goal=goal,
                          status=status or "planning", start_date=sd.isoformat() if sd else "",
                          end_date=ed.isoformat() if ed else "", sprint_length_weeks=sprint_length_weeks or 2,
                          team_size=team_size, velocity_points=velocity_points, stories=parsed, notes=notes)
        try:
            result = plan_service.request_plan(db, user, req)
        except plan_service.PlanForbidden as exc:
            return {"status": "not_allowed", "message": str(exc)}
        except plan_logic.PlanError as exc:
            return {"status": "error", "message": "Could not build a valid plan: " + "; ".join(exc.errors)}
        except Exception:
            db.rollback()
            return {"status": "error", "message": "Something went wrong while planning. Nothing was created."}
        row = result["plan"]
        view = plan_service.plan_view(db, row, user)
        plan_events.append(jsonable_encoder(view))
        s = view["summary"]
        brief = {"epics": s["epics"], "user_stories": s["stories"], "tasks": s["tasks"], "sprints": s["sprints"],
                 "total_story_points": s["total_story_points"], "warnings": s["warnings"][:5],
                 "sprint_schedule": [f'{x["name"]}: {x["start_date"]} to {x["end_date"]} ({x["stories"]} stories)'
                                     for x in s["sprints_overview"]]}
        if row.status == "created":
            return {"status": "created", **brief}
        if row.status == "pending_approval":
            return {"status": "submitted_for_approval", "approvers_notified": result["approvers"], **brief}
        return {"status": "error", "message": row.error or "plan creation failed; nothing was created"}

    return [search_knowledge, list_my_projects, get_project_summary, list_sprints,
            get_sprint_details, plan_project_work], allowed
