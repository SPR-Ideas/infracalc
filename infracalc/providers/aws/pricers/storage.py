"""AWS storage pricers: S3 buckets."""
from infracalc.providers.aws.client import AWSPricingClient


def _result(res, monthly, notes):
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


def price_s3_bucket(res: dict, client: AWSPricingClient, region: str) -> dict:
    """
    S3 bucket itself has no fixed monthly cost.
    Actual cost depends on: storage volume, requests, data transfer, replication.
    First 5GB of Standard storage is free under the AWS Free Tier.
    """
    return _result(
        res, 0.0,
        "S3 bucket has no fixed cost — charges are per GB stored + per request + data transfer"
    )
