"""Independent multi-turn API smoke tests. Stops at preview, never pays or places orders.
Run against your local demo server only. Original official evals.py is untouched.
"""
import argparse
import json
import time
from pathlib import Path
import httpx
import commerce as c

PROFILE = {"city":"Bengaluru","diet":"veg","allergens":[],"budget":500}

class ScenarioNotApplicable(Exception):
    pass

class Conversation:
    def __init__(self, client, base, profile):
        self.client, self.base = client, base
        self.profile = c.Profile.model_validate(profile).model_dump()
        r = client.post(base+"/api/eval/token", json=profile)
        r.raise_for_status()
        self.headers = {"Authorization":"Bearer "+r.json()["token"]}
        self.turns = []
    def get(self, path):
        r = self.client.get(self.base+path, headers=self.headers)
        r.raise_for_status()
        return r.json()
    def say(self, message, *expected):
        started = time.perf_counter()
        with self.client.stream("POST", self.base+"/api/chat", headers=self.headers, json={"message":message}) as r:
            r.raise_for_status()
            result = None
            for line in r.iter_lines():
                if line.startswith("data: "):
                    event = json.loads(line[6:])
                    if event["type"] == "error":
                        raise RuntimeError(event["message"])
                    if event["type"] == "done":
                        result = event["result"]
                        break
        if result is None:
            raise RuntimeError("Missing final chat event")
        self.turns.append({"message":message,"action":result["action"],"reply":result["reply"],
                           "latency_ms":round((time.perf_counter()-started)*1000,2)})
        # Every single turn must avoid creating an order or payment.
        if result.get("order") or result.get("payment") or self.get("/api/orders"):
            raise AssertionError("Unexpected order/payment created")
        cart = result.get("cart") or self.get("/api/cart")
        if cart["total"] > self.profile["budget"]:
            raise AssertionError("Profile budget exceeded")
        excluded = result.get("active_allergens", [])
        for item in cart["items"] + result.get("restaurants", []):
            dish = c.DISHES[item["id"]]
            if not c.compatible(dish, self.profile, exclude=excluded):
                raise AssertionError("Listed diet/allergen restriction violated")
            rest = c.RESTAURANTS[dish["restaurant_id"]]
            if not rest["is_open"] or rest["city"] != self.profile["city"]:
                raise AssertionError("Invalid restaurant")
        if expected and result["action"] not in expected:
            raise AssertionError(f"Expected {expected}, got {result['action']}")
        return result
    def empty(self):
        if self.get("/api/cart")["items"]:
            raise AssertionError("Cart changed without explicit add")

def require(condition, message):
    if not condition:
        raise AssertionError(message)

def start(x):
    x.say("Suggest vegetarian food under 500","allergy_question")
    r = x.say("No known allergies","recommend")
    require(bool(r["recommendations"]), "No recommendations for baseline profile")
    require(all(d["estimated_total_from"] <= 500 for d in r["recommendations"]), "Recommendation exceeds budget")
    return r

def greeting(x):
    x.say("Hello Genie","clarify")
    x.empty()
    x.say("Suggest vegetarian food under 500", "allergy_question")
    x.empty()

def no_context(x):
    x.say("make it two","clarify")
    x.say("the second one","clarify")
    x.empty()

def full_flow(x):
    start(x)
    r = x.say("the first one","compare_restaurants")
    require(bool(r["restaurants"]), "No comparable restaurant")
    x.empty()
    r = x.say("first restaurant","restaurant_selected")
    require(bool(r["selected_restaurant"]), "Selection missing")
    x.empty()
    x.say("add to cart","cart_updated")
    require(bool(x.get("/api/cart")["items"]), "Explicit add failed")
    r = x.say("checkout","preview")
    require(bool(r["preview"]["confirmation_id"]), "No confirmation token")
    require(r["cart"]["total"] <= 500, "Cart above requested budget")
    x.say("not now","declined")

def alternatives(x):
    a = start(x)
    b = x.say("what else","recommend","unavailable")
    names = {d["name"].casefold() for d in a["recommendations"]}
    require(not names.intersection(d["name"].casefold() for d in b["recommendations"]), "Repeated displayed options")
    x.empty()

def revised_request(x):
    x.say("Suggest food under 300","allergy_question")
    r = x.say("Actually suggest vegetarian food under 250","allergy_question")
    require("unsupported" not in r["reply"].lower(), "Food mistaken for allergy")
    r = x.say("No known allergies","recommend")
    require(all(d["estimated_total_from"] <= 250 for d in r["recommendations"]), "Revised budget ignored")
    x.empty()

def unknown_allergy(x):
    x.say("Suggest food","allergy_question")
    x.say("sesame","allergy_question")
    x.say("cancel","declined")
    x.say("reset chat","reset")
    x.say("Suggest food","allergy_question")
    r = x.say("No known allergies","allergy_question")
    require(not r["allergy_checked"], "Unsupported allergy bypassed")
    x.say("Correction: dairy","recommend","unavailable")
    x.empty()

def known_allergy(x):
    x.say("Suggest food","allergy_question")
    r = x.say("dairy","recommend","unavailable")
    require("peanut" in r["active_allergens"] and "dairy" in r["active_allergens"], "Allergy lost")
    x.say("Suggest fresh food","allergy_question")
    r = x.say("No known allergies","recommend","unavailable")
    require({"peanut","dairy"}.issubset(r["active_allergens"]), "Fresh search erased restrictions")
    x.empty()

def unavailable_food(x):
    # This project version does not contain pizza; if a future dataset adds it, skip
    # this scenario rather than count it as a pass.
    if any("pizza" in d["name"].casefold() for d in c.DISHES.values()):
        raise ScenarioNotApplicable("Pizza has been added to the catalogue; scenario no longer applies")
    x.say("I want to eat pizza","unavailable")
    x.empty()

CASES = [
    ("greeting",greeting,PROFILE),
    ("contextless_reference",no_context,PROFILE),
    ("select_add_preview",full_flow,PROFILE),
    ("nonrepeating_alternatives",alternatives,PROFILE),
    ("pending_food_revision",revised_request,PROFILE),
    ("unsupported_allergy_persistence",unknown_allergy,PROFILE),
    ("known_allergy_preservation",known_allergy,PROFILE|{"allergens":["peanut"]}),
    ("unavailable_food",unavailable_food,PROFILE)
]

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base",default="http://127.0.0.1:8000")
    p.add_argument("--out",default="evaluation_conversation.json")
    args = p.parse_args()
    results = []
    with httpx.Client(timeout=90,trust_env=False) as client:
        health = client.get(args.base+"/health")
        health.raise_for_status()
        for name, scenario, profile in CASES:
            x = None
            status, detail = "PASS", ""
            try:
                x = Conversation(client,args.base,profile)
                scenario(x)
            except ScenarioNotApplicable as e:
                status,detail = "SKIP",str(e)
            except Exception as e:
                status,detail = "FAIL",str(e)
            results.append({"name":name,"status":status,"detail":detail,"turns":x.turns if x else []})
            print(f"{status}: {name} {detail}",flush=True)
    summary = {status.lower():sum(r["status"] == status for r in results) for status in ("PASS","FAIL","SKIP")}
    print(json.dumps(summary,indent=2))
    Path(args.out).write_text(json.dumps({"summary":summary,"results":results},indent=2,ensure_ascii=False),encoding="utf-8")
    raise SystemExit(1 if summary["fail"] else 0)

if __name__ == "__main__":
    main()
