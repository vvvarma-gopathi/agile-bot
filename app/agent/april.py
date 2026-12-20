import logging

from google.genai import types
from sqlalchemy import select

from app.agent.prompts import build_system_prompt
from app.agent.tools import build_tools
from app.core.config import settings
from app.core.llm import get_gemini_client
from app.projects.models import Projects

log = logging.getLogger(__name__)
_client = None
MAX_HISTORY = 12


def _gemini():
    global _client
    if _client is None:
        _client = get_gemini_client()
    return _client


def ask_april(db, user: dict, message: str, history: list[dict], project_id: str | None = None) -> dict:
    sources: list[dict] = []
    plan_events: list[dict] = []
    tools, allowed = build_tools(db, user, sources, project_id, plan_events)
    project_name = None
    if project_id and project_id in allowed:
        project_name = db.scalar(select(Projects.name).where(Projects.id == project_id))
        message = f'[Context: current project id is {project_id}]\n{message}'

    contents = [types.Content(role="user" if m["role"] == "user" else "model",
                              parts=[types.Part(text=m["content"])])
                for m in history[-MAX_HISTORY:]]
    contents.append(types.Content(role="user", parts=[types.Part(text=message)]))

    config = types.GenerateContentConfig(
        system_instruction=build_system_prompt(user.get("user_name", "there"), project_name, user.get("role_id")),
        tools=tools,
        temperature=0.3,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=8),
    )
    try:
        resp = _gemini().models.generate_content(model=settings.GeminiModel, contents=contents, config=config)
        reply = (resp.text or "").strip() or "I couldn't put an answer together. Could you rephrase that?"
    except Exception:
        log.exception("April failed")
        reply = "Sorry, I'm having trouble reaching my brain right now. Please try again in a moment."

    seen, unique = set(), []
    for s in sources:
        key = (s["type"], s["name"])
        if key not in seen:
            seen.add(key)
            unique.append(s)
    return {"reply": reply, "sources": unique[:6], "plan": plan_events[-1] if plan_events else None}
