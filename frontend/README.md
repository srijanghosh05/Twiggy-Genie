# Twiggy Genie: web app

The Genie web app: chat with Twiggy's food-ordering agent, watch it use its tools, edit the cart
and track orders live. React 19, Vite, TypeScript and Tailwind. How it fits with the backend:
[ARCHITECTURE.md](../ARCHITECTURE.md).

## Run it

You need Node.js 20.19+ or 22.12+, and the backend running on port 8000 (see the
[main README](../README.md#run-the-backend-locally); the Genie chat also needs `GEMINI_API` and
`GEMINI_MODEL` in `backend/.env`).

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and sign up. In development, Vite forwards `/api`, `/auth`,
`/restaurants`, `/cart`, `/orders`, `/health` and `/mcp` to `http://localhost:8000`, so there is no CORS setup.
To use another backend address: `BACKEND_URL=http://localhost:8100 npm run dev`.

## Features

- **Accounts and profile**: sign up with your city, address, diet (veg, Jain, eggetarian, non-veg),
  allergens and default budget. Edit them any time; Genie uses the new profile from your next message.
  Server validation errors appear next to the right field.
- **Streaming chat** with Genie, with a blinking caret while it writes and a Stop button.
- **Visible tool calls**: a chip per tool (search, menu, add, cart, preview, order, track,
  cancel) with a short result, or the error code if it failed; click one for its arguments.
- **Preview bill** before every order, printed as a paper bill: items, total, ETA, address, an
  over-budget warning and a "High value" badge above ₹2000. "✅ Yes, place it" confirms and "✏️ Change something" takes you to the input.
- **Live order tracking** in the chat: Placed → Accepted → Preparing → On the way → Delivered,
  with the ETA and a Cancel button while the order can still be cancelled.
- **Cart panel**: change quantities or remove items, subtotal, ₹30 delivery fee, total, ETA and a
  budget bar (green, amber, red). Editing after a preview tells you Genie will preview again.
- **My orders**: every order with its status; open one for the live timeline, items and Cancel.
- **Your chats** in the sidebar, reopened with their tool chips and cards.
- **Notices** when Genie needs your clear yes, the AI is busy, a turn timed out or took too many steps.
- **Voice**: 🎤 dictation (Indian English) and 🔊 read-aloud, where the browser supports them.
- **Per-reply details**: tools used, time and cost behind "Show details".
- **Phone layout**: the sidebar becomes a menu, and the cart a button in the top bar that opens a bottom sheet.
- **Light and dark themes**: follows the device until you pick one with the sun/moon button; the pick is remembered.
- Keyboard friendly (Enter sends, Shift+Enter adds a line, visible focus rings), and animations
  respect "reduce motion".

## Look

A meal served on a banana leaf: leaf green panels, turmeric yellow for the main action, and order
previews printed as a paper bill. One typeface, Anek Latin (bundled, no font CDN). The colours are
variables at the top of `src/index.css`; components use only their names (`bg-surface`, `text-muted`,
`bg-turmeric`), so both themes come from one place. `.on-leaf` and `.bill` swap the same variables for
everything inside them.

Motion is CSS only and follows the order: messages rise from the input, the lamp steams while Genie
works, tool chips pop in, the bill prints and is stamped "Order placed", a light runs along the next
stretch of the road, and a delivery seen live gets confetti. Reopened chats just appear. All of it is
switched off by "reduce motion".

## Scripts

| Command | What it does |
|---|---|
| `npm run dev` | Dev server on http://localhost:5173 |
| `npm test` | Unit and component tests (Vitest, mocked API) |
| `npm run e2e` | Browser tests in Chrome against a running stack with real Gemini; see [e2e/README.md](e2e/README.md) |
| `npm run build` | Type-check and build to `dist/` |
| `npm run lint` | Oxlint |

## Production build

Build on your machine (the EC2 instance is too small to build) and upload `dist/`. The live
site serves the app and the API from one origin, so it is built with `VITE_API_URL` unset; the
exact steps and the Caddy config are in [ARCHITECTURE.md → Deployment](../ARCHITECTURE.md#deployment).

```bash
VITE_API_URL=https://api.example.com npm run build    # the backend's origin; omit if served from the same origin
```

If the API is on another origin, add the web app's origin to `CORS_ORIGINS` in `backend/.env`.
If both are served from one origin behind a reverse proxy, forward the API prefixes above to
the backend and serve `index.html` for every other path (the app's own pages, such as
`/my-orders`, never use an API prefix).

The login token is kept in `localStorage`; the trade-off is explained in
[ARCHITECTURE.md](../ARCHITECTURE.md#trade-offs-and-limits).
