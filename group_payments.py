"""Host-only test checkout for a frozen group cart. Personal carts are untouched."""
import uuid
import commerce as c
import payments as gateway
import payment_checkout as personal
import group_orders as g


def initialize(con):
    con.execute("""
        CREATE TABLE IF NOT EXISTS group_quotes(
            group_id TEXT PRIMARY KEY REFERENCES group_rooms(id),
            id TEXT NOT NULL UNIQUE,
            fingerprint TEXT NOT NULL,
            expires REAL NOT NULL
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS group_payment_attempts(
            id TEXT PRIMARY KEY,
            group_id TEXT NOT NULL UNIQUE REFERENCES group_rooms(id),
            uid TEXT NOT NULL REFERENCES users(id),
            quote_id TEXT NOT NULL UNIQUE,
            fingerprint TEXT NOT NULL,
            amount INTEGER NOT NULL CHECK(amount>0),
            receipt TEXT NOT NULL UNIQUE,
            key_id TEXT NOT NULL,
            razorpay_order_id TEXT UNIQUE,
            payment_id TEXT UNIQUE,
            food_order_id TEXT UNIQUE REFERENCES orders(id),
            status TEXT NOT NULL CHECK(status IN ('creating','ready','creation_unknown','review_required','completed')),
            snapshot TEXT NOT NULL,
            created REAL NOT NULL
        )
    """)


def require_test():
    if personal.payment_mode() != "razorpay_test":
        c.fail("Group checkout requires Razorpay Test Mode.")


def fingerprint(snapshot):
    return c.token_hash(c.dump(snapshot))


def host_room(con, uid, gid):
    r = g.room(con,gid)
    g.require_host(r,uid)
    return r


def public_checkout(row):
    if row["status"]!="ready":
        c.fail("Payment requires reconciliation. Do not create another payment.")
    key,_ = gateway.get_credentials()
    if key != row["key_id"]:
        c.fail("Test credentials changed. Review the pending payment.")
    return {"attempt_id":row["id"],"key_id":row["key_id"],
            "razorpay_order_id":row["razorpay_order_id"],"amount":row["amount"],
            "currency":"INR","mode":"test","status":"ready"}


def preview(uid,gid):
    from payment_resilience import demo_enabled
    if personal.payment_mode()!="razorpay_test" and not demo_enabled():
        c.fail("Group checkout requires Test Mode or explicitly enabled demo checkout.")
    with c.db() as con:
        r = host_room(con,uid,gid)
        g.ensure_mutable(con,r)
        if r["expires"]<=c.now():
            c.fail("This group has expired.")
        data = g.checkout_snapshot(con,r)
        token = c.identifier()
        expires = c.now()+300
        # Review locks all group mutations. Host can unlock before payment starts.
        con.execute("UPDATE group_rooms SET status='locked' WHERE id=?",(gid,))
        con.execute("INSERT OR REPLACE INTO group_quotes(group_id,id,fingerprint,expires) VALUES(?,?,?,?)",
                    (gid,token,fingerprint(data),expires))
        return {"quote_id":token,"expires_at":expires,"cart":data["cart"],
                "address":data["address"],"requires_high_total_ack":data["cart"]["total"]>2000,
                "group":g.snapshot(con,g.room(con,gid),uid),"demo_enabled":demo_enabled(),
                "test_enabled":personal.payment_mode()=="razorpay_test"}


