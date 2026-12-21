"""Delivery ETA = prep time + travel time from restaurant to the user."""
import math

# City-centre coordinates, used when a user only gives a city (eval token users)
CITY_CENTRES = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}
CITY_ALIASES = {"bangalore": "bengaluru", "bombay": "mumbai", "new delhi": "delhi", "madras": "chennai"}

ROAD_FACTOR = 1.3        # roads are longer than the straight line
RIDER_SPEED_KMPH = 20.0  # average city speed for a delivery rider
PICKUP_MINUTES = 5       # handover at the restaurant


def canonical_city(city: str) -> str:
    c = city.strip().lower()
    c = CITY_ALIASES.get(c, c)
    if c not in CITY_CENTRES:
        raise ValueError(f"Twiggy doesn't deliver in {city!r} yet")
    return c.title()


def city_centre(city: str) -> tuple[float, float]:
    return CITY_CENTRES[canonical_city(city).lower()]


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def travel_minutes(distance_km: float) -> int:
    return math.ceil(distance_km * ROAD_FACTOR / RIDER_SPEED_KMPH * 60) + PICKUP_MINUTES


def eta_minutes(prep_minutes: int, distance_km: float) -> int:
    return prep_minutes + travel_minutes(distance_km)
