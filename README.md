# Twiggy Genie

Order food from any AI assistant over MCP. Built for India AI Open, Round 2.

> Work in progress. Full setup, test-token instructions and eval results will be added here.

## Layout

- `backend/` FastAPI app: Twiggy Commerce API, MCP server at `/mcp`, Genie agent
- `frontend/` React + Vite web app for Genie
- `backend/data/` seed dataset (120 restaurants, 3,000 dishes, 40 intents)

## Run the backend locally

```bash
cd backend
python -m venv .venv && .venv\Scripts\activate   # Windows (use source .venv/bin/activate on Linux/macOS)
pip install -r requirements.txt
copy .env.example .env                             # then edit values
python -m app.seed
pytest
```
