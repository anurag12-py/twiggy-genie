"""Twiggy Genie - smart time and weather context."""

from datetime import datetime, timezone, timedelta
import time
import httpx

from commerce import CITIES

IST = timezone(timedelta(hours=5, minutes=30))

WEATHER_CACHE = {}
CACHE_TTL = 300


def get_meal_time():

    now = datetime.now(IST)

    hour = now.hour

    if 5 <= hour < 11:
        meal = "breakfast"

    elif 11 <= hour < 16:
        meal = "lunch"

    elif 16 <= hour < 19:
        meal = "snacks"

    elif 19 <= hour < 23:
        meal = "dinner"

    else:
        meal = "late_night"

    return {
        "time": now.strftime("%I:%M %p"),
        "meal_type": meal
    }


def get_weather(city):

    if city not in CITIES:
        return {
            "available": False,
            "message": "Unsupported delivery city."
        }

    cached = WEATHER_CACHE.get(city)

    if cached and time.monotonic() - cached[0] < CACHE_TTL:
        return cached[1]

    latitude, longitude = CITIES[city]

    try:

        response = httpx.get(
            "https://api.open-meteo.com/v1/forecast",

            params={
                "latitude": latitude,
                "longitude": longitude,
                "current": "temperature_2m,weather_code",
                "timezone": "Asia/Kolkata"
            },

            timeout=5
        )

        response.raise_for_status()

        current = response.json()["current"]

        temperature = current["temperature_2m"]
        code = current["weather_code"]

        tags = []

        if code in {
            51, 53, 55, 56, 57,
            61, 63, 65, 66, 67,
            80, 81, 82,
            95, 96, 99
        }:

            condition = "rainy"
            tags.append("rainy")

        elif code in {71, 73, 75, 77, 85, 86}:

            condition = "snowy"

        elif code in {45, 48}:

            condition = "foggy"

        elif code in {1, 2, 3}:

            condition = "cloudy"

        elif code == 0:

            condition = "clear"

        else:

            condition = "unknown"

        if temperature >= 30:

            tags.append("hot")

        elif temperature <= 18:

            tags.append("cold")

        result = {
            "available": True,
            "city": city,
            "temperature": temperature,
            "condition": condition,
            "weather_tags": tags,
            "observed_at": current.get("time"),
            "source": "Open-Meteo"
        }

        WEATHER_CACHE[city] = (
            time.monotonic(),
            result
        )

        return result

    except Exception as error:

        print(
            "[Weather] Unable to fetch weather:",
            type(error).__name__
        )

        return {
            "available": False,
            "city": city,
            "message": "Live weather unavailable.",
            "weather_tags": []
        }


def get_food_context(city):

    return {
        "city": city,
        **get_meal_time(),
        "weather": get_weather(city)
    }


if __name__ == "__main__":

    from pprint import pprint

    print("=" * 50)
    print("TWIGGY GENIE - SMART FOOD CONTEXT")
    print("=" * 50)

    pprint(get_food_context("Bengaluru"))