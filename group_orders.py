"""Group ordering: explicit shared budget, isolated cart, verified checkout."""
import json
import secrets
import time
from collections import defaultdict

import commerce as c
import recommendations as rec
import billing as billing_engine

ROOM_TTL = 7200
MAX_MEMBERS = 20
MAX_BUDGET = 100000


def init_db():
    with c.db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS group_rooms(
                id TEXT PRIMARY KEY,
                host_uid TEXT NOT NULL REFERENCES users(id),
                restaurant_id TEXT NOT NULL,
                city TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','locked')),
                expires REAL NOT NULL,
                budget INTEGER CHECK(budget BETWEEN 1 AND 100000)
            )
        """)
        # Existing rooms receive NULL, never an automatically inherited budget.
        columns = {r["name"] for r in con.execute("PRAGMA table_info(group_rooms)")}
        if "deleted_at" not in columns:
            con.execute(
                "ALTER TABLE group_rooms ADD COLUMN deleted_at REAL"
            )
        if "budget" not in columns:
            con.execute("ALTER TABLE group_rooms ADD COLUMN budget INTEGER CHECK(budget BETWEEN 1 AND 100000)")
        con.execute("""
            CREATE TABLE IF NOT EXISTS group_members(
                group_id TEXT NOT NULL REFERENCES group_rooms(id),
                uid TEXT NOT NULL REFERENCES users(id),
                name TEXT NOT NULL, allergies TEXT NOT NULL, joined REAL NOT NULL,
                PRIMARY KEY(group_id,uid)
            )
        """)
        con.execute("""
            CREATE TABLE IF NOT EXISTS group_items(
                group_id TEXT NOT NULL, uid TEXT NOT NULL, dish_id TEXT NOT NULL,
                qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 100),
                PRIMARY KEY(group_id,uid,dish_id),
                FOREIGN KEY(group_id,uid) REFERENCES group_members(group_id,uid)
            )
        """)
        from group_payments import initialize
        initialize(con)
        from payment_resilience import initialize as initialize_demo
        initialize_demo(con)


def fail(message):
    raise c.RuleError(message)


def room(con, group_id):
    row = con.execute("SELECT * FROM group_rooms WHERE id=?", (group_id,)).fetchone()
    if not row or row["deleted_at"] is not None:
        fail("Group not found or deleted.")
    return row


def member(con, group_id, uid):
    row = con.execute("SELECT * FROM group_members WHERE group_id=? AND uid=?", (group_id,uid)).fetchone()
    if not row:
        fail("Join this group first.")
    return row


def require_host(r, uid):
    if r["host_uid"] != uid:
        fail("Only the host can perform this action.")


def payment_row(con, group_id):
    return con.execute("SELECT * FROM group_payment_attempts WHERE group_id=?", (group_id,)).fetchone()


def demo_row(con, group_id):
    return con.execute("SELECT * FROM group_demo_orders WHERE group_id=?",(group_id,)).fetchone()


def can_delete_group(con, r, uid):
    if r["host_uid"] != uid:
        return False

    if r["deleted_at"] is not None:
        return False

    payment = payment_row(con, r["id"])
    demo = demo_row(con, r["id"])

    if payment and demo:
        return False

    if payment and payment["status"] != "completed":
        return False

    completed = payment or demo

    if completed:
        order = con.execute(
            "SELECT id FROM orders WHERE id=? AND uid=?",
            (completed["food_order_id"], r["host_uid"])
        ).fetchone()

        return order is not None

    return True


def ensure_mutable(con, r):
    if payment_row(con, r["id"]) or demo_row(con,r["id"]):
        fail("This group has a pending or completed payment. Its cart cannot be changed or deleted.")


def require_open(r):
    if r["expires"] <= time.time():
        fail("This group invitation has expired.")
    if r["status"] != "open":
        fail("The host has locked this group.")


def checked_budget(value):
    if type(value) is not int or not 1 <= value <= MAX_BUDGET:
        fail("Enter a group budget between ₹1 and ₹100,000.")
    return value


def room_budget(r):
    if r["budget"] is None:
        fail("The host must set a group budget first.")
    return checked_budget(r["budget"])


def checked_allergies(con, uid, allergens, confirmed):
    if confirmed is not True:
        fail("Confirm your known food allergies first.")
    normalized = {c.allergen(a) for a in allergens}
    row = con.execute("SELECT state FROM conversations WHERE uid=?", (uid,)).fetchone()
    state = json.loads(row["state"]) if row else {}
    if state.get("allergy_unknown"):
        fail("Resolve unsupported allergies with Genie before joining.")
    # Preserve confirmed saved/chat allergies across resets within this group.
    p = c.get_profile(con, uid)
    normalized |= set(p["allergens"])
    normalized |= {c.allergen(a) for a in c.request_policy(con,uid,p)["filters"].get("exclude_allergens",[])}
    if normalized - c.ALLERGENS:
        fail("The catalogue cannot verify one or more of these allergies.")
    return normalized


def add_member(con, r, uid, name, allergens, confirmed):
    name = name.strip()
    if not 1 <= len(name) <= 40:
        fail("Enter a display name of 1 to 40 characters.")
    allowed = checked_allergies(con, uid, allergens, confirmed)
    old = con.execute("SELECT allergies FROM group_members WHERE group_id=? AND uid=?", (r["id"],uid)).fetchone()
    if old:
        allowed |= set(json.loads(old["allergies"]))
        con.execute("UPDATE group_members SET name=?,allergies=? WHERE group_id=? AND uid=?",
                    (name,json.dumps(sorted(allowed)),r["id"],uid))
    else:
        count = con.execute("SELECT COUNT(*) FROM group_members WHERE group_id=?", (r["id"],)).fetchone()[0]
        if count >= MAX_MEMBERS:
            fail("This group is full.")
        con.execute("INSERT INTO group_members VALUES(?,?,?,?,?)",
                    (r["id"],uid,name,json.dumps(sorted(allowed)),time.time()))


def profiles(con, r, uid):
    host = dict(c.get_profile(con,r["host_uid"]))
    if host["city"] != r["city"]:
        fail("Host delivery city changed. Create a new group.")
    person = dict(c.get_profile(con,uid))
    for k in ("city","lat","lng"):
        person[k] = host[k]
    for p, owner in ((host,r["host_uid"]),(person,uid)):
        m = member(con,r["id"],owner)
        p["allergens"] = sorted(set(json.loads(m["allergies"])) | checked_allergies(con,owner,[],True))
    return host,person


def group_policy(con, uid, profile):
    # Retain dietary/allergy constraints, not a prior search's taste, time or budget.
    filters = dict(c.request_policy(con,uid,profile)["filters"])
    return {"filters": {k:v for k,v in filters.items() if k in ("diet","exclude_allergens")}}


def validate_dish(con, r, uid, dish):
    if dish["restaurant_id"] != r["restaurant_id"]:
        fail("This dish belongs to another restaurant.")
    if not rec.DISH_META.get(dish["id"],{}).get("is_available",True):
        fail("This dish is unavailable.")
    host,person = profiles(con,r,uid)
    for p,owner in ((host,r["host_uid"]),(person,uid)):
        c.ensure_request_compatible(dish,p,group_policy(con,owner,p))
    return host,person


def calculate_bill(items):
    try:
        return billing_engine.calculate_bill(items)
    except billing_engine.BillingError as error:
        fail(str(error))


def matching_restaurants(con, uid, profile, allergens, confirmed, budget):
    budget = checked_budget(budget)
    p = dict(profile)
    p["allergens"] = sorted(checked_allergies(con,uid,allergens,confirmed))
    policy = group_policy(con,uid,p)
    matches = {}
    for d in c.DISHES.values():
        r = c.RESTAURANTS.get(d["restaurant_id"])
        if not r or not r["is_open"] or r["city"] != p["city"]:
            continue
        if not rec.DISH_META.get(d["id"],{}).get("is_available",True):
            continue
        try:
            c.ensure_request_compatible(d,p,policy)
            quote = billing_engine.quote_dish(d)
        except (c.RuleError,billing_engine.BillingError):
            continue
        if quote["total"] > budget:
            continue
        rid = d["restaurant_id"]
        item = matches.setdefault(rid,{"id":rid,"name":r["name"],"cuisine":r.get("cuisine",""),
                                       "eligible_count":0,"starting_price":quote["total"]})
        item["eligible_count"] += 1
        item["starting_price"] = min(item["starting_price"],quote["total"])
    return sorted(matches.values(),key=lambda x:(-x["eligible_count"],x["starting_price"],x["name"]))


def eligible_restaurants(uid, allergens, confirmed, budget):
    with c.db() as con:
        profile = c.get_profile(con,uid)
        return {"restaurants":matching_restaurants(con,uid,profile,allergens,confirmed,budget),
                "active_allergens":sorted(checked_allergies(con,uid,allergens,confirmed))}


def item_rows(con, r):
    return con.execute("""
        SELECT i.uid,i.dish_id,i.qty,m.name
        FROM group_items i JOIN group_members m ON m.group_id=i.group_id AND m.uid=i.uid
        WHERE i.group_id=? ORDER BY i.uid,i.dish_id
    """,(r["id"],)).fetchall()


def aggregate(rows):
    quantities = defaultdict(int)
    for row in rows:
        quantities[row["dish_id"]] += row["qty"]
    return quantities


def billing_items(quantities):
    items = []
    for did,qty in sorted(quantities.items()):
        if not 1 <= qty <= 100:
            fail("Combined quantity limit per dish is 100.")
        d = c.DISHES.get(did)
        if not d:
            fail("A selected dish is no longer in the catalogue.")
        items.append({"id":did,"restaurant_id":d["restaurant_id"],"price":d["price"],"quantity":qty})
    return items


def group_bill(rows):
    return calculate_bill(billing_items(aggregate(rows)))


def invalidate_quote(con, group_id):
    con.execute("DELETE FROM group_quotes WHERE group_id=?",(group_id,))


def snapshot(con,r,uid):
    member(con,r["id"],uid)
    members = con.execute("SELECT uid,name FROM group_members WHERE group_id=? ORDER BY joined",(r["id"],)).fetchall()
    rows = item_rows(con,r)
    payment = payment_row(con,r["id"])
    demo = demo_row(con,r["id"])
    frozen_row = payment or demo
    restaurant = c.RESTAURANTS.get(r["restaurant_id"],{})
    subtotals = defaultdict(int)
    items = []
    # The immutable payment snapshot is authoritative after checkout begins.
    if frozen_row:
        frozen = c.load(frozen_row["snapshot"])
        items = [dict(i, is_mine=i["owner_uid"]==uid) for i in frozen["member_items"]]
        for i in items:
            subtotals[i["owner_uid"]] += i["line_total"]
        bill = frozen["cart"]
    else:
        for row in rows:
            d = c.DISHES.get(row["dish_id"])
            if not d:
                fail("A selected dish is no longer in the catalogue.")
            value = d["price"]*row["qty"]
            subtotals[row["uid"]] += value
            items.append({"dish_id":d["id"],"name":d["name"],"member":row["name"],
                          "owner_uid":row["uid"],"is_mine":row["uid"]==uid,
                          "quantity":row["qty"],"price":d["price"],"line_total":value})
        bill = group_bill(rows)
    # Do not expose other members' authentication IDs.
    for item in items:
        item.pop("owner_uid",None)
    order_id = None
    order_status = None
    if frozen_row:
        status = "simulated" if demo else ("paid" if payment["status"]=="completed" else "payment_pending")
        order_id = frozen_row["food_order_id"]
        if order_id:
            order = con.execute("SELECT * FROM orders WHERE id=? AND uid=?",(order_id,r["host_uid"])).fetchone()
            if order:
                order_status = c.order_status(order)
    else:
        status = "expired" if r["expires"]<=time.time() else r["status"]
    fields = ("subtotal","delivery_fee","packaging_fee","discount","total","coupons","restaurant_bills","minimum_order_met","currency")
    public_bill = {k:bill[k] for k in fields}
    restrictions = None
    if not frozen_row:
        try:
            _, person = profiles(con,r,uid)
            restrictions = {"diet":person["diet"],"allergens":person["allergens"]}
        except c.RuleError as error:
            restrictions = {"reason":str(error)}
    return {
        "group_id":r["id"],"join_path":"/?group="+r["id"],"restaurant_id":r["restaurant_id"],
        "restaurant_name":restaurant.get("name","Restaurant"),"city":r["city"],"status":status,
        "expires_at":r["expires"],"is_host":uid==r["host_uid"],"budget":r["budget"],
        "remaining_budget":None if r["budget"] is None else r["budget"]-bill["total"],
        "can_delete":can_delete_group(con,r,uid),
        "my_restrictions":restrictions,
        "members":[{"name":m["name"],"is_host":m["uid"]==r["host_uid"],"is_me":m["uid"]==uid,
                    "food_subtotal":subtotals[m["uid"]]} for m in members],
        "items":items,"food_subtotal":bill["subtotal"],"bill":public_bill,"currency":"INR",
        "payment_status":"simulated" if demo else (payment["status"] if payment else None),
        "order_id":order_id,"order_status":order_status,
        "message":"Host pays the complete test order. Member amounts are food subtotals only."
    }


def create_group(uid, restaurant_id, name, allergens, confirmed, budget):
    budget = checked_budget(budget)
    with c.db() as con:
        profile = c.get_profile(con,uid)
        options = matching_restaurants(con,uid,profile,allergens,confirmed,budget)
        if not any(x["id"]==restaurant_id for x in options):
            fail("No eligible dishes here. Choose a matching restaurant.")
        gid = secrets.token_urlsafe(24)
        con.execute("INSERT INTO group_rooms(id,host_uid,restaurant_id,city,status,expires,budget) VALUES(?,?,?,?,?,?,?)",
                    (gid,uid,restaurant_id,profile["city"],"open",time.time()+ROOM_TTL,budget))
        r = room(con,gid)
        add_member(con,r,uid,name,allergens,confirmed)
        return snapshot(con,r,uid)


def join_group(uid, group_id, name, allergens, confirmed):
    with c.db() as con:
        r = room(con,group_id)
        ensure_mutable(con,r)
        require_open(r)
        add_member(con,r,uid,name,allergens,confirmed)
        invalidate_quote(con,group_id)
        return snapshot(con,r,uid)


def get_group(uid, group_id):
    with c.db() as con:
        return snapshot(con,room(con,group_id),uid)


def list_groups(uid):
    with c.db() as con:
        rows = con.execute("""
            SELECT g.* FROM group_rooms g JOIN group_members m ON m.group_id=g.id
            WHERE m.uid=? AND g.deleted_at IS NULL
            ORDER BY g.expires DESC
        """,(uid,)).fetchall()
        return [snapshot(con,r,uid) for r in rows]


def get_menu(uid, group_id):
    with c.db() as con:
        r = room(con,group_id)
        member(con,group_id,uid)
        if payment_row(con,group_id) or demo_row(con,group_id):
            return {"dishes":[]}
        quantities = aggregate(item_rows(con,r))
        results = []
        for d in c.DISHES.values():
            if d["restaurant_id"] != r["restaurant_id"]:
                continue
            reason = ""
            try:
                require_open(r)
                budget = room_budget(r)
                validate_dish(con,r,uid,d)
                trial = dict(quantities)
                trial[d["id"]] = trial.get(d["id"],0)+1
                bill = calculate_bill(billing_items(trial))
                if bill["total"] > budget:
                    fail("Adding this dish would exceed the group budget (including fees).")
            except c.RuleError as error:
                reason = str(error)
            results.append({"id":d["id"],"name":d["name"],"price":d["price"],
                            "veg_type":d["veg_type"],"eligible":not reason,"reason":reason,
                            "allergens":sorted(c.effective_allergens(d))})
        results.sort(key=lambda d:(not d["eligible"],d["price"],d["id"]))
        return {"dishes":results}


def set_item(uid, group_id, dish_id, quantity):
    if type(quantity) is not int or not 0<=quantity<=100:
        fail("Quantity must be between 0 and 100.")
    with c.db() as con:
        r = room(con,group_id)
        member(con,group_id,uid)
        ensure_mutable(con,r)
        require_open(r)
        previous = con.execute("SELECT qty FROM group_items WHERE group_id=? AND uid=? AND dish_id=?",
                               (group_id,uid,dish_id)).fetchone()
        old_qty = previous["qty"] if previous else 0
        d = c.DISHES.get(dish_id)
        if quantity:
            if not d:
                fail("Unknown dish.")
            if quantity>old_qty:
                validate_dish(con,r,uid,d)
            con.execute("INSERT OR REPLACE INTO group_items VALUES(?,?,?,?)",(group_id,uid,dish_id,quantity))
        else:
            con.execute("DELETE FROM group_items WHERE group_id=? AND uid=? AND dish_id=?",(group_id,uid,dish_id))
        if quantity>old_qty:
            if group_bill(item_rows(con,r))["total"] > room_budget(r):
                fail("Total including fees exceeds the shared group budget.")
        invalidate_quote(con,group_id)
        return snapshot(con,r,uid)


def set_budget(uid, group_id, budget):
    budget = checked_budget(budget)
    with c.db() as con:
        r = room(con,group_id)
        require_host(r,uid)
        ensure_mutable(con,r)
        require_open(r)
        if group_bill(item_rows(con,r))["total"]>budget:
            fail("New budget is below the current group bill. Remove items first.")
        con.execute("UPDATE group_rooms SET budget=? WHERE id=?",(budget,group_id))
        invalidate_quote(con,group_id)
        return snapshot(con,room(con,group_id),uid)


def set_locked(uid,group_id,locked):
    with c.db() as con:
        r = room(con,group_id)
        require_host(r,uid)
        ensure_mutable(con,r)
        if r["expires"]<=time.time():
            fail("This group has expired.")
        con.execute("UPDATE group_rooms SET status=? WHERE id=?",("locked" if locked else "open",group_id))
        invalidate_quote(con,group_id)
        return snapshot(con,room(con,group_id),uid)


def delete_group(uid,group_id):
    with c.db() as con:
        # Serialize deletion against checkout writes.
        if not con.in_transaction:
            con.execute("BEGIN IMMEDIATE")

        r = room(con,group_id)
        require_host(r,uid)

        if not can_delete_group(con,r,uid):
            fail(
                "This group cannot be deleted while payment "
                "or order reconciliation is required."
            )

        invalidate_quote(con,group_id)

        con.execute(
            "UPDATE group_rooms SET deleted_at=?, status='locked' "
            "WHERE id=? AND deleted_at IS NULL",
            (time.time(),group_id)
        )

        return {
            "deleted": True,
            "group_id": group_id,
            "history_preserved": True
        }


def leave_group(uid,group_id):
    with c.db() as con:
        r = room(con,group_id)
        member(con,group_id,uid)
        if uid==r["host_uid"]:
            fail("The host can delete an unpaid group instead.")
        ensure_mutable(con,r)
        if r["status"]=="locked" and r["expires"]>time.time():
            fail("Ask the host to unlock the group before leaving.")
        con.execute("DELETE FROM group_items WHERE group_id=? AND uid=?",(group_id,uid))
        con.execute("DELETE FROM group_members WHERE group_id=? AND uid=?",(group_id,uid))
        invalidate_quote(con,group_id)
        return {"left":True}


def checkout_snapshot(con,r):
    """Revalidate every selection, create deterministic, immutable bill."""
    budget = room_budget(r)
    rows = item_rows(con,r)
    if not rows:
        fail("Add at least one dish to the shared group cart.")
    host = c.get_profile(con,r["host_uid"])
    member_items = []
    for row in rows:
        d = c.DISHES.get(row["dish_id"])
        if not d:
            fail("A selected dish is unavailable.")
        validate_dish(con,r,row["uid"],d)
        member_items.append({"owner_uid":row["uid"],"dish_id":d["id"],"name":d["name"],"member":row["name"],
                             "quantity":row["qty"],"price":d["price"],"line_total":d["price"]*row["qty"]})
    aggregate_items = billing_items(aggregate(rows))
    try:
        bill = billing_engine.validate_checkout(aggregate_items,budget)
    except billing_engine.BillingError as error:
        fail(str(error))
    if bill["total"]<=0:
        fail("A positive total is required for test checkout.")
    items = []
    for i in aggregate_items:
        d = c.DISHES[i["id"]]
        items.append(c.item_view(d,host)|{"quantity":i["quantity"],"line_total":i["price"]*i["quantity"]})
    cart = {**bill,"items":items,"budget":budget,"eta_minutes":max(i["eta_minutes"] for i in items)}
    return {"cart":cart,"address":host["address"],"delivery_profile":{k:host[k] for k in ("city","lat","lng","address")},
            "member_items":member_items}
