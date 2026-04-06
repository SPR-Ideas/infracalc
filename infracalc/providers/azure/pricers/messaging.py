"""Azure messaging resource pricers: Service Bus, Event Hub."""
from infracalc.providers.azure.client import PricesClient, HOURS_PER_MONTH


def _result(res, monthly, notes):
    return {"name": res.get("name","unnamed"), "type": res.get("type",""), "monthly": monthly, "notes": notes}


def price_servicebus(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Standard")
    capacity = res.get("sku", {}).get("capacity", 1)
    tier_meter_map = {
        "standard": ("Standard","Standard Base Unit"),
        "premium":  ("Premium", "Premium Messaging Unit"),
        "basic":    ("Basic",   "Basic Base Unit"),
    }
    api_sku, meter = tier_meter_map.get(sku_name.lower(), ("Standard","Standard Base Unit"))
    f = (f"armRegionName eq '{region}' and serviceName eq 'Service Bus' and "
         f"skuName eq '{api_sku}' and meterName eq '{meter}'")
    price   = client.lowest_consumption_price(f)
    units   = int(capacity) if sku_name.lower() == "premium" else 1
    monthly = round(price * HOURS_PER_MONTH * units, 4) if price else None
    return _result(res, monthly, f"SKU={sku_name}, MessagingUnits={units}")


def price_eventhub_cluster(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.EventHub/clusters — Azure Event Hub Dedicated cluster.
    1 CU = ~$5,000-$7,500/mo depending on region (e.g., northeurope $7.617/hr = ~$5,560/mo).
    Correct API meter is 'Dedicated Capacity Unit' (NOT 'Dedicated Cluster Unit').
    Falls back to hardcoded ~$5,560/CU/mo (northeurope rate) if API lookup fails.
    """
    capacity = res.get("sku", {}).get("capacity", 1)
    f = (f"armRegionName eq '{region}' and serviceName eq 'Event Hubs' and "
         f"skuName eq 'Dedicated' and meterName eq 'Dedicated Capacity Unit'")
    price = client.lowest_consumption_price(f)
    if price:
        monthly = round(price * HOURS_PER_MONTH * int(capacity), 2)
        return _result(res, monthly, f"Dedicated CUs={capacity} (API)")
    # Hardcoded fallback: ~$5,560/CU/mo (northeurope: $7.617/hr × 730)
    monthly = round(5560.0 * int(capacity), 2)
    return _result(res, monthly, f"Dedicated CUs={capacity} (hardcoded ~$5,560/CU/mo — varies by region)")


def price_eventhub(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Standard")
    capacity = res.get("sku", {}).get("capacity", 1)
    tier_meter_map = {
        "basic":    ("Basic",   "Basic Throughput Unit"),
        "standard": ("Standard","Standard Throughput Unit"),
        "premium":  ("Premium", "Premium Processing Unit"),
    }
    api_sku, meter = tier_meter_map.get(sku_name.lower(), ("Standard","Standard Throughput Unit"))
    f = (f"armRegionName eq '{region}' and serviceName eq 'Event Hubs' and "
         f"skuName eq '{api_sku}' and meterName eq '{meter}'")
    price   = client.lowest_consumption_price(f)
    monthly = round(price * HOURS_PER_MONTH * int(capacity), 4) if price else None
    return _result(res, monthly, f"SKU={sku_name}, ThroughputUnits={capacity}")
