# Enterprise Compliance Agent

Python + React chatbot for Azure AI Foundry agents.

## Stack

- FastAPI backend
- React + TypeScript frontend
- Microsoft Entra ID authentication with MSAL
- Azure AI Foundry Responses API
- SQLite chat history
- Azure Container Apps deployment via `azd`

## Features

- Entra sign-in
- Per-user conversation history
- Streaming assistant messages
- Rename and delete chats
- Delete all chats
- Light, dark, and system themes
- Copy message content
- Export conversation as JSON
- Retry last prompt
- Token usage capture
- Agent health/status check
- Automatic Foundry agent validation during deployment

## Local development

```powershell
.\deployment\scripts\start-local-dev.ps1
```

Frontend: `http://localhost:5173`  
Backend: `http://localhost:8080`

## Required config

- `backend/.env`
- `frontend/.env.local`

Main variables:

- `AI_AGENT_ENDPOINT`
- `AI_AGENT_ID`
- `AzureAd__TenantId`
- `AzureAd__ClientId`
- `AzureAd__RequiredScopes` (default: `Chat.ReadWrite`)
- `VITE_ENTRA_TENANT_ID`
- `VITE_ENTRA_SPA_CLIENT_ID`

## Live validation result

The new application successfully reached Azure AI Foundry and created conversations with the configured project.

Current state of the configured agent:

- `enterprise-compliance-agent` is reachable, but one MCP server configured on that agent returns `404 Not Found`, which breaks response execution.
- `work-iq-agent` in the same Foundry project streamed successfully through this application.

That means the remaining production issue is with the Foundry agent/tool configuration, not the Python/React app itself.
