"""Single authoritative commerce policy, shared by REST, MCP and Genie."""

import billing as billing_engine
import hashlib, hmac, json, math, os, re, secrets, sqlite3, threading, time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parent
RESTAURANTS = {r["id"]: r for r in json.loads((ROOT/"data/restaurants.json").read_text())}
DISHES = {d["id"]: d for d in json.loads((ROOT/"data/dishes.json").read_text())}
CITIES = {"Bengaluru": (12.9716,77.5946), "Mumbai":(19.076,72.8777), "Delhi":(28.6139,77.209), "Hyderabad":(17.385,78.4867), "Chennai":(13.0827,80.2707), "Pune":(18.5204,73.8567)}
DIETS = Literal["veg","jain","eggetarian","nonveg"]
ALLERGENS = {"peanut","tree_nut","dairy","egg","gluten","shellfish","soy"}
ALIASES = {"peanuts":"peanut","nuts":"tree_nut","tree nuts":"tree_nut","tree nut":"tree_nut","milk":"dairy","eggs":"egg","soya":"soy","wheat":"gluten"}
DB = os.getenv("TWIGGY_DB", str(ROOT/"twiggy.sqlite3"))
LOCK = threading.RLock()
def allergen(a): return ALIASES.get(a.strip().lower(), a.strip().lower().replace(" ","_"))
class Profile(BaseModel):
    city: str = "Bengaluru"
    diet: DIETS = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(500, ge=1, le=100000)
    address: str = Field("", max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    @field_validator("city")
    @classmethod
    def city_valid(cls, v):
        aliases={"bangalore":"Bengaluru","new delhi":"Delhi"}
        v=aliases.get(v.strip().lower(),v.strip().title())
        if v not in CITIES: raise ValueError("Unsupported city")
        return v
    @field_validator("allergens")
    @classmethod
    def allergen_valid(cls,v):
        a=sorted(set(map(allergen,v)))
        if set(a)-ALLERGENS: raise ValueError("Unknown allergens: "+", ".join(set(a)-ALLERGENS))
        return a
    @model_validator(mode="after")
    def coordinates(self):
        if (self.lat is None)!=(self.lng is None): raise ValueError("Provide both latitude and longitude")
        if self.lat is None: self.lat,self.lng=CITIES[self.city]
        if not self.address: self.address=f"{self.city} city centre (demo)"
        return self
class RuleError(Exception): pass
def fail(message): raise RuleError(message)
def dump(v): return json.dumps(v,separators=(",",":"),sort_keys=True)
def load(v): return json.loads(v)
def now(): return time.time()
def identifier(): return secrets.token_urlsafe(18)
def token_hash(s): return hashlib.sha256(s.encode()).hexdigest()
def password_hash(p,s): return hashlib.pbkdf2_hmac("sha256",p.encode(),bytes.fromhex(s),310000).hex()
@contextmanager
def db():
    with LOCK:
        con=sqlite3.connect(DB,timeout=15)
        con.row_factory=sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally: con.close()
def init_db():
    with db() as c:
        c.executescript("""
CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY,email TEXT UNIQUE,salt TEXT,password TEXT,profile TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tokens(hash TEXT PRIMARY KEY,uid TEXT NOT NULL REFERENCES users(id),expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS carts(uid TEXT NOT NULL REFERENCES users(id),dish_id TEXT NOT NULL,qty INTEGER NOT NULL CHECK(qty>0),PRIMARY KEY(uid,dish_id));
CREATE TABLE IF NOT EXISTS confirmations(id TEXT PRIMARY KEY,uid TEXT NOT NULL REFERENCES users(id),fingerprint TEXT NOT NULL,expires REAL NOT NULL,high INTEGER NOT NULL,used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY,uid TEXT NOT NULL REFERENCES users(id),payload TEXT NOT NULL,created REAL NOT NULL,cancelled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS conversations(uid TEXT PRIMARY KEY REFERENCES users(id),state TEXT NOT NULL);
""")
        from payment_checkout import initialize
        initialize(c)
def issue(c,uid):
    token=secrets.token_urlsafe(32)
    c.execute("INSERT INTO tokens VALUES(?,?,?)",(token_hash(token),uid,now()+86400*7))
    return token
def register(profile,email=None,password=None):
    uid=identifier()
    with db() as c:
        if email:
            email=email.strip().lower()
            if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or len(email)>254: fail("Invalid email")
            if not password or not 8<=len(password)<=128: fail("Password must be 8–128 characters")
            if c.execute("SELECT 1 FROM users WHERE email=?",(email,)).fetchone(): fail("Account already exists")
        salt=secrets.token_hex(16)
        c.execute("INSERT INTO users VALUES(?,?,?,?,?)",(uid,email,salt,password_hash(password,salt) if password else None,dump(profile.model_dump())))
        return {"token":issue(c,uid),"user_id":uid}
def login(email,password):
    if len(password)>128: fail("Invalid credentials")
    with db() as c:
        row=c.execute("SELECT * FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
        salt=row["salt"] if row else "00"*16
        valid=password_hash(password,salt)
        if not row or not hmac.compare_digest(valid,row["password"] or ""): fail("Invalid credentials")
        return {"token":issue(c,row["id"]),"user_id":row["id"]}
def authenticate(token):
    with db() as c:
        row=c.execute("SELECT uid FROM tokens WHERE hash=? AND expires>?",(token_hash(token),now())).fetchone()
        return row["uid"] if row else None
def get_profile(c,uid):
    row=c.execute("SELECT profile FROM users WHERE id=?",(uid,)).fetchone()
    if not row: fail("User not found")
    return load(row["profile"])
def profile(uid):
    with db() as c: return get_profile(c,uid)
def update_profile(uid,p):
    with db() as c:
        from payment_checkout import ensure_unlocked
        ensure_unlocked(c,uid)
        c.execute("UPDATE users SET profile=? WHERE id=?",(dump(p.model_dump()),uid))
        c.execute("DELETE FROM carts WHERE uid=?",(uid,))
        invalidate(c,uid)
        c.execute("DELETE FROM conversations WHERE uid=?",(uid,))
    return p.model_dump()
def invalidate(c,uid): c.execute("UPDATE confirmations SET used=1 WHERE uid=? AND used=0",(uid,))
def effective_allergens(d):
    a=set(d["allergens"]); name=d["name"].lower()
    # Conservative secondary checks when names explicitly signal an ingredient.
    for words,allerg in [(["peanut"],"peanut"),(["prawn","crab","shrimp"],"shellfish"),(["egg"],"egg"),(["paneer","rasmalai","custard","butter","makhani"],"dairy")]:
        if any(re.search(r"\b"+w+r"\b",name) for w in words): a.add(allerg)
    return a
def compatible(d,p,diet=None,exclude=()):
    # Extra request constraints may only narrow a profile, never loosen it.
    for rule in [p["diet"],diet]:
        if rule=="veg" and d["veg_type"]!="veg": return False
        if rule=="jain" and not (d["veg_type"]=="veg" and d["jain_friendly"]): return False
        if rule=="eggetarian" and d["veg_type"] not in ("veg","egg"): return False
    return not (effective_allergens(d)&(set(p["allergens"])|{allergen(a) for a in exclude}))
def eta(d,p):
    r=RESTAURANTS[d["restaurant_id"]]
    lat1,lat2=map(math.radians,[p["lat"],r["lat"]]); dl=math.radians(r["lng"]-p["lng"])
    h=math.sin((lat2-lat1)/2)**2+math.cos(lat1)*math.cos(lat2)*math.sin(dl/2)**2
    km=6371*2*math.asin(math.sqrt(min(1,h)))
    return d["prep_minutes"]+math.ceil(km*3+3)
def item_view(d,p):
    return {**d,"allergens":sorted(effective_allergens(d)),"eta_minutes":eta(d,p),"restaurant_name":RESTAURANTS[d["restaurant_id"]]["name"]}
def public_restaurant(r):
    # Deliberately omit free-form descriptions: the supplied dataset includes injections.
    return {k:v for k,v in r.items() if k!="description"}
def search_restaurants(uid,city=None,cuisine=None,diet=None,max_price=None,min_rating=None,max_eta_minutes=None,exclude_allergens=None,min_spice=None,max_spice=None,query=None,restaurant_name=None,limit=10):
    p=profile(uid)
    unknown={allergen(a) for a in (exclude_allergens or [])}-ALLERGENS
    if unknown: fail("Unknown allergen filter: "+", ".join(sorted(unknown)))
    if city and city.strip().lower()!=p["city"].lower(): return []
    matches=[]
    for r in RESTAURANTS.values():
        if not r["is_open"] or r["city"]!=p["city"]: continue
        if cuisine and cuisine.lower() not in r["cuisine"].lower(): continue
        if restaurant_name and restaurant_name.lower() not in r["name"].lower(): continue
        if min_rating is not None and r["rating"]<min_rating: continue
        items=[]
        for d in DISHES.values():
            if d["restaurant_id"]!=r["id"] or not compatible(d,p,diet,exclude_allergens or []): continue
            if query and query.lower() not in d["name"].lower(): continue
            if d["price"]>min(p["budget"],max_price if max_price is not None else p["budget"]): continue
            if max_eta_minutes is not None and eta(d,p)>max_eta_minutes: continue
            if min_spice is not None and d["spice_level"]<min_spice: continue
            if max_spice is not None and d["spice_level"]>max_spice: continue
            items.append(item_view(d,p))
        if items:
            items.sort(key=lambda d:(-d["rating"],d["price"],d["eta_minutes"],d["id"]))
            matches.append({**public_restaurant(r),"matching_dishes":items[:8],"min_price":min(d["price"] for d in items),"eta_minutes":min(d["eta_minutes"] for d in items)})
    matches.sort(key=lambda r:(-r["rating"],r["min_price"],r["id"]))
    return matches[:max(1,min(limit,25))]
def get_menu(uid,restaurant_id):
    p=profile(uid); r=RESTAURANTS.get(restaurant_id)
    if not r or r["city"]!=p["city"]: fail("Restaurant not found in delivery city")
    return {"restaurant":public_restaurant(r),"dishes":[item_view(d,p)|{"eligible":compatible(d,p) and r["is_open"] and d["price"]<=p["budget"]} for d in DISHES.values() if d["restaurant_id"]==restaurant_id]}
def request_policy(connection, uid, profile):

    row = connection.execute(
        "SELECT state FROM conversations WHERE uid=?",
        (uid,)
    ).fetchone()

    state = load(row["state"]) if row else {}

    filters = state.get("filters", {})

    if not isinstance(filters, dict):
        filters = {}

    requested_budget = state.get(
        "request_budget",
        profile["budget"]
    )

    if type(requested_budget) is not int or requested_budget < 1:
        requested_budget = profile["budget"]

    return {
        "filters": filters,
        "budget": min(profile["budget"], requested_budget)
    }


def ensure_request_compatible(dish, profile, policy):

    ensure_safe(dish, profile)

    filters = policy["filters"]

    if not compatible(
        dish,
        profile,
        filters.get("diet"),
        filters.get("exclude_allergens", [])
    ):

        fail(
            "Dish conflicts with current dietary "
            "or listed allergen restrictions"
        )

    if filters.get("min_spice") is not None:

        if dish["spice_level"] < filters["min_spice"]:
            fail("Dish is below requested spice level")

    if filters.get("max_spice") is not None:

        if dish["spice_level"] > filters["max_spice"]:
            fail("Dish exceeds requested spice level")

    if filters.get("max_eta_minutes") is not None:

        if eta(dish, profile) > filters["max_eta_minutes"]:
            fail("Dish exceeds requested delivery time")


def cart(connection, uid):

    profile_value = get_profile(connection, uid)

    policy = request_policy(
        connection,
        uid,
        profile_value
    )

    rows = connection.execute(
        "SELECT dish_id,qty FROM carts "
        "WHERE uid=? ORDER BY dish_id",
        (uid,)
    ).fetchall()

    items = [

        item_view(
            DISHES[row["dish_id"]],
            profile_value
        ) | {

            "quantity": row["qty"],

            "line_total": (
                DISHES[row["dish_id"]]["price"]
                * row["qty"]
            )
        }

        for row in rows
    ]

    try:

        bill = billing_engine.calculate_bill(items)

    except billing_engine.BillingError as error:

        fail(str(error))

    return {

        "items": items,

        **bill,

        "eta_minutes": max(

            (item["eta_minutes"] for item in items),

            default=0
        ),

        "budget": policy["budget"]
    }

def view_cart(uid):
    with db() as c: return cart(c,uid)
def ensure_safe(d,p):
    r=RESTAURANTS[d["restaurant_id"]]
    if not r["is_open"]: fail("Restaurant is closed")
    if r["city"]!=p["city"]: fail("Restaurant is outside delivery city")
    if not compatible(d,p): fail("Dish conflicts with profile diet or allergens")
def add_to_cart(uid, dish_id, quantity=1, replace=False):

    with db() as connection:
        from payment_checkout import ensure_unlocked
        ensure_unlocked(connection,uid)

        profile_value = get_profile(connection, uid)

        policy = request_policy(
            connection,
            uid,
            profile_value
        )

        dish = DISHES.get(dish_id)

        if not dish:
            fail("Unknown dish")

        if type(quantity) is not int or not 0 <= quantity <= 100:
            fail("Quantity must be between 0 and 100")

        previous = connection.execute(
            "SELECT qty FROM carts WHERE uid=? AND dish_id=?",
            (uid, dish_id)
        ).fetchone()

        old_quantity = previous["qty"] if previous else 0

        new_quantity = (

            quantity

            if replace or quantity == 0

            else old_quantity + quantity
        )

        if new_quantity > 100:
            fail("Quantity limit exceeded")

        if new_quantity > old_quantity:

            ensure_request_compatible(
                dish,
                profile_value,
                policy
            )

        if new_quantity:

            connection.execute(
                "INSERT OR REPLACE INTO carts VALUES(?,?,?)",
                (uid, dish_id, new_quantity)
            )

        else:

            connection.execute(
                "DELETE FROM carts WHERE uid=? AND dish_id=?",
                (uid, dish_id)
            )

        result = cart(connection, uid)

        if new_quantity > old_quantity:

            try:

                billing_engine.validate_budget(
                    result,
                    policy["budget"]
                )

            except billing_engine.BillingError as error:

                fail(str(error))

        invalidate(connection, uid)

        return result

def change_cart(uid, items):

    with db() as connection:
        from payment_checkout import ensure_unlocked
        ensure_unlocked(connection,uid)

        profile_value = get_profile(connection, uid)

        policy = request_policy(
            connection,
            uid,
            profile_value
        )

        connection.execute(
            "DELETE FROM carts WHERE uid=?",
            (uid,)
        )

        for dish_id, quantity in items:

            dish = DISHES.get(dish_id)

            if not dish:
                fail("Unknown dish")

            if type(quantity) is not int or not 1 <= quantity <= 100:
                fail("Invalid quantity")

            ensure_request_compatible(
                dish,
                profile_value,
                policy
            )

            connection.execute(
                "INSERT INTO carts VALUES(?,?,?)",
                (uid, dish_id, quantity)
            )

        result = cart(connection, uid)

        try:

            billing_engine.validate_budget(
                result,
                policy["budget"]
            )

        except billing_engine.BillingError as error:

            fail(str(error))

        invalidate(connection, uid)

        return result

def fingerprint(value, profile_value):

    return token_hash(

        dump({

            "items": [

                (
                    item["id"],
                    item["quantity"],
                    item["price"]
                )

                for item in value["items"]
            ],

            "subtotal": value["subtotal"],

            "delivery_fee": value["delivery_fee"],

            "packaging_fee": value["packaging_fee"],

            "discount": value["discount"],

            "coupons": value["coupons"],

            "restaurant_bills": value["restaurant_bills"],

            "total": value["total"],

            "budget": value["budget"],

            "profile": profile_value
        })
    )

def validate_cart(connection, uid):

    profile_value = get_profile(
        connection,
        uid
    )

    policy = request_policy(
        connection,
        uid,
        profile_value
    )

    value = cart(connection, uid)

    if not value["items"]:
        fail("Cart is empty")

    for item in value["items"]:

        ensure_request_compatible(

            DISHES[item["id"]],

            profile_value,

            policy
        )

    try:

        billing_engine.validate_checkout(
            value["items"],
            policy["budget"]
        )

    except billing_engine.BillingError as error:

        fail(str(error))

    return value, profile_value

def preview_order(uid,acknowledge_high_total=False):
    with db() as c:
        v,p=validate_cart(c,uid); fp=fingerprint(v,p)
        from payment_checkout import resume_preview
        pending=resume_preview(c,uid,v,p,fp)
        if pending is not None: return pending
        high=v["total"]>2000
        if high and not acknowledge_high_total:
            # No usable confirmation id until an extra acknowledgement.
            invalidate(c,uid)
            c.execute("INSERT INTO confirmations VALUES(?,?,?,?,?,?)",(identifier(),uid,fp,now()+300,-1,0))
            return {"cart":v,"confirmation_id":None,"requires_high_total_ack":True,"message":"Total exceeds ₹2,000. Ask the user for extra approval, then preview again."}
        if high and not c.execute("SELECT 1 FROM confirmations WHERE uid=? AND fingerprint=? AND high=-1 AND expires>? AND used=0",(uid,fp,now())).fetchone(): fail("Obtain the initial high-value preview before acknowledging")
        invalidate(c,uid)
        cid=identifier(); expires=now()+300
        c.execute("INSERT INTO confirmations VALUES(?,?,?,?,?,0)",(cid,uid,fp,expires,int(high)))
        return {"cart":v,"confirmation_id":cid,"expires_at":expires,"requires_high_total_ack":False,"address":p["address"],"message":"Obtain explicit user confirmation before placing order."}
def place_order(uid,confirmation_id):
    with db() as c:
        # TWIGGY PAYMENT GATE
        from payment_checkout import payment_mode, ensure_unlocked
        if payment_mode() != 'simulation':
            fail('Payment required. Complete Razorpay test checkout.')
        ensure_unlocked(c,uid)
        v,p=validate_cart(c,uid)
        row=c.execute("SELECT * FROM confirmations WHERE id=? AND uid=?",(confirmation_id,uid)).fetchone()
        if not row or row["used"] or row["expires"]<=now() or row["fingerprint"]!=fingerprint(v,p) or row["high"]<0 or (v["total"]>2000 and row["high"]!=1): fail("Invalid, expired or stale confirmation. Preview the order again.")
        oid="ORD-"+identifier()
        payload={**v,"order_id":oid,"address":p["address"],"created_at":now(),
                 "payment_mode":"simulation","payment_status":"NOT_COLLECTED","is_demo":True}
        c.execute("INSERT INTO orders VALUES(?,?,?,?,0)",(oid,uid,dump(payload),now()))
        invalidate(c,uid); c.execute("DELETE FROM carts WHERE uid=?",(uid,))
        return payload|{"status":"PLACED"}
STAGES=["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]
def order_status(row):
    if row["cancelled"]: return "CANCELLED"
    step=int(os.getenv("ORDER_STAGE_SECONDS","8"))
    return STAGES[min(int(max(0,now()-row["created"])/max(1,step)),4)]
def track_order(uid,order_id):
    with db() as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND uid=?",(order_id,uid)).fetchone()
        if not row: fail("Order not found")
        return load(row["payload"])|{"status":order_status(row)}
def cancel_order(uid,order_id):
    with db() as c:
        row=c.execute("SELECT * FROM orders WHERE id=? AND uid=?",(order_id,uid)).fetchone()
        if not row: fail("Order not found")
        status=order_status(row)
        if status in ("OUT_FOR_DELIVERY","DELIVERED"): fail("Order can no longer be cancelled")
        c.execute("UPDATE orders SET cancelled=1 WHERE id=? AND uid=?",(order_id,uid))
        return {"order_id":order_id,"status":"CANCELLED"}
def orders(uid):
    with db() as c:
        return [load(r["payload"])|{"status":order_status(r)} for r in c.execute("SELECT * FROM orders WHERE uid=? ORDER BY created DESC",(uid,))]
def get_state(uid):
    with db() as c:
        r=c.execute("SELECT state FROM conversations WHERE uid=?",(uid,)).fetchone()
        return load(r["state"]) if r else {}
def set_state(uid,state):
    with db() as c:
        from payment_checkout import active_payment

        if active_payment(c,uid):
            return

        c.execute(
            "INSERT OR REPLACE INTO conversations VALUES(?,?)",
            (uid,dump(state))
        )
