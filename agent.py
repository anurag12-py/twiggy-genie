
"""Twiggy Genie - conversational food ordering agent."""

import json
import os
import re
import time

import httpx

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

import commerce as c
import recommendations as rec

from allergy_guard import check_allergies, explicit_allergy_report
import conversation_intent as conversation_v3
import catalogue_grounding as grounding
# TWIGGY RELEASE CATALOGUE GROUNDING
# TWIGGY CONVERSATION V3 PHASE 1
import payment_checkout as payment_service
from payments import PaymentError
# TWIGGY AGENT PAYMENT FLOW


# ==========================================
# CONFIGURATION
# ==========================================

DISH_NAMES = sorted(
    {rec.base_name(d) for d in c.DISHES.values()},
    key=len,
    reverse=True
)

YES = {
    "yes", "yes please", "confirm",
    "confirm order", "place order",
    "haan", "han", "हाँ",
    "order confirm", "yes, place my order",
    "pay now", "proceed to payment", "proceed to test payment"
}

NO = {
    "no", "cancel", "don't order",
    "no thanks", "nahi", "नहीं", "not now"
}


# ==========================================
# TEXT PROCESSING
# ==========================================

def normalize(text):

    return re.sub(
        r"\s+",
        " ",
        text.lower().strip().replace("’", "'")
    ).rstrip(".!?")


def is_hinglish(text):

    return bool(re.search(
        r"[\u0900-\u097f]|\b(mujhe|chahiye|khana|"
        r"ke andar|batao|dikhao|teekha|wala|"
        r"kar do|nahi|haan|bina|sasta|bhai|karo)\b",
        text
    ))


def find_dish(text):
    return grounding.resolve_dish(text, DISH_NAMES)


# ==========================================
# EXTRACT USER REQUIREMENTS
# ==========================================


# TWIGGY FOOD REQUEST FIX

def catalog_request_problem(text, parsed):
    t = normalize(text)

    restaurant_issue = grounding.restaurant_problem(text, c.RESTAURANTS.values())
    if restaurant_issue:
        return restaurant_issue

    dish_issue = grounding.dish_problem(text, DISH_NAMES)
    if dish_issue:
        return dish_issue

    foods = {
        "pizza": r"pizzas?|पिज़्ज़ा|पिज्जा|पीजा",
        "burger": r"burgers?|बर्गर",
        "pasta": r"pasta|पास्ता",
        "sandwich": r"sandwich(?:es)?",
        "momos": r"momos?",
        "sushi": r"sushi",
        "shawarma": r"shawarma"
    }

    for food, aliases in foods.items():

        pattern = r"(?<!\w)(?:" + aliases + r")(?!\w)"

        if not re.search(pattern, t):
            continue

        if re.search(
            r"\b(?:no|without|avoid|except|not|bina)\s+"
            + pattern, t
        ) or re.search(
            pattern + r"\s+(?:nahi|mat)\b", t
        ):
            continue

        if not any(
            re.search(
                r"\b" + re.escape(food.rstrip("s")) + r"s?\b",
                name.lower()
            )
            for name in DISH_NAMES
        ):
            return (
                f"{food.title()} is not available in our current catalogue. "
                "Say 'Show more options' for alternatives. "
                "Your cart is unchanged."
            )

    if parsed.get("dish_name") or parsed.get("cuisine"):
        return None

    match = re.search(
        r"\b(?:i want to eat|i would like to eat|"
        r"i feel like eating|i am craving|i'm craving)\s+(.+)",
        t
    )

    if match:

        requested = re.split(
            r"\b(?:under|below|within|without|with|for|in)\b",
            match.group(1),
            maxsplit=1
        )[0].strip()

        generic = re.search(
            r"\b(?:food|something|anything|meal|breakfast|lunch|"
            r"dinner|snacks?|vegetarian|vegan|veg|nonveg|jain|"
            r"khana|spicy|light|healthy|sweet|dessert)\b",
            requested
        )

        if requested and not generic:
            return (
                "I could not identify that exact dish in our catalogue. "
                "Say 'Show more options' if you want alternatives. "
                "Your cart is unchanged."
            )

    return None


