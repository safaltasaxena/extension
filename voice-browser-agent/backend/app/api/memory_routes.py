"""
Phase 4.3 & 4.4: Authenticated REST routes for conversations, messages,
persisted task history, long-term memories, and user settings.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.agent.memory_manager import _is_unsafe_memory_content
from app.auth.supabase_auth import AuthUser, get_current_user
from app.services.supabase_store import get_persistence_store

router = APIRouter(prefix="/api", tags=["persistence"])


class CreateConversationRequest(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=120)


class RenameConversationRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)


class CreateMemoryRequest(BaseModel):
    category: str = Field(default="preference", pattern="^(preference|fact|workflow_hint|constraint)$")
    content: str = Field(..., min_length=1, max_length=500)
    memory_key: str | None = Field(default=None, max_length=64)


class UpdateMemoryRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=500)


class UpdateSettingsRequest(BaseModel):
    memory_enabled: bool | None = None
    history_retention_days: int | None = Field(default=None, ge=1, le=3650)
    reduced_motion: bool | None = None
    high_contrast: bool | None = None
    verbose_announcements: bool | None = None


@router.get("/conversations")
async def list_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    items = await store.list_conversations(user, limit=limit, offset=offset)
    return {"conversations": items}


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: CreateConversationRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    conv = await store.create_conversation(user, title=body.title)
    return {"conversation": conv}


@router.patch("/conversations/{conversation_id}")
async def rename_conversation(
    conversation_id: str,
    body: RenameConversationRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    conv = await store.rename_conversation(user, conversation_id, body.title)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return {"conversation": conv}


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(
    conversation_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    deleted = await store.delete_conversation(user, conversation_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    return {"deleted": True, "conversation_id": conversation_id}


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(
    conversation_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    conv = await store.get_conversation(user, conversation_id)
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    msgs = await store.list_messages(user, conversation_id, limit=limit)
    return {"conversation": conv, "messages": msgs}


@router.get("/history/tasks")
async def list_persisted_tasks(
    limit: int = Query(default=20, ge=1, le=100),
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    tasks = await store.list_tasks(user, limit=limit)
    return {"tasks": tasks}


@router.get("/memories")
async def list_memories(
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    items = await store.list_memories(user, limit=50)
    return {"memories": items}


@router.post("/memories", status_code=status.HTTP_201_CREATED)
async def create_memory(
    body: CreateMemoryRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    unsafe = _is_unsafe_memory_content(body.content)
    if unsafe:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=unsafe)
    store = get_persistence_store()
    settings = await store.get_settings(user)
    if not settings.get("memory_enabled", True):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Long-term memory is disabled in your settings.",
        )
    mem = await store.upsert_memory(
        user,
        category=body.category,
        content=body.content,
        memory_key=body.memory_key,
        source="explicit_user",
    )
    return {"memory": mem}


@router.patch("/memories/{memory_id}")
async def update_memory(
    memory_id: str,
    body: UpdateMemoryRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    unsafe = _is_unsafe_memory_content(body.content)
    if unsafe:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=unsafe)
    store = get_persistence_store()
    mem = await store.update_memory(user, memory_id, body.content)
    if not mem:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")
    return {"memory": mem}


@router.delete("/memories/{memory_id}")
async def delete_memory(
    memory_id: str,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    deleted = await store.delete_memory(user, memory_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found.")
    return {"deleted": True, "memory_id": memory_id}


@router.delete("/memories")
async def clear_memories(
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    count = await store.clear_memories(user)
    return {"cleared": count}


@router.get("/settings")
async def get_settings(
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    settings = await store.get_settings(user)
    return {"settings": settings}


@router.put("/settings")
async def update_settings(
    body: UpdateSettingsRequest,
    user: AuthUser = Depends(get_current_user),
) -> dict:
    store = get_persistence_store()
    settings = await store.update_settings(user, body.model_dump(exclude_none=True))
    return {"settings": settings}
