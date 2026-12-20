"""Celery tasks that keep the Chroma vector store in sync with PostgreSQL.

Flow: API commits to Postgres -> dispatches a task with just (type, id) ->
worker re-reads the *current* row, chunks it, and only re-embeds chunks whose
content changed (hash diff). Deleting rows removes their vectors.
"""
import logging
from uuid import UUID

from sqlalchemy import select

from celery_app import celery_app
from app.chroma_db.chromadb import get_collection
from app.core.database import SessionLocal
from app.workers.chunking import chunk_text, content_hash

log = logging.getLogger(__name__)

ENTITY_TYPES = ("project", "epic", "story", "task", "sprint")
# metadata key that identifies an entity's id AND that every descendant carries
# (used for cascading deletes: deleting an epic removes its stories/tasks vectors)
SCOPE_KEY = {"project": "project_id", "epic": "epic_id", "story": "story_id", "task": "task_id",
             "sprint": "sprint_id"}


# ----------------------------------------------------------------- loaders
def _s(v) -> str:
    return "" if v is None else str(v)


def _load_project(db, pid):
    from app.projects.models import Projects
    p = db.scalar(select(Projects).where(Projects.id == pid))
    if not p:
        return None
    body = (f"Description: {p.description}\nGoal: {p.goal}\nStatus: {p.status}\n"
            f"Start date: {p.start_date}\nEnd date: {p.end_date}")
    meta = {"project_id": _s(p.id), "owner_id": _s(p.owner_id), "name": p.name}
    return f"Project: {p.name}", body, meta


def _load_epic(db, eid):
    from app.epics.models import Epics
    e = db.scalar(select(Epics).where(Epics.id == eid))
    if not e:
        return None
    body = f"Description: {e.description}\nStatus: {e.status}\nPriority: {e.priority}"
    meta = {"project_id": _s(e.project_id), "epic_id": _s(e.id), "name": e.title,
            "created_by": _s(e.created_by)}
    return f"Epic: {e.title}", body, meta


def _load_story(db, sid):
    from app.epics.models import UserStories, Epics
    s = db.scalar(select(UserStories).where(UserStories.id == sid))
    if not s:
        return None
    project_id = db.scalar(select(Epics.project_id).where(Epics.id == s.epic_id))
    body = (f"Description: {s.description}\nAcceptance criteria: {s.acceptance_criteria}\n"
            f"Priority: {s.priority}\nStory points: {s.story_points}\nStatus: {s.status}")
    meta = {"project_id": _s(project_id), "epic_id": _s(s.epic_id), "story_id": _s(s.id),
            "name": s.title, "created_by": _s(s.created_by)}
    return f"User story: {s.title}", body, meta


def _load_task(db, tid):
    from app.epics.models import Tasks, UserStories
    t = db.scalar(select(Tasks).where(Tasks.id == tid))
    if not t:
        return None
    epic_id = db.scalar(select(UserStories.epic_id).where(UserStories.id == t.user_story_id))
    body = (f"Description: {t.description}\nPriority: {t.priority}\nStatus: {t.status}\n"
            f"Estimated hours: {t.estimated_hours}\nDue date: {t.due_date}")
    meta = {"project_id": _s(t.project_id), "epic_id": _s(epic_id), "story_id": _s(t.user_story_id),
            "task_id": _s(t.id), "name": t.title, "assigned_to": _s(t.assigned_to),
            "created_by": _s(t.created_by)}
    return f"Task: {t.title}", body, meta


def _load_sprint(db, spid):
    from app.sprints.models import Sprints
    s = db.scalar(select(Sprints).where(Sprints.id == spid))
    if not s:
        return None
    body = (f"Goal: {s.goal}\nStatus: {s.status}\nStart date: {s.start_date}\n"
            f"End date: {s.end_date}")
    meta = {"project_id": _s(s.project_id), "sprint_id": _s(s.id), "name": s.name,
            "created_by": _s(s.created_by)}
    return f"Sprint: {s.name}", body, meta


_LOADERS = {"sprint": _load_sprint, "project": _load_project, "epic": _load_epic, "story": _load_story, "task": _load_task}


# ------------------------------------------------------------- core logic
def _own_filter(entity_type: str, entity_id: str) -> dict:
    return {"$and": [{"entity_type": entity_type}, {"entity_id": entity_id}]}


def sync_entity_chunks(collection, entity_type: str, entity_id: str, header: str,
                       body: str, meta: dict) -> dict:
    """Chunk the entity, upsert only new/changed chunks, delete stale ones."""
    chunks = chunk_text(body, header=header)
    new = {}
    for i, text in enumerate(chunks):
        new[f"{entity_type}:{entity_id}:{i}"] = (text, content_hash(text), i)

    existing = collection.get(where=_own_filter(entity_type, entity_id), include=["metadatas"])
    old_hash = {cid: (m or {}).get("content_hash") for cid, m in zip(existing["ids"], existing["metadatas"])}

    changed = [cid for cid, (_, h, _) in new.items() if old_hash.get(cid) != h]
    stale = [cid for cid in old_hash if cid not in new]

    if changed:
        collection.upsert(
            ids=changed,
            documents=[new[c][0] for c in changed],
            metadatas=[{**meta, "entity_type": entity_type, "entity_id": entity_id,
                        "chunk_index": new[c][2], "chunk_count": len(new),
                        "content_hash": new[c][1]} for c in changed],
        )
    if stale:
        collection.delete(ids=stale)
    return {"chunks": len(new), "embedded": len(changed), "removed": len(stale),
            "unchanged": len(new) - len(changed)}


