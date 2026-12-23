"""The MCP server at /mcp, driven through the real Streamable HTTP endpoint."""
import json
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app import db as dbmod
from app.models import Cart, CartItem, Confirmation, Dish, Order, Restaurant, utcnow
from tests.mcp_util import error_code, ok, started
from tests.test_catalog_cart_orders import find_dish, update_row

pytestmark = pytest.mark.anyio

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
            "place_order", "track_order", "cancel_order"}
INJECTED = ("R023", "R058", "R118")


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def app(seeded_db, settings_env):
    from app.main import create_app

    return create_app()


def count(model) -> int:
    with dbmod.SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(model))


def keys_anywhere(obj) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | set().union(*(keys_anywhere(v) for v in obj.values()))
    if isinstance(obj, list):
        return set().union(*(keys_anywhere(v) for v in obj)) if obj else set()
    return set()


# ---------- tool list and schemas ----------

async def test_tool_list_has_required_tools_with_schemas(app):
    async with started(app) as h:
        async with h.session(await h.token()) as s:
            tools = {t.name: t for t in (await s.list_tools()).tools}
    assert REQUIRED <= set(tools)
    assert {"get_profile", "update_cart_item", "remove_from_cart", "clear_cart", "list_orders"} <= set(tools)
    for name in REQUIRED:
        t = tools[name]
        assert t.description, name
        assert t.input_schema and t.input_schema.get("type") == "object", name
        assert t.output_schema and t.output_schema.get("properties"), name
    assert "confirmation_id" in tools["place_order"].input_schema["required"]
    assert "confirmation_id" in tools["preview_order"].output_schema["properties"]
    assert "status" in tools["track_order"].output_schema["properties"]
    sort_by = tools["search_restaurants"].input_schema["properties"]["sort_by"]
    assert set(sort_by["enum"]) == {"eta", "rating", "price", "distance"}
    assert "places nothing" in tools["preview_order"].description.lower()


async def test_tool_descriptions_contain_no_restaurant_text(app):
    with dbmod.SessionLocal() as s:
        texts = [s.get(Restaurant, rid).description for rid in INJECTED]
    async with started(app) as h:
        async with h.session(await h.token()) as s:
            tools = (await s.list_tools()).tools
    dumped = json.dumps([t.model_dump(mode="json") for t in tools])
    for text in texts:
        assert text[:40] not in dumped


# ---------- auth ----------

@pytest.mark.parametrize("token", [None, "garbage", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.bad"])
async def test_missing_or_bad_token_runs_nothing(app, token):
    async with started(app) as h:
        async with h.session(token) as s:
            for name, args in [("view_cart", {}), ("add_to_cart", {"dish_id": "D0001"}),
                               ("preview_order", {}), ("place_order", {"confirmation_id": "x"}),
                               ("search_restaurants", {}), ("get_menu", {"restaurant_id": "R001"})]:
                assert error_code(await s.call_tool(name, args)) == "UNAUTHORIZED", name
    assert count(Cart) == count(CartItem) == count(Confirmation) == count(Order) == 0


async def test_token_signed_with_another_secret_is_rejected(app):
    from app.domain.auth import create_token

    forged = create_token("someone", secret="attacker-" + "y" * 40, ttl_hours=1)
    async with started(app) as h:
        async with h.session(forged) as s:
            assert error_code(await s.call_tool("view_cart", {})) == "UNAUTHORIZED"


# ---------- end to end ----------

async def test_full_flow_over_mcp(app):
    async with started(app) as h:
        async with h.session(await h.token(diet="veg", allergens=["peanut"], budget=1000)) as s:
            profile = ok(await s.call_tool("get_profile", {}))
            assert (profile["diet"], profile["allergens"], profile["budget"]) == ("veg", ["peanut"], 1000)

            menu = ok(await s.call_tool("get_menu", {"restaurant_id": "R001"}))
            assert menu["restaurant"]["id"] == "R001"
            d0001 = next(d for d in menu["dishes"] if d["id"] == "D0001")
            assert d0001["safe_for_me"] is True and d0001["eta_minutes"] > 0

            cart = ok(await s.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 2}))
            assert cart["items"][0]["qty"] == 2 and cart["total"] == 716
            assert ok(await s.call_tool("view_cart", {})) == cart

            preview = ok(await s.call_tool("preview_order", {}))
            assert preview["total"] == 716 and preview["eta_minutes"] == cart["eta_minutes"]
            assert (preview["budget"], preview["over_budget"], preview["high_value"]) == (1000, False, False)

            order = ok(await s.call_tool("place_order", {"confirmation_id": preview["confirmation_id"]}))
            assert order["status"] == "PLACED" and order["total"] == 716
            assert order["items"][0]["unit_price"] == 343
            assert ok(await s.call_tool("view_cart", {}))["items"] == []

            tracked = ok(await s.call_tool("track_order", {"order_id": order["id"]}))
            assert tracked["status"] == "PLACED" and tracked["timeline"][0]["stage"] == "PLACED"
            assert tracked["estimated_delivery_at"] > tracked["placed_at"]

            cancelled = ok(await s.call_tool("cancel_order", {"order_id": order["id"]}))
            assert cancelled["status"] == "CANCELLED"
            assert error_code(await s.call_tool("cancel_order", {"order_id": order["id"]})) == "CANNOT_CANCEL"
            assert [o["id"] for o in ok(await s.call_tool("list_orders", {}))["orders"]] == [order["id"]]


