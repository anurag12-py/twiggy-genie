
"""Recommendation and restaurant comparison engine for Twiggy Genie."""

import billing as billing_engine

import json
import re
from pathlib import Path
from collections import defaultdict
from datetime import datetime, timezone, timedelta

import commerce as c
import food_context as fc
import time


ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


# ==========================================
# LOAD METADATA
# ==========================================

def load_metadata(filename, key):

    records = json.loads(
        (DATA / filename).read_text(encoding="utf-8")
    )

    return {
        record[key]: record
        for record in records
    }


RESTAURANT_META = load_metadata(
    "restaurant_metadata.json",
    "restaurant_id"
)

DISH_META = load_metadata(
    "dish_metadata.json",
    "dish_id"
)


# ==========================================
# DISH GROUPING
# ==========================================

def base_name(dish):

    metadata = DISH_META.get(dish["id"], {})

    return metadata.get(
        "base_name",
        re.sub(r"\s*\([^)]*\)$", "", dish["name"])
    ).strip()


# ==========================================
# TIME CONTEXT
# ==========================================

def get_time_context():

    india_timezone = timezone(
        timedelta(hours=5, minutes=30)
    )

    current = datetime.now(india_timezone)
    hour = current.hour

    if 6 <= hour < 11:
        meal = "breakfast"

    elif 11 <= hour < 15:
        meal = "lunch"

    elif 15 <= hour < 19:
        meal = "snacks"

    elif 19 <= hour < 23:
        meal = "dinner"

    else:
        meal = "late_night"

    return {
        "time": current.strftime("%I:%M %p"),
        "hour": hour,
        "meal": meal
    }


# ==========================================
# PRICE AND OFFER CALCULATION
# ==========================================

def calculate_price(dish, quantity=1):

    return billing_engine.quote_dish(
        dish,
        quantity
    )



# ==========================================
# FILTER ELIGIBLE DISHES
# ==========================================

def eligible_dishes(
    profile,
    budget=None,
    diet=None,
    min_spice=None,
    max_spice=None,
    max_eta_minutes=None,
    exclude_allergens=None,
    cuisine=None,
    query=None,
    quantity=1
):

    if type(quantity) is not int or not 1 <= quantity <= 100:
        raise ValueError("Invalid quantity")

    budget = min(
        profile["budget"],
        budget if budget is not None else profile["budget"]
    )

    if budget < 1:
        raise ValueError("Budget must be positive")

    if diet not in (None, "veg", "jain", "eggetarian", "nonveg"):
        raise ValueError("Unknown diet")

    excluded = [
        c.allergen(a)
        for a in (exclude_allergens or [])
    ]

    if set(excluded) - c.ALLERGENS:
        raise ValueError("Unknown allergen")

    results = []

    for dish in c.DISHES.values():

        restaurant = c.RESTAURANTS.get(
            dish["restaurant_id"]
        )

        if not restaurant:
            continue

        if not restaurant["is_open"]:
            continue

        if restaurant["city"] != profile["city"]:
            continue

        metadata = DISH_META.get(dish["id"], {})

        if not metadata.get("is_available", True):
            continue

        # Explicit nonveg requests require nonveg dishes.

        if diet == "nonveg" and dish["veg_type"] != "nonveg":
            continue

        if not c.compatible(
            dish,
            profile,
            diet,
            excluded
        ):
            continue

        if cuisine and cuisine.lower() not in (
            restaurant["cuisine"].lower()
        ):
            continue

        if query and query.strip().casefold() != (
            base_name(dish).casefold()
        ):
            continue

        if min_spice is not None:
            if dish["spice_level"] < min_spice:
                continue

        if max_spice is not None:
            if dish["spice_level"] > max_spice:
                continue

        eta = c.eta(dish, profile)

        if max_eta_minutes is not None:
            if eta > max_eta_minutes:
                continue

        pricing = calculate_price(dish, quantity)

        if not pricing["minimum_order_met"]:
            continue

        if pricing["estimated_total"] > budget:
            continue

        if pricing["subtotal"] > budget:
            continue

        restaurant_metadata = RESTAURANT_META.get(
            restaurant["id"], {}
        )

        result = {
            **c.item_view(dish, profile),

            "base_name": base_name(dish),

            "restaurant_rating": restaurant["rating"],

            "review_count": restaurant_metadata.get(
                "review_count", 0
            ),

            "reviews": restaurant_metadata.get(
                "reviews", []
            ),

            "offers": restaurant_metadata.get(
                "offers", []
            ),

            "meal_types": metadata.get(
                "meal_types", []
            ),

            "weather_tags": metadata.get(
                "weather_tags", []
            ),

            "pricing": pricing,

            "is_simulated": True
        }

        results.append(result)

    return results


