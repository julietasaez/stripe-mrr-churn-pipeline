"""Generates realistic SaaS billing data (customers, subscriptions, invoices)
in Stripe test mode, using Test Clocks to simulate 4 months of history"""

import os
import random
import time

import stripe
from dotenv import load_dotenv
from faker import Faker

load_dotenv()
stripe.api_key = os.environ["STRIPE_SECRET_KEY"]

fake = Faker("es_ES")

NUM_CUSTOMERS = 30
CUSTOMERS_PER_CLOCK = 3 
NUM_CLOCKS = NUM_CUSTOMERS // CUSTOMERS_PER_CLOCK

NUM_PERIODS = 4
CHURN_RATE = 0.15
DECLINE_RATE = 0.10

SECONDS_PER_MONTH = 30 * 24 * 60 * 60
START_TIME = int(time.time()) - (NUM_PERIODS * SECONDS_PER_MONTH)


def create_test_clocks(count: int) -> list[stripe.test_helpers.TestClock]:
    clocks = []
    for i in range(count):
        clock = stripe.test_helpers.TestClock.create(
            frozen_time=START_TIME,
            name=f"saas-billing-clock-{i}",
        )
        clocks.append(clock)

    print(f"Created {len(clocks)} test clocks")
    return clocks


def create_plans() -> dict[str, stripe.Price]:
    product = stripe.Product.create(name="SaaS Analytics Platform")

    basic = stripe.Price.create(
        product=product.id,
        unit_amount=1900,
        currency="eur",
        recurring={"interval": "month"},
        nickname="Basic",
    )
    pro = stripe.Price.create(
        product=product.id,
        unit_amount=4900,
        currency="eur",
        recurring={"interval": "month"},
        nickname="Pro",
    )
    return {"basic": basic, "pro": pro}


def create_customers(clocks: list) -> list[dict]:
    customers = []

    for clock in clocks:
        for _ in range(CUSTOMERS_PER_CLOCK):
            will_decline = random.random() < DECLINE_RATE

            customer = stripe.Customer.create(
                name=fake.name(),
                email=fake.unique.email(),
                address={"country": "ES", "city": fake.city()},
                test_clock=clock.id,
            )

            pm_id = "pm_card_chargeCustomerFail" if will_decline else "pm_card_visa"

            try:
                pm = stripe.PaymentMethod.attach(pm_id, customer=customer.id)
                stripe.Customer.modify(
                    customer.id,
                    invoice_settings={"default_payment_method": pm.id},
                )
            except (stripe.error.CardError, stripe.error.InvalidRequestError) as e:
                print(f"Warning attaching PM to customer {customer.id}: {e}")

            customers.append({
                "customer": customer,
                "will_decline": will_decline,
                "clock_id": clock.id,
            })

    print(f"Created {len(customers)} customers across {len(clocks)} clocks")
    return customers


def create_subscriptions(
    customers: list[dict], plans: dict) -> list[stripe.Subscription]:
    subscriptions = []
    for entry in customers:
        plan = random.choice([plans["basic"], plans["pro"]])
        try:
            sub = stripe.Subscription.create(
                customer=entry["customer"].id,
                items=[{"price": plan.id}],
                payment_behavior="allow_incomplete",
            )
            subscriptions.append(sub)
        except stripe.error.StripeError as e:
            print(f"Error creating subscription for {entry['customer'].id}: {e}")

    print(f"Created {len(subscriptions)} subscriptions")
    return subscriptions


def advance_clock(clock_id: str, months: int) -> None:
    new_time = START_TIME + (months * SECONDS_PER_MONTH)
    clock = stripe.test_helpers.TestClock.advance(
        clock_id, frozen_time=new_time
    )

    while clock.status != "ready":
        time.sleep(3)
        clock = stripe.test_helpers.TestClock.retrieve(clock_id)


def advance_all_clocks(clocks: list, months: int) -> None:
    for clock in clocks:
        advance_clock(clock.id, months)
    print(f"All {len(clocks)} clocks advanced to month {months}")


def cancel_random_subscriptions(subscriptions: list[stripe.Subscription]) -> None:
    active = []
    for s in subscriptions:
        try:
            updated_sub = stripe.Subscription.retrieve(s.id)
            if updated_sub.status in ["active", "trialing"]:
                active.append(updated_sub)
        except stripe.error.StripeError:
            continue

    if not active:
        return

    to_cancel_count = int(len(active) * CHURN_RATE)
    to_cancel = random.sample(active, k=min(to_cancel_count, len(active)))

    for sub in to_cancel:
        try:
            stripe.Subscription.cancel(sub.id)
        except stripe.error.StripeError as e:
            print(f"Error canceling sub {sub.id}: {e}")

    print(f"Canceled {len(to_cancel)} subscriptions (simulated churn)")


def main():
    clocks = create_test_clocks(NUM_CLOCKS)
    plans = create_plans()
    customers = create_customers(clocks)
    subscriptions = create_subscriptions(customers, plans)

    for period in range(1, NUM_PERIODS + 1):
        advance_all_clocks(clocks, months=period)
        if period < NUM_PERIODS:
            cancel_random_subscriptions(subscriptions)

    print("Done. Data generated across 4 simulated months.")


if __name__ == "__main__":
    main()
