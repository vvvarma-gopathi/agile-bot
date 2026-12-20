import uuid

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, String, Text, func
from sqlalchemy.types import UUID

from app.core.database import Base

# status lifecycle:
#   pending_approval -> creating -> created | failed ; pending_approval -> rejected
#   created -> undone
PLAN_STATUSES = ("pending_approval", "created", "rejected", "failed", "undone")


class AiPlans(Base):
    """A project plan drafted by April (project/epics/stories/sprints/tasks)."""
    __tablename__ = "ai_plans"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    requested_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # set when the plan targets an existing project (or after a new project was created)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(225), nullable=False)
    requires_approval = Column(Boolean, nullable=False, default=False)
    status = Column(String(20), nullable=False, default="pending_approval", index=True)
    request_payload = Column(JSON, nullable=False)   # what the user told April
    plan_payload = Column(JSON, nullable=False)      # the drafted, validated plan
    created_ids = Column(JSON, nullable=True)        # ids of everything created (for undo)
    decided_by = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    decision_note = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
