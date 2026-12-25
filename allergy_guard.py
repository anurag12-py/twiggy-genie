
"""Food allergy confirmation and conversation safety."""

import re
from conversation_intent import is_greeting, option_number, quantity_only


SUPPORTED_ALLERGENS = {
    "peanut",
    "dairy",
    "gluten",
    "egg",
    "tree_nut",
    "soy",
    "shellfish"
}


ALLERGY_ALIASES = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "moongfali": "peanut",

    "milk": "dairy",
    "dairy": "dairy",
    "doodh": "dairy",

    "gluten": "gluten",
    "wheat": "gluten",
    "gehun": "gluten",

    "egg": "egg",
    "eggs": "egg",
    "anda": "egg",

    "tree nuts": "tree_nut",
    "tree nut": "tree_nut",
    "tree_nut": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "badam": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "kaju": "tree_nut",

    "soy": "soy",
    "soya": "soy",

    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish"
}


NO_ALLERGIES = {
    "no",
    "none",
    "no allergy",
    "no allergies",
    "no known allergies",
    "i have no allergies",
    "i have no known allergies",
    "no additional allergies",
    "nahi",
    "koi allergy nahi",
    "mujhe koi allergy nahi hai",
    "नहीं",
    "कोई एलर्जी नहीं"
}


def normalize(text):

    return re.sub(
        r"\s+",
        " ",
        text.lower().strip().replace("’", "'")
    ).rstrip(".!?")


# ==========================================
# EXTRACT ALLERGY ANSWER
# ==========================================

def parse_allergy_answer(text):

    text = normalize(text)

    if text in NO_ALLERGIES:

        return set(), []

    text = re.sub(
        r"^(?:yes,?\s*|haan,?\s*)",
        "",
        text
    )

    text = re.sub(
        r"^(?:i am allergic to|i have allergies to|"
        r"allergic to|allergy to|allergies to|"
        r"mujhe)\s+",
        "",
        text
    )

    text = re.sub(
        r"\s+(?:se allergy hai|allergy hai)$",
        "",
        text
    )

    parts = re.split(
        r"\s*(?:,|;|/|\band\b|\baur\b|\b&\b)\s*",
        text
    )

    allergies = set()
    unknown = []

    for part in parts:

        part = part.strip()

        part = re.sub(
            r"^(?:no|avoid|without|bina)\s+",
            "",
            part
        )

        if not part:
            continue

        if part in ALLERGY_ALIASES:

            allergies.add(
                ALLERGY_ALIASES[part]
            )

        else:

            unknown.append(part)

    if not allergies and not unknown:
        unknown = ["(no ingredient specified)"]

    return allergies, unknown


# ==========================================
# SAVE ALLERGY RESTRICTIONS
# ==========================================

def save_allergies(state, profile, allergies):

    filters = state.setdefault("filters", {})

    previous = set(
        filters.get("exclude_allergens", [])
    )

    saved_profile = set(
        profile.get("allergens", [])
    )

    combined = (
        previous
        | saved_profile
        | set(allergies)
    )

    filters["exclude_allergens"] = sorted(combined)

    return sorted(combined)


# ==========================================
# ALLERGY QUESTION
# ==========================================

def allergy_question(state, profile, hinglish=False):

    saved = sorted(
        set(profile.get("allergens", []))
        | set(
            state.get("filters", {}).get(
                "exclude_allergens", []
            )
        )
    )

    if hinglish:

        message = (
            "Food recommend karne se pehle, "
            "kya aapko kisi ingredient se allergy hai?\n\n"
            "Peanuts, Dairy, Gluten, Eggs, "
            "Tree nuts, Soy ya Shellfish?\n\n"
            "Agar koi known allergy nahi hai, "
            "'No known allergies' likhein."
        )

    else:

        message = (
            "Before recommending food, do you have "
            "any known food allergies?\n\n"
            "Peanuts, Dairy, Gluten, Eggs, "
            "Tree nuts, Soy or Shellfish?\n\n"
            "You can enter multiple allergens separated "
            "by commas, or say 'No known allergies'."
        )

    if saved:

        message += (
            "\n\nExisting restrictions: "
            + ", ".join(saved)
            + ". These restrictions will remain active."
        )

    message += (
        "\n\nOur catalogue only checks listed allergens. "
        "Actual ingredients and cross-contamination "
        "cannot be independently verified."
    )

    return message