def parse(text):

    t = normalize(text)

    result = {}

    budget = re.search(
        r"(?:under|below|within|up to|budget(?: of)?|"
        r"less than)\s*(?:₹|rs\.?\s*)?"
        r"(\d+)\b(?!\s*(?:min(?:ute)?s?)\b)",
        t
    )

    hindi_budget = re.search(
        r"(?:₹|rs\.?\s*)?(\d+)\s*"
        r"(?:rupees|rs|rupaye|₹)?\s*"
        r"(?:ke andar|se kam|tak|mein)",
        t
    )

    currency_budget = re.search(
        r"₹\s*(\d+)",
        t
    )

    money = budget or hindi_budget or currency_budget

    if money:
        result["budget"] = int(money.group(1))

    eta = re.search(
        r"(\d+)\s*(?:min(?:ute)?s?|मिनट)\b",
        t
    )

    if eta:

        result["max_eta_minutes"] = int(
            eta.group(1)
        )

    # Spice preference

    if re.search(
        r"\b(less spicy|mild|kam spicy|kam teekha|"
        r"not spicy|non spicy)\b",
        t
    ):

        result["max_spice"] = 2

    elif re.search(
        r"\b(spicy|teekha|chatpata|masaledar|tikha)\b",
        t
    ):

        result["min_spice"] = 3

    # Dietary preference

    if "jain" in t:

        result["diet"] = "jain"

    elif re.search(
        r"\bnon[- ]?veg(?:etarian)?\b", t
    ):

        result["diet"] = "nonveg"

    elif "eggetarian" in t:

        result["diet"] = "eggetarian"

    elif re.search(
        r"\b(vegetarian|veg|shakahari)\b",
        t
    ):

        result["diet"] = "veg"

    # Allergen requirements

    allergen_terms = {

        "peanut": [
            "peanut", "peanuts", "moongfali"
        ],

        "dairy": [
            "dairy", "milk", "doodh"
        ],

        "gluten": [
            "gluten", "wheat", "gehun"
        ],

        "soy": [
            "soy", "soya"
        ],

        "egg": [
            "egg", "eggs", "anda"
        ],

        "tree_nut": [
            "tree nuts", "tree nut",
            "almond", "cashew", "badam", "kaju"
        ],

        "shellfish": [
            "shellfish", "prawn", "shrimp", "crab"
        ]
    }

    excluded = set()

    for allergen, terms in allergen_terms.items():

        for term in terms:

            pattern = (
                r"\b(?:no|without|avoid|allergic to|bina)"
                r"\s+(?:any\s+)?"
                + re.escape(term)
                + r"\b"
            )

            if re.search(pattern, t):

                excluded.add(allergen)

            elif re.search(
                re.escape(term) + r"[- ]free\b",
                t
            ):

                excluded.add(allergen)

            elif re.search(
                r"\b" + re.escape(term)
                + r"\s+(?:nahi|mat)\b",
                t
            ):

                excluded.add(allergen)

    if excluded:

        result["exclude_allergens"] = sorted(
            excluded
        )

    # Dish identification

    dish = find_dish(t)

    if dish:

        result["dish_name"] = dish

    # Cuisine identification

    if "dessert" in t or "meetha" in t:

        result["cuisine"] = "Desserts"

    elif "chinese" in t:

        result["cuisine"] = "Chinese"

    else:

        cuisines = {
            r["cuisine"]
            for r in c.RESTAURANTS.values()
        }

        for cuisine in sorted(
            cuisines,
            key=len,
            reverse=True
        ):

            if cuisine.lower() in t and not dish:

                result["cuisine"] = cuisine

                break

    # Quantity

    qty = re.search(
        r"\b(?:order|add|get me|make it)\s+(\d+)\b",
        t
    )

    if qty and not re.search(
        r"^\s*(?:rupees|rs|₹|minutes|ke andar)",
        t[qty.end():]
    ):

        result["quantity"] = int(qty.group(1))

    elif re.search(
        r"\b(for two|two portions|do portion)\b",
        t
    ):

        result["quantity"] = 2

    elif "for three" in t:

        result["quantity"] = 3

    return result


# ==========================================
# OPTIONAL LLM INTEGRATION
# ==========================================

async def optional_plan(text, parsed):

    key = os.getenv("LLM_API_KEY")

    if not key:

        return parsed, 0, 0

    try:

        async with httpx.AsyncClient(
            timeout=12
        ) as client:

            response = await client.post(

                os.getenv(
                    "LLM_BASE_URL",
                    "https://api.openai.com/v1"
                ).rstrip("/") + "/chat/completions",

                headers={
                    "Authorization": "Bearer " + key
                },

                json={

                    "model": os.getenv(
                        "LLM_MODEL",
                        "gpt-4o-mini"
                    ),

                    "temperature": 0,

                    "response_format": {
                        "type": "json_object"
                    },

                    "messages": [

                        {
                            "role": "system",

                            "content": (
                                "Extract explicitly requested food "
                                "constraints from English, Hindi or "
                                "Hinglish. Return JSON containing "
                                "optional budget, diet, min_spice, "
                                "max_spice, max_eta_minutes, cuisine, "
                                "dish_name and quantity. "
                                "Never authorize purchases. "
                                "Do not invent preferences or allergies."
                            )
                        },

                        {
                            "role": "user",
                            "content": text
                        }
                    ]
                }
            )

            response.raise_for_status()

            payload = response.json()

            values = json.loads(
                payload["choices"][0]["message"]["content"]
            )

            output = {}

            for name, minimum, maximum in [

                ("budget", 1, 100000),
                ("min_spice", 1, 5),
                ("max_spice", 1, 5),
                ("max_eta_minutes", 1, 180),
                ("quantity", 1, 100)

            ]:

                value = values.get(name)

                if type(value) is int:

                    if minimum <= value <= maximum:

                        output[name] = value

            if values.get("diet") in (
                "veg", "jain", "eggetarian", "nonveg"
            ):

                output["diet"] = values["diet"]

            cuisines = {
                r["cuisine"]
                for r in c.RESTAURANTS.values()
            }

            if values.get("cuisine") in cuisines:

                output["cuisine"] = values["cuisine"]

            if isinstance(values.get("dish_name"), str):

                dish = find_dish(values["dish_name"])

                if dish:

                    output["dish_name"] = dish

            usage = payload.get("usage", {})

            return (
                output | parsed,
                usage.get("prompt_tokens", 0),
                usage.get("completion_tokens", 0)
            )

    except Exception:

        return parsed, 0, 0


# ==========================================
# SORTING
# ==========================================