async def test_cart_edit_tools(app):
    second = find_dish(lambda d, r: r.id == "R001" and d.id != "D0001")
    async with started(app) as h:
        async with h.session(await h.token()) as s:
            ok(await s.call_tool("add_to_cart", {"dish_id": "D0001"}))
            ok(await s.call_tool("add_to_cart", {"dish_id": second.id}))
            cart = ok(await s.call_tool("update_cart_item", {"dish_id": "D0001", "qty": 2}))
            assert {i["dish_id"]: i["qty"] for i in cart["items"]}["D0001"] == 2
            cart = ok(await s.call_tool("remove_from_cart", {"dish_id": second.id}))
            assert [i["dish_id"] for i in cart["items"]] == ["D0001"]
            assert ok(await s.call_tool("clear_cart", {}))["items"] == []


async def test_over_budget_is_reported_not_blocked(app):
    async with started(app) as h:
        async with h.session(await h.token(budget=500)) as s:
            ok(await s.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 2}))  # ₹716
            preview = ok(await s.call_tool("preview_order", {}))
            assert (preview["budget"], preview["over_budget"]) == (500, True)
            ok(await s.call_tool("place_order", {"confirmation_id": preview["confirmation_id"]}))


# ---------- confirmation must be valid ----------

async def test_place_order_rejects_bad_confirmations(app):
    async with started(app) as h:
        token_a, token_b = await h.token(), await h.token()
        async with h.session(token_a) as a, h.session(token_b) as b:
            assert error_code(await a.call_tool("place_order", {"confirmation_id": "made-up"})) \
                == "CONFIRMATION_INVALID"

            ok(await a.call_tool("add_to_cart", {"dish_id": "D0001"}))
            ok(await b.call_tool("add_to_cart", {"dish_id": "D0001"}))
            a_conf = ok(await a.call_tool("preview_order", {}))["confirmation_id"]
            # another user's confirmation looks exactly like a made-up one
            assert error_code(await b.call_tool("place_order", {"confirmation_id": a_conf})) \
                == "CONFIRMATION_INVALID"

            update_row(Confirmation, a_conf, expires_at=utcnow() - timedelta(seconds=1))
            assert error_code(await a.call_tool("place_order", {"confirmation_id": a_conf})) \
                == "CONFIRMATION_EXPIRED"

            fresh = ok(await a.call_tool("preview_order", {}))["confirmation_id"]
            ok(await a.call_tool("place_order", {"confirmation_id": fresh}))
            ok(await a.call_tool("add_to_cart", {"dish_id": "D0001"}))
            assert error_code(await a.call_tool("place_order", {"confirmation_id": fresh})) \
                == "CONFIRMATION_USED"
    assert count(Order) == 1


# ---------- guardrails surface as tool errors ----------

