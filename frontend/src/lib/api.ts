import type { AccountInfo, IPublicClientApplication } from "@azure/msal-browser";
import { loginRequest } from "../auth/msal";
import type {
  AgentStatusResponse,
  ConversationDetail,
  ConversationSummary,
  MeResponse,
  RenameConversationRequest
} from "../types";

const API_BASE = "/api";

async function getAccessToken(instance: IPublicClientApplication, account: AccountInfo) {
  try {
    const silent = await instance.acquireTokenSilent({
      ...loginRequest,
      account
    });
    return silent.accessToken;
  } catch {
    // Fallback to redirect to guarantee we have a fresh token
    await instance.acquireTokenRedirect(loginRequest);
    throw new Error("Redirecting for authentication...");
  }
}

async function authorizedFetch(
  instance: IPublicClientApplication,
  account: AccountInfo,
  input: RequestInfo | URL,
  init?: RequestInit
) {
  const token = await getAccessToken(instance, account);
  const headers = new Headers(init?.headers ?? {});
  headers.set("Authorization", `Bearer ${token}`);
  if (!headers.has("Content-Type") && init?.body) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(input, {
    ...init,
    headers
  });

  if (!response.ok) {
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("text/html")) {
      throw new Error(`Request failed (${response.status}). Are you signed in?`);
    }

    const bodyText = await response.text();
    let parsed: unknown | null = null;

    try {
      parsed = JSON.parse(bodyText);
    } catch {
      parsed = null;
    }

    if (parsed && typeof parsed === "object") {
      const errorObject = parsed as {
        detail?: unknown;
        message?: unknown;
        error?: { message?: unknown };
      };

      if (typeof errorObject.detail === "string" && errorObject.detail.trim()) {
        throw new Error(errorObject.detail);
      }
      if (typeof errorObject.message === "string" && errorObject.message.trim()) {
        throw new Error(errorObject.message);
      }
      if (
        errorObject.error &&
        typeof errorObject.error.message === "string" &&
        errorObject.error.message.trim()
      ) {
        throw new Error(errorObject.error.message);
      }
    }

    throw new Error(bodyText || `Request failed (${response.status}).`);
  }

  return response;
}

export async function fetchMe(instance: IPublicClientApplication, account: AccountInfo) {
  const response = await authorizedFetch(instance, account, `${API_BASE}/me`);
  return (await response.json()) as MeResponse;
}

export async function fetchAgentStatus(
  instance: IPublicClientApplication,
  account: AccountInfo
) {
  const response = await authorizedFetch(instance, account, `${API_BASE}/agent/status`);
  return (await response.json()) as AgentStatusResponse;
}

export async function fetchConversations(
  instance: IPublicClientApplication,
  account: AccountInfo
) {
  const response = await authorizedFetch(instance, account, `${API_BASE}/conversations`);
  return (await response.json()) as ConversationSummary[];
}

export async function createConversation(
  instance: IPublicClientApplication,
  account: AccountInfo,
  title?: string
) {
  const response = await authorizedFetch(instance, account, `${API_BASE}/conversations`, {
    method: "POST",
    body: JSON.stringify({ title })
  });
  return (await response.json()) as ConversationDetail;
}

export async function fetchConversation(
  instance: IPublicClientApplication,
  account: AccountInfo,
  conversationId: string
) {
  const response = await authorizedFetch(
    instance,
    account,
    `${API_BASE}/conversations/${conversationId}`
  );
  return (await response.json()) as ConversationDetail;
}

export async function renameConversation(
  instance: IPublicClientApplication,
  account: AccountInfo,
  conversationId: string,
  body: RenameConversationRequest
) {
  const response = await authorizedFetch(
    instance,
    account,
    `${API_BASE}/conversations/${conversationId}`,
    {
      method: "PATCH",
      body: JSON.stringify(body)
    }
  );
  return (await response.json()) as ConversationDetail;
}

export async function deleteConversation(
  instance: IPublicClientApplication,
  account: AccountInfo,
  conversationId: string
) {
  await authorizedFetch(instance, account, `${API_BASE}/conversations/${conversationId}`, {
    method: "DELETE"
  });
}

export async function deleteAllConversations(
  instance: IPublicClientApplication,
  account: AccountInfo
) {
  await authorizedFetch(instance, account, `${API_BASE}/conversations`, {
    method: "DELETE"
  });
}

export async function streamConversationMessage(
  instance: IPublicClientApplication,
  account: AccountInfo,
  conversationId: string,
  content: string,
  signal: AbortSignal,
  onEvent: (event: Record<string, unknown>) => void
) {
  const response = await authorizedFetch(
    instance,
    account,
    `${API_BASE}/conversations/${conversationId}/messages/stream`,
    {
      method: "POST",
      body: JSON.stringify({ content }),
      signal
    }
  );

  const reader = response.body?.getReader();
  if (!reader) {
    throw new Error("Streaming is not available in this browser.");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }

    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";

    for (const part of parts) {
      const line = part
        .split("\n")
        .find((candidate) => candidate.startsWith("data: "));
      if (!line) {
        continue;
      }
      const raw = line.replace("data: ", "").trim();
      if (!raw) {
        continue;
      }
      try {
        onEvent(JSON.parse(raw) as Record<string, unknown>);
      } catch {
        onEvent({ type: "error", message: `Malformed stream payload: ${raw.slice(0, 160)}` });
      }
    }
  }
}
