"""Azure storage resource pricers."""
from infracalc.providers.azure.client import PricesClient


def _result(res, monthly, notes):
    return {"name": res.get("name","unnamed"), "type": res.get("type",""), "monthly": monthly, "notes": notes}


def price_storage_account(res: dict, client: PricesClient, region: str) -> dict:
    arm_sku = res.get("sku", {}).get("name", "Standard_LRS")
    kind    = res.get("kind", "StorageV2")
    sku_lookup = {
        "Standard_LRS":   ("General Block Blob v2", "Hot LRS",    "Hot LRS Data Stored"),
        "Standard_GRS":   ("General Block Blob v2", "Hot GRS",    "Hot GRS Data Stored"),
        "Standard_ZRS":   ("General Block Blob v2", "Hot ZRS",    "Hot ZRS Data Stored"),
        "Standard_RAGRS": ("General Block Blob v2", "Hot RA-GRS", "Hot RA-GRS Data Stored"),
        "Standard_GZRS":  ("General Block Blob v2", "Hot GZRS",   "Hot GZRS Data Stored"),
        "Premium_LRS":    ("Premium Block Blob",    "Premium LRS","Premium LRS Data Stored"),
        "Premium_ZRS":    ("Premium Block Blob",    "Premium ZRS","Premium ZRS Data Stored"),
    }
    product_name, api_sku, meter = sku_lookup.get(arm_sku, ("General Block Blob v2","Hot LRS","Hot LRS Data Stored"))
    f = (f"armRegionName eq '{region}' and productName eq '{product_name}' and "
         f"skuName eq '{api_sku}' and meterName eq '{meter}'")
    price   = client.lowest_consumption_price(f)
    monthly = round(price * 100, 4) if price else None
    return _result(res, monthly, f"SKU={arm_sku}, Kind={kind}, EstimatedData=100GB")
