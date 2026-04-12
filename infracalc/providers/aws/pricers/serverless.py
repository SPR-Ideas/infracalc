"""AWS serverless pricers: Lambda functions."""
from infracalc.providers.aws.client import AWSPricingClient


def _result(res, monthly, notes):
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


def price_lambda_function(res: dict, client: AWSPricingClient, region: str) -> dict:
    """
    Lambda has no fixed monthly cost. Pricing is purely usage-based:
      - First 1M requests/month free
      - $0.20 per 1M requests thereafter
      - $0.0000166667 per GB-second (first 400,000 GB-seconds free)
    The function definition itself incurs $0 in infrastructure cost.
    """
    props       = res.get("properties", {})
    memory_mb   = props.get("memorySize", 128)
    return _result(
        res, 0.0,
        f"Memory={memory_mb}MB — Lambda is usage-based: 1M requests/mo free, "
        f"then $0.20/1M + $0.0000166667/GB-sec"
    )
