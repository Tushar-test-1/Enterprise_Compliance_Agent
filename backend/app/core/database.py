from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

import aiosqlite
from azure.cosmos.aio import CosmosClient
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from azure.identity import AzureCliCredential, AzureDeveloperCliCredential, ChainedTokenCredential, ManagedIdentityCredential

from app.core.config import Settings, get_settings
from app.models.schemas import Annotation, MessageResponse, UsageInfo


ROOT_DIR = Path(__file__).resolve().parents[2]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class StoredMessage:
    id: str
    role: str
    content: str
    status: str
    annotations: list[dict]
    usage: dict | None
    created_at: str


@dataclass(slots=True)
class StoredConversation:
    id: str
    user_oid: str
    foundry_conversation_id: str
    title: str
    created_at: str
    updated_at: str
    messages: list[StoredMessage] = field(default_factory=list)


class ConversationStore(Protocol):
    async def initialize(self) -> None: ...
    async def list_conversations(self, user_oid: str) -> list[StoredConversation]: ...
    async def get_conversation(self, conversation_id: str, user_oid: str) -> StoredConversation | None: ...
    async def create_conversation(
        self,
        *,
        user_oid: str,
        title: str,
        foundry_conversation_id: str,
    ) -> StoredConversation: ...
    async def save_conversation(self, conversation: StoredConversation) -> StoredConversation: ...
    async def delete_conversation(self, conversation_id: str, user_oid: str) -> bool: ...
    async def delete_all_conversations(self, user_oid: str) -> int: ...


def message_to_response(message: StoredMessage) -> MessageResponse:
    return MessageResponse(
        id=message.id,
        role=message.role,  # type: ignore[arg-type]
        content=message.content,
        status=message.status,
        annotations=[Annotation.model_validate(item) for item in message.annotations],
        usage=UsageInfo.model_validate(message.usage) if message.usage else None,
        created_at=datetime.fromisoformat(message.created_at),
    )


def new_message(
    *,
    role: str,
    content: str,
    status: str = "completed",
    annotations: list[dict] | None = None,
    usage: dict | None = None,
) -> StoredMessage:
    return StoredMessage(
        id=str(uuid4()),
        role=role,
        content=content,
        status=status,
        annotations=annotations or [],
        usage=usage,
        created_at=utc_now_iso(),
    )


def _conversation_from_dict(payload: dict) -> StoredConversation:
    messages_payload = payload.get("messages", [])
    messages: list[StoredMessage] = []
    for message in messages_payload:
        if not isinstance(message, dict):
            continue
        messages.append(
            StoredMessage(
                id=str(message.get("id") or uuid4()),
                role=str(message.get("role") or "assistant"),
                content=str(message.get("content") or ""),
                status=str(message.get("status") or "completed"),
                annotations=message.get("annotations") if isinstance(message.get("annotations"), list) else [],
                usage=message.get("usage") if isinstance(message.get("usage"), dict) else None,
                created_at=str(message.get("created_at") or utc_now_iso()),
            )
        )

    return StoredConversation(
        id=str(payload.get("id") or uuid4()),
        user_oid=str(payload.get("user_oid") or ""),
        foundry_conversation_id=str(
            payload.get("foundry_conversation_id")
            or payload.get("foundryConversationId")
            or payload.get("id")
            or uuid4()
        ),
        title=str(payload.get("title") or "New conversation"),
        created_at=str(payload.get("created_at") or utc_now_iso()),
        updated_at=str(payload.get("updated_at") or utc_now_iso()),
        messages=messages,
    )


