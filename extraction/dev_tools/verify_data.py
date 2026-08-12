"""Sanity check: prints a sample of customers -> subscriptions -> invoices
to confirm the chain is linked correctly after generate_fake_data.py runs"""

import os
import stripe
from dotenv import load_dotenv

load_dotenv()
stripe.api_key = os.environ["STRIPE_SECRET_KEY"]


def verify_customer(customer_id: str) -> None:
    customer = stripe.Customer.retrieve(customer_id)
    default_pm = customer.invoice_settings.default_payment_method

    print(f"\nCustomer: {customer.id} ({customer.email})")
    print(f"  default_payment_method: {default_pm}")

    subs = stripe.Subscription.list(customer=customer.id, limit=10)
    for sub in subs.data:
        print(f"  Subscription: {sub.id} — status: {sub.status}")

        invoices = stripe.Invoice.list(subscription=sub.id, limit=10)
        for inv in invoices.data:
            print(
                f"    Invoice: {inv.id} — status: {inv.status} — "
                f"created: {inv.created} — "
                f"amount_due: {inv.amount_due/100} {inv.currency} — "
                f"amount_paid: {inv.amount_paid/100} {inv.currency}"
            )


def main():
    clocks = stripe.test_helpers.TestClock.list(limit=100)

    if not clocks.data:
        print("No test clocks found. Did generate_fake_data.py run successfully?")
        return

    checked = 0
    for clock in clocks.data:
        customers = stripe.Customer.list(test_clock=clock.id, limit=10)
        for c in customers.data:
            verify_customer(c.id)
            checked += 1
            if checked >= 15:  # sample size, same as before
                return


if __name__ == "__main__":
    main()
