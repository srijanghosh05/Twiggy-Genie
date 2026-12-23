"""Chat with Genie in the terminal, against a running server and the real model.

    python -m scripts.genie_chat [--base-url http://localhost:8000] [--diet veg]
        [--allergens peanut,dairy] [--city Bengaluru] [--budget 500] [--token <JWT>]

Without --token a fresh eval user is created from the profile flags.
Commands: /new (new conversation), /cart, /orders, /quit.
"""
import argparse
import sys

from scripts.genie_client import DEFAULT_BASE_URL, GenieClient, GenieError, Style, fmt_cart, mask, render, setup_console

HELP = "Commands: /new  /cart  /orders  /quit"


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Chat with Genie against a running Twiggy server.")
    p.add_argument("--base-url", default=DEFAULT_BASE_URL)
    p.add_argument("--diet", default="veg")
    p.add_argument("--allergens", default="", help="comma-separated, e.g. peanut,dairy")
    p.add_argument("--city", default="Bengaluru")
    p.add_argument("--budget", type=int, default=500)
    p.add_argument("--token", help="an existing JWT (otherwise a fresh eval user is created)")
    return p.parse_args(argv)


def show_orders(orders: list[dict]) -> str:
    if not orders:
        return "no orders"
    return "\n".join(
        f"{o['id']}  {o['status']:<16} ₹{o['total']:<6} "
        + ", ".join(f"{i.get('name', i.get('dish_id'))} × {i.get('qty')}" for i in o.get("items", []))
        for o in orders)


def run_turn(client: GenieClient, cid: str, text: str, style: Style) -> None:
    streaming = False
    for event, data in client.send(cid, text):
        if event == "text_delta":
            if not streaming:
                print(style.cyan("genie> "), end="")
                streaming = True
            print(data.get("text", ""), end="", flush=True)
            continue
        if streaming:
            print()
            streaming = False
        print(render(event, data, style), flush=True)
    if streaming:
        print()


def main(argv=None) -> int:
    setup_console()
    args = parse_args(argv)
    style = Style()
    client = GenieClient(args.base_url, args.token)
    try:
        if not args.token:
            allergens = [a.strip() for a in args.allergens.split(",") if a.strip()]
            client.get_eval_token(diet=args.diet, allergens=allergens, city=args.city, budget=args.budget)
            print(style.dim(f"test user: {args.diet}, allergens {allergens or 'none'}, {args.city}, "
                            f"budget ₹{args.budget}"))
        profile = client.get("/auth/me")
        print(style.dim(f"token {mask(client.token)} · {profile.get('city')} · {profile.get('diet')}"))
        cid = client.new_conversation()
        print(style.dim(f"conversation {cid}. {HELP}"))
        while True:
            try:
                line = input("you> ").strip()
            except EOFError:
                break
            if not line:
                continue
            try:
                if line == "/quit":
                    break
                elif line == "/new":
                    cid = client.new_conversation()
                    print(style.dim(f"new conversation {cid}"))
                elif line == "/cart":
                    print(style.cyan(fmt_cart(client.get("/cart"))))
                elif line == "/orders":
                    print(show_orders(client.get("/orders")))
                elif line.startswith("/"):
                    print(HELP)
                else:
                    run_turn(client, cid, line, style)
            except GenieError as e:
                print(style.bold_red(str(e)))
    except GenieError as e:
        print(style.bold_red(str(e)), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
