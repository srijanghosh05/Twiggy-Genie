"""Checks shared by cart and orders. Every cart change, preview and order calls these."""
from app.domain.errors import DomainError
from app.domain.rules import Violation, check_dish_for_user
from app.models import Dish, Restaurant, User


def dish_violations(user: User, dish: Dish) -> list[Violation]:
    return check_dish_for_user(
        diet=user.diet, user_allergens=user.allergens or [], dish_name=dish.name,
        veg_type=dish.veg_type, jain_friendly=dish.jain_friendly,
        dish_allergens=dish.allergens or [],
    )


def enforce_dish_rules(user: User, dish: Dish) -> None:
    """Raise DIET or ALLERGEN with every reason in the message."""
    violations = dish_violations(user, dish)
    if violations:
        code = "DIET" if any(v.code == "DIET" for v in violations) else "ALLERGEN"
        raise DomainError(code, f"{dish.id} is blocked for you: " + "; ".join(v.message for v in violations))


def ensure_open(restaurant: Restaurant) -> None:
    if not restaurant.is_open:
        raise DomainError("CLOSED", f"{restaurant.name} ({restaurant.id}) is closed and can't take orders")
