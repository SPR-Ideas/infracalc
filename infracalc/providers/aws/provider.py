"""
AWSProvider — routes NormalizedResource objects to the correct AWS pricer.
Mirrors the structure of AzureProvider for consistency.
"""
from infracalc.models.resource import NormalizedResource
from infracalc.providers.aws.client import AWSPricingClient
from infracalc.providers.aws.pricers import PRICERS, FREE_RESOURCES


class AWSProvider:
    def __init__(self, currency: str = "USD"):
        self.client = AWSPricingClient(currency)

    def estimate(self, resource: NormalizedResource) -> dict:
        res_dict = resource.to_arm_dict()
        res_type = resource.type.lower()
        region   = resource.location or "us-east-1"

        if resource.kind == "_aws_free":
            return {"name": resource.name, "type": resource.type, "monthly": 0.0, "notes": "Free (infrastructure wiring)"}

        if res_type in FREE_RESOURCES:
            return {"name": resource.name, "type": resource.type, "monthly": 0.0, "notes": "Free resource"}

        pricer = PRICERS.get(res_type)
        if not pricer:
            return {
                "name":    resource.name,
                "type":    resource.type,
                "monthly": None,
                "notes":   "Unsupported resource type — manual pricing required",
            }

        try:
            return pricer(res_dict, self.client, region)
        except Exception as e:
            return {
                "name":    resource.name,
                "type":    resource.type,
                "monthly": None,
                "notes":   f"Pricing error: {str(e)[:80]}",
            }
