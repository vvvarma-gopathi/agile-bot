from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth.dependencies import validate_user
from app.core.database import get_db
from app.notifications import services as svc

notification_router = APIRouter(prefix="/notifications", tags=["Notifications"])


class NotificationOut(BaseModel):
    id: UUID
    type: str
    title: str
    body: str
    data: Optional[dict[str, Any]] = None
    is_read: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class UnreadCount(BaseModel):
    unread: int


@notification_router.get("", response_model=list[NotificationOut])
def get_notifications(unread_only: bool = False, payload=Depends(validate_user), db=Depends(get_db)):
    return svc.list_notifications(db, payload["id"], unread_only)


@notification_router.get("/unread-count", response_model=UnreadCount)
def get_unread_count(payload=Depends(validate_user), db=Depends(get_db)):
    return {"unread": svc.unread_count(db, payload["id"])}


@notification_router.post("/read-all", response_model=UnreadCount)
def read_all(payload=Depends(validate_user), db=Depends(get_db)):
    svc.mark_all_read(db, payload["id"])
    return {"unread": 0}


@notification_router.post("/{notification_id}/read", response_model=UnreadCount)
def read_one(notification_id: UUID, payload=Depends(validate_user), db=Depends(get_db)):
    if not svc.mark_read(db, payload["id"], notification_id):
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"unread": svc.unread_count(db, payload["id"])}
