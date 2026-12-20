from typing import Literal, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.agent.april import ask_april
from app.auth.dependencies import validate_user
from app.core.database import get_db

assistant_router = APIRouter(prefix="/assistant", tags=["April AI Assistant"])


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatTurn] = Field(default_factory=list)
    project_id: Optional[str] = None


class Source(BaseModel):
    type: Optional[str] = None
    name: Optional[str] = None
    project: Optional[str] = None


class ChatResponse(BaseModel):
    reply: str
    sources: list[Source] = []
    plan: Optional[dict] = None   # set when April created / submitted a plan this turn


# plain `def` so FastAPI runs the blocking Gemini/Chroma calls in a worker thread
@assistant_router.post("/chat", response_model=ChatResponse)
def chat(body: ChatRequest, payload=Depends(validate_user), db=Depends(get_db)):
    return ask_april(db, payload, body.message.strip(),
                     [t.model_dump() for t in body.history], body.project_id)


# ------------------------------------------------------------------ plans (approval flow)
from datetime import datetime  # noqa: E402
from typing import Any  # noqa: E402
from uuid import UUID  # noqa: E402

from fastapi import HTTPException  # noqa: E402

from app.agent import plan_service as ps  # noqa: E402


class PlanOut(BaseModel):
    id: UUID
    title: str
    status: str
    requires_approval: bool
    requested_by: str
    project_id: Optional[UUID] = None
    decision_note: Optional[str] = None
    error: Optional[str] = None
    created_at: datetime
    summary: dict[str, Any]
    can_decide: bool
    can_undo: bool


class RejectBody(BaseModel):
    note: str = Field("", max_length=500)


def _run(db, user, fn, *args):
    try:
        return ps.plan_view(db, fn(db, user, *args), user)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ps.PlanForbidden as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@assistant_router.get("/plans/{plan_id}", response_model=PlanOut)
def read_plan(plan_id: UUID, payload=Depends(validate_user), db=Depends(get_db)):
    return _run(db, payload, ps.get_plan_for, plan_id)


@assistant_router.post("/plans/{plan_id}/approve", response_model=PlanOut)
def approve(plan_id: UUID, payload=Depends(validate_user), db=Depends(get_db)):
    return _run(db, payload, ps.approve_plan, plan_id)


@assistant_router.post("/plans/{plan_id}/reject", response_model=PlanOut)
def reject(plan_id: UUID, body: RejectBody, payload=Depends(validate_user), db=Depends(get_db)):
    return _run(db, payload, ps.reject_plan, plan_id, body.note)


@assistant_router.post("/plans/{plan_id}/undo", response_model=PlanOut)
def undo(plan_id: UUID, payload=Depends(validate_user), db=Depends(get_db)):
    return _run(db, payload, ps.undo_plan, plan_id)
