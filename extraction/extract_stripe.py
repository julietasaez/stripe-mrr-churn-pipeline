"""
Extracts data from Stripe and loads it into BigQuery via Cloud
Storage, partitioned by date.
"""

import os
import json
import logging
import sys
import time
from datetime import date
from functools import wraps

import stripe
from google.cloud import storage, bigquery
from dotenv import load_dotenv

load_dotenv()
stripe.api_key = os.environ["STRIPE_SECRET_KEY"]

GCS_BUCKET = "saas-billing-pipeline-raw"
BQ_PROJECT = "billing-saas-analytics"
BQ_DATASET = "raw"
RUN_DATE = date.today().isoformat()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("extract_stripe")

RETRYABLE_STRIPE_ERRORS = (
    stripe.error.APIConnectionError,
    stripe.error.RateLimitError,
    stripe.error.APIError,
)


def retry_stripe(max_attempts: int = 3, base_delay: float = 2.0):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            for attempt in range(1, max_attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except RETRYABLE_STRIPE_ERRORS as e:
                    if attempt == max_attempts:
                        raise
                    delay = base_delay * (2 ** (attempt - 1))
                    log.warning(
                        "Retryable error in %s (attempt %d/%d): %s — retrying in %.0fs",
                        fn.__name__, attempt, max_attempts, e, delay,
                    )
                    time.sleep(delay)
        return wrapper
    return decorator


class ExtractionError(Exception):
    """Raised when a pipeline step fails."""


@retry_stripe()
def _list_products():
    return list(stripe.Product.list(limit=100).auto_paging_iter())


@retry_stripe()
def _list_prices():
    return list(stripe.Price.list(limit=100).auto_paging_iter())


@retry_stripe()
def _list_customers_for_clock(clock_id: str):
    return list(stripe.Customer.list(test_clock=clock_id, limit=100).auto_paging_iter())


@retry_stripe()
def _list_subscriptions_for_customer(customer_id: str):
    return list(stripe.Subscription.list(customer=customer_id, status="all", limit=100).auto_paging_iter())


@retry_stripe()
def _list_invoices_for_subscription(subscription_id: str):
    return list(stripe.Invoice.list(subscription=subscription_id, limit=100).auto_paging_iter())


def fetch_all_products() -> list[dict]:
    try:
        products = [p.to_dict() for p in _list_products()]
    except stripe.error.StripeError as e:
        raise ExtractionError(f"Failed to fetch products: {e}") from e
    log.info("Fetched %d products", len(products))
    return products


def fetch_all_prices() -> list[dict]:
    try:
        prices = [p.to_dict() for p in _list_prices()]
    except stripe.error.StripeError as e:
        raise ExtractionError(f"Failed to fetch prices: {e}") from e
    log.info("Fetched %d prices", len(prices))
    return prices


def fetch_all_customers() -> list[dict]:
    customers = []
    try:
        clocks = stripe.test_helpers.TestClock.list(limit=100)
        for clock in clocks.auto_paging_iter():
            customers.extend(c.to_dict() for c in _list_customers_for_clock(clock.id))
    except stripe.error.StripeError as e:
        raise ExtractionError(f"Failed to fetch customers: {e}") from e
    log.info("Fetched %d customers", len(customers))
    return customers


def fetch_all_subscriptions(customers: list[dict]) -> list[dict]:
    subscriptions = []
    try:
        for c in customers:
            subscriptions.extend(s.to_dict() for s in _list_subscriptions_for_customer(c["id"]))
    except stripe.error.StripeError as e:
        raise ExtractionError(f"Failed to fetch subscriptions: {e}") from e
    log.info("Fetched %d subscriptions", len(subscriptions))
    return subscriptions


def fetch_all_invoices(subscriptions: list[dict]) -> list[dict]:
    invoices = []
    try:
        for sub in subscriptions:
            invoices.extend(inv.to_dict() for inv in _list_invoices_for_subscription(sub["id"]))
    except stripe.error.StripeError as e:
        raise ExtractionError(f"Failed to fetch invoices: {e}") from e
    log.info("Fetched %d invoices", len(invoices))
    return invoices


def _to_json(value) -> str:
    return json.dumps(value, default=str)


def _normalize_record(record: dict) -> dict:
    return {
        k: (_to_json(v) if isinstance(v, dict) else v)
        for k, v in record.items()
    }


def upload_to_gcs(records: list[dict], entity: str) -> str:
    blob_path = f"raw/{entity}/dt={RUN_DATE}/{entity}.json"
    try:
        client = storage.Client(project=BQ_PROJECT)
        bucket = client.bucket(GCS_BUCKET)
        blob = bucket.blob(blob_path)

        normalized = [_normalize_record(r) for r in records]
        ndjson = "\n".join(_to_json(r) for r in normalized)
        blob.upload_from_string(ndjson, content_type="application/json")
    except Exception as e:
        raise ExtractionError(f"Failed to upload {entity} to GCS ({blob_path}): {e}") from e
    log.info("Uploaded %d %s to gs://%s/%s", len(records), entity, GCS_BUCKET, blob_path)
    return f"gs://{GCS_BUCKET}/{blob_path}"


def load_to_bigquery(gcs_uri: str, table_name: str) -> None:
    table_id = f"{BQ_PROJECT}.{BQ_DATASET}.{table_name}"
    try:
        client = bigquery.Client(project=BQ_PROJECT)
        job_config = bigquery.LoadJobConfig(
            source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
            autodetect=True,
            write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        )
        job = client.load_table_from_uri(gcs_uri, table_id, job_config=job_config)
        job.result()
    except Exception as e:
        raise ExtractionError(f"Failed to load {gcs_uri} into {table_id}: {e}") from e
    log.info("Loaded into %s", table_id)


def main():
    try:
        products = fetch_all_products()
        prices = fetch_all_prices()
        customers = fetch_all_customers()
        subscriptions = fetch_all_subscriptions(customers)
        invoices = fetch_all_invoices(subscriptions)

        products_uri = upload_to_gcs(products, "products")
        prices_uri = upload_to_gcs(prices, "prices")
        customers_uri = upload_to_gcs(customers, "customers")
        subscriptions_uri = upload_to_gcs(subscriptions, "subscriptions")
        invoices_uri = upload_to_gcs(invoices, "invoices")

        load_to_bigquery(products_uri, "raw_products")
        load_to_bigquery(prices_uri, "raw_prices")
        load_to_bigquery(customers_uri, "raw_customers")
        load_to_bigquery(subscriptions_uri, "raw_subscriptions")
        load_to_bigquery(invoices_uri, "raw_invoices")

    except ExtractionError as e:
        log.error("Extraction failed: %s", e)
        sys.exit(1)

    log.info("Done")


if __name__ == "__main__":
    main()