def start(uid,gid,quote_id,acknowledge_high_total=False):
    require_test()
    from payment_resilience import require_available
    with c.db() as con:
        r = host_room(con,uid,gid)
        old = g.payment_row(con,gid)
        if old:
            if old["quote_id"]==quote_id:
                return public_checkout(old)
            c.fail("Resume the existing group payment.")
        g.ensure_mutable(con,r)
    require_available()
    key,_ = gateway.get_credentials()
    with c.db() as con:
        r = host_room(con,uid,gid)
        old = g.payment_row(con,gid)
        if old:
            if old["quote_id"]==quote_id:
                return public_checkout(old)
            c.fail("Resume the existing group payment.")
        g.ensure_mutable(con,r)
        if r["status"]!="locked" or r["expires"]<=c.now():
            c.fail("Review and lock the group again.")
        data = g.checkout_snapshot(con,r)
        fp = fingerprint(data)
        quote = con.execute("SELECT * FROM group_quotes WHERE group_id=? AND id=?",(gid,quote_id)).fetchone()
        if not quote or quote["expires"]<=c.now() or quote["fingerprint"]!=fp:
            c.fail("Your review is expired or the order changed. Review it again.")
        if data["cart"]["total"]>2000 and acknowledge_high_total is not True:
            c.fail("Explicitly approve totals above ₹2,000.")
        attempt_id = uuid.uuid4().hex
        receipt = "TGG-"+attempt_id
        amount = gateway.rupees_to_paise(data["cart"]["total"])
        con.execute("""
            INSERT INTO group_payment_attempts(id,group_id,uid,quote_id,fingerprint,amount,receipt,key_id,status,snapshot,created)
            VALUES(?,?,?,?,?,?,?,?,'creating',?,?)
        """,(attempt_id,gid,uid,quote_id,fp,amount,receipt,key,c.dump(data),c.now()))
        g.invalidate_quote(con,gid)
    try:
        order = gateway.create_test_order(data["cart"]["total"],receipt)
        if order["key_id"]!=key or order["amount"]!=amount or order["currency"]!="INR":
            raise gateway.PaymentError("Gateway order did not match the approved bill.")
    except gateway.PaymentError:
        with c.db() as con:
            con.execute("UPDATE group_payment_attempts SET status='creation_unknown' WHERE id=? AND status='creating'",(attempt_id,))
        c.fail("Group payment creation needs reconciliation. Do not retry blindly.")
    with c.db() as con:
        con.execute("UPDATE group_payment_attempts SET razorpay_order_id=?,status='ready' WHERE id=? AND status='creating'",
                    (order["razorpay_order_id"],attempt_id))
        return public_checkout(g.payment_row(con,gid))


def pending(uid,gid):
    require_test()
    with c.db() as con:
        host_room(con,uid,gid)
        row = g.payment_row(con,gid)
        if not row:
            return {"pending":None}
        if row["status"]=="ready":
            return {"pending":public_checkout(row)}
        return {"pending":{"attempt_id":row["id"],"status":row["status"],"mode":"test"}}


def completed_order(con,row,payment_id=None):
    if payment_id is not None and row["payment_id"]!=payment_id:
        c.fail("Payment already completed with a different payment ID.")
    order = con.execute("SELECT * FROM orders WHERE id=? AND uid=?",(row["food_order_id"],row["uid"])).fetchone()
    if not order:
        c.fail("Completed payment needs order reconciliation.")
    return c.load(order["payload"])|{"status":c.order_status(order)}


def finalize(uid,gid,attempt_id,order_id,payment_id):
    """Called only after server-side gateway verification of full captured test payment."""
    review = False
    result = None
    with c.db() as con:
        r = host_room(con,uid,gid)
        row = g.payment_row(con,gid)
        if not row or row["id"]!=attempt_id or row["razorpay_order_id"]!=order_id:
            c.fail("Group payment attempt not found.")
        if row["status"]=="completed":
            return completed_order(con,row,payment_id)
        if row["status"]!="ready":
            c.fail("Payment requires reconciliation.")
        key,_ = gateway.get_credentials()
        if row["key_id"]!=key:
            c.fail("Test credentials changed. Review the pending payment.")
        # A payment ID cannot be redeemed through both personal and group flows.
        duplicate = con.execute("SELECT 1 FROM payment_attempts WHERE payment_id=? OR razorpay_order_id=?",(payment_id,order_id)).fetchone()
        if duplicate:
            c.fail("Payment is associated with a personal checkout; reconciliation required.")
        try:
            live = g.checkout_snapshot(con,r)
            if fingerprint(live)!=row["fingerprint"]:
                c.fail("Approved group order changed.")
        except c.RuleError:
            con.execute("UPDATE group_payment_attempts SET status='review_required',payment_id=? WHERE id=?",
                        (payment_id,row["id"]))
            review = True
        else:
            frozen = c.load(row["snapshot"])
            oid = "ORD-"+c.identifier()
            created = c.now()
            shares = [{k:v for k,v in i.items() if k!="owner_uid"} for i in frozen["member_items"]]
            payload = {**frozen["cart"],"order_id":oid,"group_id":gid,"order_type":"group",
                       "group_member_items":shares,"address":frozen["address"],"created_at":created,
                       "payment_mode":"test","payment_status":"TEST_PAID","payment_id":payment_id,
                       "razorpay_order_id":order_id}
            con.execute("INSERT INTO orders VALUES(?,?,?,?,0)",(oid,uid,c.dump(payload),created))
            con.execute("UPDATE group_payment_attempts SET status='completed',payment_id=?,food_order_id=? WHERE id=?",
                        (payment_id,oid,row["id"]))
            result = payload|{"status":"PLACED"}
    if review:
        c.fail("Test payment was captured, but the approved group order changed. Review required. Do not pay again.")
    return result


