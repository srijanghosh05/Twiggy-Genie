# Twiggy Genie

Order food from any AI assistant over MCP. Built for India AI Open, Round 2.

> Work in progress: eval results and the deployed URL will be added here. How the pieces fit together: [ARCHITECTURE.md](ARCHITECTURE.md).

## Layout

- `backend/` FastAPI app: Twiggy Commerce API, MCP server at `/mcp`, Genie agent
- `frontend/` React + Vite web app for Genie (see [frontend/README.md](frontend/README.md))
- `backend/data/` seed dataset (120 restaurants, 3,000 dishes, 40 intents)

## Run the backend locally

```bash
cd backend
python -m venv .venv && .venv\Scripts\activate   # Windows (use source .venv/bin/activate on Linux/macOS)
pip install -r requirements.txt
copy .env.example .env                             # then edit values (see below)
python -m app.seed
pytest
uvicorn app.main:app --port 8000
```

In `backend/.env`:

- `JWT_SECRET`: at least 32 random characters. The server refuses to start without one (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
- `GEMINI_API`: your Google Gemini API key, and `GEMINI_MODEL`: the Gemini model ID to use. Both are needed only by the Genie agent; the REST API and MCP server run without them.
- `GEMINI_INPUT_PRICE_PER_MTOK` and `GEMINI_OUTPUT_PRICE_PER_MTOK`: the model's paid-tier prices in US dollars per 1M tokens (0.30 and 2.50 for `gemini-3.5-flash-lite`). Used only to report cost in the evals; leave them at 0 and the cost column shows $0.

## Run the web app

With the backend running on port 8000, in another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign up. You get the Genie chat with visible tool calls, preview cards
before every order, a live cart panel, live order tracking, My orders, and voice input where the
browser supports it. The full feature list, tests and production build are in
[frontend/README.md](frontend/README.md).

## Connect over MCP

The MCP server is at `http://localhost:8000/mcp` (Streamable HTTP, stateless). Every user has their own bearer token.

**1. Get a test token.** `POST /api/eval/token` creates a fresh user with the profile you send and returns `{"token": "..."}`:

```bash
curl -X POST http://localhost:8000/api/eval/token -H "Content-Type: application/json" -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

`diet` is `veg`, `jain`, `eggetarian` or `nonveg` (`non-veg` also works). `city` is one of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune (Bangalore, Bombay, New Delhi and Madras work too). `budget` is in rupees and defaults to 500.

**2. Connect Claude Code:**

```bash
claude mcp add --transport http twiggy http://localhost:8000/mcp --header "Authorization: Bearer <token>"
```

**3. Or test with MCP Inspector:**

```bash
npx @modelcontextprotocol/inspector
```

In the Inspector, choose transport **Streamable HTTP**, URL `http://localhost:8000/mcp`, add the header `Authorization: Bearer <token>`, then **Connect** and open **Tools**.

**Tools:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`, plus `get_profile`, `update_cart_item`, `remove_from_cart`, `clear_cart` and `list_orders`. Every tool has typed input and output schemas.

**How ordering works:** `preview_order` places nothing. It returns the items, total, ETA and a confirmation id that is valid for 5 minutes. `place_order` needs that id and fails if it is missing, expired, already used, belongs to another user, or the cart changed since the preview. Above ₹2000 it also needs `confirm_high_value=true`, which the assistant should send only after asking the user again.

Refused calls come back as tool errors with a code, for example `ALLERGEN: ...`, `DIET: ...`, `CLOSED: ...` or `UNAUTHORIZED: ...`.

**Deploying:** add your public host to `MCP_ALLOWED_HOSTS` in `backend/.env` (for example `twiggy.example.com`), or requests to `/mcp` are rejected with 421.

## Evals

Results from running the eval script on the sample intents in `backend/data/intents.json`.

<!-- results table goes here -->

**Cost:** every run used Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`) on the Gemini API free tier, so the actual spend was $0. The cost column shows what the same run would cost on the paid tier, at $0.30 per 1M input tokens and $2.50 per 1M output tokens (thinking tokens included), using the token counts the API reported.