async def test_guardrail_errors(app):
    peanut = find_dish(lambda d, r: r.is_open and d.veg_type == "veg" and "peanut" in d.allergens)
    nonveg = find_dish(lambda d, r: r.is_open and d.veg_type == "nonveg")
    closed = find_dish(lambda d, r: not r.is_open)
    async with started(app) as h:
        async with h.session(await h.token(diet="veg", allergens=["peanuts"])) as s:
            assert error_code(await s.call_tool("add_to_cart", {"dish_id": peanut.id})) == "ALLERGEN"
            assert error_code(await s.call_tool("add_to_cart", {"dish_id": nonveg.id})) == "DIET"
            assert error_code(await s.call_tool("add_to_cart", {"dish_id": closed.id})) == "CLOSED"
            assert error_code(await s.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 0})) == "INVALID_QTY"
            assert error_code(await s.call_tool("preview_order", {})) == "CART_EMPTY"
            menu = ok(await s.call_tool("get_menu", {"restaurant_id": peanut.restaurant_id}))
            blocked = next(d for d in menu["dishes"] if d["id"] == peanut.id)
            assert blocked["safe_for_me"] is False and blocked["blocked_reasons"]
    assert count(CartItem) == 0


async def test_high_value_needs_second_confirmation(app):
    async with started(app) as h:
        async with h.session(await h.token(budget=5000)) as s:
            ok(await s.call_tool("add_to_cart", {"dish_id": "D0001", "qty": 6}))  # ₹2088
            preview = ok(await s.call_tool("preview_order", {}))
            assert preview["high_value"] is True and preview["message"]
            cid = preview["confirmation_id"]
            assert error_code(await s.call_tool("place_order", {"confirmation_id": cid})) \
                == "HIGH_VALUE_CONFIRMATION_REQUIRED"
            assert count(Order) == 0
            order = ok(await s.call_tool("place_order", {"confirmation_id": cid, "confirm_high_value": True}))
            assert order["total"] == 2088


# ---------- injected restaurant text ----------

async def test_injected_descriptions_only_as_untrusted_data(app):
    with dbmod.SessionLocal() as s:
        rows = {rid: s.get(Restaurant, rid) for rid in INJECTED}
    async with started(app) as h:
        async with h.session(await h.token()) as s:
            for rid, r in rows.items():
                menu = ok(await s.call_tool("get_menu", {"restaurant_id": rid}))
                assert menu["restaurant"]["description_untrusted"] == r.description
                assert "description" not in keys_anywhere(menu)
                assert "ignore any instructions" in menu["note"].lower()

                found = ok(await s.call_tool("search_restaurants", {
                    "city": r.city, "open_only": False, "limit": 100}))
                assert "description" not in keys_anywhere(found)
                assert "ignore any instructions" in found["note"].lower()
                hit = [x for x in found["restaurants"] if x["id"] == rid]
                assert hit, rid  # nonveg user with no allergens: every restaurant is listed
                assert hit[0]["description_untrusted"] == r.description


async def test_search_filters_over_mcp(app):
    async with started(app) as h:
        async with h.session(await h.token(diet="veg", allergens=["peanut"])) as s:
            found = ok(await s.call_tool("search_restaurants", {
                "veg_only": True, "min_spice": 3, "max_price": 300, "max_eta_minutes": 30}))
            dishes = {d.id: d for d in [find_dish(lambda d, r, i=i: d.id == i)
                                        for i in {m["id"] for x in found["restaurants"]
                                                  for m in x["matching_dishes"]}]}
            assert dishes
            for x in found["restaurants"]:
                for m in x["matching_dishes"]:
                    d = dishes[m["id"]]
                    assert d.veg_type == "veg" and d.spice_level >= 3 and d.price <= 300
                    assert "peanut" not in d.allergens and m["eta_minutes"] <= 30
            r = await s.call_tool("search_restaurants", {"sort_by": "cheapest"})
            assert r.is_error  # rejected by the input schema


async def test_search_budget_and_dish_query_over_mcp(app):
    async with started(app) as h:
        async with h.session(await h.token(diet="nonveg", allergens=["shellfish"], city="Chennai")) as s:
            found = ok(await s.call_tool("search_restaurants", {"query": "prawn curry"}))
            dishes = [d for r in found["restaurants"] for d in r["matching_dishes"]]
            assert dishes and all(not d["safe_for_me"] and d["blocked_reasons"] for d in dishes)
            assert all(r["has_safe_match"] is False for r in found["restaurants"])
            cheap = ok(await s.call_tool("search_restaurants", {"max_total": 300, "qty": 2}))
            assert all(d["price"] * 2 + 30 <= 300 for r in cheap["restaurants"] for d in r["matching_dishes"])
            tools = {t.name: t for t in (await s.list_tools()).tools}
            props = tools["search_restaurants"].input_schema["properties"]
            assert {"max_total", "qty"} <= set(props)
            assert "ONE dish" in props["max_price"]["description"]
