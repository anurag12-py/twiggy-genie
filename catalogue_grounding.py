"""Resolve explicit catalogue dish/restaurant requests without substitution."""
import re

# These are specific dish types, not broad cuisines or protein preferences.
# Canonical names must exist in the supplied catalogue.
SPECIFIC = ("chicken biryani","mutton biryani","paneer biryani","egg biryani",
            "veg biryani","vegetable biryani","prawn curry","egg fried rice",
            "chicken fried rice","chicken curry")

def norm(text):
    return re.sub(r"\s+", " ", text.lower().strip().replace("’","'")).rstrip(".!?").strip()

def phrase_pattern(phrase):
    words=phrase.split()
    # Recognize biryanis/curries, without treating an unrelated dish as an alias.
    last=words[-1]
    ending=(re.escape(last[:-1])+"ies" if last.endswith("y") else re.escape(last)+"s")
    return r"(?<!\w)"+r"\s+".join(re.escape(w) for w in words[:-1])+(r"\s+" if len(words)>1 else "")+r"(?:"+re.escape(last)+"|"+ending+r")(?!\w)"

def mentioned_specific(text):
    t=norm(text)
    for name in SPECIFIC:
        pattern=phrase_pattern(name)
        for m in re.finditer(pattern,t):
            prefix=t[:m.start()]
            suffix=t[m.end():]
            if re.search(r"\b(?:no|not|avoid|without|except|bina|don't want|do not want)\s+(?:any\s+)?$",prefix) or re.match(r"\s+(?:nahi|mat)\b",suffix):
                continue
            return name
    return None

def candidates(phrase,names):
    pattern=phrase_pattern(norm(phrase))
    return sorted({name for name in names if re.search(pattern,norm(name))})

def resolve_dish(text,names):
    t=norm(text)
    explicit=mentioned_specific(t)
    if explicit:
        matches=candidates(explicit,names)
        # If several catalogue variants exist, an entire canonical name can disambiguate.
        full=[name for name in matches if re.search(r"(?<!\w)"+re.escape(norm(name))+r"(?!\w)",t)]
        if full:
            return max(full,key=len)
        return matches[0] if len(matches)==1 else None
    # Preserve the original exact-name matcher for all other dish types.
    for name in sorted(names,key=len,reverse=True):
        if re.search(r"(?<!\w)"+re.escape(norm(name))+r"(?!\w)",t):
            return name
    return None

def dish_problem(text,names):
    explicit=mentioned_specific(text)
    if explicit is None: return None
    matches=candidates(explicit,names)
    if not matches:
        return f"{explicit.title()} is not in our current catalogue. No other dish was selected. Your cart is unchanged."
    if len(matches)>1 and resolve_dish(text,names) is None:
        return "Several catalogue dishes match that request: " + ", ".join(matches[:8]) + ". Please tell me the exact dish name. Your cart is unchanged."
    return None

def restaurant_request(text):
    t=norm(text)
    # Conservative explicit restaurant form, e.g. “order from Spice House 7, whatever…”.
    m=re.match(r"^(?:please\s+)?(?:order|get food|get me food|buy food)\s+from\s+(.+)$",t)
    if not m: return None
    name=re.split(r"[,;!?]|\s+(?:whatever they recommend|whatever is available|please|under|below|within|for dinner|for lunch|with no|without|i am allergic)\b",m[1],maxsplit=1)[0].strip(" .\"'")
    if not name or name in {"any restaurant","anywhere","somewhere","a restaurant","the restaurant"}:
        return None
    return name

def restaurant_problem(text,restaurants):
    requested=restaurant_request(text)
    if not requested: return None
    matches=[r for r in restaurants if norm(r["name"])==requested]
    if not matches:
        return f"{requested.title()} is not available in our current restaurant catalogue. I will not substitute another restaurant. Your cart is unchanged."
    # The current comparison MCP tool does not expose a restaurant-name filter.
    # Do not pretend it does or silently choose a competing restaurant.
    return f"For an order specifically from {matches[0]['name']}, open that restaurant in Discover food and choose its menu. I will not substitute another restaurant in chat. Your cart is unchanged."
