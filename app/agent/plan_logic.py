"""Deterministic plan logic: normalisation, sprint allocation, validation, de-duplication.

The LLM decomposes work; everything numeric (dates, capacity, sprint filling) is done here.
A plan is a plain JSON-serialisable dict:
{
  "project": {name, description, goal, status, start_date, end_date} | None,
  "project_id": str | None, "sprint_length_weeks": int,
  "epics":   [{title, description, priority, status, stories: [{title, description, acceptance_criteria,
               priority, story_points, status, tasks: [{title, description, priority, estimated_hours}]}]}],
  "sprints": [{name, goal, start_date, end_date, status, stories: [[epic_idx, story_idx], ...]}],
  "backlog": [[epic_idx, story_idx], ...],
  "warnings": [str]
}
"""
import math
from datetime import date, timedelta

LIMITS = {"epics": 8, "stories": 30, "tasks": 150, "sprints": 12}
EPIC_PRIORITY = {"high": "High", "moderate": "Medium", "low": "Low"}
_PRIORITY_RANK = {"high": 0, "moderate": 1, "low": 2}


class PlanError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _text(value, min_len: int, fallback: str, max_len: int | None = None) -> str:
    s = (value or "").strip()
    if len(s) < min_len:
        s = f"{fallback}. {s}".strip(" .") if s else fallback
        if len(s) < min_len:
            s = (s + " - details to be refined").strip()
    return s[:max_len] if max_len else s


def norm_priority(value) -> str:
    v = (value or "").strip().lower()
    if v in ("high", "critical", "urgent", "highest", "p0", "p1"):
        return "high"
    if v in ("low", "minor", "lowest", "trivial", "p3"):
        return "low"
    return "moderate"


def norm_story(story: dict) -> dict:
    title = _text(story.get("title"), 3, "Untitled story", 225)
    tasks = []
    for t in (story.get("tasks") or []):
        ttl = _text(t.get("title"), 3, "Task", 225)
        try:
            hours = float(t.get("estimated_hours") or 2)
        except (TypeError, ValueError):
            hours = 2.0
        tasks.append({"title": ttl, "description": _text(t.get("description"), 8, ttl),
                      "priority": norm_priority(t.get("priority")),
                      "estimated_hours": round(min(max(hours, 0.5), 40.0), 1)})
    try:
        points = int(story.get("story_points") or 3)
    except (TypeError, ValueError):
        points = 3
    return {"title": title, "description": _text(story.get("description"), 8, title),
            "acceptance_criteria": _text(story.get("acceptance_criteria"), 8, f"{title} works as described"),
            "priority": norm_priority(story.get("priority")), "story_points": min(max(points, 1), 5),
            "status": "planning", "tasks": tasks}


def norm_epics(raw_epics: list[dict]) -> list[dict]:
    out = []
    for e in raw_epics:
        title = _text(e.get("title"), 4, "General work", 225)
        out.append({"title": title, "description": _text(e.get("description"), 8, title),
                    "priority": EPIC_PRIORITY[norm_priority(e.get("priority"))], "status": "Not Started",
                    "stories": [norm_story(s) for s in (e.get("stories") or [])]})
    return out


def ensure_user_stories_present(epics: list[dict], wanted: list[dict]) -> None:
    """Stories the user supplied must never be silently dropped by the LLM."""
    have = {s["title"].strip().lower() for e in epics for s in e["stories"]}
    missing = [w for w in wanted if w["title"].strip().lower() not in have]
    if not missing:
        return
    story_list = [norm_story({"title": m["title"], "description": m.get("description"),
                              "acceptance_criteria": m.get("acceptance_criteria"), "story_points": 3,
                              "tasks": [{"title": f"Implement: {m['title']}"[:225], "description": m.get("description") or m["title"],
                                         "priority": "moderate", "estimated_hours": 6},
                                        {"title": f"Test: {m['title']}"[:225], "description": f"Verify {m['title']}", "priority": "moderate", "estimated_hours": 2}]})
                  for m in missing]
    epics.append({"title": "Additional stories", "description": "Stories provided by the requester",
                  "priority": "Medium", "status": "Not Started", "stories": story_list})


