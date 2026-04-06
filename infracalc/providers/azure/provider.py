"""
AzureProvider — dispatcher that routes NormalizedResource objects to the
correct Azure pricer and returns cost results.
"""
from infracalc.models.resource import NormalizedResource
from infracalc.providers.azure.client import PricesClient
from infracalc.providers.azure.pricers import PRICERS, FREE_RESOURCES


class AzureProvider:
    """
    Routes each NormalizedResource to the correct Azure pricer function.

    Pricers expect an ARM-shaped dict (res.to_arm_dict()), so they work
    identically regardless of whether the source was ARM, Bicep, or Terraform.
    """

    def __init__(self, currency: str = "USD"):
        self.client = PricesClient(currency)

    def estimate(self, resource: NormalizedResource) -> dict:
        """
        Price a single resource. Returns a cost result dict:
            { name, type, monthly (float|None), notes (str) }
        """
        arm_dict = resource.to_arm_dict()
        res_type = resource.type.lower()
        region   = resource.location or "eastus"

        # TF-only glue resources (subnets, associations, etc.) — always free
        if resource.kind == "_tf_free":
            return {"name": resource.name, "type": resource.type, "monthly": 0.0, "notes": "Free (infrastructure wiring)"}

        # Web/sites — cost is in the App Service Plan
        if res_type == "microsoft.web/sites":
            return {
                "name":    resource.name,
                "type":    resource.type,
                "monthly": 0.0,
                "notes":   "Cost included in App Service Plan (Microsoft.Web/serverfarms)",
            }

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
            return pricer(arm_dict, self.client, region)
        except Exception as e:
            return {
                "name":    resource.name,
                "type":    resource.type,
                "monthly": None,
                "notes":   f"API error: {str(e)[:80]}",
            }
