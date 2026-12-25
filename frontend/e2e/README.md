# Browser tests (Playwright)

Real Chrome against a **running** stack with real Gemini. Every test also fails on any browser console error. Not part of `npm test`: a run costs a
few Gemini calls and takes about 3 minutes, because the tracking test waits for an order to be
delivered (4 stages × `SIM_SECONDS_PER_STAGE`, 30 s by default).

| Test | Checks |
|---|---|
| `stop.e2e.ts` | Stop mid-turn: the fetch is aborted, the backend stores `STOPPED` (history stays valid), the next message works |
| `tracking.e2e.ts` | Preview card → "Yes, place it" → tracking card shows Placed → Accepted → Preparing → On the way → Delivered; Cancel disappears once out for delivery; the order then shows in My orders with its full timeline |
| `tracking.e2e.ts` (cancel) | An order placed through REST, opened by loading `/my-orders` directly, cancelled from its detail page, still cancelled after a refresh |
| `tracking.e2e.ts` (mobile) | 390 px wide: menu drawer and cart bottom sheet |

The tests create their own users through `/auth/signup`. Point the backend at a throwaway
database so they don't land in your real one. A second stack on other ports can run next to
your normal dev servers:

```bash
# backend/ : fresh SQLite, seeded
export DATABASE_URL="sqlite:///C:/tmp/twiggy-e2e.db"   # any throwaway path
python -m app.seed
uvicorn app.main:app --port 8100

# frontend/ : a second Vite that proxies to it (--bypass-lock: another Vite already runs here)
BACKEND_URL=http://localhost:8100 npx vite --port 5174 --strictPort --bypass-lock

# frontend/ : run
E2E_BASE_URL=http://localhost:5174 npm run e2e
```

Defaults are `http://localhost:5173` and the installed Chrome (`E2E_CHANNEL=msedge` for Edge).
Screenshots, traces and failure reports go to `e2e/.results/` (gitignored; Vite ignores `e2e/`
so writing them can't reload the app mid-turn).