# ------------------------------------------------------------------ sprint allocation
def build_sprints(epics: list[dict], start: date, end: date, length_weeks: int, velocity: int,
                  first_index: int, has_active_sprint: bool, today: date | None = None):
    """Return (sprints, backlog, warnings). Stories are filled into sprints by priority."""
    today = today or date.today()
    warnings: list[str] = []
    length = max(1, min(length_weeks or 2, 4)) * 7
    total_days = (end - start).days + 1
    n = max(1, min(total_days // length, LIMITS["sprints"]))
    if total_days < length:
        warnings.append("The date range is shorter than one sprint; everything was put in a single sprint.")
        length = max(total_days, 2)

    order = sorted(((ei, si) for ei, e in enumerate(epics) for si in range(len(e["stories"]))),
                   key=lambda p: (_PRIORITY_RANK[epics[p[0]]["stories"][p[1]]["priority"]], p))
    points = lambda p: epics[p[0]]["stories"][p[1]]["story_points"]  # noqa: E731
    total = sum(points(p) for p in order)
    cap = velocity if velocity > 0 else max(1, math.ceil(total / n))

    buckets: list[list[tuple]] = [[] for _ in range(n)]
    loads = [0] * n
    backlog: list[tuple] = []
    cur = 0
    for p in order:
        while cur < n and loads[cur] + points(p) > cap and loads[cur] > 0:
            cur += 1
        if cur < n:
            buckets[cur].append(p)
            loads[cur] += points(p)
        elif velocity > 0:
            backlog.append(p)           # real capacity exceeded: keep for later
        else:
            buckets[-1].append(p)       # even spread: nothing may be left out
            loads[-1] += points(p)
    if backlog:
        warnings.append(f"{len(backlog)} stories exceed the team's capacity of {velocity} points per sprint "
                        f"and were left in the backlog.")

    sprints = []
    for i, bucket in enumerate(buckets):
        s_start = start + timedelta(days=i * length)
        s_end = min(s_start + timedelta(days=length - 1), end)
        if s_end <= s_start:
            s_end = s_start + timedelta(days=1)
        if not bucket and not (i == 0):
            continue
        titles = [epics[ei]["stories"][si]["title"] for ei, si in bucket]
        goal = ("Deliver: " + "; ".join(titles[:3]) + (f" (+{len(titles) - 3} more)" if len(titles) > 3 else "")) if titles else "Planning and preparation"
        active = (not has_active_sprint) and not any(sp["status"] == "active" for sp in sprints) and s_start <= today <= s_end
        sprints.append({"name": f"Sprint {first_index + len(sprints)}", "goal": goal[:500], "start_date": s_start.isoformat(),
                        "end_date": s_end.isoformat(), "status": "active" if active else "planned",
                        "stories": [list(p) for p in bucket]})
    return sprints, [list(p) for p in backlog], warnings


# ------------------------------------------------------------------ validation / dedupe
def validate_plan(plan: dict) -> None:
    errors = []
    epics = plan.get("epics") or []
    stories = [s for e in epics for s in e["stories"]]
    tasks = [t for s in stories for t in s["tasks"]]
    if not epics:
        errors.append("the plan has no epics")
    if epics and not stories:
        errors.append("the plan has no user stories")
    if stories and not tasks:
        errors.append("the plan has no tasks")
    for e in epics:
        for s in e["stories"]:
            if not s["tasks"]:
                errors.append(f'story "{s["title"]}" has no tasks')
    if len(epics) > LIMITS["epics"]:
        errors.append(f"too many epics ({len(epics)} > {LIMITS['epics']})")
    if len(stories) > LIMITS["stories"]:
        errors.append(f"too many user stories ({len(stories)} > {LIMITS['stories']})")
    if len(tasks) > LIMITS["tasks"]:
        errors.append(f"too many tasks ({len(tasks)} > {LIMITS['tasks']})")
    proj = plan.get("project")
    if proj:
        if len(proj["name"]) < 7:
            errors.append("project name must be at least 7 characters")
        if len(proj["description"]) < 20 or len(proj["goal"]) < 20:
            errors.append("project description and goal must be at least 20 characters")
        if date.fromisoformat(proj["end_date"]) <= date.fromisoformat(proj["start_date"]):
            errors.append("project end date must be after the start date")
    for sp in plan.get("sprints", []):
        if date.fromisoformat(sp["end_date"]) <= date.fromisoformat(sp["start_date"]):
            errors.append(f'sprint "{sp["name"]}" ends before it starts')
    if errors:
        raise PlanError(errors)


def _unique(title: str, taken: set, limit: int = 225) -> str:
    base, n, cand = title, 2, title
    while cand.lower() in taken:
        suffix = f" ({n})"
        cand = base[: limit - len(suffix)] + suffix
        n += 1
    taken.add(cand.lower())
    return cand


def dedupe_titles(plan: dict, existing_epics=(), existing_tasks=(), existing_sprints=()) -> list[str]:
    """Make titles unique inside the project (epics, tasks, sprints) / epic (stories),
    renaming clashes with ' (2)'. Returns a list of human-readable notes."""
    notes = []
    epics_taken = {t.lower() for t in existing_epics}
    tasks_taken = {t.lower() for t in existing_tasks}
    sprints_taken = {t.lower() for t in existing_sprints}
    for e in plan["epics"]:
        new = _unique(e["title"], epics_taken)
        if new != e["title"]:
            notes.append(f'Epic "{e["title"]}" renamed to "{new}" (name already used in this project).')
            e["title"] = new
        stories_taken: set = set()
        for s in e["stories"]:
            s["title"] = _unique(s["title"], stories_taken)
            for t in s["tasks"]:
                new = _unique(t["title"], tasks_taken)
                if new != t["title"]:
                    notes.append(f'Task "{t["title"]}" renamed to "{new}" (name already used in this project).')
                    t["title"] = new
    for sp in plan["sprints"]:
        new = _unique(sp["name"], sprints_taken)
        if new != sp["name"]:
            notes.append(f'Sprint "{sp["name"]}" renamed to "{new}".')
            sp["name"] = new
    return notes


def summarize_plan(plan: dict) -> dict:
    epics = plan["epics"]
    stories = [s for e in epics for s in e["stories"]]
    tasks = [t for s in stories for t in s["tasks"]]
    sprint_of = {}
    for sp in plan["sprints"]:
        for ei, si in sp["stories"]:
            sprint_of[(ei, si)] = sp["name"]
    return {
        "epics": len(epics), "stories": len(stories), "tasks": len(tasks), "sprints": len(plan["sprints"]),
        "total_story_points": sum(s["story_points"] for s in stories),
        "total_estimated_hours": round(sum(t["estimated_hours"] for t in tasks), 1),
        "project": plan.get("project"),
        "outline": [{"epic": e["title"], "stories": [
            {"title": s["title"], "points": s["story_points"], "tasks": len(s["tasks"]),
             "sprint": sprint_of.get((ei, si), "Backlog")} for si, s in enumerate(e["stories"])]}
            for ei, e in enumerate(epics)],
        "sprints_overview": [{"name": sp["name"], "start_date": sp["start_date"], "end_date": sp["end_date"],
                              "status": sp["status"], "stories": len(sp["stories"]),
                              "points": sum(epics[ei]["stories"][si]["story_points"] for ei, si in sp["stories"])}
                             for sp in plan["sprints"]],
        "warnings": plan.get("warnings", []),
    }
