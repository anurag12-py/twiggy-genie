"""Twiggy Genie - Razorpay Test Mode payment gateway."""

import os
import re
import hmac
import hashlib
from pathlib import Path

import razorpay
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")


class PaymentError(Exception):
    """Payment operation failed."""


class PaymentPending(PaymentError):
    """Payment has not been fully captured yet."""


def get_credentials():

    key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
    key_secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()

    if not key_id or not key_secret:
        raise PaymentError(
            "Razorpay credentials are missing."
        )

    if not key_id.startswith("rzp_test_"):
        raise PaymentError(
            "Only Razorpay Test Mode is allowed."
        )

    return key_id, key_secret


def get_client():

    key_id, key_secret = get_credentials()

    return razorpay.Client(
        auth=(key_id, key_secret)
    )


# Convert rupees into paise.

def rupees_to_paise(amount):

    if type(amount) is not int or amount <= 0:
        raise PaymentError(
            "Invalid payment amount."
        )

    return amount * 100


# Verify Razorpay API connection.

def test_connection():

    client = get_client()

    try:
        client.order.all({"count": 1})

    except Exception:
        raise PaymentError(
            "Unable to connect to Razorpay Test API."
        ) from None

    return True


# Create a Razorpay test order.
# Amount must come from the trusted backend bill.

def create_test_order(total_rupees, receipt):

    amount = rupees_to_paise(total_rupees)

    if not isinstance(receipt, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,40}", receipt
    ):
        raise PaymentError(
            "Invalid payment receipt."
        )

    client = get_client()

    try:

        order = client.order.create({
            "amount": amount,
            "currency": "INR",
            "receipt": receipt,
            "partial_payment": False
        })

    except Exception:
        raise PaymentError(
            "Unable to create Razorpay test order."
        ) from None

    if (
        order.get("amount") != amount
        or order.get("currency") != "INR"
        or not str(order.get("id", "")).startswith("order_")
    ):
        raise PaymentError(
            "Invalid response from Razorpay."
        )

    key_id, _ = get_credentials()

    return {
        "key_id": key_id,
        "razorpay_order_id": order["id"],
        "amount": amount,
        "currency": "INR",
        "receipt": receipt,
        "mode": "test"
    }


# Verify payment signature.

def verify_signature(
    expected_order_id,
    payment_id,
    signature
):

    _, key_secret = get_credentials()

    if (
        not isinstance(expected_order_id, str)
        or not expected_order_id.startswith("order_")
        or not isinstance(payment_id, str)
        or not payment_id.startswith("pay_")
        or not isinstance(signature, str)
        or not re.fullmatch(r"[a-fA-F0-9]{64}", signature)
    ):
        return False

    message = (
        expected_order_id + "|" + payment_id
    )

    expected_signature = hmac.new(
        key_secret.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(
        expected_signature,
        signature.lower()
    )


# Verify the payment directly with Razorpay.
# Do not trust frontend payment success alone.

def verify_captured_payment(
    expected_order_id,
    expected_total_rupees,
    payment_id,
    signature
):

    expected_amount = rupees_to_paise(
        expected_total_rupees
    )

    if not verify_signature(
        expected_order_id,
        payment_id,
        signature
    ):

        raise PaymentError(
            "Invalid payment signature."
        )

    client = get_client()

    try:

        payment = client.payment.fetch(
            payment_id
        )

        order = client.order.fetch(
            expected_order_id
        )

    except Exception:

        raise PaymentError(
            "Unable to verify payment with Razorpay."
        ) from None

    # Match payment with the original order.

    if payment.get("order_id") != expected_order_id:

        raise PaymentError(
            "Payment order mismatch."
        )

    if payment.get("id") != payment_id:

        raise PaymentError(
            "Payment ID mismatch."
        )

    # Verify the charged amount.

    if payment.get("amount") != expected_amount:

        raise PaymentError(
            "Payment amount mismatch."
        )

    if payment.get("currency") != "INR":

        raise PaymentError(
            "Invalid payment currency."
        )

    if (
        order.get("id") != expected_order_id
        or order.get("amount") != expected_amount
        or order.get("currency") != "INR"
    ):

        raise PaymentError(
            "Razorpay order details mismatch."
        )

    # Require successful capture.

    if (
        payment.get("status") != "captured"
        or order.get("status") != "paid"
    ):

        raise PaymentPending(
            "Payment capture is pending."
        )

    if (
        order.get("amount_paid") != expected_amount
        or order.get("amount_due") != 0
    ):

        raise PaymentError(
            "Full payment has not been received."
        )

    if payment.get("amount_refunded") != 0:

        raise PaymentError(
            "Payment has been refunded."
        )

    return {
        "verified": True,
        "payment_id": payment_id,
        "razorpay_order_id": expected_order_id,
        "amount": expected_amount,
        "amount_rupees": expected_total_rupees,
        "currency": "INR",
        "status": "captured",
        "method": payment.get("method"),
        "mode": "test"
    }


# Run connection test.

if __name__ == "__main__":

    print("=" * 50)
    print("TWIGGY GENIE - PAYMENT GATEWAY")
    print("=" * 50)

    try:

        test_connection()

        print("Razorpay API: Connected")
        print("Payment mode: TEST")
        print("Currency: INR")
        print("Payment verification: Enabled")
        print("Real money transactions: Disabled")
        print("Payment module loaded successfully.")

    except PaymentError as error:

        print("Payment gateway error:", error)

        raise SystemExit(1)