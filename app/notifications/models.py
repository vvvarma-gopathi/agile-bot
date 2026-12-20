import uuid

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, String, Text, func
from sqlalchemy.types import UUID

from app.core.database import Base


class Notifications(Base):
    __tablename__ = "notifications"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(40), nullable=False)       # plan_approval_request | plan_approved | plan_rejected | plan_created
    title = Column(String(225), nullable=False)
    body = Column(Text, nullable=False)
    data = Column(JSON, nullable=True)              # e.g. {"plan_id": "..."}
    is_read = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