def get_sort_type(text):

    if re.search(
        r"\b(cheapest|lowest price|sasta|kam price)\b",
        text
    ):

        return "price"

    if re.search(
        r"\b(best rated|highest rating|top rated|best reviews)\b",
        text
    ):

        return "rating"

    if re.search(
        r"\b(fastest|quickest|jaldi)\b",
        text
    ):

        return "fastest"

    if re.search(
        r"\b(best offers|best discount|maximum discount)\b",
        text
    ):

        return "offers"

    return None


# ==========================================
# CART FORMATTING
# ==========================================

def format_cart(cart):

    if not cart["items"]:
        return "Your cart is empty."

    items = ", ".join(

        f"{item['quantity']} x {item['name']}"

        for item in cart["items"]
    )

    return (

        f"{items}. "

        f"Food subtotal: Rs {cart.get('subtotal', cart['total'])}. "

        f"Delivery: Rs {cart.get('delivery_fee', 0)}. "

        f"Packaging: Rs {cart.get('packaging_fee', 0)}. "

        f"Discount: Rs {cart.get('discount', 0)}. "

        f"Final total: Rs {cart['total']}. "

        f"ETA: {cart['eta_minutes']} min."
    )



# ==========================================
# CONVERSATION MEMORY
# ==========================================

def get_filters(state, profile):

    allowed = {

        "diet",
        "min_spice",
        "max_spice",
        "max_eta_minutes",
        "exclude_allergens",
        "cuisine"
    }

    filters = {

        key: value

        for key, value in state.get(
            "filters", {}
        ).items()

        if key in allowed
    }

    filters["budget"] = min(
        state.get(
            "request_budget",
            profile["budget"]
        ),
        profile["budget"]
    )

    filters["quantity"] = state.get(
        "quantity", 1
    )

    return filters


def clear_confirmation(uid, state):

    if state.get("pending"):

        with c.db() as connection:

            c.invalidate(connection, uid)

    state.pop("pending", None)
    state.pop("cid", None)


# ==========================================
# MAIN GENIE AGENT
# ==========================================

