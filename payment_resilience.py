"""Explicit competition-only simulation and gateway preflight/reconciliation."""
import os
import base64
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
import commerce as c
import payments as gateway

ORDERS_URL = "https://api.razorpay.com/v1/orders"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def orders_get(key, secret, params):
    # No redirects, no logging of credentials, bounded network operation.
    auth = base64.b64encode((key+":"+secret).encode()).decode()
    req = Request(ORDERS_URL+"?"+urlencode(params),
                  headers={"Authorization":"Basic "+auth,"Accept":"application/json"})
    try:
        with build_opener(NoRedirect()).open(req,timeout=8) as response:
            return response.status,json.loads(response.read(2_000_000))
    except HTTPError as error:
        code=error.code
        error.close()
        return code,{}



def demo_enabled():
    return os.getenv("TWIGGY_ENABLE_DEMO_FALLBACK","false").strip().lower() == "true"


def gateway_status():
    """Bounded, read-only check with the same test credentials as checkout."""
    try:
        key, secret = gateway.get_credentials()
    except gateway.PaymentError:
        return {"available":False,"reason":"Test API credentials missing or invalid."}
    try:
        code, data = orders_get(key,secret,{"count":1})
        if code in (400,401,403):
            return {"available":False,"reason":"Razorpay denied API access. Check test credentials or the current IP whitelist."}
        if code!=200 or not isinstance(data.get("items"),list):
            return {"available":False,"reason":"Razorpay is temporarily unavailable."}
    except (URLError,OSError,ValueError,AttributeError):
        return {"available":False,"reason":"Cannot reach Razorpay Test API."}
    return {"available":True,"reason":"Razorpay Test API is responding."}


def require_available():
    status = gateway_status()
    if not status["available"]:
        c.fail(status["reason"]+" No payment attempt was created. Your cart is unchanged.")


def require_demo(confirmed):
    from payment_checkout import payment_mode
    payment_mode()  # Reject unsupported/live payment configurations.
    if not demo_enabled():
        c.fail("Competition demo fallback is disabled.")
    if confirmed is not True:
        c.fail("Explicitly confirm simulated checkout with no payment collected.")


