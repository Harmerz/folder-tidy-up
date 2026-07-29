"""Persistence for sessions + operations. PRD 16, 10.22."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from . import models


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


def create_session(target: str, output_root: str, mode: str,
                   model: str, backend: str, total: int) -> str:
    sid = new_id()
    with models.connect() as c:
        c.execute(
            "INSERT INTO scan_session(id,target_folder,output_root,mode,status,"
            "started_at,model_name,llm_backend,total_files) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (sid, target, output_root, mode, "running", _now(), model, backend, total),
        )
    return sid


def finish_session(sid: str, status: str, processed: int, failed: int) -> None:
    with models.connect() as c:
        c.execute(
            "UPDATE scan_session SET status=?,completed_at=?,processed=?,failed=? WHERE id=?",
            (status, _now(), processed, failed, sid),
        )


def record_operation(sid: str, op_type: str, source: str, dest: str,
                     status: str, seq: int, error: str = "") -> str:
    oid = new_id()
    with models.connect() as c:
        c.execute(
            "INSERT INTO operation(id,session_id,operation_type,source_path,"
            "destination_path,status,error_message,executed_at,seq) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (oid, sid, op_type, source, dest, status, error, _now(), seq),
        )
    return oid


def mark_reverted(oid: str) -> None:
    with models.connect() as c:
        c.execute("UPDATE operation SET status='reverted',reverted_at=? WHERE id=?",
                  (_now(), oid))


def latest_session() -> dict | None:
    with models.connect() as c:
        row = c.execute(
            "SELECT * FROM scan_session ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None


def session_operations(sid: str, only_completed: bool = True) -> list[dict]:
    with models.connect() as c:
        q = "SELECT * FROM operation WHERE session_id=?"
        if only_completed:
            q += " AND status='completed'"
        q += " ORDER BY seq DESC"
        return [dict(r) for r in c.execute(q, (sid,)).fetchall()]


def all_sessions(limit: int = 20) -> list[dict]:
    with models.connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM scan_session ORDER BY started_at DESC LIMIT ?", (limit,)
        ).fetchall()]


# ---- user rules (PRD 10.23, 16.5) ----
def add_rule(name: str, condition_type: str, condition_value: str,
             destination: str, priority: int = 100) -> str:
    rid = new_id()
    with models.connect() as c:
        c.execute(
            "INSERT INTO folder_rule(id,rule_name,condition_type,condition_value,"
            "destination,priority,enabled,created_at) VALUES(?,?,?,?,?,?,1,?)",
            (rid, name, condition_type, condition_value, destination, priority, _now()),
        )
    return rid


def list_rules(enabled_only: bool = True) -> list[dict]:
    with models.connect() as c:
        q = "SELECT * FROM folder_rule"
        if enabled_only:
            q += " WHERE enabled=1"
        q += " ORDER BY priority ASC, created_at ASC"
        return [dict(r) for r in c.execute(q).fetchall()]


def delete_rule(rid: str) -> int:
    with models.connect() as c:
        cur = c.execute("DELETE FROM folder_rule WHERE id LIKE ?", (rid + "%",))
        return cur.rowcount


# ---- entity memory (PRD 10.24, 16.6) ----
def upsert_entity(entity_type: str, canonical_name: str,
                  preferred_folder: str, aliases: list[str] | None = None) -> str:
    import json
    with models.connect() as c:
        row = c.execute(
            "SELECT * FROM entity_memory WHERE entity_type=? AND lower(canonical_name)=?",
            (entity_type, canonical_name.lower()),
        ).fetchone()
        if row:
            merged = set(json.loads(row["aliases"] or "[]")) | set(aliases or [])
            c.execute(
                "UPDATE entity_memory SET preferred_folder=?,aliases=?,hits=hits+1,"
                "updated_at=? WHERE id=?",
                (preferred_folder or row["preferred_folder"], json.dumps(sorted(merged)),
                 _now(), row["id"]),
            )
            return row["id"]
        eid = new_id()
        c.execute(
            "INSERT INTO entity_memory(id,entity_type,canonical_name,aliases,"
            "preferred_folder,hits,created_at,updated_at) VALUES(?,?,?,?,?,1,?,?)",
            (eid, entity_type, canonical_name, json.dumps(sorted(set(aliases or []))),
             preferred_folder, _now(), _now()),
        )
        return eid


def list_entities(entity_type: str = "") -> list[dict]:
    with models.connect() as c:
        q = "SELECT * FROM entity_memory"
        args: tuple = ()
        if entity_type:
            q += " WHERE entity_type=?"
            args = (entity_type,)
        q += " ORDER BY hits DESC, canonical_name ASC"
        return [dict(r) for r in c.execute(q, args).fetchall()]


# ---- corrections (PRD 10.25, 16.7) ----
def record_correction(source_path: str, original_name: str, suggested_name: str,
                      user_name: str, suggested_dest: str, user_dest: str) -> str:
    ctype = ("both" if (suggested_name != user_name and suggested_dest != user_dest)
             else "name" if suggested_name != user_name else "destination")
    cid = new_id()
    with models.connect() as c:
        c.execute(
            "INSERT INTO user_correction(id,source_path,original_name,suggested_name,"
            "user_name,suggested_dest,user_dest,correction_type,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (cid, source_path, original_name, suggested_name, user_name,
             suggested_dest, user_dest, ctype, _now()),
        )
    return cid


def list_corrections(limit: int = 200) -> list[dict]:
    with models.connect() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM user_correction ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()]