async def run(uid, token, text, endpoint, emit):

    started = time.perf_counter()

    state = c.get_state(uid)
    profile = c.profile(uid)

    text = conversation_v3.resolve(text, state)
    lower = normalize(text)

    hinglish = is_hinglish(lower)

    response = ""
    action = "clarify"

    final_cart = None
    preview = None
    order = None
    payment = None

    recommendations = []
    restaurants = []

    selected_restaurant = None

    trace = []

    prompt_tokens = 0
    completion_tokens = 0


    # Resolve pending payments before new food requests.

    if payment_service.payment_mode() == "razorpay_test":

        try:

            existing = payment_service.pending_payment(uid)

        except (c.RuleError, PaymentError):

            existing = {"status": "review_required"}

        if existing:

            ready = existing.get("status") == "ready"

            response = (
                "Your test payment is pending. "
                "Use Resume test payment. "
                "No food order has been placed yet."

                if ready else

                "An existing test payment requires review. "
                "Do not start another payment."
            )

            return {

                "reply": response,

                "action": "payment_pending",

                "payment": existing if ready else None,

                "cart": c.view_cart(uid),

                "preview": None,

                "order": None,

                "recommendations": [],

                "restaurants": [],

                "selected_restaurant": None,

                "allergy_checked": state.get(
                    "allergy_checked", False
                ),

                "allergy_options": [],

                "active_allergens": sorted(

                    set(profile.get("allergens", []))

                    | set(
                        state.get("filters", {}).get(
                            "exclude_allergens", []
                        )
                    )
                ),

                "request_budget": state.get(
                    "request_budget",
                    profile["budget"]
                ),

                "language": (
                    "hinglish" if hinglish else "english"
                ),

                "tool_calls": [],

                "latency_ms": round(
                    (time.perf_counter() - started) * 1000
                ),

                "prompt_tokens": 0,

                "completion_tokens": 0
            }

    async with httpx.AsyncClient(

        headers={
            "Authorization": "Bearer " + token
        },

        timeout=20,

        trust_env=False

    ) as client:

        async with streamable_http_client(

            endpoint,

            http_client=client

        ) as (read, write, _):

            async with ClientSession(
                read, write
            ) as session:

                await session.initialize()

                # ==================================
                # MCP TOOL EXECUTION
                # ==================================

                async def tool(name, **arguments):

                    await emit({

                        "type": "tool_start",

                        "name": name,

                        "arguments": arguments
                    })

                    result = await session.call_tool(
                        name,
                        arguments
                    )

                    if result.isError:

                        message = "; ".join(

                            getattr(item, "text", "")

                            for item in result.content
                        )

                        trace.append({

                            "name": name,
                            "ok": False
                        })

                        await emit({

                            "type": "tool_end",

                            "name": name,

                            "ok": False,

                            "summary": message[:300]
                        })

                        raise c.RuleError(message)

                    value = result.structuredContent

                    if value is None:

                        value = json.loads(
                            result.content[0].text
                        )

                    trace.append({

                        "name": name,

                        "ok": True
                    })

                    await emit({

                        "type": "tool_end",

                        "name": name,

                        "ok": True,

                        "summary": "Completed successfully"
                    })

                    return value

                # ==================================
                # FOOD RECOMMENDATION
                # ==================================

                async def show_food():

                    if not state.get("allergy_checked"):

                        raise c.RuleError(
                            "Please confirm your food allergies first."
                        )

                    requested_diet = state.get("filters", {}).get("diet")

                    if (
                        requested_diet == "nonveg"
                        and profile.get("diet") in {"veg", "jain", "eggetarian"}
                    ):

                        return [], (
                            "Your saved diet does not allow non-vegetarian food. "
                            "Change your diet in Preferences if you want to order it."
                        )

                    result = await tool(

                        "recommend_food",

                        **get_filters(state, profile),

                        excluded_names=state.get(
                            "seen_foods", []
                        ),

                        limit=5
                    )

                    options = result["recommendations"]

                    state["food_options"] = options

                    state["stage"] = "food"

                    state.pop("selected_dish", None)
                    state.pop("selected_restaurant", None)
                    state.pop("restaurant_options", None)

                    if not options and state.get("seen_foods"):

                        return [], (
                            "No additional matching options remain. "
                            "Say 'Suggest fresh food' to start a new search "
                            "while keeping your diet, allergies and budget."
                        )

                    if not options:

                        return [], (

                            "Aur matching options nahi mile. "
                            "Kya aap budget ya taste preference "
                            "change karna chahenge?"

                            if hinglish else

                            "No more matching food options. "
                            "Would you like to adjust your "
                            "budget or taste preference?"
                        )

                    state["seen_foods"] = list(

                        set(

                            state.get("seen_foods", [])

                            + [
                                item["name"]
                                for item in options
                            ]
                        )
                    )

                    for item in options:

                        item["price"] = item["starting_price"]

                    message = (

                        "Ye dishes aapki requirements ke "
                        "according hain. Aap kya khana chahenge?"

                        if hinglish else

                        "Here are dishes matching your "
                        "requirements. Choose what you "
                        "would like to eat."
                    )

                    message += "\n\n" + rec.recommendation_context_summary(profile)

                    return options, message

                # ==================================
                # RESTAURANT COMPARISON
                # ==================================

                async def show_restaurants(
                    dish_name,
                    sort_by="recommended"
                ):

                    if not state.get("allergy_checked"):

                        raise c.RuleError(
                            "Please confirm your food allergies first."
                        )

                    result = await tool(

                        "compare_restaurants",

                        dish_name=dish_name,

                        sort_by=sort_by,

                        **get_filters(state, profile)
                    )

                    options = result["restaurants"]

                    state["selected_dish"] = dish_name

                    state["restaurant_options"] = options

                    state["sort_by"] = sort_by

                    state["stage"] = "restaurant"

                    state.pop(
                        "selected_restaurant",
                        None
                    )

                    if not options:

                        return [], (

                            f"No restaurants match "
                            f"{dish_name} and your "
                            "current requirements."
                        )

                    message = (

                        f"{dish_name} ke liye ye restaurants "
                        "available hain. Price, rating aur "
                        "offers compare karke choose karein."

                        if hinglish else

                        f"Here are restaurants serving "
                        f"{dish_name}. Compare their estimated "
                        "prices, ratings, offers and delivery time."
                    )

                    return options, message

                # ==================================
                # PROCESS CHAT
                # ==================================

                try:

                    final_cart = await tool(
                        "view_cart"
                    )

                    # ==============================
                    # MANDATORY ALLERGY GUARD
                    # ==============================

                    allergy_prompt, resume_text = (
                        check_allergies(

                            state=state,

                            profile=profile,

                            text=text,

                            parsed=parse(text),

                            hinglish=hinglish
                        )
                    )

                    if (
                        not state.get("allergy_checked")
                        and allergy_prompt is None
                        and resume_text is None
                        and re.search(
                            r"\b(more options|alternative|"
                            r"choose dish|select dish|"
                            r"add option|different food)\b",
                            lower
                        )
                    ):

                        allergy_prompt, resume_text = (
                            check_allergies(
                                state,
                                profile,
                                "Suggest food",
                                {},
                                hinglish
                            )
                        )

                    if resume_text is not None:

                        text = resume_text

                        lower = normalize(text)

                        hinglish = is_hinglish(lower)

                    if allergy_prompt:

                        clear_confirmation(uid, state)

                        response = allergy_prompt

                        action = "allergy_question"

                    # ==============================
                    # CONFIRM ORDER
                    # ==============================

                    elif conversation_v3.is_greeting(lower):

                        clear_confirmation(uid, state)
                        response = (
                            "Hi! What are you craving today? "
                            "Tell me your food preference and budget."
                        )
                        action = "clarify"

                    elif conversation_v3.unresolved_reference(text, state):

                        clear_confirmation(uid, state)
                        response = (
                            "Which dish or restaurant do you mean? "
                            "Choose from the current recommendations first."
                        )
                        action = "clarify"

                    elif lower in YES:

                        pending = state.get("pending")

                        if not state.get("allergy_checked"):

                            response = (
                                "Please confirm your allergies "
                                "and review your order first."
                            )

                        elif pending == "high":

                            preview = await tool(

                                "preview_order",

                                acknowledge_high_total=True
                            )

                            state["pending"] = "confirm"

                            state["cid"] = preview[
                                "confirmation_id"
                            ]

                            response = (
                                "High-value approval recorded. Confirm again "
                                + ("to proceed with test payment."
                                   if payment_service.payment_mode() == "razorpay_test"
                                   else "to place your simulated order.")
                            )

                            action = "preview"

                        elif (
                            pending == "confirm"
                            and state.get("cid")
                        ):

                            if payment_service.payment_mode() == "razorpay_test":

                                payment = await tool(
                                    "start_payment",
                                    confirmation_id=state["cid"]
                                )

                                state.pop("pending", None)
                                state.pop("cid", None)

                                response = (
                                    "Your Razorpay test checkout is ready. "
                                    "Click Pay in Test Mode to continue. "
                                    "No real money will be charged, and your "
                                    "food order will only be placed after verification."
                                )

                                action = "payment_required"

                            else:
                                order = await tool(

                                    "place_order",

                                    confirmation_id=state["cid"]
                                )

                                state = conversation_v3.reset_state(
                                    state, order["order_id"]
                                )

                                final_cart = await tool(
                                    "view_cart"
                                )

                                response = (

                                    "Simulated order placed successfully! "
                                    f"Order ID: {order['order_id']}"
                                )

                                action = "placed"

                        else:

                            response = (
                                "Please review your order "
                                "before confirming."
                            )

                    # ==============================
                    # DECLINE ORDER
                    # ==============================

                    elif lower in NO:

                        clear_confirmation(uid, state)

                        response = (
                            "Okay, the order will not be placed. "
                            "Your cart is unchanged."
                        )

                        action = "declined"

                    # ==============================
                    # RESET CHAT
                    # ==============================

                    elif lower in {

                        "reset chat",

                        "new chat",

                        "clear chat"
                    }:

                        clear_confirmation(uid, state)

                        last_order = state.get(
                            "last_order"
                        )

                        allergy_filters = state.get(
                            "filters", {}
                        ).get(
                            "exclude_allergens", []
                        )

                        state = conversation_v3.reset_state(state)

                        if last_order:

                            state["last_order"] = last_order

                        response = (
                            "Conversation reset. Your cart "
                            "and known allergy restrictions "
                            "are unchanged."
                        )

                        action = "reset"

                    # ==============================
                    # ORDER TRACKING
                    # ==============================

                    elif (

                        lower.startswith("track")

                        or "where is my order" in lower

                        or "order kaha" in lower
                    ):

                        match = re.search(

                            r"ORD-[A-Za-z0-9_-]+",

                            text
                        )

                        order_id = (

                            match.group()

                            if match else

                            state.get("last_order")
                        )

                        if order_id:

                            order = await tool(

                                "track_order",

                                order_id=order_id
                            )

                            response = (

                                f"Order {order_id}: "
                                f"{order['status']}"
                            )

                            action = "track"

                        else:

                            response = (
                                "Please provide your order ID."
                            )

                    # ==============================
                    # CANCEL ORDER
                    # ==============================

                    elif lower.startswith("cancel order"):

                        match = re.search(

                            r"ORD-[A-Za-z0-9_-]+",

                            text
                        )

                        order_id = (

                            match.group()

                            if match else

                            state.get("last_order")
                        )

                        if not order_id:

                            response = (
                                "Which order would you like "
                                "to cancel?"
                            )

                        elif state.get(
                            "cancel_pending"
                        ) == order_id:

                            order = await tool(

                                "cancel_order",

                                order_id=order_id
                            )

                            state.pop(
                                "cancel_pending",
                                None
                            )

                            response = "Order cancelled."

                            action = "cancelled"

                        else:

                            state["cancel_pending"] = order_id

                            response = (
                                "Repeat 'cancel order' "
                                "to confirm cancellation."
                            )

                    # ==============================
                    # VIEW CART
                    # ==============================

                    elif lower in {

                        "cart",

                        "show cart",

                        "view cart",

                        "show my cart",

                        "cart dikhao"

                    }:

                        response = format_cart(
                            final_cart
                        )

                        action = "view_cart"

                    # ==============================
                    # CHECKOUT
                    # ==============================

                    elif lower in {

                        "checkout",

                        "review order",

                        "review my order",

                        "preview order"
                    }:

                        clear_confirmation(uid, state)

                        if not final_cart["items"]:

                            response = (
                                "Your cart is empty."
                            )

                        elif not state.get("allergy_checked"):

                            response = (
                                "Please confirm allergies first."
                            )

                        else:

                            filters = get_filters(
                                state,
                                profile
                            )

                            if (
                                final_cart["total"]
                                > filters["budget"]
                            ):

                                raise c.RuleError(
                                    "Cart exceeds your budget."
                                )

                            for item in final_cart["items"]:

                                dish = c.DISHES[
                                    item["id"]
                                ]

                                if not c.compatible(

                                    dish,

                                    profile,

                                    filters.get("diet"),

                                    filters.get(
                                        "exclude_allergens", []
                                    )
                                ):

                                    raise c.RuleError(

                                        "A cart item conflicts with "
                                        "your dietary or listed "
                                        "allergen restrictions."
                                    )

                                if (
                                    filters.get("min_spice")
                                    is not None
                                    and dish["spice_level"]
                                    < filters["min_spice"]
                                ):

                                    raise c.RuleError(
                                        "A cart item does not match "
                                        "your spice preference."
                                    )

                                if (
                                    filters.get("max_spice")
                                    is not None
                                    and dish["spice_level"]
                                    > filters["max_spice"]
                                ):

                                    raise c.RuleError(
                                        "A cart item exceeds "
                                        "your spice preference."
                                    )

                                if (
                                    filters.get("max_eta_minutes")
                                    is not None
                                    and c.eta(dish, profile)
                                    > filters["max_eta_minutes"]
                                ):

                                    raise c.RuleError(
                                        "A cart item exceeds your "
                                        "delivery time requirement."
                                    )

                            preview = await tool(
                                "preview_order"
                            )

                            if preview[
                                "requires_high_total_ack"
                            ]:

                                state["pending"] = "high"

                                response = (
                                    "Your order exceeds ₹2,000. "
                                    "Please approve the high total."
                                )

                                action = "high_ack"

                            else:

                                state["pending"] = "confirm"

                                state["cid"] = preview[
                                    "confirmation_id"
                                ]

                                response = (

                                    "Review your final simulated total: "

                                    + format_cart(preview["cart"])

                                    + " Eligible fees and discounts are included. "
                                    + ("Confirm to proceed with Razorpay Test Mode."
                                       if payment_service.payment_mode() == "razorpay_test"
                                       else "Confirm to place a simulated order.")
                                )

                                action = "preview"

                    # ==============================
                    # SELECT RESTAURANT
                    # ==============================

                    elif re.fullmatch(

                        r"(?:choose|select)\s+restaurant\s+\d+",

                        lower
                    ):

                        clear_confirmation(uid, state)

                        number = int(
                            re.search(r"\d+$", lower).group()
                        )

                        options = state.get(
                            "restaurant_options",
                            []
                        )

                        if not state.get("allergy_checked"):

                            response = (
                                "Please confirm allergies first."
                            )

                        elif not 1 <= number <= len(options):

                            response = (
                                "Please choose a valid restaurant."
                            )

                        else:

                            selected_restaurant = options[
                                number - 1
                            ]

                            state["selected_restaurant"] = (
                                selected_restaurant
                            )

                            state["stage"] = "selected"

                            response = (

                                f"You selected "
                                f"{selected_restaurant['name']} from "
                                f"{selected_restaurant['restaurant_name']}. "

                                f"Estimated total: "
                                f"₹{selected_restaurant['pricing']['estimated_total']}. "

                                "Say 'add to cart' to add this dish."
                            )

                            action = "restaurant_selected"

                    # ==============================
                    # EXPLICIT ADD TO CART
                    # ==============================

                    elif lower in {

                        "add to cart",

                        "add selected dish",

                        "add it to cart",

                        "cart mein add karo",

                        "cart me add karo"

                    }:

                        clear_confirmation(uid, state)

                        selected = state.get(
                            "selected_restaurant"
                        )

                        if not state.get("allergy_checked"):

                            response = (
                                "Please confirm allergies first."
                            )

                        elif not selected:

                            response = (
                                "Please select a dish and "
                                "restaurant first."
                            )

                        else:

                            filters = get_filters(
                                state,
                                profile
                            )

                            refreshed = await tool(

                                "compare_restaurants",

                                dish_name=selected[
                                    "base_name"
                                ],

                                sort_by="price",

                                **filters
                            )

                            current = next(

                                (

                                    item

                                    for item in refreshed[
                                        "restaurants"
                                    ]

                                    if item["id"] == selected["id"]
                                ),

                                None
                            )

                            if not current:

                                raise c.RuleError(

                                    "This dish no longer matches "
                                    "your current requirements."
                                )

                            if (

                                current["pricing"]["estimated_total"]

                                != selected["pricing"]["estimated_total"]
                            ):

                                state.pop(
                                    "selected_restaurant",
                                    None
                                )

                                raise c.RuleError(

                                    "The estimated price changed. "
                                    "Please compare restaurants again."
                                )


                            final_cart = await tool(

                                "add_to_cart",

                                dish_id=current["id"],

                                quantity=filters["quantity"],

                                replace=False
                            )

                            state.pop(
                                "selected_restaurant",
                                None
                            )

                            response = (

                                "Cart mein add kar diya! "

                                if hinglish else

                                "Added to your cart. "
                            )

                            response += (

                                format_cart(final_cart)

                                + " Say checkout to review."
                            )

                            action = "cart_updated"

                    # ==============================
                    # CHOOSE A FOOD OPTION
                    # ==============================

                    elif re.fullmatch(

                        r"(?:(?:choose|select)\s+(?:dish|option)"
                        r"|add\s+option)\s+\d+",

                        lower
                    ):

                        clear_confirmation(uid, state)

                        number = int(
                            re.search(r"\d+$", lower).group()
                        )

                        options = state.get(
                            "food_options",
                            []
                        )

                        if state.get("stage") != "food":

                            response = (
                                "Please request food recommendations."
                            )

                        elif not 1 <= number <= len(options):

                            response = (
                                "Please choose a valid dish."
                            )

                        else:

                            dish_name = options[
                                number - 1
                            ]["name"]

                            restaurants, response = (
                                await show_restaurants(
                                    dish_name
                                )
                            )

                            action = (

                                "compare_restaurants"

                                if restaurants else

                                "unavailable"
                            )

                    # ==============================
                    # GENERAL CONVERSATION
                    # ==============================

                    else:

                        clear_confirmation(uid, state)

                        sort_by = get_sort_type(
                            lower
                        )

                        rejection = bool(re.search(

                            r"\b(don't like|do not like|don't want|do not want|"
                            r"dislike|not interested|pasand nahi)\b",

                            lower
                        ))

                        more_options = bool(re.search(

                            r"\b(more|alternative|different|"
                            r"something else|aur options|"
                            r"kuch aur|dusra)\b",

                            lower
                        ))

                        parsed = parse(text)

                        # TWIGGY FRESH SEARCH V1

                        restart_search = bool(re.search(
                            r"^(?:please\s+)?(?:suggest|recommend)\s+(?:me\s+)?fresh\b"
                            r"|^restart recommendations\b|^start fresh\b",
                            lower
                        ))

                        if restart_search:

                            old_filters = state.get("filters", {})

                            state["filters"] = {
                                key: value
                                for key, value in old_filters.items()
                                if key in {"diet", "exclude_allergens"}
                            }

                            state["seen_foods"] = []

                            state.pop("recommendation_signature", None)

                            state["quantity"] = 1
                        request_problem = (
                            None if rejection else
                            catalog_request_problem(text, parsed)
                        )

                        if (

                            not rejection

                            and not more_options

                            and not sort_by
                            and not request_problem
                            and not restart_search
                        ):

                            (
                                parsed,
                                prompt_tokens,
                                completion_tokens
                            ) = await optional_plan(
                                text,
                                parsed
                            )

                        has_requirements = bool(parsed)

                        dish_name = parsed.pop(
                            "dish_name",
                            None
                        )

                        quantity = parsed.pop(

                            "quantity",

                            state.get("quantity", 1)
                        )

                        budget = parsed.pop(

                            "budget",

                            state.get(

                                "request_budget",

                                profile["budget"]
                            )
                        )

                        if not 1 <= quantity <= 100:

                            raise c.RuleError(
                                "Invalid quantity."
                            )

                        if budget < 1:

                            raise c.RuleError(
                                "Invalid budget."
                            )

                        filters = state.get(

                            "filters", {}

                        ).copy()

                        if "min_spice" in parsed:

                            filters.pop(
                                "max_spice",
                                None
                            )

                        if "max_spice" in parsed:

                            filters.pop(
                                "min_spice",
                                None
                            )

                        if parsed.get(
                            "exclude_allergens"
                        ):

                            parsed["exclude_allergens"] = sorted(

                                set(

                                    filters.get(

                                        "exclude_allergens", []
                                    )

                                    + parsed["exclude_allergens"]
                                )
                            )

                        if dish_name and "cuisine" not in parsed:
                            filters.pop("cuisine", None)

                        filters.update(parsed)

                        state["filters"] = filters

                        state["request_budget"] = min(

                            budget,

                            profile["budget"]
                        )

                        state["quantity"] = quantity

                        state.pop(
                            "selected_restaurant",
                            None
                        )

                        signature = json.dumps({
                            "filters": get_filters(state, profile),
                            "city": profile.get("city"),
                            "diet": profile.get("diet"),
                            "allergens": sorted(profile.get("allergens", []))
                        }, sort_keys=True)

                        if state.get("recommendation_signature") != signature:
                            state["seen_foods"] = []
                            state["recommendation_signature"] = signature

                        if request_problem:

                            state["stage"] = "unavailable"

                            for key in (
                                "selected_dish", "selected_restaurant",
                                "food_options", "restaurant_options"
                            ):
                                state.pop(key, None)

                            response = request_problem
                            action = "unavailable"

                        # Sort existing restaurant results
                        elif (

                            sort_by

                            and state.get("selected_dish")
                        ):

                            restaurants, response = (
                                await show_restaurants(

                                    state["selected_dish"],

                                    sort_by
                                )
                            )

                            action = (

                                "compare_restaurants"

                                if restaurants else

                                "unavailable"
                            )

                        # Suggest alternatives

                        elif rejection or more_options:

                            if rejection and dish_name:

                                state["seen_foods"] = list(

                                    set(

                                        state.get(
                                            "seen_foods", []
                                        )

                                        + [dish_name]
                                    )
                                )

                            recommendations, response = (
                                await show_food()
                            )

                            action = (

                                "recommend"

                                if recommendations else

                                "unavailable"
                            )

                        # User selected a known dish

                        elif dish_name:

                            restaurants, response = (
                                await show_restaurants(

                                    dish_name,

                                    sort_by or "recommended"
                                )
                            )

                            action = (

                                "compare_restaurants"

                                if restaurants else

                                "unavailable"
                            )

                        # General food recommendations

                        elif (

                            has_requirements
                            or restart_search

                            or re.search(

                                r"\b(suggest|recommend|food|"
                                r"breakfast|lunch|dinner|"
                                r"khana|craving|hungry|"
                                r"batao|dikhao)\b",

                                lower
                            )
                        ):

                            recommendations, response = (
                                await show_food()
                            )

                            action = (

                                "recommend"

                                if recommendations else

                                "unavailable"
                            )

                        # Ask for clarification

                        else:

                            response = (

                                "Aapko kya khane ka mann hai? "
                                "Budget, taste aur preference batayein."

                                if hinglish else

                                "What would you like to eat? "
                                "Tell me your budget, taste "
                                "and dietary preferences."
                            )

                except c.RuleError as error:

                    clear_confirmation(uid, state)

                    response = str(error)

                    action = "refuse"

                    final_cart = await tool(
                        "view_cart"
                    )

    # ==========================================
    # SAVE CONVERSATION
    # ==========================================

    c.set_state(uid, state)

    # ==========================================
    # RETURN STRUCTURED RESPONSE
    # ==========================================

    return {

        "reply": response,

        "action": action,

        "cart": final_cart,

        "preview": preview,

        "order": order,
        "payment": payment,

        "recommendations": recommendations,

        "restaurants": restaurants,

        "selected_restaurant": selected_restaurant,

        "allergy_checked": state.get(
            "allergy_checked",
            False
        ),

        "allergy_options": [

            "Peanuts",
            "Dairy",
            "Gluten",
            "Eggs",
            "Tree nuts",
            "Soy",
            "Shellfish"

        ] if action == "allergy_question" else [],

        "active_allergens": sorted(

            set(profile.get("allergens", []))

            | set(

                state.get("filters", {}).get(
                    "exclude_allergens", []
                )
            )
        ),

        "request_budget": state.get(

            "request_budget",

            profile["budget"]
        ),

        "language": (
            "hinglish" if hinglish else "english"
        ),

        "tool_calls": trace,

        "latency_ms": round(
            (time.perf_counter() - started) * 1000
        ),

        "prompt_tokens": prompt_tokens,

        "completion_tokens": completion_tokens
    }


