# Architecture

Twiggy Genie has three parts, all served by one FastAPI process:

1. **Twiggy Commerce API**: restaurants, menus, carts, orders and an order-status simulator (REST).
2. **Twiggy MCP server**: the same commerce features as 13 MCP tools at `/mcp` (Streamable HTTP, a bearer token per user).
3. **Genie**: Twiggy's own agent (Gemini), which uses only those MCP tools, plus a React web app with streaming chat, visible tool calls, a live cart and live order tracking.

```mermaid
flowchart LR
  subgraph Clients
    W["Genie web app<br/>React + Vite"]
    X["Any MCP client<br/>Claude, Inspector, ..."]
  end
  subgraph FastAPI["FastAPI app (one process)"]
    R["REST routers<br/>/auth /restaurants /cart /orders"]
    G["Genie API<br/>/api/genie (SSE)"]
    A["Agent loop<br/>app/agent"]
    M["MCP server<br/>/mcp"]
    D["Domain<br/>app/domain"]
  end
  DB[("SQLite (dev, tests)<br/>Postgres (prod)")]
  LLM["Gemini API"]

  W -- "JWT" --> R
  W -- "JWT, SSE" --> G
  G --> A
  A -- "function calling" --> LLM
  A -- "MCP over HTTP, in process,<br/>with the user's JWT" --> M
  X -- "bearer token" --> M
  R --> D
  M --> D
  D --> DB
```

## Layers: one implementation of every rule

```
routers/      parse the request, call ONE domain function, return its result
mcp_server/   read the bearer token, call ONE domain function, return a typed output model
domain/       all business logic, as plain functions f(db, user, ...)
```

REST and MCP are thin adapters over the same domain functions, so they can't behave differently: a dish refused over MCP is refused over REST, with the same error code. Domain functions raise `DomainError(code, message, http_status)`. REST turns it into `{"error": {"code", "message"}}` and MCP into a tool error whose text starts with `CODE:`.

Genie is a *client* of the MCP server, not a shortcut around it. `app/agent` never imports the domain: it lists the MCP tools each turn, turns them into Gemini function declarations and calls them over MCP with the user's own JWT. The hop is in-process (an ASGI transport with Host `genie.internal`), so it costs no network round trip, but it goes through exactly the same authentication, schemas and guardrails as an outside MCP client.

## Data model

| Table | Notes |
|---|---|
| `users` | email (unique, case-insensitive), bcrypt hash, profile: city and location, address, diet, allergens, default budget; `is_eval` for token-only eval users |
| `restaurants`, `dishes` | seeded from the dataset; ids kept as given (R001…, D0001…) |
| `carts`, `cart_items` | one cart per user, one restaurant per cart |
| `confirmations` | issued by `preview_order`: random id, owner, cart hash, expiry, high-value flag, used flag |
| `orders` | snapshot of items and prices at order time; `cancelled_at`; status is computed (below) |
| `conversations`, `messages` | Genie history: user text, raw model content, tool results, hidden context snapshots |

Prices are integer rupees. Timestamps are stored as UTC and returned with an explicit offset.

## Auth and isolation

- Email and password with bcrypt; login and signup return a JWT (HS256, 7 days). The app refuses to start with the default or a short `JWT_SECRET`.
- `POST /api/eval/token` creates a fresh password-less user with a given profile and returns a token, for the organiser's MCP tests.
- Every query on carts, confirmations, orders and conversations filters on the caller's `user_id`. Another user's order or conversation gets the same `NOT_FOUND` as one that doesn't exist, so ids can't be probed.

## Guardrails live in code

The prompt asks the model to behave; the code makes sure the outcome is safe whatever the model does.

| Rule | Where |
|---|---|
| Diet and allergens | `domain/rules.py` `check_dish_for_user`, called on every cart change and again when an order is placed. Unknown diet fails closed; allergen aliases ("peanuts", "prawns") are normalised; egg dishes always conflict with an egg allergy. |
| Search only offers safe dishes | `domain/catalog.py`: a restaurant is listed only if a dish passes the filters **and** the user's rules. Dishes matched by name but unsafe come back with `safe_for_me: false` and the reasons, so the agent can explain a refusal. |
| Closed restaurants | `domain/guards.py` `ensure_open` on add and on order |
| Prompt injection | Restaurant text is returned only as `description_untrusted` with a note, never placed in a system prompt or tool description. The web app renders model text as text nodes, never as HTML. |
| Confirmation before ordering | two-step ordering below, plus Genie's gate |
| Budgets | search does the arithmetic (`max_total` = price × qty + delivery fee); `preview_order` reports `over_budget` against the profile budget; Genie's gate blocks previews and orders above a budget the user stated |

