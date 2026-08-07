import os
import stripe
from dotenv import load_dotenv

load_dotenv()

stripe.api_key = os.environ["STRIPE_SECRET_KEY"]

account = stripe.Account.retrieve()
print(f"Conectado correctamente a la cuenta: {account.id}")