# TWIGGY MULTILINGUAL V1

import multilingual_input as multi

_original_genie_run = run


async def run(uid, token, text, endpoint, emit):

    if not multi.needs_translation(text):

        return await _original_genie_run(
            uid, token, text, endpoint, emit
        )

    started = time.perf_counter()

    state = c.get_state(uid)
    profile = c.profile(uid)

    # Translation cannot authorize an order.

    clear_confirmation(uid, state)
    c.set_state(uid, state)

    translated = ""
    pt = ct = 0

    try:

        translated, pt, ct = await multi.translate_text(text)

        reply = (
            "I understood: " + translated +
            "\n\nPlease review the English translation in the message box. "
            "Correct any food, budget or allergy details, then press Send."
        )

    except Exception:

        reply = (
            "Translation unavailable. "
            "Please type in English or Hinglish."
        )

    return {
        "reply": reply,
        "translated_text": translated,
        "action": "clarify",
        "cart": c.view_cart(uid),
        "preview": None,
        "order": None,
        "payment": None,
        "recommendations": [],
        "restaurants": [],
        "selected_restaurant": None,

        "allergy_checked": state.get("allergy_checked", False),

        "allergy_options": [],

        "active_allergens": sorted(
            set(profile.get("allergens", [])) |
            set(
                state.get("filters", {}).get(
                    "exclude_allergens", []
                )
            )
        ),

        "request_budget": state.get(
            "request_budget",
            profile["budget"]
        ),

        "language": "english",
        "tool_calls": [],

        "latency_ms": round(
            (time.perf_counter() - started) * 1000
        ),

        "prompt_tokens": pt,
        "completion_tokens": ct
    }