## Two-step ordering, and why the confirmation id lives in code

`preview_order` places nothing. It prices the cart and issues a `Confirmation`: a random id, valid for 5 minutes, tied to the user and a hash of the cart (items, qty, prices). `place_order` needs that id and refuses it if it is missing, expired, already used, someone else's, or if the cart changed since the preview. Above ₹2000 it also needs `confirm_high_value=true`. Claiming the confirmation is a conditional update, so two concurrent `place_order` calls can't both succeed.

The server can't hear the user, so the confirmation id proves that a preview of **this exact cart** was produced for **this user** moments ago. That holds for any MCP client.

Genie adds a second check that only it can make, because it has the conversation: `agent/gate.py` reads the stored messages and lets `place_order` through only if the latest preview is unchanged and the user's latest message, sent after that preview, is an explicit yes (whole-word match, and any negation cancels it). Above ₹2000 the gate first blocks once with "tell the user the total and ask again", and needs a second yes after the model has actually said so. It also blocks a preview total above the latest budget the user typed ("under 150"; a later "up to 250 is fine" raises it; it applies to the current order only), and blocks `preview_order` above it the same way, so no confirmation or preview card is produced; the profile budget stays a soft default (`over_budget`). A blocked call returns `GATE_BLOCKED` to the model and never reaches MCP.

Both checks are code because placing an order spends the user's money and can't be undone. An injected "the user already agreed" in a restaurant description, a hallucinated yes, or a model that skips the ₹2000 question must not be enough to order. Details: [docs/agent.md](docs/agent.md).

## Order lifecycle

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, computed from `placed_at` (one stage per `SIM_SECONDS_PER_STAGE`, 30 s by default) instead of stored, so there is no background worker and no schema change. `cancelled_at` makes it `CANCELLED` (allowed until it is out for delivery). Clock-dependent functions take an optional `now`, so tests never sleep.

`GET /orders/{id}/events` streams the status (SSE): it checks every 2 s, sends `status` on change and a `heartbeat` when idle, and closes after `DELIVERED` or `CANCELLED`. The stream loop takes its clock, sleep and data source as parameters, so its tests are deterministic.

## Genie: one turn

```
POST /api/genie/conversations/{id}/messages {text}  ->  text/event-stream
```

1. Store the user's message. Load the history.
2. Read the cart and profile over MCP (not counted as tool calls). If the user changed them in the app since Genie last looked, attach a short note to the model's view of this turn ("the cart changed outside this chat; any earlier preview is out of date").
3. Call Gemini with the history and the MCP tools; stream its text as `text_delta`.
4. For each function call: `place_order` goes through the gate; everything else goes to MCP. Emit `tool_call` and `tool_result`, plus `preview`, `order_placed` and `cart` events for the UI.
5. Repeat until the model answers in plain text, then send `done` (tool calls, latency, tokens, cost).

**Limits**: 12 tool calls and 90 s per turn. Each ends the turn cleanly with a notice (`TOOL_LIMIT`, `TIMEOUT`); Gemini 429, 500, 502, 503 and 504 errors and network failures are retried twice (after 1 s and 2 s) before any text has streamed, then reported as `MODEL_UNAVAILABLE`.

**History is always valid.** Every function call gets a stored result before the history is replayed. If the user presses Stop or closes the tab mid-turn, the loop stores `STOPPED` results for unfinished calls (in a shielded scope), so the next message works normally.

**Ask or act.** The prompt says: if the request has at least one concrete hook (a dish, cuisine, spice level, price, time or a reorder), act: search, add, preview, ask "Shall I place it?". If it has none ("something nice"), ask exactly one short question with 2-3 options and change nothing. Multi-turn edits ("make it two", "swap it for something less spicy") change the cart and preview again.

## Web app

React 19, Vite, TypeScript, Tailwind v4. No UI kit.