def verify(uid,gid,attempt_id,order_id,payment_id,signature):
    require_test()
    with c.db() as con:
        host_room(con,uid,gid)
        row = g.payment_row(con,gid)
        if not row or row["id"]!=attempt_id or row["razorpay_order_id"]!=order_id:
            c.fail("Group payment attempt not found.")
        key,_ = gateway.get_credentials()
        if row["key_id"]!=key or not gateway.verify_signature(order_id,payment_id,signature):
            c.fail("Invalid group payment signature or credentials.")
        if row["status"]=="completed":
            return completed_order(con,row,payment_id)
        if row["status"]!="ready":
            c.fail("Payment requires reconciliation.")
        amount = row["amount"]
    gateway.verify_captured_payment(order_id,amount//100,payment_id,signature)
    return finalize(uid,gid,attempt_id,order_id,payment_id)


def recover(uid,gid):
    """Read trusted gateway state when checkout callback is lost; no new charge."""
    require_test()
    from payment_resilience import recover_creation
    with c.db() as con:
        host_room(con,uid,gid)
        row = g.payment_row(con,gid)
        if not row:
            c.fail("No pending group payment.")
        needs_creation = row["status"] in ("creating","creation_unknown")
    if needs_creation:
        recover_creation(uid,"group",gid)
    with c.db() as con:
        host_room(con,uid,gid)
        row = g.payment_row(con,gid)
        if not row:
            c.fail("No pending group payment.")
        if row["status"]=="completed":
            return {"verified":True,"order":completed_order(con,row)}
        if row["status"]!="ready":
            c.fail("Group payment requires manual reconciliation. Do not pay again.")
        payment = public_checkout(row)
    order_id = payment["razorpay_order_id"]
    amount = payment["amount"]
    try:
        client = gateway.get_client()
        order = client.order.fetch(order_id)
        listing = client.order.payment(order_id)
    except Exception:
        c.fail("Could not check the existing test payment. Do not start a new payment.")
    if order.get("id")!=order_id or order.get("amount")!=amount or order.get("currency")!="INR":
        c.fail("Existing gateway order does not match the approved group bill.")
    items = listing.get("items",[])
    captured = [p for p in items if p.get("status")=="captured"]
    if not captured:
        if order.get("status")=="paid" or any(p.get("status") in ("authorized","created","refunded") for p in items):
            c.fail("Payment is awaiting capture or reconciliation. Do not pay again.")
        if order.get("status") not in ("created","attempted") or order.get("amount_paid")!=0:
            c.fail("Existing test payment needs review.")
        return {"verified":False,"pending":payment}
    if len(captured)!=1:
        c.fail("Multiple captured payments require reconciliation.")
    payment_id = captured[0].get("id","")
    if not isinstance(payment_id,str) or not payment_id.startswith("pay_"):
        c.fail("Gateway payment details are invalid.")
    try:
        paid = client.payment.fetch(payment_id)
    except Exception:
        c.fail("Could not verify the captured test payment.")
    if (paid.get("id")!=payment_id or paid.get("order_id")!=order_id or paid.get("status")!="captured"
        or paid.get("currency")!="INR" or paid.get("amount")!=amount or paid.get("amount_refunded")!=0
        or order.get("status")!="paid" or order.get("amount_paid")!=amount or order.get("amount_due")!=0):
        c.fail("Captured test payment needs reconciliation.")
    return {"verified":True,"order":finalize(uid,gid,payment["attempt_id"],order_id,payment_id)}
