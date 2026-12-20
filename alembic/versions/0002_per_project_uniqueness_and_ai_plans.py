"""per-project unique titles; ai_plans + notifications tables

Epic/story/task titles and sprint names were globally unique, so two projects could not both
have e.g. a task called "Setup CI". They are now unique inside their project (stories: inside
their epic). Idempotent so it is safe on databases created from the current models.

Revision ID: 0002_plans
Revises: 0001_baseline
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_plans"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

# table, old global unique constraint, new composite constraint name, new columns
CHANGES = [
    ("epics", "epics_title_key", "uq_epics_project_title", ["project_id", "title"]),
    ("user_stories", "user_stories_title_key", "uq_user_stories_epic_title", ["epic_id", "title"]),
    ("tasks", "tasks_title_key", "uq_tasks_project_title", ["project_id", "title"]),
    ("sprints", "sprints_name_key", "uq_sprints_project_name", ["project_id", "name"]),
]


def _uniques(inspector, table):
    return {u["name"] for u in inspector.get_unique_constraints(table)}


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    for table, old, new, cols in CHANGES:
        existing = _uniques(insp, table)
        if old in existing:
            op.drop_constraint(old, table, type_="unique")
        if new not in existing:
            op.create_unique_constraint(new, table, cols)

    tables = set(insp.get_table_names())
    if "ai_plans" not in tables:
        op.create_table(
            "ai_plans",
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("requested_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("project_id", sa.UUID(), sa.ForeignKey("projects.id", ondelete="SET NULL"), nullable=True),
            sa.Column("title", sa.String(225), nullable=False),
            sa.Column("requires_approval", sa.Boolean(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("request_payload", sa.JSON(), nullable=False),
            sa.Column("plan_payload", sa.JSON(), nullable=False),
            sa.Column("created_ids", sa.JSON(), nullable=True),
            sa.Column("decided_by", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("decision_note", sa.Text(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_ai_plans_status", "ai_plans", ["status"])
    if "notifications" not in tables:
        op.create_table(
            "notifications",
            sa.Column("id", sa.UUID(), primary_key=True),
            sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("type", sa.String(40), nullable=False),
            sa.Column("title", sa.String(225), nullable=False),
            sa.Column("body", sa.Text(), nullable=False),
            sa.Column("data", sa.JSON(), nullable=True),
            sa.Column("is_read", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_notifications_user_id", "notifications", ["user_id"])


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("ai_plans")
    for table, old, new, cols in CHANGES:
        op.drop_constraint(new, table, type_="unique")
        # NOTE: restoring the global unique constraint fails if duplicate titles exist across projects
        op.create_unique_constraint(old, table, [cols[1]])
