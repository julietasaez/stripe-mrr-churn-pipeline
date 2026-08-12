"""Deletes all test clocks (and everything attached to them) to reset test data"""

import os
import stripe
from dotenv import load_dotenv

load_dotenv()
stripe.api_key = os.environ["STRIPE_SECRET_KEY"]


def main():
    clocks = stripe.test_helpers.TestClock.list(limit=100)
    count = 0

    for clock in clocks.auto_paging_iter():
        stripe.test_helpers.TestClock.delete(clock.id)
        print(f"Deleted clock {clock.id}")
        count += 1

    print(f"Cleanup done. Deleted {count} test clock(s).")


if __name__ == "__main__":
    main()