# ==========================================
# TWIGGY AVAILABILITY FIRST V1
# ==========================================

_previous_run_availability = run


async def run(uid, token, text, endpoint, emit):

    t = normalize(text)

    direct_food_request = bool(re.search(
        r"^(?:please\s+)?(?:i want|i would like|"
        r"i feel like eating|i am craving|i'm craving|"
        r"show me|suggest|recommend|mujhe)\b",
        t
    ))

    bare_food_request = bool(re.fullmatch(
        r"pizza(?:s)?|burger(?:s)?|pasta|sandwich(?:es)?|"
        r"momo(?:s)?|sushi|shawarma",
        t
    ))

    problem = None

    # Check food availability before asking allergies.

    if (
        not multi.needs_translation(text)
        and not explicit_allergy_report(t)
        and not parse(text).get("exclude_allergens")
        and (direct_food_request or bare_food_request
             or grounding.restaurant_request(t) is not None
             or grounding.mentioned_specific(t) is not None)
    ):

        problem = catalog_request_problem(
            text,
            parse(text)
        )

    # Available food continues through normal allergy checks.

    if not problem:

        return await _previous_run_availability(
            uid,
            token,
            text,
            endpoint,
            emit
        )

    started = time.perf_counter()

    state = c.get_state(uid)
    profile = c.profile(uid)

    clear_confirmation(uid, state)

    # Preserve existing allergies and cart.
    # A later allergy answer must not resume an unrelated OLD food request.
    if "allergy_pending_text" in state:
        state["allergy_pending_text"] = text

    state["stage"] = "unavailable"

    for key in (
        "selected_dish",
        "selected_restaurant",
        "food_options",
        "restaurant_options"
    ):
        state.pop(key, None)

    c.set_state(uid, state)

    return {

        "reply": problem,

        "action": "unavailable",

        "cart": c.view_cart(uid),

        "preview": None,
        "payment": None,
        "order": None,

        "recommendations": [],
        "restaurants": [],

        "selected_restaurant": None,

        "allergy_checked": state.get(
            "allergy_checked",
            False
        ),

        "allergy_options": [],

        "active_allergens": sorted(
            set(profile.get("allergens", [])) |
            set(
                state.get("filters", {}).get(
                    "exclude_allergens",
                    []
                )
            )
        ),

        "request_budget": state.get(
            "request_budget",
            profile["budget"]
        ),

        "language": "english",

        "tool_calls": [],

        "latency_ms": round(
            (time.perf_counter() - started) * 1000
        ),

        "prompt_tokens": 0,
        "completion_tokens": 0
    }
# TWIGGY ALLERGY RECONFIRMATION FOR FRESH SEARCH

_previous_run_allergy_refresh = run


async def run(uid, token, text, endpoint, emit):

    fresh_search = bool(re.search(
        r"^(?:please\s+)?(?:suggest|recommend)\s+(?:me\s+)?fresh\b"
        r"|^restart recommendations\b|^start fresh\b",
        normalize(text)
    ))

    if fresh_search and not multi.needs_translation(text):

        state = c.get_state(uid)

        # Ask again without deleting known allergies.
        state["allergy_checked"] = False

        c.set_state(uid, state)

    return await _previous_run_allergy_refresh(
        uid, token, text, endpoint, emit
    )