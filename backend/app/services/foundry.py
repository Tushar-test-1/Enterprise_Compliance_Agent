from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx
from azure.identity import (
    AzureCliCredential,
    AzureDeveloperCliCredential,
    ChainedTokenCredential,
    ManagedIdentityCredential,
)

from app.core.config import Settings


AI_FOUNDRY_SCOPE = "https://ai.azure.com/.default"


@dataclass(slots=True)
class StreamAccumulator:
    response_id: str | None = None
    text_parts: list[str] = field(default_factory=list)
    annotations: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, int] | None = None
    approval_request: dict[str, Any] | None = None

    @property
    def text(self) -> str:
        return "".join(self.text_parts).strip()


class FoundryAgentService:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._credential = (
            ChainedTokenCredential(AzureCliCredential(), AzureDeveloperCliCredential())
            if settings.is_development
            else ManagedIdentityCredential()
        )
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            http2=True,
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def _get_access_token(self) -> str:
        token = self._credential.get_token(AI_FOUNDRY_SCOPE)
        return token.token

    async def _headers(self, user_isolation_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {await self._get_access_token()}",
            "Content-Type": "application/json",
            "x-ms-user-isolation-key": user_isolation_key,
        }

    async def create_conversation(self, *, title: str, user_isolation_key: str) -> str:
        url = f"{self._settings.ai_agent_endpoint.rstrip('/')}/openai/v1/conversations"
        payload = {"metadata": {"title": title[:80]}}
        response = await self._client.post(
            url,
            headers=await self._headers(user_isolation_key),
            json=payload,
        )
        if response.is_error:
            raise RuntimeError(
                f"Foundry conversation creation failed ({response.status_code}): "
                f"{self._format_error_payload(response.text)}"
            )
        body = response.json()
        return body["id"]

    async def stream_message(
        self,
        *,
        conversation_id: str,
        message: str,
        user_isolation_key: str,
        user_name: str,
        accumulator: StreamAccumulator,
    ):
        url = f"{self._settings.ai_agent_endpoint.rstrip('/')}/openai/v1/responses"
        payload = {
            "stream": True,
            "conversation": conversation_id,
            "input": message,
            "user": user_name,
            "agent_reference": {
                "type": "agent_reference",
                "name": self._settings.ai_agent_id,
            },
        }

        async with self._client.stream(
            "POST",
            url,
            headers=await self._headers(user_isolation_key),
            json=payload,
            timeout=None,
        ) as response:
            if response.is_error:
                error_detail = await self._read_error_response(response)
                raise RuntimeError(
                    f"Foundry stream request failed ({response.status_code}): {error_detail}"
                )
            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                raw = line[6:].strip()
                if not raw or raw == "[DONE]":
                    continue
                event = json.loads(raw)
                event_type = event.get("type")

                if event_type == "response.output_text.delta":
                    delta = event.get("delta", "")
                    accumulator.text_parts.append(delta)
                    yield {"type": "delta", "delta": delta}
                    continue

                if event_type == "response.output_item.done":
                    item = event.get("item") or {}
                    annotations = self._extract_annotations(item)
                    if annotations:
                        accumulator.annotations.extend(annotations)
                        yield {"type": "annotations", "annotations": annotations}
                    approval_request = self._extract_approval_request(item)
                    if approval_request:
                        accumulator.approval_request = approval_request
                        yield {"type": "approval_request", "approvalRequest": approval_request}
                    continue

                if event_type == "response.completed":
                    completed = event.get("response") or {}
                    accumulator.response_id = completed.get("id")
                    usage = completed.get("usage") or {}
                    accumulator.usage = {
                        "input_tokens": usage.get("input_tokens", 0),
                        "output_tokens": usage.get("output_tokens", 0),
                        "total_tokens": usage.get("total_tokens", 0),
                    }
                    yield {
                        "type": "usage",
                        "usage": accumulator.usage,
                        "responseId": accumulator.response_id,
                    }
                    continue

                if event_type == "response.failed":
                    error = event.get("response", {}).get("error") or event.get("error") or {}
                    message = self._extract_error_message(error) or "Foundry response failed."
                    raise RuntimeError(message)

    async def _read_error_response(self, response: httpx.Response) -> str:
        raw = await response.aread()
        text = raw.decode("utf-8", errors="replace").strip()
        if not text:
            return response.reason_phrase or "No response body."
        return self._format_error_payload(text)

    def _format_error_payload(self, payload: str) -> str:
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            return payload
        return self._extract_error_message(parsed)

    def _extract_error_message(self, error: Any) -> str:
        if isinstance(error, dict):
            if "error" in error:
                return self._extract_error_message(error.get("error"))

            message = error.get("message") or error.get("detail") or error.get("error_description")
            kind = error.get("kind") or error.get("type")
            code = error.get("code")

            if message and (kind or code):
                return f"{message} (kind={kind or 'unknown'}, code={code or 'unknown'})"
            if message:
                return str(message)
            if kind or code:
                return f"Foundry error (kind={kind or 'unknown'}, code={code or 'unknown'})"

            try:
                return json.dumps(error)
            except TypeError:
                return str(error)

        if isinstance(error, list):
            if not error:
                return "Unknown error."
            return "; ".join(self._extract_error_message(item) for item in error)

        if isinstance(error, str):
            return error

        return str(error)

    def _extract_annotations(self, item: dict[str, Any]) -> list[dict[str, Any]]:
        if item.get("type") != "message":
            return []

        annotations: list[dict[str, Any]] = []
        for content_part in item.get("content", []):
            for annotation in content_part.get("annotations", []):
                annotation_type = annotation.get("type", "annotation")
                label = (
                    annotation.get("title")
                    or annotation.get("filename")
                    or annotation.get("file_id")
                    or "Source"
                )
                annotations.append(
                    {
                        "type": annotation_type,
                        "label": label,
                        "url": annotation.get("url") or annotation.get("uri"),
                        "file_id": annotation.get("file_id"),
                        "quote": annotation.get("quote") or annotation.get("text"),
                    }
                )
        return annotations

    def _extract_approval_request(self, item: dict[str, Any]) -> dict[str, Any] | None:
        if item.get("type") != "mcp_approval_request":
            return None

        return {
            "id": item.get("id"),
            "serverLabel": item.get("server_label"),
            "toolName": item.get("tool_name"),
            "arguments": item.get("arguments"),
        }
