"""Twiggy Genie - SQLite-backed Razorpay Test Checkout."""

import os
import uuid
import commerce as c
import payments as gateway


# ==================================================
# PAYMENT MODE
# ==================================================

def payment_mode():

    mode = os.getenv(
        "TWIGGY_PAYMENT_MODE",
        "razorpay_test"
    )

    if mode not in ("razorpay_test", "simulation"):
        c.fail("Invalid payment mode")

    return mode


# ==================================================
# PAYMENT DATABASE
# ==================================================

def initialize(con):

    con.execute("""
        CREATE TABLE IF NOT EXISTS payment_attempts (
            id TEXT PRIMARY KEY,

            uid TEXT NOT NULL
                REFERENCES users(id),

            confirmation_id TEXT NOT NULL UNIQUE
                REFERENCES confirmations(id),

            fingerprint TEXT NOT NULL,

            amount INTEGER NOT NULL CHECK(amount > 0),

            receipt TEXT NOT NULL UNIQUE,

            key_id TEXT NOT NULL,

            razorpay_order_id TEXT UNIQUE,

            payment_id TEXT UNIQUE,

            food_order_id TEXT UNIQUE
                REFERENCES orders(id),

            status TEXT NOT NULL CHECK(status IN (
                'creating',
                'ready',
                'creation_unknown',
                'review_required',
                'completed'
            )),

            snapshot TEXT NOT NULL,

            created REAL NOT NULL
        )
    """)

    con.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
        active_payment_per_user
        ON payment_attempts(uid)
        WHERE status <> 'completed'
    """)


# ==================================================
# ACTIVE PAYMENT
# ==================================================

def active_payment(con, uid):

    return con.execute(
        "SELECT * FROM payment_attempts "
        "WHERE uid=? AND status<>'completed'",
        (uid,)
    ).fetchone()


# Prevent changing the cart during payment.

def ensure_unlocked(con, uid):

    if active_payment(con, uid):

        c.fail(
            "Resolve the pending test payment "
            "before changing your cart or profile."
        )


# ==================================================
# PUBLIC CHECKOUT DETAILS
# ==================================================

def public_checkout(row):

    if row["status"] != "ready":

        c.fail(
            "Payment is pending reconciliation. "
            "Do not start another payment."
        )

    key_id, _ = gateway.get_credentials()

    if key_id != row["key_id"]:

        c.fail(
            "Payment credentials changed. "
            "Review the existing test payment."
        )

    return {
        "attempt_id": row["id"],
        "key_id": row["key_id"],
        "razorpay_order_id": row["razorpay_order_id"],
        "amount": row["amount"],
        "currency": "INR",
        "mode": "test",
        "status": row["status"]
    }


# ==================================================
# RESUME EXISTING CHECKOUT
# ==================================================

def resume_preview(
    con,
    uid,
    cart,
    profile,
    fingerprint
):

    row = active_payment(con, uid)

    if not row:
        return None

    if (
        row["status"] != "ready"
        or row["fingerprint"] != fingerprint
    ):

        c.fail(
            "Existing test payment requires "
            "review before checkout."
        )

    return {
        "cart": cart,
        "confirmation_id": row["confirmation_id"],
        "requires_high_total_ack": False,
        "address": profile["address"],
        "message": "Resume existing test payment."
    }


# ==================================================
# START PAYMENT
# ==================================================

def start_payment(uid, confirmation_id):

    if payment_mode() != "razorpay_test":

        c.fail(
            "Razorpay test checkout is disabled."
        )

    # Read-only health check before recording a new attempt. Resume does not create one.
    with c.db() as con:
        old = active_payment(con,uid)
        if old:
            if old["confirmation_id"]==confirmation_id:
                return public_checkout(old)
            c.fail("Resume the existing test payment instead.")

    from payment_resilience import require_available
    require_available()
    key_id, _ = gateway.get_credentials()

    with c.db() as con:

        old = active_payment(con, uid)

        if old:

            if old["confirmation_id"] == confirmation_id:

                return public_checkout(old)

            c.fail(
                "Resume the existing test payment instead."
            )

        cart, profile = c.validate_cart(
            con,
            uid
        )

        fingerprint = c.fingerprint(
            cart,
            profile
        )

        confirmation = con.execute(
            "SELECT * FROM confirmations "
            "WHERE id=? AND uid=?",
            (confirmation_id, uid)
        ).fetchone()

        if (
            not confirmation
            or confirmation["used"]
            or confirmation["expires"] <= c.now()
            or confirmation["fingerprint"] != fingerprint
            or confirmation["high"] < 0
            or (
                cart["total"] > 2000
                and confirmation["high"] != 1
            )
        ):

            c.fail(
                "Invalid or stale confirmation. "
                "Review your order again."
            )

        attempt_id = uuid.uuid4().hex

        receipt = "TG-" + attempt_id

        amount = gateway.rupees_to_paise(
            cart["total"]
        )

        con.execute("""
            INSERT INTO payment_attempts (
                id,
                uid,
                confirmation_id,
                fingerprint,
                amount,
                receipt,
                key_id,
                status,
                snapshot,
                created
            )
            VALUES (
                ?,?,?,?,?,?,?,'creating',?,?
            )
        """, (
            attempt_id,
            uid,
            confirmation_id,
            fingerprint,
            amount,
            receipt,
            key_id,
            c.dump({
                "cart": cart,
                "address": profile["address"]
            }),
            c.now()
        ))

        c.invalidate(con, uid)

    # Create Razorpay order using the backend bill.

    try:

        order = gateway.create_test_order(
            cart["total"],
            receipt
        )

    except gateway.PaymentError:

        with c.db() as con:

            con.execute(
                "UPDATE payment_attempts "
                "SET status='creation_unknown' "
                "WHERE id=?",
                (attempt_id,)
            )

        c.fail(
            "Test payment creation needs reconciliation. "
            "Do not retry blindly."
        )

    with c.db() as con:

        con.execute(
            "UPDATE payment_attempts "
            "SET razorpay_order_id=?,status='ready' "
            "WHERE id=? AND status='creating'",
            (
                order["razorpay_order_id"],
                attempt_id
            )
        )

        row = con.execute(
            "SELECT * FROM payment_attempts WHERE id=?",
            (attempt_id,)
        ).fetchone()

        return public_checkout(row)


# ==================================================
# GET PENDING PAYMENT
# ==================================================

def pending_payment(uid):

    with c.db() as con:

        row = active_payment(con, uid)

        if not row:
            return None

        if row["status"] == "ready":

            return public_checkout(row)

        return {
            "attempt_id": row["id"],
            "status": row["status"],
            "mode": "test"
        }


# ==================================================
# PREVENT DUPLICATE FOOD ORDERS
# ==================================================

def completed_order(con, row, payment_id):

    if row["payment_id"] != payment_id:

        c.fail(
            "Payment has already been completed."
        )

    order = con.execute(
        "SELECT * FROM orders "
        "WHERE id=? AND uid=?",
        (
            row["food_order_id"],
            row["uid"]
        )
    ).fetchone()

    if not order:

        c.fail(
            "Completed payment requires "
            "order reconciliation."
        )

    return c.load(order["payload"]) | {
        "status": c.order_status(order)
    }


# ==================================================
# VERIFY PAYMENT AND PLACE FOOD ORDER
# ==================================================

def confirm_payment(
    uid,
    attempt_id,
    order_id,
    payment_id,
    signature
):

    if payment_mode() != "razorpay_test":

        c.fail(
            "Razorpay test checkout is disabled."
        )

    with c.db() as con:

        row = con.execute(
            "SELECT * FROM payment_attempts "
            "WHERE id=? AND uid=?",
            (attempt_id, uid)
        ).fetchone()

        if (
            not row
            or order_id != row["razorpay_order_id"]
        ):

            c.fail("Payment attempt not found.")

        key_id, _ = gateway.get_credentials()

        if (
            row["key_id"] != key_id
            or not gateway.verify_signature(
                row["razorpay_order_id"],
                payment_id,
                signature
            )
        ):

            c.fail(
                "Invalid payment signature or credentials."
            )

        if row["status"] == "completed":

            return completed_order(
                con,
                row,
                payment_id
            )

        if row["status"] != "ready":

            c.fail(
                "Payment requires reconciliation."
            )

        expected_amount = row["amount"]

    # Verify payment directly through Razorpay.

    try:

        gateway.verify_captured_payment(
            order_id,
            expected_amount // 100,
            payment_id,
            signature
        )

    except gateway.PaymentError as error:

        c.fail(str(error))

    needs_review = False

    result = None

    with c.db() as con:

        row = con.execute(
            "SELECT * FROM payment_attempts "
            "WHERE id=? AND uid=?",
            (attempt_id, uid)
        ).fetchone()

        if row["status"] == "completed":

            return completed_order(
                con,
                row,
                payment_id
            )

        if row["status"] != "ready":

            c.fail(
                "Payment requires reconciliation."
            )

        try:

            cart, profile = c.validate_cart(
                con,
                uid
            )

            if (
                c.fingerprint(cart, profile)
                != row["fingerprint"]
            ):

                c.fail("Approved bill changed.")

        except c.RuleError:

            con.execute(
                "UPDATE payment_attempts "
                "SET status='review_required',payment_id=? "
                "WHERE id=?",
                (payment_id, attempt_id)
            )

            needs_review = True

        else:

            oid = "ORD-" + c.identifier()

            created = c.now()

            payload = {
                **cart,
                "order_id": oid,
                "address": profile["address"],
                "created_at": created,
                "payment_mode": "test",
                "payment_status": "TEST_PAID",
                "payment_id": payment_id,
                "razorpay_order_id": order_id
            }

            # Store food order.

            con.execute(
                "INSERT INTO orders VALUES(?,?,?,?,0)",
                (
                    oid,
                    uid,
                    c.dump(payload),
                    created
                )
            )

            # Mark payment completed.

            con.execute(
                "UPDATE payment_attempts "
                "SET status='completed',"
                "payment_id=?,food_order_id=? "
                "WHERE id=?",
                (
                    payment_id,
                    oid,
                    attempt_id
                )
            )

            # Invalidate previous order confirmation.

            previous = con.execute(
                "SELECT state FROM conversations WHERE uid=?",
                (uid,)
            ).fetchone()

            chat_state = (
                c.load(previous["state"])
                if previous else {}
            )

            chat_state.pop("pending", None)
            chat_state.pop("cid", None)
            chat_state.pop("cancel_pending", None)

            chat_state["last_order"] = oid

            con.execute(
                "INSERT OR REPLACE INTO conversations VALUES(?,?)",
                (uid, c.dump(chat_state))
            )

            c.invalidate(con, uid)

            # Empty the cart after verified payment.

            con.execute(
                "DELETE FROM carts WHERE uid=?",
                (uid,)
            )

            result = payload | {
                "status": "PLACED"
            }

    if needs_review:

        c.fail(
            "Test payment was captured but the cart "
            "changed. Review required; do not pay again."
        )

    return result