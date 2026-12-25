
"""Centralized billing engine for Twiggy Genie."""

import json
from pathlib import Path
from collections import defaultdict


ROOT = Path(__file__).resolve().parent

DATA = ROOT / "data"


# ==========================================
# LOAD RESTAURANT METADATA
# ==========================================

with open(
    DATA / "restaurant_metadata.json",
    "r",
    encoding="utf-8"
) as file:

    RESTAURANT_METADATA = {

        restaurant["restaurant_id"]: restaurant

        for restaurant in json.load(file)
    }


class BillingError(Exception):

    pass


# ==========================================
# VALIDATE AMOUNTS
# ==========================================

def validate_amount(value, label):

    if type(value) is not int or value < 0:

        raise BillingError(
            f"Invalid {label}"
        )

    return value


# ==========================================
# FIND BEST ELIGIBLE OFFER
# ==========================================

def find_best_offer(
    restaurant_id,
    subtotal
):

    metadata = RESTAURANT_METADATA.get(
        restaurant_id
    )

    if metadata is None:

        raise BillingError(
            "Restaurant pricing metadata not found"
        )

    best_discount = 0
    best_coupon = None

    for offer in metadata.get("offers", []):

        if not offer.get("active"):

            continue

        min_order = validate_amount(
            offer.get("min_order", 0),
            "offer minimum order"
        )

        if subtotal < min_order:

            continue

        percentage = validate_amount(
            offer["discount_percent"],
            "discount percentage"
        )

        if percentage > 100:

            raise BillingError(
                "Discount cannot exceed 100 percent"
            )

        max_discount = validate_amount(
            offer["max_discount"],
            "maximum discount"
        )

        discount = min(

            subtotal * percentage // 100,

            max_discount,

            subtotal
        )

        if discount > best_discount:

            best_discount = discount

            best_coupon = offer["code"]

    return {
        "discount": best_discount,
        "coupon": best_coupon
    }


# ==========================================
# CALCULATE SINGLE RESTAURANT BILL
# ==========================================

def calculate_restaurant_bill(
    restaurant_id,
    items
):

    metadata = RESTAURANT_METADATA.get(
        restaurant_id
    )

    if metadata is None:

        raise BillingError(
            "Restaurant metadata not found"
        )

    subtotal = 0

    for item in items:

        if item["restaurant_id"] != restaurant_id:

            raise BillingError(
                "Restaurant mismatch"
            )

        price = validate_amount(
            item["price"],
            "food price"
        )

        quantity = item["quantity"]

        if type(quantity) is not int:

            raise BillingError(
                "Invalid quantity"
            )

        if not 1 <= quantity <= 100:

            raise BillingError(
                "Quantity must be between 1 and 100"
            )

        subtotal += price * quantity

    if not items:

        raise BillingError(
            "Cannot calculate an empty restaurant bill"
        )

    delivery_fee = validate_amount(

        metadata.get("delivery_fee", 0),

        "delivery fee"
    )

    packaging_fee = validate_amount(

        metadata.get("packaging_fee", 0),

        "packaging fee"
    )

    minimum_order = validate_amount(

        metadata.get("minimum_order", 0),

        "minimum order"
    )

    offer = find_best_offer(
        restaurant_id,
        subtotal
    )

    discount = offer["discount"]

    total = (

        subtotal

        + delivery_fee

        + packaging_fee

        - discount
    )

    return {

        "restaurant_id": restaurant_id,

        "subtotal": subtotal,

        "delivery_fee": delivery_fee,

        "packaging_fee": packaging_fee,

        "discount": discount,

        "coupon": offer["coupon"],

        "total": total,

        "minimum_order": minimum_order,

        "minimum_order_met": (
            subtotal >= minimum_order
        ),

        "minimum_order_shortfall": max(
            0,
            minimum_order - subtotal
        ),

        "is_simulated": True
    }


# ==========================================
# QUOTE A SINGLE DISH
# ==========================================

def quote_dish(dish, quantity=1):

    bill = calculate_restaurant_bill(

        dish["restaurant_id"],

        [
            {

                "restaurant_id": dish["restaurant_id"],

                "price": dish["price"],

                "quantity": quantity
            }
        ]
    )

    return {

        "unit_price": dish["price"],

        "quantity": quantity,

        **bill,

        "estimated_total": bill["total"]
    }


# ==========================================
# COMPLETE CART BILL
# ==========================================

def calculate_bill(items):

    grouped = defaultdict(list)

    for item in items:

        grouped[
            item["restaurant_id"]
        ].append(item)

    restaurant_bills = []

    for restaurant_id, restaurant_items in grouped.items():

        bill = calculate_restaurant_bill(

            restaurant_id,

            restaurant_items
        )

        restaurant_bills.append(bill)

    subtotal = sum(

        bill["subtotal"]

        for bill in restaurant_bills
    )

    delivery_fee = sum(

        bill["delivery_fee"]

        for bill in restaurant_bills
    )

    packaging_fee = sum(

        bill["packaging_fee"]

        for bill in restaurant_bills
    )

    discount = sum(

        bill["discount"]

        for bill in restaurant_bills
    )

    total = (

        subtotal

        + delivery_fee

        + packaging_fee

        - discount
    )

    coupons = [

        bill["coupon"]

        for bill in restaurant_bills

        if bill["coupon"]
    ]

    return {

        "subtotal": subtotal,

        "delivery_fee": delivery_fee,

        "packaging_fee": packaging_fee,

        "discount": discount,

        "total": total,

        "coupons": coupons,

        "restaurant_bills": restaurant_bills,

        "minimum_order_met": all(

            bill["minimum_order_met"]

            for bill in restaurant_bills
        ),

        "currency": "INR",

        "is_simulated": True
    }


# ==========================================
# VALIDATE BUDGET
# ==========================================

def validate_budget(bill, budget):

    validate_amount(
        budget,
        "budget"
    )

    if bill["total"] > budget:

        raise BillingError(

            f"Order total ₹{bill['total']} exceeds "

            f"your budget of ₹{budget}"
        )

    return True


# ==========================================
# CHECKOUT VALIDATION
# ==========================================

def validate_checkout(items, budget):

    if not items:

        raise BillingError(
            "Your cart is empty"
        )

    bill = calculate_bill(items)

    for restaurant_bill in bill["restaurant_bills"]:

        if not restaurant_bill["minimum_order_met"]:

            raise BillingError(

                f"Restaurant {restaurant_bill['restaurant_id']} "

                f"requires an additional food subtotal of "

                f"₹{restaurant_bill['minimum_order_shortfall']}"
            )

    validate_budget(
        bill,
        budget
    )

    return bill
