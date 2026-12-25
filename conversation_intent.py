"""Deterministic, non-authorizing conversation helpers for Twiggy Genie."""
import re

NUMBERS = {name: i for i, name in enumerate(
    ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), 1
)}
ORDINALS = {name: i for i, name in enumerate(
    ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"), 1
)}

def norm(text):
    return re.sub(r"\s+", " ", text.strip().lower().replace("’", "'")).rstrip(".!?").strip()

def is_greeting(text):
    return bool(re.fullmatch(r"(?:hi|hello|hey|namaste|good morning|good afternoon|good evening)(?: genie| bro)?", norm(text)))

def quantity_only(text):
    m = re.fullmatch(r"(?:make it|change quantity to|quantity|i want)\s+(\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten)(?:\s+(?:portions?|servings?))?(?: please)?", norm(text))
    if m:
        return int(m[1]) if m[1].isdigit() else NUMBERS[m[1]]
    return None

def option_number(text):
    t = norm(text)
    m = re.fullmatch(r"(?:(?:i'll (?:take|go with)|i will (?:take|go with)|i choose|choose|select|pick|go with|the)\s+)?(?:the\s+)?(?:(?:option|dish|restaurant|number)\s+)?(\d{1,3}|first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)(?:\s+(?:one|option|dish|restaurant))?(?:\s+(?:looks good|please))?", t)
    if not m:
        return None
    return int(m[1]) if m[1].isdigit() else ORDINALS[m[1]]

def resolve(text, state):
    """Exact aliases only. Never synthesize add, confirmation, payment or cancellation."""
    t = norm(text)
    if state.get("allergy_pending_text") or state.get("allergy_unknown"):
        return text
    n = option_number(t)
    if n is not None:
        stage = state.get("stage")
        if stage == "food" and not re.search(r"\brestaurant\b", t):
            return f"Choose dish {n}"
        if stage in {"restaurant", "selected"} and not re.search(r"\bdish\b", t):
            return f"Choose restaurant {n}"
        return text
    q = quantity_only(t)
    dish = state.get("selected_dish")
    if q is not None and isinstance(dish, str) and dish and state.get("stage") in {"restaurant", "selected"}:
        return f"make it {q} {dish}"
    if t in {"something else", "anything else", "any other options", "show me something different", "show another option", "what else", "more please", "kuch aur", "aur dikhao"}:
        return "Show more options"
    if state.get("selected_dish") and state.get("stage") in {"restaurant", "selected"}:
        if t in {"something cheaper", "show cheaper options", "lowest cost", "cheaper please", "which is cheapest", "sasta wala"}:
            return "Cheapest"
        if t in {"which is fastest", "which arrives first", "faster please", "show faster options"}:
            return "Fastest"
        if t in {"which is best rated", "best rating", "highest rated", "show top rated"}:
            return "Best rated"
        m = re.fullmatch(r"(?:under|below|within|budget(?: is| of)?|maximum|max)\s*(?:₹|rs\.?\s*)?(\d+)(?:\s*(?:rupees|rs|₹))?(?: please)?", t)
        if m:
            return f"{dish} under {m[1]}"
    m = re.fullmatch(r"(?:budget is|my budget is|max|maximum)\s*(?:₹|rs\.?\s*)?(\d+)(?:\s*(?:rupees|rs|₹))?(?: please)?", t)
    if m:
        return f"Suggest food under {m[1]}"
    return text

def unresolved_reference(text, state):
    t = norm(text)
    # Exact legacy choice commands must still reach their original handlers.
    if re.fullmatch(r"(?:choose|select) (?:dish|option|restaurant) \d+", t):
        return False
    if quantity_only(t) is not None:
        return True
    return option_number(t) is not None

def reset_state(state, last_order=None):
    """Reset presentation state but retain allergy facts and unsupported reports."""
    out = {"filters": {"exclude_allergens": list(state.get("filters", {}).get("exclude_allergens", []))}}
    if state.get("allergy_unknown"):
        out["allergy_unknown"] = list(state["allergy_unknown"])
    if last_order or state.get("last_order"):
        out["last_order"] = last_order or state["last_order"]
    out["allergy_checked"] = False
    return out