def _delete_own(collection, entity_type, entity_id) -> int:
    got = collection.get(where=_own_filter(entity_type, entity_id))
    if got["ids"]:
        collection.delete(ids=got["ids"])
    return len(got["ids"])


# ------------------------------------------------------------------ tasks
def do_sync_entity(entity_type: str, entity_id: str) -> dict:
    """Plain function (no Celery): create/update the embeddings of one entity from its current DB state."""
    if entity_type not in _LOADERS:
        raise ValueError(f"unknown entity type {entity_type!r}")
    collection = get_collection()
    db = SessionLocal()
    try:
        loaded = _LOADERS[entity_type](db, UUID(entity_id))
    finally:
        db.close()
    if loaded is None:  # row vanished before we ran -> make sure no vectors linger
        removed = _delete_own(collection, entity_type, entity_id)
        return {"entity": entity_type, "id": entity_id, "deleted": removed}
    header, body, meta = loaded
    result = sync_entity_chunks(collection, entity_type, entity_id, header, body, meta)
    log.info("embeddings synced %s %s %s", entity_type, entity_id, result)
    return {"entity": entity_type, "id": entity_id, **result}


@celery_app.task(bind=True, name="embeddings.sync_entity", max_retries=3, default_retry_delay=5)
def sync_entity_embedding(self, entity_type: str, entity_id: str):
    """Create or update the embeddings of one entity from its current DB state."""
    try:
        return do_sync_entity(entity_type, entity_id)
    except Exception as exc:
        raise self.retry(exc=exc)


@celery_app.task(bind=True, name="embeddings.delete_scope", max_retries=3, default_retry_delay=5)
def delete_entity_embeddings(self, entity_type: str, entity_id: str):
    """Remove an entity's vectors and those of everything beneath it
    (project -> all, epic -> its stories/tasks, story -> its tasks)."""
    try:
        collection = get_collection()
        got = collection.get(where={SCOPE_KEY[entity_type]: entity_id})
        if got["ids"]:
            collection.delete(ids=got["ids"])
        removed = len(got["ids"])
        removed += _delete_own(collection, entity_type, entity_id)
        return {"entity": entity_type, "id": entity_id, "deleted": removed}
    except Exception as exc:
        raise self.retry(exc=exc)


@celery_app.task(name="embeddings.reindex_all")
def reindex_all():
    """Backfill / repair: purge vectors with no matching DB row (incl. legacy
    entries without entity metadata) then re-sync every row."""
    from app.projects.models import Projects
    from app.epics.models import Epics, UserStories, Tasks
    from app.sprints.models import Sprints
    models = {"sprint": Sprints, "project": Projects, "epic": Epics, "story": UserStories, "task": Tasks}
    collection = get_collection()
    db = SessionLocal()
    try:
        live = {t: {str(i) for i in db.scalars(select(m.id)).all()} for t, m in models.items()}
    finally:
        db.close()

    got = collection.get(include=["metadatas"])
    orphans = [cid for cid, m in zip(got["ids"], got["metadatas"])
               if not m or m.get("entity_type") not in live
               or m.get("entity_id") not in live[m["entity_type"]]]
    if orphans:
        collection.delete(ids=orphans)

    total = 0
    for etype, ids in live.items():
        for eid in ids:
            do_sync_entity(etype, eid)
            total += 1
    return {"orphans_removed": len(orphans), "entities_synced": total}


@celery_app.task(name="embeddings.sync_many")
def sync_entities_bulk(items):
    """Sync many entities with a single broker message (used after a plan creates hundreds of rows)."""
    done = failed = 0
    for entity_type, entity_id in items:
        try:
            do_sync_entity(entity_type, entity_id)
            done += 1
        except Exception:
            failed += 1
            log.exception("bulk sync failed for %s %s", entity_type, entity_id)
    return {"synced": done, "failed": failed}


# --------------------------------------------------------------- dispatch
def _safe_send(task, *args) -> bool:
    """Queue a task without ever breaking the API request if the broker is down."""
    try:
        task.delay(*args)
        return True
    except Exception as exc:  # broker unreachable etc.
        log.warning("could not queue %s%s (%s); run embeddings.reindex_all to repair",
                    task.name, args, exc)
        return False


def queue_embedding_sync(entity_type: str, entity_id) -> bool:
    return _safe_send(sync_entity_embedding, entity_type, str(entity_id))


def queue_embedding_delete(entity_type: str, entity_id) -> bool:
    return _safe_send(delete_entity_embeddings, entity_type, str(entity_id))


def queue_embeddings_many(items) -> bool:
    return _safe_send(sync_entities_bulk, [[t, str(i)] for t, i in items])