# ==========================================
# IDENTIFY FOOD REQUEST
# ==========================================

def is_food_request(text, parsed):
    if parsed.get("dish_name"):
        return True
    if any(k in parsed for k in (
        "budget", "diet", "min_spice", "max_spice", "max_eta_minutes", "cuisine", "exclude_allergens"
    )):
        return True
    return bool(re.search(
        r"\b(suggest|recommend|request|food|hungry|craving|breakfast|lunch|dinner|snacks?|"
        r"khana|chahiye|batao|dikhao|more options|something else|alternative|kuch aur)\b", text
    ))

def explicit_allergy_report(text):
    return bool(re.search(r"\b(?:allergy|allergies|allergic)\b", normalize(text)))

def reported_allergies(text):
    """Capture additional explicit allergy clauses before any answer can omit them."""
    t = normalize(text)
    m = re.search(r"\b(?:allergic to|allerg(?:y|ies) to)\s+(.+)", t)
    if not m:
        # Hinglish form: "mujhe sesame se allergy hai".
        m = re.fullmatch(r"(?:mujhe\s+)?(.+?)\s+se allergy hai", t)
    if not m:
        m = re.fullmatch(r"(?:i have (?:an? )?)?(.+?) allerg(?:y|ies)", t)
        if m and t not in NO_ALLERGIES:
            return parse_allergy_answer(m[1])
        if explicit_allergy_report(t) and t not in NO_ALLERGIES and not re.search(r"\b(?:no|not)\s+(?:known\s+)?allerg", t):
            return set(), [t]
        return set(), []
    terms = re.split(r"\s*[,;]\s*(?=(?:i |please |suggest |recommend |show |under |budget ))|\s+(?:under|below|within|for dinner|for lunch|please|but i)\b", m[1], maxsplit=1)[0]
    return parse_allergy_answer(terms)

def clear_choices(state):
    for key in ("food_options", "restaurant_options", "selected_dish", "selected_restaurant", "stage", "seen_foods", "recommendation_signature"):
        state.pop(key, None)

def unknown_prompt(state):
    return (
        "Your reported allergy terms are not supported by our catalogue: "
        + ", ".join(state.get("allergy_unknown", []))
        + ". I cannot reliably filter food for those allergies. "
        "Do not rely on this demo for them. If your answer was actually incorrect, "
        "enter 'Correction:' followed by the correct list. Existing known restrictions remain active."
    )

def remember_allergies(state, profile, parsed, text):
    known, unknown = reported_allergies(text)
    save_allergies(state, profile, set(parsed.get("exclude_allergens", [])) | known)
    if unknown:
        state["allergy_unknown"] = sorted(set(state.get("allergy_unknown", [])) | set(unknown))

def pending_request(state, profile, parsed, text):
    # Only preserve the request budget when replacing an unanswered food request;
    # stricter saved diet and exclusion rules are never removed.
    budget = parsed.get("budget")
    if type(budget) is int and budget > 0:
        state["request_budget"] = min(budget, profile["budget"])
    filters = state.setdefault("filters", {})
    if parsed.get("diet") in {"veg", "jain", "eggetarian", "nonveg"}:
        filters["diet"] = parsed["diet"]
    for key in ("min_spice", "max_spice", "max_eta_minutes"):
        value = parsed.get(key)
        upper = 180 if key == "max_eta_minutes" else 5
        if type(value) is int and 1 <= value <= upper:
            if key == "min_spice":
                filters.pop("max_spice", None)
            elif key == "max_spice":
                filters.pop("min_spice", None)
            filters[key] = value
    remember_allergies(state, profile, parsed, text)
    state["allergy_pending_text"] = text
    state["allergy_checked"] = False
    clear_choices(state)

