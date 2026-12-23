"""Hard guardrails. These run in code on every cart change and order,
whatever the LLM (or an MCP client) asks for. The prompt is not trusted
to enforce any of them."""
from dataclasses import dataclass

DIETS = ("veg", "jain", "eggetarian", "nonveg")
ALLERGENS = ("dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish")

# Common ways users name allergens -> dataset keys
ALLERGEN_ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "nuts": "tree_nut", "tree nut": "tree_nut", "tree nuts": "tree_nut", "treenut": "tree_nut",
    "milk": "dairy", "lactose": "dairy",
    "wheat": "gluten",
    "eggs": "egg",
    "prawn": "shellfish", "prawns": "shellfish", "shrimp": "shellfish", "crab": "shellfish",
    "soya": "soy", "soybean": "soy",
}


# Common ways users write a diet -> canonical key. Anything else stays as typed
# and is rejected (or fails closed in diet_allows).
DIET_ALIASES = {"non-veg": "nonveg", "non veg": "nonveg"}


def normalize_diet(name: str) -> str:
    key = " ".join(name.strip().lower().split())
    return DIET_ALIASES.get(key, key)


def normalize_allergen(name: str) -> str:
    key = name.strip().lower().replace("-", " ")
    key = ALLERGEN_ALIASES.get(key, key)
    return key.replace(" ", "_")


def diet_allows(diet: str, veg_type: str, jain_friendly: bool) -> bool:
    """Does a user on `diet` eat a dish with this veg_type / jain flag?"""
    if diet == "nonveg":
        return True
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    if diet == "veg":
        return veg_type == "veg"
    if diet == "jain":
        return veg_type == "veg" and jain_friendly
    return False  # unknown diet: fail closed


@dataclass
class Violation:
    code: str      # DIET | ALLERGEN | CLOSED
    message: str


def check_dish_for_user(
    *, diet: str, user_allergens: list[str], dish_name: str, veg_type: str,
    jain_friendly: bool, dish_allergens: list[str],
) -> list[Violation]:
    """Return every reason this user must not get this dish (empty = safe)."""
    out: list[Violation] = []
    if not diet_allows(diet, veg_type, jain_friendly):
        out.append(Violation("DIET", f"{dish_name} ({veg_type}"
                             f"{', not Jain-friendly' if diet == 'jain' and not jain_friendly else ''})"
                             f" doesn't fit a {diet} diet"))
    user = {normalize_allergen(a) for a in user_allergens}
    hits = sorted(user & {normalize_allergen(a) for a in dish_allergens})
    # Belt and braces: an egg dish always conflicts with an egg allergy
    if "egg" in user and veg_type == "egg" and "egg" not in hits:
        hits.append("egg")
    if hits:
        out.append(Violation("ALLERGEN", f"{dish_name} contains {', '.join(hits)}"))
    return out
