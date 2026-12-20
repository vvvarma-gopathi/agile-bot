"""Semantic retrieval over the Chroma store, always scoped to projects the
requesting user is a member of (so the assistant can never leak other teams' data)."""
from sqlalchemy import select

from app.chroma_db.chromadb import get_collection
from app.projects.models import Project_members

ENTITY_TYPES = {"project", "epic", "story", "task", "sprint"}


def accessible_project_ids(db, user_id) -> list[str]:
    rows = db.scalars(select(Project_members.project_id).where(
        Project_members.user_id == user_id, Project_members.is_active.is_(True))).all()
    return [str(r) for r in rows]


def retrieve(query: str, allowed_project_ids: list[str], project_id: str | None = None,
             entity_type: str | None = None, k: int = 6) -> list[dict]:
    """Top-k chunks relevant to `query`, restricted to `allowed_project_ids`
    (and optionally one project / one entity type)."""
    if not allowed_project_ids:
        return []
    if project_id:
        if project_id not in allowed_project_ids:
            return []
        scope = {"project_id": project_id}
    else:
        scope = {"project_id": {"$in": allowed_project_ids}}
    where = scope
    if entity_type in ENTITY_TYPES:
        where = {"$and": [scope, {"entity_type": entity_type}]}

    collection = get_collection()
    total = collection.count()
    if total == 0:
        return []
    res = collection.query(query_texts=[query], n_results=min(k, total), where=where)
    out = []
    for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        out.append({
            "entity_type": meta.get("entity_type"),
            "entity_id": meta.get("entity_id"),
            "name": meta.get("name"),
            "project_id": meta.get("project_id"),
            "chunk": f'{meta.get("chunk_index", 0) + 1}/{meta.get("chunk_count", 1)}',
            "text": doc,
            "distance": round(float(dist), 4),
        })
    return out
