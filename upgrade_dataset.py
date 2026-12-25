
import json
import random
import re
import shutil
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BACKUP = DATA / "backup_v1"

rng = random.Random(42)


def read_json(filename):
    return json.loads(
        (DATA / filename).read_text(encoding="utf-8")
    )


def save_json(filename, records):
    path = DATA / filename
    temporary = path.with_suffix(".tmp")

    temporary.write_text(
        json.dumps(records, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    temporary.replace(path)


def backup_dataset():
    BACKUP.mkdir(exist_ok=True)

    for filename in [
        "restaurants.json",
        "dishes.json",
        "intents.json",
        "DATASET.md"
    ]:
        source = DATA / filename
        destination = BACKUP / filename

        if source.exists() and not destination.exists():
            shutil.copy2(source, destination)

    print("Original dataset backed up.")


def upgrade_restaurants(restaurants):

    sample_reviews = [
        (5, "Enjoyed the food and packaging."),
        (4, "Good taste and portion size."),
        (4, "Food was packed neatly."),
        (3, "Average experience."),
        (5, "Would order again.")
    ]

    upgraded = []

    for restaurant in restaurants:

        discount = rng.choice([10, 15, 20, 25, 30])

        record = {
            "restaurant_id": restaurant["id"],
            "review_count": rng.randint(50, 2500),
            "delivery_fee": rng.choice([15, 20, 25, 30, 40]),
            "packaging_fee": rng.choice([0, 5, 10, 15]),
            "minimum_order": rng.choice([0, 99, 149]),
            "group_order_enabled": True,
            "image": None,
            "is_simulated": True,

            "offers": [
                {
                    "code": f"SAVE{discount}",
                    "discount_percent": discount,
                    "max_discount": rng.choice([50, 75, 100]),
                    "min_order": 199,
                    "active": restaurant["is_open"],
                    "is_simulated": True
                }
            ],

            "reviews": [
                {
                    "rating": rating,
                    "comment": comment,
                    "is_simulated": True
                }
                for rating, comment in rng.sample(
                    sample_reviews, 3
                )
            ]
        }

        upgraded.append(record)

    return upgraded


def base_dish_name(name):

    return re.sub(
        r"\s*\((regular|large|small|special|combo|medium)\)\s*$",
        "",
        name,
        flags=re.IGNORECASE
    ).strip()


def get_meal_types(name):

    name = name.lower()

    if any(word in name for word in [
        "dosa", "idli", "upma", "poha", "paratha"
    ]):
        return ["breakfast", "lunch", "dinner"]

    if any(word in name for word in [
        "samosa", "pakora", "chaat", "dabeli",
        "vada", "sandwich", "momos", "pav bhaji"
    ]):
        return ["snacks", "evening"]

    if any(word in name for word in [
        "ice cream", "cake", "gulab jamun",
        "rasmalai", "jalebi", "dessert", "kulfi"
    ]):
        return ["dessert", "snacks"]

    if any(word in name for word in [
        "tea", "coffee", "lassi", "juice", "shake"
    ]):
        return ["beverage", "snacks"]

    return ["lunch", "dinner"]


def get_weather_tags(name):

    name = name.lower()

    tags = []

    if any(word in name for word in [
        "soup", "tea", "coffee", "pakora",
        "samosa", "momos", "biryani", "bhaji"
    ]):
        tags.extend(["cold", "rainy"])

    if any(word in name for word in [
        "ice cream", "lassi", "juice",
        "shake", "salad", "kulfi"
    ]):
        tags.append("hot")

    return tags or ["all_weather"]


def get_keywords(dish):

    name = base_dish_name(dish["name"]).lower()

    keywords = [name]

    if dish["spice_level"] >= 3:
        keywords.extend([
            "spicy",
            "teekha",
            "chatpata",
            "masaledar"
        ])

    if dish["spice_level"] <= 2:
        keywords.extend([
            "mild",
            "kam teekha",
            "kam spicy"
        ])

    if dish["veg_type"] == "veg":
        keywords.extend([
            "veg",
            "vegetarian",
            "shakahari"
        ])

    if dish["veg_type"] == "nonveg":
        keywords.extend([
            "nonveg",
            "non vegetarian",
            "non veg"
        ])

    if dish["veg_type"] == "egg":
        keywords.extend([
            "egg",
            "anda",
            "eggetarian"
        ])

    if dish["jain_friendly"]:
        keywords.append("jain")

    return sorted(set(keywords))


def upgrade_dishes(dishes):

    upgraded = []

    for dish in dishes:

        record = {
            "dish_id": dish["id"],
            "base_name": base_dish_name(dish["name"]),
            "meal_types": get_meal_types(dish["name"]),
            "weather_tags": get_weather_tags(dish["name"]),
            "search_keywords": get_keywords(dish),
            "image": None,
            "is_available": True,
            "is_simulated": True
        }

        upgraded.append(record)

    return upgraded


def validate_dataset(restaurants, dishes):

    restaurant_ids = [r["id"] for r in restaurants]
    dish_ids = [d["id"] for d in dishes]

    if len(restaurants) != 120:
        raise ValueError("Expected 120 restaurants")

    if len(dishes) != 3000:
        raise ValueError("Expected 3000 dishes")

    if len(set(restaurant_ids)) != 120:
        raise ValueError("Duplicate restaurant IDs")

    if len(set(dish_ids)) != 3000:
        raise ValueError("Duplicate dish IDs")

    if set(restaurant_ids) != {
        f"R{i:03d}" for i in range(1, 121)
    }:
        raise ValueError("Restaurant IDs do not match")

    if set(dish_ids) != {
        f"D{i:04d}" for i in range(1, 3001)
    }:
        raise ValueError("Dish IDs do not match")

    valid_restaurants = set(restaurant_ids)

    for dish in dishes:

        if dish["restaurant_id"] not in valid_restaurants:
            raise ValueError(
                f"Invalid restaurant for {dish['id']}"
            )

    counts = Counter(
        d["restaurant_id"] for d in dishes
    )

    if any(counts[rid] != 25 for rid in restaurant_ids):
        raise ValueError(
            "Expected 25 dishes per restaurant"
        )

    print("Dataset validation passed.")


def main():

    print("=" * 50)
    print("TWIGGY GENIE - DATASET UPGRADE")
    print("=" * 50)

    restaurants = read_json("restaurants.json")
    dishes = read_json("dishes.json")

    validate_dataset(restaurants, dishes)

    backup_dataset()

    rng.seed(42)

    restaurant_metadata = upgrade_restaurants(
        restaurants
    )

    dish_metadata = upgrade_dishes(dishes)

    save_json(
        "restaurant_metadata.json",
        restaurant_metadata
    )

    save_json(
        "dish_metadata.json",
        dish_metadata
    )

    print(
        f"Restaurants enriched: {len(restaurant_metadata)}"
    )

    print(
        f"Dishes enriched: {len(dish_metadata)}"
    )

    print("\nNew files created:")
    print("data/restaurant_metadata.json")
    print("data/dish_metadata.json")
    print("data/backup_v1/")

    print("\nOriginal dataset and IDs preserved.")
    print("Reviews and offers are simulated.")
    print("Dataset upgrade completed successfully.")


if __name__ == "__main__":
    main()
