"""An empty search_restaurants result lists the cuisines the city does have for this
user, so the agent stops guessing dish names (eval intent 20: 12 dessert-name guesses
in Mumbai, which has no dessert restaurant, until the tool limit)."""
import json

import pytest

from app.agent.loop import ToolOutcome, summarize
from app.agent.prompt import SYSTEM_PROMPT
from tests.mcp_util import ok, started

pytestmark = pytest.mark.anyio
DATA = __import__("pathlib").Path(__file__).resolve().parents[1] / "data"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(seeded_db, settings_env):
    from app.main import create_app

    return create_app()


def expected_cuisines(city: str, diet_ok, bad_allergens: set[str], *, max_total: int | None = None,
                      qty: int = 1, max_price: int | None = None, min_rating: float | None = None) -> list[str]:
    """Straight from the dataset: open restaurants in the city with at least one safe dish
    that meets the same hard limits (price × qty + ₹30 delivery ≤ max_total, ...)."""
    rs = {r["id"]: r for r in json.loads((DATA / "restaurants.json").read_text(encoding="utf-8"))}
    dishes = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))

    def fits(d):
        r = rs[d["restaurant_id"]]
        return (r["city"] == city and r["is_open"] and diet_ok(d) and not (bad_allergens & set(d["allergens"]))
                and (max_total is None or d["price"] * qty + 30 <= max_total)
                and (max_price is None or d["price"] <= max_price)
                and (min_rating is None or r["rating"] >= min_rating))
    return sorted({rs[d["restaurant_id"]]["cuisine"] for d in dishes if fits(d)})


VEG = lambda d: d["veg_type"] == "veg"  # noqa: E731


async def test_empty_search_lists_available_cuisines(app):
    async with started(app) as h:
        token = await h.token(diet="veg", allergens=["tree_nut"], city="Mumbai")
        async with h.session(token) as s:
            empty = ok(await s.call_tool("search_restaurants", {"query": "kulfi", "max_total": 150}))
            assert empty["restaurants"] == []
            want = expected_cuisines("Mumbai", VEG, {"tree_nut"}, max_total=150)
            assert empty["available_cuisines"] == want == ["Street Food"]   # only Bhel Puri / Vada Pav fit

            found = ok(await s.call_tool("search_restaurants", {"cuisine": want[0], "max_total": 150}))
            assert found["restaurants"] and found.get("available_cuisines") is None

            # without the budget, the same empty search lists every cuisine with a safe dish
            unbounded = ok(await s.call_tool("search_restaurants", {"query": "kulfi"}))
            assert unbounded["available_cuisines"] == expected_cuisines("Mumbai", VEG, {"tree_nut"})
            assert len(unbounded["available_cuisines"]) > 1


async def test_intent_34_nothing_in_the_city_fits_the_budget(app):
    """Hyderabad, veg, tree-nut allergy, under ₹150: no dish in the dataset fits, so the
    list is empty and the agent can't be pointed at a cuisine that breaks the budget
    (Run 2 offered South Indian and ordered a ₹214 dosa)."""
    async with started(app) as h:
        token = await h.token(diet="veg", allergens=["tree_nut"], city="Hyderabad")
        async with h.session(token) as s:
            for args in ({"query": "dessert", "max_total": 150, "veg_only": True}, {"max_total": 150}):
                empty = ok(await s.call_tool("search_restaurants", args))
                assert empty["restaurants"] == [] and empty["available_cuisines"] == []


async def test_available_cuisines_keep_qty_price_rating_and_eta_limits(app):
    async with started(app) as h:
        token = await h.token(diet="nonveg", allergens=[], city="Delhi")
        async with h.session(token) as s:
            r = ok(await s.call_tool("search_restaurants", {"query": "no such dish xyz", "max_total": 500, "qty": 2}))
            assert r["available_cuisines"] == expected_cuisines("Delhi", lambda d: True, set(), max_total=500, qty=2)
            r = ok(await s.call_tool("search_restaurants", {"query": "no such dish xyz", "max_price": 120,
                                                            "min_rating": 4.5}))
            assert r["available_cuisines"] == expected_cuisines("Delhi", lambda d: True, set(),
                                                                max_price=120, min_rating=4.5)
            r = ok(await s.call_tool("search_restaurants", {"query": "no such dish xyz", "max_eta_minutes": 1}))
            assert r["available_cuisines"] == []   # nothing arrives in a minute


async def test_available_cuisines_follow_the_city_argument_and_the_user_rules(app):
    async with started(app) as h:
        token = await h.token(diet="nonveg", allergens=[], city="Bengaluru")
        async with h.session(token) as s:
            empty = ok(await s.call_tool("search_restaurants", {"query": "no such dish xyz", "city": "Hyderabad"}))
            assert empty["available_cuisines"] == expected_cuisines("Hyderabad", lambda d: True, set())
        veg = await h.token(diet="veg", allergens=[], city="Hyderabad")
        async with h.session(veg) as s:
            empty = ok(await s.call_tool("search_restaurants", {"query": "no such dish xyz"}))
            assert empty["available_cuisines"] == expected_cuisines("Hyderabad", lambda d: d["veg_type"] == "veg", set())


async def test_tool_schema_documents_available_cuisines(app):
    async with started(app) as h:
        async with h.session() as s:
            tool = next(t for t in (await s.list_tools()).tools if t.name == "search_restaurants")
            assert "available_cuisines" in json.dumps(tool.output_schema)
            assert "available_cuisines" in tool.description


def test_ui_summary_of_an_empty_search():
    empty = ToolOutcome(ok=True, result={"restaurants": [], "available_cuisines": ["Biryani", "Healthy"]})
    assert summarize("search_restaurants", empty) == "0 restaurants (available here: Biryani, Healthy)"
    none = ToolOutcome(ok=True, result={"restaurants": [], "available_cuisines": []})
    assert summarize("search_restaurants", none) == "0 restaurants (available here: none)"
    some = ToolOutcome(ok=True, result={"restaurants": [{"id": "R1"}], "available_cuisines": None})
    assert summarize("search_restaurants", some) == "1 restaurants"


def test_prompt_rules_from_the_eval_failures():
    p = SYSTEM_PROMPT
    assert "single sentence with one question mark" in p                     # intent 4
    assert "first one you offered" in p and "anything is" in p                # intent 20, turn 2
    assert "After two searches that return no restaurants" in p and "available_cuisines" in p
    assert "A neutral answer never relaxes a budget, diet or allergen the user stated" in p   # intent 34
    assert "If available_cuisines is empty" in p and "ask whether to raise the budget" in p
    assert "Both preview_order and place_order are blocked" in p and "is not a new budget" in p  # intent 34, Run 3
