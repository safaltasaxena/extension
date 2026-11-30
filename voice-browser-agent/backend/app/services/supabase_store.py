"""
User-scoped persistence store for Phase 4.3 & 4.4.

Uses Supabase PostgREST with the authenticated user's JWT (`Authorization: Bearer <jwt>`)
and `SUPABASE_PUBLISHABLE_KEY`, ensuring all database operations are subject to PostgreSQL RLS.
Falls back to `InMemoryPersistenceStore` only when Supabase is unconfigured or in offline test mode.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from app.agent.safety import sanitize_for_log
from app.auth.supabase_auth import AuthUser, is_production_env

logger = logging.getLogger("vba.persistence")

_SENSITIVE_QUERY_KEYS = frozenset({
    "token", "access_token", "refresh_token", "id_token", "code", "state",
    "key", "api_key", "apikey", "secret", "password", "passwd", "auth",
    "session", "sid", "sig", "signature", "otp", "pin",
})

_PROCESS_HMAC_FALLBACK = secrets.token_hex(32)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_hmac_secret() -> bytes:
    secret = os.environ.get("RECEIPT_HMAC_SECRET", "").strip()
    if not secret:
        secret = _PROCESS_HMAC_FALLBACK
    return secret.encode("utf-8")


def sanitize_url_for_storage(url: str | None) -> str | None:
    """Strip credentials, fragments, and sensitive query parameters from a URL."""
    if not url or not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url.strip())
        if parts.scheme not in ("http", "https"):
            return None
        netloc = parts.hostname or ""
        if parts.port:
            netloc = f"{netloc}:{parts.port}"
        if not netloc:
            return None
        filtered_q = [
            (k, "[REDACTED]" if k.lower() in _SENSITIVE_QUERY_KEYS else v)
            for k, v in parse_qsl(parts.query, keep_blank_values=True)
        ]
        query = urlencode(filtered_q) if filtered_q else ""
        cleaned = urlunsplit((parts.scheme, netloc, parts.path, query, ""))
        return cleaned[:500]
    except Exception:
        return None


def compute_receipt_hmac(
    *,
    task_id: str,
    user_id: str,
    action_type: str,
    execution_status: str,
    verification_status: str,
    verification_evidence: str,
) -> str:
    """Compute backend attestation HMAC for an action receipt."""
    payload = "|".join([
        task_id,
        user_id,
        action_type,
        execution_status,
        verification_status,
        verification_evidence,
    ]).encode("utf-8")
    return hmac.new(_get_hmac_secret(), payload, hashlib.sha256).hexdigest()


def verify_receipt_hmac(row: dict[str, Any]) -> bool:
    """Verify whether an action receipt carries a valid backend attestation HMAC."""
    sig = row.get("attestation_hmac")
    if not sig or not isinstance(sig, str) or not row.get("is_backend_verified"):
        return False
    expected = compute_receipt_hmac(
        task_id=str(row.get("task_id", "")),
        user_id=str(row.get("user_id", "")),
        action_type=str(row.get("action_type", "")),
        execution_status=str(row.get("execution_status", "")),
        verification_status=str(row.get("verification_status", "")),
        verification_evidence=str(row.get("verification_evidence", "")),
    )
    return hmac.compare_digest(sig, expected)


class InMemoryPersistenceStore:
    """Thread/async-safe user-isolated in-memory store for offline tests and local fallback."""

    def __init__(self) -> None:
        self.conversations: dict[str, dict[str, Any]] = {}
        self.messages: list[dict[str, Any]] = []
        self.tasks: dict[str, dict[str, Any]] = {}
        self.receipts: list[dict[str, Any]] = []
        self.memories: dict[str, dict[str, Any]] = {}
        self.settings: dict[str, dict[str, Any]] = {}

    def clear(self) -> None:
        self.conversations.clear()
        self.messages.clear()
        self.tasks.clear()
        self.receipts.clear()
        self.memories.clear()
        self.settings.clear()

    # -- Conversations --
    async def list_conversations(self, user: AuthUser, limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        rows = [
            c for c in self.conversations.values()
            if c["user_id"] == user.user_id and not c.get("archived", False)
        ]
        rows.sort(key=lambda c: c["updated_at"], reverse=True)
        return [dict(r) for r in rows[offset: offset + limit]]

    async def create_conversation(self, user: AuthUser, title: str = "New Conversation") -> dict[str, Any]:
        cid = str(uuid.uuid4())
        now = _now_iso()
        row = {
            "id": cid,
            "user_id": user.user_id,
            "title": sanitize_for_log(title.strip() or "New Conversation")[:120],
            "archived": False,
            "created_at": now,
            "updated_at": now,
        }
        self.conversations[cid] = row
        return dict(row)

    async def get_conversation(self, user: AuthUser, conversation_id: str) -> dict[str, Any] | None:
        row = self.conversations.get(conversation_id)
        if not row or row["user_id"] != user.user_id:
            return None
        return dict(row)

    async def rename_conversation(self, user: AuthUser, conversation_id: str, title: str) -> dict[str, Any] | None:
        row = self.conversations.get(conversation_id)
        if not row or row["user_id"] != user.user_id:
            return None
        row["title"] = sanitize_for_log(title.strip() or "Untitled")[:120]
        row["updated_at"] = _now_iso()
        return dict(row)

    async def delete_conversation(self, user: AuthUser, conversation_id: str) -> bool:
        row = self.conversations.get(conversation_id)
        if not row or row["user_id"] != user.user_id:
            return False
        del self.conversations[conversation_id]
        self.messages = [m for m in self.messages if m["conversation_id"] != conversation_id]
        task_ids = {tid for tid, t in self.tasks.items() if t.get("conversation_id") == conversation_id}
        for tid in task_ids:
            self.tasks.pop(tid, None)
        self.receipts = [r for r in self.receipts if r["task_id"] not in task_ids]
        return True

    # -- Messages --
    async def append_message(
        self,
        user: AuthUser,
        conversation_id: str,
        *,
        role: str,
        content: str,
        message_type: str = "text",
        answer_type: str | None = None,
        structured_payload: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> dict[str, Any] | None:
        conv = self.conversations.get(conversation_id)
        if not conv or conv["user_id"] != user.user_id:
            return None
        if task_id and role == "assistant" and message_type in ("answer", "error"):
            for existing in self.messages:
                if (
                    existing["conversation_id"] == conversation_id
                    and existing.get("task_id") == task_id
                    and existing["role"] == role
                    and existing["message_type"] == message_type
                ):
                    return dict(existing)
        now = _now_iso()
        row = {
            "id": str(uuid.uuid4()),
            "conversation_id": conversation_id,
            "user_id": user.user_id,
            "role": role,
            "content": sanitize_for_log(content)[:8000],
            "message_type": message_type,
            "answer_type": answer_type,
            "structured_payload": structured_payload,
            "task_id": task_id,
            "created_at": now,
        }
        self.messages.append(row)
        conv["updated_at"] = now
        return dict(row)

    async def list_messages(self, user: AuthUser, conversation_id: str, limit: int = 50) -> list[dict[str, Any]]:
        conv = self.conversations.get(conversation_id)
        if not conv or conv["user_id"] != user.user_id:
            return []
        rows = [
            m for m in self.messages
            if m["conversation_id"] == conversation_id and m["user_id"] == user.user_id
        ]
        return [dict(r) for r in rows[-limit:]]

    # -- Tasks & Verified Receipts --
    async def upsert_task(
        self,
        user: AuthUser,
        *,
        task_id: str,
        conversation_id: str | None,
        goal: str,
        status: str,
        verified_outcome: str = "unknown",
        answer: str | None = None,
        answer_type: str | None = None,
        failure_reason: str | None = None,
        final_url: str | None = None,
        completed: bool = False,
    ) -> dict[str, Any]:
        if conversation_id:
            conv = self.conversations.get(conversation_id)
            if not conv or conv["user_id"] != user.user_id:
                conversation_id = None
        now = _now_iso()
        existing = self.tasks.get(task_id)
        if existing and existing["user_id"] != user.user_id:
            raise PermissionError("Task ownership mismatch.")
        row = {
            "id": task_id,
            "user_id": user.user_id,
            "conversation_id": conversation_id,
            "goal": sanitize_for_log(goal)[:500],
            "status": status,
            "verified_outcome": verified_outcome,
            "answer": sanitize_for_log(answer)[:4000] if answer else None,
            "answer_type": answer_type,
            "failure_reason": sanitize_for_log(failure_reason)[:500] if failure_reason else None,
            "final_url": sanitize_url_for_storage(final_url),
            "started_at": existing["started_at"] if existing else now,
            "completed_at": now if completed else (existing.get("completed_at") if existing else None),
            "updated_at": now,
        }
        self.tasks[task_id] = row
        return dict(row)

    async def list_tasks(self, user: AuthUser, limit: int = 20) -> list[dict[str, Any]]:
        rows = [t for t in self.tasks.values() if t["user_id"] == user.user_id]
        rows.sort(key=lambda t: t["updated_at"], reverse=True)
        return [dict(r) for r in rows[:limit]]

    async def save_action_receipt(
        self,
        user: AuthUser,
        *,
        task_id: str,
        step_index: int,
        action_type: str,
        target_description: str,
        execution_status: str,
        verification_status: str,
        verification_evidence: str,
        is_backend_verified: bool = True,
    ) -> dict[str, Any]:
        task = self.tasks.get(task_id)
        if not task or task["user_id"] != user.user_id:
            raise PermissionError("Cannot attach receipt to unowned task.")
        clean_evidence = sanitize_for_log(verification_evidence)[:400]
        clean_target = sanitize_for_log(target_description)[:200]
        sig = (
            compute_receipt_hmac(
                task_id=task_id,
                user_id=user.user_id,
                action_type=action_type,
                execution_status=execution_status,
                verification_status=verification_status,
                verification_evidence=clean_evidence,
            )
            if is_backend_verified
            else None
        )
        row = {
            "id": str(uuid.uuid4()),
            "task_id": task_id,
            "user_id": user.user_id,
            "step_index": step_index,
            "action_type": action_type,
            "target_description": clean_target,
            "execution_status": execution_status,
            "verification_status": verification_status,
            "verification_evidence": clean_evidence,
            "is_backend_verified": is_backend_verified,
            "attestation_hmac": sig,
            "created_at": _now_iso(),
        }
        self.receipts.append(row)
        return dict(row)

    async def list_task_receipts(self, user: AuthUser, task_id: str) -> list[dict[str, Any]]:
        rows = []
        for r in self.receipts:
            if r["task_id"] == task_id and r["user_id"] == user.user_id:
                copy = dict(r)
                copy["hmac_valid"] = verify_receipt_hmac(copy)
                rows.append(copy)
        return rows

    # -- User Memories --
    async def list_memories(self, user: AuthUser, limit: int = 50) -> list[dict[str, Any]]:
        rows = [
            m for m in self.memories.values()
            if m["user_id"] == user.user_id and m.get("consent_status") == "granted"
        ]
        rows.sort(key=lambda m: m["updated_at"], reverse=True)
        return [dict(r) for r in rows[:limit]]

    async def upsert_memory(
        self,
        user: AuthUser,
        *,
        category: str,
        content: str,
        memory_key: str | None = None,
        source: str = "explicit_user",
    ) -> dict[str, Any]:
        now = _now_iso()
        clean_content = sanitize_for_log(content.strip())[:500]
        if memory_key:
            for existing in self.memories.values():
                if (
                    existing["user_id"] == user.user_id
                    and existing["category"] == category
                    and existing.get("memory_key") == memory_key
                ):
                    existing["content"] = clean_content
                    existing["source"] = source
                    existing["consent_status"] = "granted"
                    existing["updated_at"] = now
                    return dict(existing)
        mid = str(uuid.uuid4())
        row = {
            "id": mid,
            "user_id": user.user_id,
            "category": category,
            "memory_key": memory_key,
            "content": clean_content,
            "source": source,
            "consent_status": "granted",
            "expires_at": None,
            "created_at": now,
            "updated_at": now,
        }
        self.memories[mid] = row
        return dict(row)

    async def update_memory(self, user: AuthUser, memory_id: str, content: str) -> dict[str, Any] | None:
        row = self.memories.get(memory_id)
        if not row or row["user_id"] != user.user_id:
            return None
        row["content"] = sanitize_for_log(content.strip())[:500]
        row["source"] = "user_edit"
        row["updated_at"] = _now_iso()
        return dict(row)

    async def delete_memory(self, user: AuthUser, memory_id: str) -> bool:
        row = self.memories.get(memory_id)
        if not row or row["user_id"] != user.user_id:
            return False
        del self.memories[memory_id]
        return True

    async def clear_memories(self, user: AuthUser) -> int:
        to_del = [mid for mid, m in self.memories.items() if m["user_id"] == user.user_id]
        for mid in to_del:
            del self.memories[mid]
        return len(to_del)

    # -- User Settings --
    async def get_settings(self, user: AuthUser) -> dict[str, Any]:
        row = self.settings.get(user.user_id)
        if not row:
            row = {
                "user_id": user.user_id,
                "memory_enabled": True,
                "history_retention_days": 90,
                "reduced_motion": False,
                "high_contrast": False,
                "verbose_announcements": False,
            }
            self.settings[user.user_id] = row
        return dict(row)

    async def update_settings(self, user: AuthUser, patch: dict[str, Any]) -> dict[str, Any]:
        cur = await self.get_settings(user)
        allowed = {"memory_enabled", "history_retention_days", "reduced_motion", "high_contrast", "verbose_announcements"}
        for k, v in patch.items():
            if k in allowed and v is not None:
                cur[k] = v
        self.settings[user.user_id] = cur
        return dict(cur)


class SupabaseRestStore:
    """
    User-scoped Supabase PostgREST persistence store.
    All calls carry the user's JWT so PostgreSQL RLS enforces isolation.
    """

    def __init__(self, supabase_url: str, publishable_key: str) -> None:
        self._base = f"{supabase_url.rstrip('/')}/rest/v1"
        self._apikey = publishable_key

    def _headers(self, user: AuthUser, prefer: str = "return=representation") -> dict[str, str]:
        return {
            "apikey": self._apikey,
            "Authorization": f"Bearer {user.access_token}",
            "Content-Type": "application/json",
            "Prefer": prefer,
        }

    async def _req(
        self,
        method: str,
        path: str,
        user: AuthUser,
        *,
        params: dict[str, str] | None = None,
        json_body: Any = None,
        prefer: str = "return=representation",
    ) -> Any:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.request(
                method,
                f"{self._base}/{path}",
                headers=self._headers(user, prefer=prefer),
                params=params,
                json=json_body,
            )
        if resp.status_code >= 400:
            logger.warning("Supabase REST %s %s failed: status=%s", method, path, resp.status_code)
            raise RuntimeError(f"Database operation failed ({resp.status_code}).")
        if not resp.content:
            return None
        return resp.json()

    # -- Conversations --
    async def list_conversations(self, user: AuthUser, limit: int = 30, offset: int = 0) -> list[dict[str, Any]]:
        data = await self._req(
            "GET",
            "conversations",
            user,
            params={
                "select": "id,user_id,title,archived,created_at,updated_at",
                "archived": "eq.false",
                "order": "updated_at.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
        return data or []

    async def create_conversation(self, user: AuthUser, title: str = "New Conversation") -> dict[str, Any]:
        rows = await self._req(
            "POST",
            "conversations",
            user,
            json_body={
                "user_id": user.user_id,
                "title": sanitize_for_log(title.strip() or "New Conversation")[:120],
            },
        )
        return rows[0]

    async def get_conversation(self, user: AuthUser, conversation_id: str) -> dict[str, Any] | None:
        rows = await self._req(
            "GET",
            "conversations",
            user,
            params={"id": f"eq.{conversation_id}", "select": "*"},
        )
        return rows[0] if rows else None

    async def rename_conversation(self, user: AuthUser, conversation_id: str, title: str) -> dict[str, Any] | None:
        rows = await self._req(
            "PATCH",
            "conversations",
            user,
            params={"id": f"eq.{conversation_id}"},
            json_body={"title": sanitize_for_log(title.strip() or "Untitled")[:120]},
        )
        return rows[0] if rows else None

    async def delete_conversation(self, user: AuthUser, conversation_id: str) -> bool:
        rows = await self._req(
            "DELETE",
            "conversations",
            user,
            params={"id": f"eq.{conversation_id}"},
        )
        return bool(rows)

    # -- Messages --
    async def append_message(
        self,
        user: AuthUser,
        conversation_id: str,
        *,
        role: str,
        content: str,
        message_type: str = "text",
        answer_type: str | None = None,
        structured_payload: dict[str, Any] | None = None,
        task_id: str | None = None,
    ) -> dict[str, Any] | None:
        if task_id and role == "assistant" and message_type in ("answer", "error"):
            existing = await self._req(
                "GET",
                "messages",
                user,
                params={
                    "conversation_id": f"eq.{conversation_id}",
                    "task_id": f"eq.{task_id}",
                    "role": f"eq.{role}",
                    "message_type": f"eq.{message_type}",
                    "limit": "1",
                },
            )
            if existing:
                return existing[0]
        rows = await self._req(
            "POST",
            "messages",
            user,
            json_body={
                "conversation_id": conversation_id,
                "user_id": user.user_id,
                "role": role,
                "content": sanitize_for_log(content)[:8000],
                "message_type": message_type,
                "answer_type": answer_type,
                "structured_payload": structured_payload,
                "task_id": task_id,
            },
        )
        return rows[0] if rows else None

    async def list_messages(self, user: AuthUser, conversation_id: str, limit: int = 100) -> list[dict[str, Any]]:
        rows = await self._req(
            "GET",
            "messages",
            user,
            params={
                "conversation_id": f"eq.{conversation_id}",
                "order": "created_at.desc",
                "limit": str(limit),
            },
        )
        items = list(rows or [])
        items.reverse()
        return items

    # -- Tasks & Verified Receipts --
    async def upsert_task(
        self,
        user: AuthUser,
        *,
        task_id: str,
        conversation_id: str | None,
        goal: str,
        status: str,
        verified_outcome: str = "unknown",
        answer: str | None = None,
        answer_type: str | None = None,
        failure_reason: str | None = None,
        final_url: str | None = None,
        completed: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "id": task_id,
            "user_id": user.user_id,
            "conversation_id": conversation_id,
            "goal": sanitize_for_log(goal)[:500],
            "status": status,
            "verified_outcome": verified_outcome,
            "answer": sanitize_for_log(answer)[:4000] if answer else None,
            "answer_type": answer_type,
            "failure_reason": sanitize_for_log(failure_reason)[:500] if failure_reason else None,
            "final_url": sanitize_url_for_storage(final_url),
        }
        if completed:
            payload["completed_at"] = _now_iso()
        rows = await self._req(
            "POST",
            "tasks",
            user,
            params={"on_conflict": "id"},
            json_body=payload,
            prefer="resolution=merge-duplicates,return=representation",
        )
        return rows[0]

    async def list_tasks(self, user: AuthUser, limit: int = 20) -> list[dict[str, Any]]:
        rows = await self._req(
            "GET",
            "tasks",
            user,
            params={"order": "updated_at.desc", "limit": str(limit)},
        )
        return rows or []

    async def save_action_receipt(
        self,
        user: AuthUser,
        *,
        task_id: str,
        step_index: int,
        action_type: str,
        target_description: str,
        execution_status: str,
        verification_status: str,
        verification_evidence: str,
        is_backend_verified: bool = True,
    ) -> dict[str, Any]:
        clean_evidence = sanitize_for_log(verification_evidence)[:400]
        clean_target = sanitize_for_log(target_description)[:200]
        sig = (
            compute_receipt_hmac(
                task_id=task_id,
                user_id=user.user_id,
                action_type=action_type,
                execution_status=execution_status,
                verification_status=verification_status,
                verification_evidence=clean_evidence,
            )
            if is_backend_verified
            else None
        )
        rows = await self._req(
            "POST",
            "action_receipts",
            user,
            json_body={
                "task_id": task_id,
                "user_id": user.user_id,
                "step_index": step_index,
                "action_type": action_type,
                "target_description": clean_target,
                "execution_status": execution_status,
                "verification_status": verification_status,
                "verification_evidence": clean_evidence,
                "is_backend_verified": is_backend_verified,
                "attestation_hmac": sig,
            },
        )
        return rows[0]

    async def list_task_receipts(self, user: AuthUser, task_id: str) -> list[dict[str, Any]]:
        rows = await self._req(
            "GET",
            "action_receipts",
            user,
            params={"task_id": f"eq.{task_id}", "order": "step_index.asc"},
        )
        result = []
        for r in rows or []:
            r["hmac_valid"] = verify_receipt_hmac(r)
            result.append(r)
        return result

    # -- User Memories --
    async def list_memories(self, user: AuthUser, limit: int = 50) -> list[dict[str, Any]]:
        rows = await self._req(
            "GET",
            "user_memories",
            user,
            params={
                "consent_status": "eq.granted",
                "order": "updated_at.desc",
                "limit": str(limit),
            },
        )
        return rows or []

    async def upsert_memory(
        self,
        user: AuthUser,
        *,
        category: str,
        content: str,
        memory_key: str | None = None,
        source: str = "explicit_user",
    ) -> dict[str, Any]:
        clean_content = sanitize_for_log(content.strip())[:500]
        if memory_key:
            existing = await self._req(
                "GET",
                "user_memories",
                user,
                params={"category": f"eq.{category}", "memory_key": f"eq.{memory_key}", "limit": "1"},
            )
            if existing:
                rows = await self._req(
                    "PATCH",
                    "user_memories",
                    user,
                    params={"id": f"eq.{existing[0]['id']}"},
                    json_body={"content": clean_content, "source": source, "consent_status": "granted"},
                )
                return rows[0]
        rows = await self._req(
            "POST",
            "user_memories",
            user,
            json_body={
                "user_id": user.user_id,
                "category": category,
                "memory_key": memory_key,
                "content": clean_content,
                "source": source,
                "consent_status": "granted",
            },
        )
        return rows[0]

    async def update_memory(self, user: AuthUser, memory_id: str, content: str) -> dict[str, Any] | None:
        rows = await self._req(
            "PATCH",
            "user_memories",
            user,
            params={"id": f"eq.{memory_id}"},
            json_body={"content": sanitize_for_log(content.strip())[:500], "source": "user_edit"},
        )
        return rows[0] if rows else None

    async def delete_memory(self, user: AuthUser, memory_id: str) -> bool:
        rows = await self._req("DELETE", "user_memories", user, params={"id": f"eq.{memory_id}"})
        return bool(rows)

    async def clear_memories(self, user: AuthUser) -> int:
        rows = await self._req("DELETE", "user_memories", user, params={"user_id": f"eq.{user.user_id}"})
        return len(rows or [])

    # -- User Settings --
    async def get_settings(self, user: AuthUser) -> dict[str, Any]:
        rows = await self._req("GET", "user_settings", user, params={"limit": "1"})
        if rows:
            return rows[0]
        created = await self._req(
            "POST",
            "user_settings",
            user,
            json_body={"user_id": user.user_id},
        )
        return created[0]

    async def update_settings(self, user: AuthUser, patch: dict[str, Any]) -> dict[str, Any]:
        allowed = {"memory_enabled", "history_retention_days", "reduced_motion", "high_contrast", "verbose_announcements"}
        clean = {k: v for k, v in patch.items() if k in allowed and v is not None}
        await self.get_settings(user)
        rows = await self._req(
            "PATCH",
            "user_settings",
            user,
            params={"user_id": f"eq.{user.user_id}"},
            json_body=clean,
        )
        return rows[0]


_OFFLINE_STORE = InMemoryPersistenceStore()


def get_persistence_store() -> InMemoryPersistenceStore | SupabaseRestStore:
    """Return SupabaseRestStore when configured and not in offline_test/MOCK_LLM, else InMemoryPersistenceStore."""
    url = os.environ.get("SUPABASE_URL", "").strip()
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip()
    auth_mode = os.environ.get("AUTH_MODE", "").strip().lower()
    if (
        url
        and key
        and auth_mode != "offline_test"
        and (is_production_env() or os.environ.get("MOCK_LLM", "") != "1")
    ):
        return SupabaseRestStore(url, key)
    return _OFFLINE_STORE


def get_offline_persistence_store() -> InMemoryPersistenceStore:
    """Return the in-memory store (for test setup/assertions)."""
    return _OFFLINE_STORE