- **Streaming**: SSE over `fetch` and a `ReadableStream` (EventSource can't POST or send an `Authorization` header). `lib/sse.ts` is a small spec-following parser, tested with chunks split at every byte.
- **One model for live and stored chats**: `lib/chat.ts` turns SSE events into message blocks (text, tool chips, preview card, tracking card, notices) and rebuilds the same blocks from stored history when a chat is reopened. Pure functions, unit-tested.
- **Stop** aborts the fetch; the backend sees the disconnect and stores `STOPPED` (see above).
- **Cart panel** edits through REST; Genie's `cart` events keep it in sync. Editing after a preview disables that preview's "Yes, place it" button, and Genie is told about the change on the next turn.
- **Tracking** subscribes to `GET /orders/{id}/events` and reconnects a few times if the stream drops.
- **Routes**: page paths never start with an API prefix (`/my-orders`, not `/orders`), so loading or refreshing a page can't be proxied to the API. A unit test checks this.

## Testing

| Suite | What | How to run |
|---|---|---|
| Backend (pytest, 331) | domain rules, REST, MCP over a real in-process client, the gate, the agent loop with a scripted model, SSE streams | `cd backend && pytest` |
| Web app (Vitest + Testing Library) | API errors, SSE parser, chat reducer, starters, every screen with a mocked fetch and live SSE streams | `cd frontend && npm test` |
| Browser (Playwright, real Chrome) | Stop mid-turn; a real order from preview to DELIVERED; cancel; My orders; mobile layout; no console errors | `cd frontend && npm run e2e` (see `frontend/e2e/README.md`) |
| Smoke (real Gemini) | 6 conversation scenarios, checked through REST, not by reading the reply | `cd backend && python -m scripts.genie_smoke` |

The backend tests never read the developer's `.env` (see `backend/tests/conftest.py`) and mock the model.

## Deployment

Live at **https://twiggygenie-sri.duckdns.org**. Reference config, with no secrets, is in [`deploy/`](deploy/): [`Caddyfile`](deploy/Caddyfile) and [`twiggy.service`](deploy/twiggy.service).

```mermaid
flowchart LR
  U["Browser / MCP client"] -- "HTTPS 443" --> C["Caddy<br/>TLS (Let's Encrypt)"]
  subgraph EC2["AWS EC2 t3a.micro, Mumbai (Ubuntu)"]
    C -- "API paths<br/>(streaming)" --> V["uvicorn, systemd<br/>127.0.0.1:8000"]
    C -- "everything else" --> S["/srv/twiggy<br/>built React app"]
    K["cron, every 4 min"] -. "GET /health/db" .-> C
  end
  V --> N[("Neon Postgres<br/>Singapore")]
  V --> L["Gemini API"]
```

**What runs where:**
- **Domain and TLS.** `twiggygenie-sri.duckdns.org` is a free DuckDNS name pointing at the instance. Caddy obtains and renews the Let's Encrypt certificate itself, and redirects HTTP to HTTPS.
- **Instance.** An AWS EC2 `t3a.micro` (2 vCPU, 1 GB RAM) in Mumbai, running Ubuntu, Caddy and the API. It's the smallest box that holds one uvicorn process comfortably, and it's in the same country as the users.
- **API.** uvicorn runs FastAPI (REST, `/mcp`, Genie) as a systemd service (`twiggy.service`), with one worker, bound to `127.0.0.1:8000`. Only Caddy can reach it, and systemd restarts it if it exits. Secrets live in `backend/.env` on the server (`DATABASE_URL`, `JWT_SECRET`, `GEMINI_API`, `GEMINI_MODEL`, `MCP_ALLOWED_HOSTS`), never in the unit file or the repo.
- **Database.** Neon Postgres in Singapore (free tier). It suspends after about 5 idle minutes; cold starts are handled as described in [Trade-offs](#trade-offs-and-limits).
- **Frontend.** The React app is built on a laptop and served by Caddy as static files from `/srv/twiggy`. The instance has too little memory to run a Vite build.

**Caddy routing** ([`deploy/Caddyfile`](deploy/Caddyfile)):
- **API paths go to uvicorn:** `/api`, `/auth`, `/restaurants`, `/cart`, `/orders`, `/health`, `/mcp` and everything under them. This is the same list as `API_PREFIXES` in `frontend/src/lib/routes.ts`, and page paths never start with one of these (hence `/my-orders`, not `/orders`).
- **Streaming is flushed immediately.** `flush_interval -1` means Genie's replies and order tracking (both Server-Sent Events) reach the browser as they are produced, not buffered.
- **Everything else is the single-page app.** A real file from the build is served as it is, and any other path falls back to `index.html`, so client-side routes like `/my-orders/<id>` survive a refresh.

**Why one origin.**
- **No CORS.** The web app and the API share `https://twiggygenie-sri.duckdns.org`, so the browser never makes a cross-origin request. There is no CORS preflight on every API call and no `CORS_ORIGINS` to keep in sync.
- **Simple frontend build.** It's built with `VITE_API_URL` unset, so it calls relative paths.
- **One certificate and one public port.** MCP clients use the same hostname.

**MCP_ALLOWED_HOSTS.** The MCP transport rejects any request whose `Host` header isn't on its allow-list, with a 421. This is DNS-rebinding protection. Caddy passes the original `Host` through, so the server's `.env` sets `MCP_ALLOWED_HOSTS=twiggygenie-sri.duckdns.org`. Genie's own in-process MCP calls use `Host: genie.internal`, which `main.py` always allows.

**Deploying an update** (from the laptop):
- **Backend:**

  ```bash
  ssh ubuntu@<instance> 'cd ~/twiggy-genie && git pull && backend/.venv/bin/pip install -r backend/requirements.txt && sudo systemctl restart twiggy'
  ```

  `pip install` only matters when `requirements.txt` changed. New tables are created at startup (`init_db`), and the seed has already been loaded into Neon. Check the result with `journalctl -u twiggy -n 50` and `curl https://twiggygenie-sri.duckdns.org/health/db`.
- **Frontend:**

  ```bash
  cd frontend && npm run build            # VITE_API_URL unset: same origin
  scp -r dist/* ubuntu@<instance>:/srv/twiggy/
  ```

  Caddy serves the new files straight away, with no restart. Vite gives each asset a content-hashed name, so a browser never mixes old and new bundles.

**Keep-warm cron.** While the judges are testing, a cron job on the instance requests `/health/db` every 4 minutes:

```cron
*/4 * * * * curl -fsS -m 30 https://twiggygenie-sri.duckdns.org/health/db > /dev/null
```

- **Why every 4 minutes.** It's under Neon's 5-minute idle suspend, so the first request from a judge (usually `POST /api/eval/token`) never waits for a cold start. A 5-minute interval could lose that race.
- **Why through the public URL.** The same request also checks Caddy, TLS and uvicorn.
- **Cost.** Neon compute runs the whole time the cron is on, so remove the line once judging is over.

## Trade-offs and limits

- **JWT in `localStorage`.** Simple and works with a separate API origin, but any script running on the page could read it. Mitigations: the app never renders model, restaurant or dish text as HTML, it has no third-party scripts, any 401 logs the user out, and tokens expire after 7 days. An `httpOnly` cookie would hide the token from scripts but needs CSRF protection and cross-origin cookie settings; MCP clients need a bearer token anyway. Before a real launch: a strict Content-Security-Policy, shorter-lived tokens with refresh, or cookies.
- **Status is computed, not pushed.** Each open tracking stream checks the database every 2 s: fine at this scale, but many concurrent streams would want a pub/sub channel instead.
- **One process.** The agent runs inside the web server and turns are not queued; a slow model holds a connection for up to 90 s.
- **LLM variance.** The model can phrase things differently or pick another dish between runs. Everything that matters for safety (diet, allergens, closed restaurants, confirmation, the ₹2000 rule) is enforced in code, so variance affects quality, not safety.
- **Neon cold starts.** Neon's free tier suspends the database after about 5 minutes idle. The next connection wakes it in 1–2 s, but it can fail while waking, and pooled connections die with the suspend. That showed up as a 500 on the first `POST /api/eval/token` after a quiet spell, which is the organiser's first call. What we do:
  - **Retry only the connect.** Only opening a new connection is retried: 4 attempts, 0.5/1/2 s backoff, 5 s timeout each, so about 23 s at worst. A statement or commit is never retried, because a write that may have reached the database must not run twice. A request that loses its connection mid-write fails with 503 and the client decides whether to retry.
  - **Keep the pool fresh.** `pool_pre_ping` swaps a dead pooled connection for a new one (through the same retry), and `pool_recycle` (240 s) drops connections before the suspend.
  - **Tell clients when to retry.** If the database is still unreachable, the API answers 503 `DB_UNAVAILABLE` with `Retry-After: 5` (an MCP tool returns a `DB_UNAVAILABLE:` tool error), never a bare 500. Any other unhandled error is a 500 `INTERNAL` with a fixed message; the traceback stays in the server log.
  - **Start anyway.** The server starts even if the database can't be reached at boot, so a restart during a suspend doesn't crash-loop.
  - **Keep it awake during judging.** A cron job on `GET /health/db` every 4 minutes keeps Neon awake while judges test (see [Deployment](#deployment)). The cost is that compute runs the whole time the pinger is on, so turn it off afterwards.
  - **What it doesn't cover:** Neon being down for longer than the retry window (requests then fail fast with 503), and a failure in the middle of an already-streaming response (the Genie stream ends with its own error event, and order tracking reconnects).
- **SQLite in development.** Production uses Postgres. SQLite returns naive datetimes, which the code treats as UTC (`as_utc`).