# ==========================================
# RECOMMENDATION RANKING
# ==========================================

def recommendation_score(
    dish,
    meal=None,
    weather=None
):

    score = (
        dish["rating"] * 10
        + dish["restaurant_rating"] * 5
        - dish["pricing"]["estimated_total"] * 0.02
        - dish["eta_minutes"] * 0.1
    )

    # Context bonuses do not override eligibility.

    meal_tags = {meal} if meal else set()

    if meal == "snacks":
        meal_tags.add("evening")

    if meal == "late_night":
        meal_tags.update({
            "snacks",
            "evening",
            "dinner"
        })

    if meal_tags.intersection(dish.get("meal_types", [])):
        score += 8

    weather_tags = (
        {weather} if isinstance(weather, str)
        else set(weather or [])
    )

    if weather_tags.intersection(dish.get("weather_tags", [])):
        score += 8

    return score


# ==========================================
# STAGE 1: RECOMMEND UNIQUE FOOD TYPES
# ==========================================

def recommend_food(
    profile,
    limit=5,
    weather=None,
    excluded_names=None,
    **filters
):

    candidates = eligible_dishes(
        profile,
        **filters
    )

    meal = get_time_context()["meal"]

    # Fetch live weather after strict food filtering.

    if weather is None and candidates:

        current_weather = fc.get_weather(
            profile["city"]
        )

        weather = current_weather.get(
            "weather_tags",
            []
        )
    excluded = {
        name.strip().casefold()
        for name in (excluded_names or [])
    }

    grouped = defaultdict(list)

    for dish in candidates:

        name = dish["base_name"].casefold()

        if name not in excluded:
            grouped[name].append(dish)

    recommendations = []

    for dishes in grouped.values():

        best = max(
            dishes,
            key=lambda d: recommendation_score(
                d, meal, weather
            )
        )

        recommendations.append({
            "name": best["base_name"],

            "starting_price": min(
                d["price"] for d in dishes
            ),

            "estimated_total_from": min(
                d["pricing"]["estimated_total"]
                for d in dishes
            ),

            "restaurant_count": len({
                d["restaurant_id"] for d in dishes
            }),

            "veg_type": best["veg_type"],
            "spice_level": best["spice_level"],

            "score": round(
                recommendation_score(
                    best, meal, weather
                ),
                2
            )
        })

    recommendations.sort(
        key=lambda d: d["score"],
        reverse=True
    )

    return recommendations[:max(1, min(limit, 25))]


# ==========================================
# STAGE 2: COMPARE RESTAURANTS
# ==========================================

def compare_restaurants(
    profile,
    dish_name,
    sort_by="recommended",
    **filters
):

    filters = dict(filters)
    filters.pop("query", None)

    candidates = eligible_dishes(
        profile,
        query=dish_name,
        **filters
    )

    restaurants = defaultdict(list)

    for dish in candidates:
        restaurants[dish["restaurant_id"]].append(dish)

    results = []

    for dishes in restaurants.values():

        best = min(
            dishes,
            key=lambda d: (
                d["pricing"]["estimated_total"],
                -d["rating"]
            )
        )

        results.append(best)

    if sort_by == "price":

        results.sort(
            key=lambda d: d["pricing"]["estimated_total"]
        )

    elif sort_by == "rating":

        results.sort(
            key=lambda d: d["restaurant_rating"],
            reverse=True
        )

    elif sort_by == "fastest":

        results.sort(
            key=lambda d: d["eta_minutes"]
        )

    elif sort_by == "offers":

        results.sort(
            key=lambda d: d["pricing"]["discount"],
            reverse=True
        )

    else:

        results.sort(
            key=recommendation_score,
            reverse=True
        )

    return results


# TWIGGY SMART CONTEXT V1

def recommendation_context_summary(profile):

    meal = get_time_context()
    city = profile["city"]

    summary = (
        f"Local time in {city}: {meal['time']} "
        f"({meal['meal'].replace('_', ' ').title()})."
    )

    cached = fc.WEATHER_CACHE.get(city)

    if cached and time.monotonic() - cached[0] < fc.CACHE_TTL:

        weather = cached[1]

        if weather.get("available"):

            summary += (
                f" Current weather: "
                f"{weather['temperature']:.1f}°C, "
                f"{weather['condition']} (Open-Meteo)."
            )

            if weather.get("weather_tags"):

                summary += (
                    " Matching meal and weather tags "
                    "receive ranking bonuses."
                )

            else:

                summary += (
                    " Meal-time matches receive a ranking bonus."
                )

            return summary

    return summary + (
        " Live weather not used; "
        "meal-time ranking still applies."
    )