class SqliteConversationStore:
    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path

    async def initialize(self) -> None:
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._database_path) as db:
            await self._ensure_schema(db)
            await db.commit()

    async def _ensure_schema(self, db: aiosqlite.Connection) -> None:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
              id TEXT PRIMARY KEY,
              user_oid TEXT NOT NULL,
              foundry_conversation_id TEXT NOT NULL UNIQUE,
              title TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              document_json TEXT NOT NULL
            )
            """
        )

        cursor = await db.execute("PRAGMA table_info(conversations)")
        columns = [row[1] for row in await cursor.fetchall()]

        if "document_json" not in columns:
            await self._migrate_legacy_schema(db)

        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_conversations_user_updated ON conversations(user_oid, updated_at DESC)"
        )

    async def _migrate_legacy_schema(self, db: aiosqlite.Connection) -> None:
        await db.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations_new (
              id TEXT PRIMARY KEY,
              user_oid TEXT NOT NULL,
              foundry_conversation_id TEXT NOT NULL UNIQUE,
              title TEXT NOT NULL,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              document_json TEXT NOT NULL
            )
            """
        )

        cursor = await db.execute(
            "SELECT id, user_oid, foundry_conversation_id, title, created_at, updated_at FROM conversations"
        )
        legacy_rows = await cursor.fetchall()

        has_messages_table = False
        cursor = await db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='messages'"
        )
        if await cursor.fetchone():
            has_messages_table = True

        for row in legacy_rows:
            conversation_id, user_oid, foundry_id, title, created_at, updated_at = row
            messages = []

            if has_messages_table:
                message_cursor = await db.execute(
                    """
                    SELECT id, role, content, annotations_json, usage_json, status, created_at
                    FROM messages
                    WHERE conversation_id = ?
                    ORDER BY created_at ASC
                    """,
                    (conversation_id,),
                )
                legacy_messages = await message_cursor.fetchall()

                for message_row in legacy_messages:
                    (
                        message_id,
                        role,
                        content,
                        annotations_json,
                        usage_json,
                        status,
                        message_created_at,
                    ) = message_row
                    messages.append(
                        {
                            "id": str(message_id or uuid4()),
                            "role": str(role or "assistant"),
                            "content": str(content or ""),
                            "status": str(status or "completed"),
                            "annotations": self._safe_json(annotations_json, default=[]),
                            "usage": self._safe_json(usage_json, default=None),
                            "created_at": str(message_created_at or utc_now_iso()),
                        }
                    )

            payload: dict[str, Any] = {
                "id": str(conversation_id),
                "user_oid": str(user_oid),
                "foundry_conversation_id": str(foundry_id),
                "title": str(title or "New conversation"),
                "created_at": str(created_at or utc_now_iso()),
                "updated_at": str(updated_at or utc_now_iso()),
                "messages": messages,
            }

            await db.execute(
                """
                INSERT OR REPLACE INTO conversations_new
                (id, user_oid, foundry_conversation_id, title, created_at, updated_at, document_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["id"],
                    payload["user_oid"],
                    payload["foundry_conversation_id"],
                    payload["title"],
                    payload["created_at"],
                    payload["updated_at"],
                    json.dumps(payload),
                ),
            )

        await db.execute("DROP TABLE conversations")
        await db.execute("ALTER TABLE conversations_new RENAME TO conversations")

    @staticmethod
    def _safe_json(value: str | None, default: Any):
        if value is None:
            return default
        try:
            parsed = json.loads(value)
            return parsed
        except json.JSONDecodeError:
            return default

    async def list_conversations(self, user_oid: str) -> list[StoredConversation]:
        async with aiosqlite.connect(self._database_path) as db:
            cursor = await db.execute(
                "SELECT document_json FROM conversations WHERE user_oid = ? ORDER BY updated_at DESC",
                (user_oid,),
            )
            rows = await cursor.fetchall()
        return [_conversation_from_dict(json.loads(row[0])) for row in rows]

    async def get_conversation(self, conversation_id: str, user_oid: str) -> StoredConversation | None:
        async with aiosqlite.connect(self._database_path) as db:
            cursor = await db.execute(
                "SELECT document_json FROM conversations WHERE id = ? AND user_oid = ?",
                (conversation_id, user_oid),
            )
            row = await cursor.fetchone()
        return _conversation_from_dict(json.loads(row[0])) if row else None

    async def create_conversation(
        self,
        *,
        user_oid: str,
        title: str,
        foundry_conversation_id: str,
    ) -> StoredConversation:
        now = utc_now_iso()
        conversation = StoredConversation(
            id=str(uuid4()),
            user_oid=user_oid,
            title=title,
            foundry_conversation_id=foundry_conversation_id,
            created_at=now,
            updated_at=now,
            messages=[],
        )
        return await self.save_conversation(conversation)

    async def save_conversation(self, conversation: StoredConversation) -> StoredConversation:
        document_json = json.dumps(asdict(conversation))
        async with aiosqlite.connect(self._database_path) as db:
            await db.execute(
                """
                INSERT INTO conversations (id, user_oid, foundry_conversation_id, title, created_at, updated_at, document_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  title = excluded.title,
                  updated_at = excluded.updated_at,
                  document_json = excluded.document_json,
                  foundry_conversation_id = excluded.foundry_conversation_id
                """,
                (
                    conversation.id,
                    conversation.user_oid,
                    conversation.foundry_conversation_id,
                    conversation.title,
                    conversation.created_at,
                    conversation.updated_at,
                    document_json,
                ),
            )
            await db.commit()
        return conversation

    async def delete_conversation(self, conversation_id: str, user_oid: str) -> bool:
        async with aiosqlite.connect(self._database_path) as db:
            cursor = await db.execute(
                "DELETE FROM conversations WHERE id = ? AND user_oid = ?",
                (conversation_id, user_oid),
            )
            await db.commit()
            return cursor.rowcount > 0

    async def delete_all_conversations(self, user_oid: str) -> int:
        async with aiosqlite.connect(self._database_path) as db:
            cursor = await db.execute(
                "DELETE FROM conversations WHERE user_oid = ?",
                (user_oid,),
            )
            await db.commit()
            return cursor.rowcount


class CosmosConversationStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._endpoint = settings.cosmos_endpoint
        self._database_name = settings.cosmos_database_name
        self._container_name = settings.cosmos_container_name
        self._client: CosmosClient | None = None
        self._container = None

    def _credential(self):
        return (
            ChainedTokenCredential(AzureCliCredential(), AzureDeveloperCliCredential())
            if self._settings.is_development
            else ManagedIdentityCredential()
        )

    async def initialize(self) -> None:
        if not self._endpoint:
            raise RuntimeError("COSMOS_ENDPOINT is required when APP_PERSISTENCE_PROVIDER=cosmos.")
        self._client = CosmosClient(self._endpoint, credential=self._credential())
        database = self._client.get_database_client(self._database_name)
        self._container = database.get_container_client(self._container_name)

    async def list_conversations(self, user_oid: str) -> list[StoredConversation]:
        query = "SELECT * FROM c WHERE c.user_oid = @user_oid ORDER BY c.updated_at DESC"
        items = self._container.query_items(  # type: ignore[union-attr]
            query=query,
            parameters=[{"name": "@user_oid", "value": user_oid}],
        )
        results = []
        async for item in items:
            results.append(_conversation_from_dict(item))
        return results

    async def get_conversation(self, conversation_id: str, user_oid: str) -> StoredConversation | None:
        try:
            item = await self._container.read_item(item=conversation_id, partition_key=user_oid)  # type: ignore[union-attr]
        except CosmosResourceNotFoundError:
            return None
        except Exception as exc:
            raise RuntimeError("Failed to read conversation from Cosmos DB.") from exc
        return _conversation_from_dict(item)

    async def create_conversation(
        self,
        *,
        user_oid: str,
        title: str,
        foundry_conversation_id: str,
    ) -> StoredConversation:
        now = utc_now_iso()
        conversation = StoredConversation(
            id=str(uuid4()),
            user_oid=user_oid,
            title=title,
            foundry_conversation_id=foundry_conversation_id,
            created_at=now,
            updated_at=now,
            messages=[],
        )
        return await self.save_conversation(conversation)

    async def save_conversation(self, conversation: StoredConversation) -> StoredConversation:
        await self._container.upsert_item(asdict(conversation))  # type: ignore[union-attr]
        return conversation

    async def delete_conversation(self, conversation_id: str, user_oid: str) -> bool:
        try:
            await self._container.delete_item(item=conversation_id, partition_key=user_oid)  # type: ignore[union-attr]
            return True
        except CosmosResourceNotFoundError:
            return False
        except Exception as exc:
            raise RuntimeError("Failed to delete conversation from Cosmos DB.") from exc

    async def delete_all_conversations(self, user_oid: str) -> int:
        conversations = await self.list_conversations(user_oid)
        deleted = 0
        for conversation in conversations:
            if await self.delete_conversation(conversation.id, user_oid):
                deleted += 1
        return deleted


def get_store(settings: Settings | None = None) -> ConversationStore:
    resolved_settings = settings or get_settings()
    if resolved_settings.persistence_provider == "cosmos":
        return CosmosConversationStore(resolved_settings)

    database_path = ROOT_DIR / resolved_settings.sqlite_database_path
    return SqliteConversationStore(database_path)
