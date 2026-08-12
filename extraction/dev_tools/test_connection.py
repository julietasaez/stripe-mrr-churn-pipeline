"""Sanity check: confirms STRIPE_SECRET_KEY works and can connect to Stripe. Prints the account ID"""

import os
import stripe
from dotenv import load_dotenv

load_dotenv()

stripe.api_key = os.environ["STRIPE_SECRET_KEY"]

account = stripe.Account.retrieve()
print(f"Connected to account: {account.id}")
