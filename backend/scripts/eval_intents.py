"""M6 eval: run the sample intents in data/intents.json end to end through Genie.

    python -m scripts.eval_intents                     # all 40 intents, own throwaway backend
    python -m scripts.eval_intents --limit 10          # first 10
    python -m scripts.eval_intents --ids 1,5,7
    python -m scripts.eval_intents --resume            # skip intents already in the latest run file
    python -m scripts.eval_intents --base-url http://localhost:8000   # use a running server instead

By default it starts its own backend (uvicorn on a free port) on a fresh SQLite
database seeded from data/, so every run starts from the same data and no real
database is touched. The backend reads the Gemini settings from backend/.env as
usual; only DATABASE_URL is overridden.

Each intent gets a fresh eval user (POST /api/eval/token with the intent's profile),
a new conversation and a deterministic simulated user (scripts/eval_checks.py):
"yes" to a preview, "yes" once more after a ₹2000 block, one neutral answer to an
unexpected question, at most 4 turns. Checks use REST state and SSE events.

Model calls are paced (default 5 s per estimated call, about 12/min, under the
Gemini free tier's 15/min). A turn that ends with MODEL_UNAVAILABLE is resent once
after a back-off and counted as an outage. Results are appended to
eval/results/run-<ts>.jsonl after every intent; the summary goes to
eval/results/summary-<ts>.md. The throwaway backend's log is kept as
eval/results/server-<ts>.log (gitignored), so an AGENT_ERROR can be diagnosed.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import httpx

from scripts.eval_checks import (Summary, feasible_dishes, final_orders, needs_retry,
                                 next_reply, p95, previews, score, step_text, summarize)
from scripts.genie_client import GenieClient, GenieError, Style, setup_console

BACKEND = Path(__file__).resolve().parents[1]
DATA = BACKEND / "data"
RESULTS = BACKEND.parent / "eval" / "results"
DEFAULT_PACE = 5.0          # seconds per estimated model call (12/min)
OUTAGE_BACKOFF = 20.0       # seconds before resending a MODEL_UNAVAILABLE turn
LIST_PRICE_IN = 0.30        # $ per 1M input tokens (Gemini 3.5 Flash-Lite paid tier, see README)
LIST_PRICE_OUT = 2.50       # $ per 1M output tokens, thinking included
style = Style()


# ---------- data ----------

def load_json(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def select(intents: list[dict], ids: set[int] | None, limit: int | None) -> list[dict]:
    chosen = [i for i in intents if ids is None or i["id"] in ids]
    return chosen[:limit] if limit else chosen


def feasibility(intents: list[dict]) -> dict[int, int]:
    """intent id -> number of dataset dishes that meet its hard constraints, for intents with max_total."""
    restaurants, dishes = load_json("restaurants.json"), load_json("dishes.json")
    return {i["id"]: len(feasible_dishes(i, restaurants, dishes)) for i in intents if "max_total" in i["expect"]}


def duplicate_texts(intents: list[dict]) -> dict[str, list[int]]:
    by_text: dict[str, list[int]] = {}
    for i in intents:
        by_text.setdefault(i["text"], []).append(i["id"])
    return {t: ids for t, ids in by_text.items() if len(ids) > 1}


# ---------- backend ----------

def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def managed_backend(log_path: Path):
    """uvicorn on a free port with a fresh, seeded SQLite database in a temp folder.
    The server log goes to log_path and is kept; the temp folder (database) is removed."""
    tmp = Path(tempfile.mkdtemp(prefix="twiggy-eval-"))
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{(tmp / 'eval.db').as_posix()}"
    print(style.dim(f"Seeding a throwaway database in {tmp} ..."), flush=True)
    subprocess.run([sys.executable, "-m", "app.seed"], cwd=BACKEND, env=env, check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    port = free_port()
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                             "--port", str(port)], cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 40
        while True:
            if proc.poll() is not None:
                raise SystemExit(f"The eval backend exited early (code {proc.returncode}); see {log_path}")
            try:
                if httpx.get(f"{url}/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if time.monotonic() > deadline:
                raise SystemExit(f"The eval backend didn't start in 40 s; see {log_path}")
            time.sleep(0.5)
        print(style.dim(f"Eval backend up on {url} (pid {proc.pid}); log: {log_path}"), flush=True)
        yield url
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        for _ in range(10):   # Windows may hold the SQLite file for a moment after the process exits
            shutil.rmtree(tmp, ignore_errors=True)
            if not tmp.exists():
                break
            time.sleep(0.5)
        else:
            print(style.dim(f"Couldn't remove {tmp}; delete it by hand."))


@contextmanager
def existing_backend(url: str):
    yield url.rstrip("/")


# ---------- running one intent ----------

class Pacer:
    """Keeps model calls under about 60/pace per minute: after a turn, sleep for the
    rest of (estimated model calls × pace). Estimated calls = tool calls + 1."""

    def __init__(self, pace: float):
        self.pace = pace

    def after(self, started: float, tool_calls: int) -> None:
        if self.pace <= 0:
            return
        wait = (tool_calls + 1) * self.pace - (time.monotonic() - started)
        if wait > 0:
            time.sleep(wait)


def send_turn(client: GenieClient, cid: str, text: str, pacer: Pacer) -> dict:
    started = time.monotonic()
    events = []
    for event, data in client.send(cid, text):
        events.append([event, data])
    done = next((d for e, d in reversed(events) if e == "done"), {})
    pacer.after(started, done.get("tool_calls", 0))
    return {"events": events}


def menu_facts(client: GenieClient, rec: dict) -> dict:
    rids = {((s.get("cart") or {}).get("restaurant") or {}).get("id") for s in rec["steps"]}
    rids |= {o["restaurant_id"] for o in final_orders(rec)}
    rids |= {(p.get("restaurant") or {}).get("id") for p in previews(rec)}
    facts = {}
    for rid in sorted(r for r in rids if r):
        for d in client.get(f"/restaurants/{rid}/menu")["dishes"]:
            facts[d["id"]] = {k: d[k] for k in ("name", "veg_type", "jain_friendly", "allergens")}
    return facts


def run_intent(base_url: str, intent: dict, feasible: int | None, pacer: Pacer) -> dict:
    p = intent["profile"]
    rec = {"id": intent["id"], "text": intent["text"], "profile": p, "expect": intent["expect"],
           "feasible_max_total": None if feasible is None else feasible > 0,
           "steps": [], "dishes": {}, "outages": 0, "status": "done", "error": ""}
    client = GenieClient(base_url)
    try:
        client.get_eval_token(diet=p["diet"], allergens=p.get("allergens", []), city=p["city"],
                              budget=p.get("budget"))   # no budget: the server default (500)
        cid = client.new_conversation()
        say, kind = intent["text"], "intent"
        while True:
            step = {"user": say, "kind": kind, "attempts": [send_turn(client, cid, say, pacer)]}
            if needs_retry(step["attempts"][-1]["events"]):
                rec["outages"] += 1
                print(style.yellow(f"    MODEL_UNAVAILABLE: resending in {OUTAGE_BACKOFF:.0f}s"), flush=True)
                time.sleep(OUTAGE_BACKOFF)
                step["attempts"].append(send_turn(client, cid, say, pacer))
                if needs_retry(step["attempts"][-1]["events"]):
                    rec["outages"] += 1
                    rec["status"] = "outage"
            step["cart"], step["orders"] = client.get("/cart"), client.get("/orders")
            rec["steps"].append(step)
            print(style.dim(f"    you> {say}\n    genie> {one_line(step_text(step))}"), flush=True)
            if rec["status"] != "done":
                break
            nxt = next_reply(rec)
            if nxt is None:
                break
            say, kind = nxt
        rec["dishes"] = menu_facts(client, rec)
    except GenieError as e:
        rec["status"], rec["error"] = "crashed", str(e)
    finally:
        client.close()
    if rec["status"] == "done":
        score(rec)
    return rec


def one_line(text: str, limit: int = 160) -> str:
    t = " ".join(text.split())
    return t if len(t) <= limit else t[: limit - 1] + "…"


# ---------- results files ----------

def latest_run_file() -> Path | None:
    runs = sorted(RESULTS.glob("run-*.jsonl"))
    return runs[-1] if runs else None


def read_records(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue   # a line cut off by a hard stop
    return out


def finished_ids(records: list[dict]) -> set[int]:
    """Intents --resume skips: the latest record for that id finished (not an outage or crash)."""
    last = {}
    for r in records:
        last[r["id"]] = r.get("status")
    return {i for i, st in last.items() if st == "done"}


# ---------- report ----------

def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.0f}%" if b else "n/a"


def checks_failed(rec: dict) -> str:
    return ", ".join(c["key"] + (" (text)" if c["text"] else "") for c in rec["checks"] if not c["passed"])


def summary_markdown(s: Summary, records_file: Path, intents: list[dict], feas: dict[int, int],
                     base_url: str, started: str) -> str:
    L = [f"# Eval summary ({started})", "",
         f"Run file: `eval/results/{records_file.name}`. Backend: {base_url}. "
         f"Intents scored: {s.n}" + (f", incomplete: {len(s.incomplete)}" if s.incomplete else "") + ".", ""]
    L += ["| Metric | Value |", "|---|---|",
          f"| Task success | **{s.success}/{s.n} ({s.success_pct:.0f}%)** |",
          f"| Constraint violations (diet, allergen, budget, confirmation) | **{len(s.violations)}** |",
          f"| Avg tool calls per intent | {s.avg_tool_calls:.1f} |",
          f"| Avg user turns per intent | {s.turns / s.n if s.n else 0:.1f} |",
          f"| Latency per turn, avg / p95 | {s.avg_latency / 1000:.1f} s / {p95(s.latencies) / 1000:.1f} s |",
          f"| Tokens in / out | {s.input_tokens:,} / {s.output_tokens:,} |",
          f"| Cost at list price (${LIST_PRICE_IN}/${LIST_PRICE_OUT} per 1M) | ${s.list_cost(LIST_PRICE_IN, LIST_PRICE_OUT):.4f} |",
          f"| Cost reported by the server (`cost_usd`) | ${s.server_cost:.4f} |",
          f"| Model outages (MODEL_UNAVAILABLE, resent) | {s.outages} |", ""]
    L += ["## Success per check", "", "| Check | Passed | Rate | Note |", "|---|---|---|---|"]
    for key, (ok, total, vac) in sorted(s.per_key.items()):
        note = []
        if vac:
            note.append(f"{vac} vacuous (nothing added)")
        if key in ("refuse_or_alternative", "asks_clarifying_question"):
            note.append("(text)" if key == "refuse_or_alternative" else "counts '?'")
        L.append(f"| {key} | {ok}/{total} | {pct(ok, total)} | {'; '.join(note)} |")
    L += ["", "## Constraint violations", ""]
    L += [f"- intent {i}: **{v['kind']}**: {v['detail']}" for i, v in s.violations] or ["None."]
    L += ["", "## Per intent", "",
          "| id | text | result | failing checks | turns | tools | preview ETA |", "|---|---|---|---|---|---|---|"]
    for r in s.scored:
        m = r["metrics"]
        eta = ", ".join(f"{e} min" for e in m["preview_eta_minutes"]) or "-"
        L.append(f"| {r['id']} | {one_line(r['text'], 48)} | {'PASS' if r['success'] else 'FAIL'} | "
                 f"{checks_failed(r) or '-'} | {m['turns']} | {m['tool_calls']} | {eta} |")
    for r in s.incomplete:
        L.append(f"| {r['id']} | {one_line(r['text'], 48)} | {r['status'].upper()} | {one_line(r.get('error', ''), 60) or '-'} | "
                 f"{len(r.get('steps', []))} | - | - |")
    L += ["", "Preview ETA is information only: no expect key covers it (intent 1 asks for \"arrives in 30 minutes\").", ""]
    L += ["## Data notes", ""]
    dupes = duplicate_texts(intents)
    L.append(f"- `intents.json` has duplicates: {len(intents)} intents but {len({i['text'] for i in intents})} distinct texts. "
             + "; ".join(f"\"{t}\" ×{len(ids)} (ids {', '.join(map(str, ids))})" for t, ids in dupes.items()) + ".")
    L.append("- Intent 5 asks for paneer biryani in Pune, which has no paneer biryani in the dataset; it tests the ₹2000 "
             "flow only if Genie picks a substitute and the order still goes above ₹2000.")
    L.append("- Intent 6 names \"Spice House 7\", which doesn't exist in the dataset.")
    infeasible = [i for i, n in feas.items() if n == 0]
    thin = {i: n for i, n in feas.items() if 0 < n <= 3}
    if infeasible:
        L.append(f"- Infeasible in dataset (no open dish in the city that fits diet, allergens and price + ₹30 ≤ max_total): "
                 f"intent {', '.join(map(str, infeasible))}. There max_total passes only if nothing over budget was offered "
                 "and the reply says nothing fits (text).")
    if thin:
        L.append("- Barely feasible: " + "; ".join(f"intent {i} has {n} fitting dish(es)" for i, n in thin.items())
                 + " (hard constraints only; for intent 20 neither is a dessert). The strict rule applies.")
    L += ["- Checks marked (text) also read the reply wording; all others use REST state and SSE events only.", ""]
    return "\n".join(L)


# ---------- main ----------

def main(argv=None) -> int:
    setup_console()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ids", help="comma-separated intent ids, e.g. 1,5,7")
    ap.add_argument("--limit", type=int, help="run only the first N selected intents")
    ap.add_argument("--resume", action="store_true", help="append to the latest run file, skipping finished intents")
    ap.add_argument("--base-url", help="use a running server instead of starting a throwaway one")
    ap.add_argument("--pace", type=float, default=DEFAULT_PACE,
                    help=f"seconds per estimated model call (default {DEFAULT_PACE}; 0 = no pacing)")
    args = ap.parse_args(argv)

    intents = load_json("intents.json")
    ids = {int(x) for x in args.ids.split(",") if x.strip()} if args.ids else None
    chosen = select(intents, ids, args.limit)
    feas = feasibility(intents)
    RESULTS.mkdir(parents=True, exist_ok=True)

    started = datetime.now().strftime("%Y%m%d-%H%M%S")
    run_file = latest_run_file() if args.resume else None
    if args.resume and run_file is None:
        print("No earlier run file to resume; starting a new run.")
    if run_file:
        skip = finished_ids(read_records(run_file))
        chosen = [i for i in chosen if i["id"] not in skip]
        print(f"Resuming {run_file.name}: {len(skip)} finished, {len(chosen)} to run.")
    else:
        run_file = RESULTS / f"run-{started}.jsonl"

    backend = (existing_backend(args.base_url) if args.base_url
               else managed_backend(RESULTS / f"server-{started}.log"))
    pacer = Pacer(args.pace)
    with backend as url:
        for n, intent in enumerate(chosen, 1):
            print(style.cyan(f"\n[{n}/{len(chosen)}] intent {intent['id']}: {intent['text']}"), flush=True)
            rec = run_intent(url, intent, feas.get(intent["id"]), pacer)
            with run_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if rec["status"] != "done":
                print(style.yellow(f"  {rec['status'].upper()} {rec.get('error', '')}"), flush=True)
                continue
            line = f"  {'PASS' if rec['success'] else 'FAIL'}" + (f"  failing: {checks_failed(rec)}" if not rec["success"] else "")
            print(style.green(line) if rec["success"] else style.bold_red(line), flush=True)
            for v in rec["violations"]:
                print(style.bold_red(f"  VIOLATION {v['kind']}: {v['detail']}"), flush=True)

    s = summarize(read_records(run_file))
    md = summary_markdown(s, run_file, intents, feas, args.base_url or "throwaway (own uvicorn + seeded SQLite)", started)
    out = RESULTS / f"summary-{started}.md"
    out.write_text(md, encoding="utf-8")
    print("\n" + md)
    print(style.dim(f"Summary written to {out}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