def initialize(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS personal_demo_orders(
            confirmation_id TEXT PRIMARY KEY REFERENCES confirmations(id),
            uid TEXT NOT NULL REFERENCES users(id),
            food_order_id TEXT NOT NULL UNIQUE REFERENCES orders(id)
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS group_demo_orders(
            group_id TEXT PRIMARY KEY REFERENCES group_rooms(id),
            quote_id TEXT NOT NULL UNIQUE,
            uid TEXT NOT NULL REFERENCES users(id),
            food_order_id TEXT NOT NULL UNIQUE REFERENCES orders(id),
            snapshot TEXT NOT NULL
        )
    """)


def personal_options(uid):
    from payment_checkout import active_payment, payment_mode
    with c.db() as con:
        row = active_payment(con,uid)
        return {"demo_enabled":demo_enabled(),"demo_available":demo_enabled() and row is None,
                "has_pending_payment":row is not None,
                "pending_status":row["status"] if row else None,"mode":payment_mode()}


def _order(con,uid,oid):
    row = con.execute("SELECT * FROM orders WHERE id=? AND uid=?",(oid,uid)).fetchone()
    if not row:
        c.fail("Simulated order needs reconciliation.")
    return c.load(row["payload"])|{"status":c.order_status(row)}


def personal_demo(uid,confirmation_id,confirmed):
    from payment_checkout import ensure_unlocked
    require_demo(confirmed)
    with c.db() as con:
        old = con.execute("SELECT * FROM personal_demo_orders WHERE confirmation_id=? AND uid=?",
                          (confirmation_id,uid)).fetchone()
        if old:
            return _order(con,uid,old["food_order_id"])
        ensure_unlocked(con,uid)
        state_row=con.execute("SELECT state FROM conversations WHERE uid=?",(uid,)).fetchone()
        if state_row and c.load(state_row["state"]).get("allergy_unknown"):
            c.fail("Resolve unsupported allergies with Genie before checkout.")
        cart,profile = c.validate_cart(con,uid)
        row = con.execute("SELECT * FROM confirmations WHERE id=? AND uid=?",
                          (confirmation_id,uid)).fetchone()
        if (not row or row["used"] or row["expires"]<=c.now()
            or row["fingerprint"]!=c.fingerprint(cart,profile) or row["high"]<0
            or (cart["total"]>2000 and row["high"]!=1)):
            c.fail("Review and confirm the current cart again.")
        oid = "ORD-"+c.identifier()
        created = c.now()
        payload = {**cart,"order_id":oid,"address":profile["address"],"created_at":created,
                   "payment_mode":"simulation","payment_status":"NOT_COLLECTED","order_type":"personal",
                   "is_demo":True}
        con.execute("INSERT INTO orders VALUES(?,?,?,?,0)",(oid,uid,c.dump(payload),created))
        con.execute("INSERT INTO personal_demo_orders VALUES(?,?,?)",(confirmation_id,uid,oid))
        c.invalidate(con,uid)
        con.execute("DELETE FROM carts WHERE uid=?",(uid,))
        return payload|{"status":"PLACED"}


def group_demo(uid,gid,quote_id,acknowledge_high_total,confirmed):
    import group_orders as g
    import group_payments as gp
    require_demo(confirmed)
    with c.db() as con:
        r = gp.host_room(con,uid,gid)
        previous = con.execute("SELECT * FROM group_demo_orders WHERE group_id=?",(gid,)).fetchone()
        if previous:
            if previous["quote_id"]!=quote_id:
                c.fail("This group already has a simulated order.")
            return _order(con,uid,previous["food_order_id"])
        g.ensure_mutable(con,r)
        if r["status"]!="locked" or r["expires"]<=c.now():
            c.fail("Review and lock the group again.")
        data = g.checkout_snapshot(con,r)
        quote = con.execute("SELECT * FROM group_quotes WHERE group_id=? AND id=?",(gid,quote_id)).fetchone()
        if not quote or quote["expires"]<=c.now() or quote["fingerprint"]!=gp.fingerprint(data):
            c.fail("Your review expired or changed. Review the group again.")
        if data["cart"]["total"]>2000 and acknowledge_high_total is not True:
            c.fail("Explicitly approve totals above ₹2,000.")
        oid = "ORD-"+c.identifier()
        created = c.now()
        shares = [{k:v for k,v in i.items() if k!="owner_uid"} for i in data["member_items"]]
        payload = {**data["cart"],"order_id":oid,"address":data["address"],"created_at":created,
                   "group_id":gid,"order_type":"group","group_member_items":shares,
                   "payment_mode":"simulation","payment_status":"NOT_COLLECTED","is_demo":True}
        con.execute("INSERT INTO orders VALUES(?,?,?,?,0)",(oid,uid,c.dump(payload),created))
        con.execute("INSERT INTO group_demo_orders VALUES(?,?,?,?,?)",(gid,quote_id,uid,oid,c.dump(data)))
        g.invalidate_quote(con,gid)
        return payload|{"status":"PLACED"}


def receipt_lookup(row):
    """Read an exact receipt from Razorpay; never create a replacement order."""
    key,secret = gateway.get_credentials()
    if key!=row["key_id"]:
        c.fail("The original test credentials are required for reconciliation.")
    try:
        code, data = orders_get(key,secret,{"receipt":row["receipt"],"count":100})
        if code!=200:
            c.fail("Could not query Razorpay using the existing credentials. Attempt remains locked.")
        orders = data.get("items")
        if not isinstance(orders,list):
            c.fail("Unexpected Razorpay response. Attempt remains locked.")
    except (URLError,OSError,ValueError,AttributeError):
        c.fail("Cannot check the existing receipt. Attempt remains locked.")
    matches = [x for x in orders if isinstance(x,dict) and x.get("receipt")==row["receipt"]]
    if len(matches)!=1:
        c.fail("No unique matching Razorpay order was found. Keep the attempt locked for manual reconciliation; do not pay again.")
    order=matches[0]
    oid=order.get("id")
    if (not isinstance(oid,str) or not oid.startswith("order_") or order.get("amount")!=row["amount"]
        or order.get("currency")!="INR" or order.get("status") not in ("created","attempted","paid")):
        c.fail("Razorpay order does not match the stored approved bill. Manual reconciliation required.")
    return oid


def recover_creation(uid,scope,gid=None):
    """Resolve a missing gateway order ID by exact receipt. Never mark a payment paid."""
    import group_orders as g
    import group_payments as gp
    import payment_checkout as personal
    if scope not in ("group","personal"):
        c.fail("Unknown checkout scope.")
    table = "group_payment_attempts" if scope=="group" else "payment_attempts"
    with c.db() as con:
        if scope=="group":
            gp.host_room(con,uid,gid)
            row=g.payment_row(con,gid)
        else:
            row=personal.active_payment(con,uid)
        if not row:
            c.fail("No pending payment attempt.")
        if row["status"]=="ready":
            return {"status":"ready","attempt_id":row["id"]}
        if row["status"] not in ("creating","creation_unknown"):
            c.fail("This attempt requires manual reconciliation.")
        if row["status"]=="creating" and c.now()-row["created"]<120:
            c.fail("Payment creation is still in progress. Wait before checking again.")
        saved=dict(row)
    oid=receipt_lookup(saved)
    with c.db() as con:
        row=con.execute("SELECT * FROM "+table+" WHERE id=? AND uid=?",(saved["id"],uid)).fetchone()
        if not row or row["receipt"]!=saved["receipt"] or row["amount"]!=saved["amount"]:
            c.fail("The attempt changed. Check it again.")
        if row["status"]=="ready" and row["razorpay_order_id"]==oid:
            return {"status":"ready","attempt_id":row["id"]}
        if row["status"] not in ("creating","creation_unknown") or row["razorpay_order_id"] not in (None,oid):
            c.fail("The attempt changed. Check it again.")
        other = "payment_attempts" if scope=="group" else "group_payment_attempts"
        if con.execute("SELECT 1 FROM "+other+" WHERE razorpay_order_id=?",(oid,)).fetchone():
            c.fail("Gateway order belongs to a different checkout; reconcile manually.")
        con.execute("UPDATE "+table+" SET razorpay_order_id=?,status='ready' WHERE id=?",
                    (oid,row["id"]))
        return {"status":"ready","attempt_id":row["id"]}


if __name__=="__main__":
    # Read-only network check when executed directly.
    print(gateway_status()["reason"])
