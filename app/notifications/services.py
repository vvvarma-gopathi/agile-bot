from sqlalchemy import func, select, update

from app.notifications.models import Notifications


def notify(db, user_ids, type_: str, title: str, body: str, data: dict | None = None, commit: bool = True):
    for uid in user_ids:
        db.add(Notifications(user_id=uid, type=type_, title=title[:225], body=body, data=data or {}))
    if commit:
        db.commit()


def list_notifications(db, user_id, unread_only=False, limit=30):
    q = select(Notifications).where(Notifications.user_id == user_id)
    if unread_only:
        q = q.where(Notifications.is_read.is_(False))
    return db.scalars(q.order_by(Notifications.created_at.desc()).limit(limit)).all()


def unread_count(db, user_id) -> int:
    return db.scalar(select(func.count(Notifications.id)).where(
        Notifications.user_id == user_id, Notifications.is_read.is_(False))) or 0


def mark_read(db, user_id, notification_id) -> bool:
    res = db.execute(update(Notifications).where(Notifications.id == notification_id, Notifications.user_id == user_id)
                     .values(is_read=True))
    db.commit()
    return res.rowcount > 0


def mark_all_read(db, user_id) -> int:
    res = db.execute(update(Notifications).where(Notifications.user_id == user_id, Notifications.is_read.is_(False))
                     .values(is_read=True))
    db.commit()
    return res.rowcount