def check_allergies(state, profile, text, parsed, hinglish=False):
    lower = normalize(text).strip()
    question = lambda: allergy_question(state, profile, hinglish)

    if lower in {"reset chat", "new chat", "clear chat"}:
        return None, None
    if lower in {"cancel", "not now", "don't order", "no thanks"}:
        state.pop("allergy_pending_text", None)
        # Never delete an unsupported allergy via a navigation action.
        return None, None
    if lower.startswith("track") or "where is my order" in lower or lower.startswith("cancel order"):
        return None, None

    fresh = bool(re.search(r"^(?:please\s+)?(?:suggest|recommend)\s+(?:me\s+)?fresh\b|^restart recommendations\b|^start fresh\b", lower))
    new_search = bool(re.search(r"^(?:please\s+)?(?:suggest|recommend|request)\b", lower))
    follow_up = bool(re.search(r"\b(more|another|alternative|alternatives|different|something else|cheaper|kuch aur|sort|cheapest|fastest|best rated)\b", lower))
    pending = "allergy_pending_text" in state
    correction = lower.startswith("correction:")
    answer = text.split(":", 1)[1].strip() if correction else text
    allergies, unknown = parse_allergy_answer(answer)
    explicit_none = normalize(answer) in NO_ALLERGIES
    valid_answer = explicit_none or (bool(allergies) and not unknown)
    mutation_or_choice = bool(
        option_number(lower) is not None or quantity_only(lower) is not None
        or re.fullmatch(r"(?:choose|select|add)\s+(?:dish|restaurant|option)\s+\d+", lower)
        or lower in {"add to cart", "add selected dish", "add it to cart", "cart mein add karo", "cart me add karo",
                     "checkout", "review order", "review my order", "preview order", "confirm order", "place order",
                     "confirm", "pay now", "proceed to payment", "proceed to test payment", "yes, place my order"}
    )

    # An unresolved allergy cannot be bypassed by reset, search or a normal "no".
    if state.get("allergy_unknown") and not correction:
        state["allergy_checked"] = False
        if is_greeting(lower) and not pending:
            return None, None
        if is_food_request(lower, parsed) or fresh:
            pending_request(state, profile, parsed, text)
        elif not pending:
            state["allergy_pending_text"] = "Suggest food"
        return unknown_prompt(state), None

    # If a correction is explicitly supplied, require an actual answer and keep known exclusions.
    if correction and (pending or state.get("allergy_unknown")):
        if not valid_answer:
            save_allergies(state, profile, allergies)
            if unknown and normalize(answer) not in {"", "yes", "haan", "han"}:
                state["allergy_unknown"] = sorted(set(state.get("allergy_unknown", [])) | set(unknown))
            return "Please provide a corrected list of ingredients, or 'Correction: No known allergies' only if accurate.", None
        state.pop("allergy_unknown", None)
        save_allergies(state, profile, allergies)
        state["allergy_checked"] = True
        return None, state.pop("allergy_pending_text", "Suggest food")

    if pending:
        if is_greeting(lower) or not lower.strip(" ,;/&") or lower in {"yes", "yes please", "haan", "han", "हाँ", "i don't know", "not sure"}:
            return "Please name your known allergens, or say 'No known allergies' if accurate.\n\n" + question(), None
        if valid_answer:
            save_allergies(state, profile, allergies)
            state["allergy_checked"] = True
            return None, state.pop("allergy_pending_text")
        if mutation_or_choice or (follow_up and not parsed and not fresh):
            return question(), None
        # A FOOD request while awaiting an answer revises the pending search, not the allergen list.
        if is_food_request(lower, parsed) and (not explicit_allergy_report(lower) or re.search(r"\b(?:suggest|recommend|request|i want|show me|food|dinner|lunch)\b", lower)):
            pending_request(state, profile, parsed, text)
            if state.get("allergy_unknown"):
                return unknown_prompt(state), None
            return "I updated your food request.\n\n" + question(), None
        # A declaration with unsupported ingredients stays blocked.
        save_allergies(state, profile, allergies)
        if unknown:
            state["allergy_unknown"] = unknown
            state["allergy_checked"] = False
            return unknown_prompt(state), None
        return question(), None

    # Greetings and contextless shorthand must not become food allergy questions.
    if is_greeting(lower) or quantity_only(lower) is not None or option_number(lower) is not None:
        return None, None

    # Preserve the user's chosen confirmation behavior for explicit fresh/new searches.
    new_allergy = bool(parsed.get("exclude_allergens") or explicit_allergy_report(lower))
    if fresh or (new_search and not follow_up) or new_allergy or (
        not state.get("allergy_checked") and (is_food_request(lower, parsed) or mutation_or_choice)
    ):
        standalone = explicit_allergy_report(lower) and not is_food_request(lower, {k:v for k,v in parsed.items() if k != "exclude_allergens"})
        resume = "Suggest food" if mutation_or_choice or standalone else text
        pending_request(state, profile, parsed, text)
        state["allergy_pending_text"] = resume
        if state.get("allergy_unknown"):
            return unknown_prompt(state), None
        return question(), None

    return None, None
