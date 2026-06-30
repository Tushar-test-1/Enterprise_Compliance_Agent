# Backend

FastAPI service for:

- Microsoft Entra ID JWT validation
- Azure AI Foundry agent streaming over the Responses API
- SQLite-backed local development storage
- Azure Cosmos DB production chat persistence
- Single-container deployment with the built React app served as static files

## Local development

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e .[dev]
uvicorn app.main:app --reload --port 8080
```

The backend loads `backend/.env` automatically.
