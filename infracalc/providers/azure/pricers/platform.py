"""Azure platform/PaaS resource pricers: App Service, Key Vault, APIM, Logic Apps, SignalR, Batch, App Config, App Insights."""
import re
from infracalc.providers.azure.client import PricesClient, HOURS_PER_MONTH


def _result(res, monthly, notes):
    return {"name": res.get("name","unnamed"), "type": res.get("type",""), "monthly": monthly, "notes": notes}


def _asp_sku_name(arm_sku: str) -> str:
    return re.sub(r"([A-Za-z]\d+)(v\d+)$", r"\1 \2", arm_sku)


def price_app_service_plan(res: dict, client: PricesClient, region: str) -> dict:
    sku      = res.get("sku", {})
    arm_sku  = sku.get("name", "S1")
    tier     = sku.get("tier", "Standard")
    capacity = sku.get("capacity", 1)
    api_sku  = _asp_sku_name(arm_sku)

    # ARM: properties.reserved=true means Linux. Terraform parser maps os_type→reserved.
    is_linux = bool(res.get("properties", {}).get("reserved", False))
    os_label = "Linux" if is_linux else "Windows"

    # Consumption plan (Y1) — no fixed cost; pay per execution only
    if arm_sku.upper() in ("Y1", "F1", "D1"):
        return _result(res, 0.0, f"SKU={arm_sku} (Consumption/Free — no fixed cost; execution charges apply)")

    # Elastic Premium plans (EP1/EP2/EP3) — not in Retail Prices API, hardcoded
    ep_rates = {"EP1": 0.20, "EP2": 0.40, "EP3": 0.80}
    if arm_sku.upper() in ep_rates:
        rate = ep_rates[arm_sku.upper()]
        monthly = round(rate * HOURS_PER_MONTH * int(capacity), 2)
        return _result(res, monthly, f"SKU={arm_sku}, OS={os_label}, Instances={capacity} (hardcoded — not in Retail Prices API)")

    f = (f"armRegionName eq '{region}' and serviceName eq 'Azure App Service' and skuName eq '{api_sku}'")
    items = client.get_items(f)

    if is_linux:
        target = [i for i in items if "Linux" in i.get("productName", "")]
    else:
        target = [i for i in items if "Linux" not in i.get("productName", "")]
    target = target or items  # fallback if OS filter returns nothing

    price   = min(float(i["retailPrice"]) for i in target) if target else None
    monthly = round(price * HOURS_PER_MONTH * int(capacity), 4) if price else None
    return _result(res, monthly, f"SKU={arm_sku}→{api_sku}, OS={os_label}, Tier={tier}, Instances={capacity}")


def price_keyvault(res: dict, client: PricesClient, region: str) -> dict:
    tier = res.get("properties", {}).get("sku", {}).get("name", "standard")
    f = (f"armRegionName eq '{region}' and serviceName eq 'Key Vault' and "
         f"skuName eq '{tier.capitalize()}' and meterName eq 'Operations'")
    price   = client.lowest_consumption_price(f)
    monthly = round(price * 10, 4) if price else None
    return _result(res, monthly, f"Tier={tier}, ~10k ops/month")


def price_app_insights(res: dict, client: PricesClient, region: str) -> dict:
    kind = res.get("kind", "web")
    f = (f"armRegionName eq '{region}' and serviceName eq 'Application Insights' and "
         f"meterName eq 'Enterprise Overage Data'")
    price   = client.lowest_consumption_price(f)
    monthly = round(price * 5, 4) if price else None
    return _result(res, monthly, f"Kind={kind}, ~10GB/mo ingestion (5GB free)")


def price_apim(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Developer")
    capacity = res.get("sku", {}).get("capacity", 1)
    classic_rates = {"Developer":0.07,"Basic":0.15,"Standard":0.95,"Premium":3.83,"Isolated":21.77}
    tier_lower = sku_name.lower()
    if tier_lower == "consumption":
        f = (f"armRegionName eq '{region}' and serviceName eq 'API Management' and "
             f"skuName eq 'Consumption' and meterName eq 'Consumption Calls'")
        items  = client.get_items(f)
        prices = [float(i["retailPrice"]) for i in items if float(i["retailPrice"]) > 0]
        price  = min(prices) if prices else None
        monthly = round(price * 400, 4) if price else None
        return _result(res, monthly, "Tier=Consumption, ~5M calls/mo (1M free)")
    if tier_lower in ("basic_v2","basicv2"):
        f = (f"armRegionName eq '{region}' and serviceName eq 'API Management' and "
             f"skuName eq 'Basic v2' and meterName eq 'Basic v2 Secondary Unit'")
        price  = client.lowest_consumption_price(f)
        monthly = round(price * HOURS_PER_MONTH * int(capacity), 4) if price else None
        return _result(res, monthly, f"Tier=Basic_v2, Units={capacity} (API data)")
    if tier_lower in ("standard_v2","standardv2"):
        f = (f"armRegionName eq '{region}' and serviceName eq 'API Management' and "
             f"skuName eq 'Standard v2' and meterName eq 'Standard v2 Secondary Unit'")
        price  = client.lowest_consumption_price(f)
        monthly = round(price * HOURS_PER_MONTH * int(capacity), 4) if price else None
        return _result(res, monthly, f"Tier=Standard_v2, Units={capacity} (API data)")
    rate    = classic_rates.get(sku_name, classic_rates["Developer"])
    monthly = round(rate * HOURS_PER_MONTH * int(capacity), 2)
    return _result(res, monthly, f"Tier={sku_name}, Units={capacity} (hardcoded — not in Retail Prices API)")


def price_logic_app(res: dict, client: PricesClient, region: str) -> dict:
    sku  = res.get("sku", {}).get("name", "")
    if sku.upper().startswith("WS"):
        vcpu_map = {"WS1":1,"WS2":2,"WS3":4}
        vcpus = vcpu_map.get(sku.upper(), 1)
        f = (f"armRegionName eq '{region}' and serviceName eq 'Logic Apps' and "
             f"skuName eq 'Standard' and meterName eq 'Standard vCPU Duration'")
        price   = client.lowest_consumption_price(f)
        monthly = round(price * HOURS_PER_MONTH * vcpus, 4) if price else None
        return _result(res, monthly, f"Tier=Standard({sku}), {vcpus} vCPU")
    f = (f"armRegionName eq '{region}' and serviceName eq 'Logic Apps' and "
         f"skuName eq 'Consumption' and meterName eq 'Consumption Standard Connector Actions'")
    items  = client.get_items(f)
    price  = min(float(i["retailPrice"]) for i in items if float(i["retailPrice"]) > 0) if items else None
    monthly = round(price * 100_000, 4) if price else None
    return _result(res, monthly, "Tier=Consumption, ~100K standard connector actions/mo")


def price_signalr(res: dict, client: PricesClient, region: str) -> dict:
    sku      = res.get("sku", {})
    tier     = sku.get("name", "Standard")
    capacity = sku.get("capacity", 1)
    tier     = re.sub(r"[_-][A-Z0-9]+$", "", tier)
    if tier.lower() == "free":
        return _result(res, 0.0, "Tier=Free (1 unit, 20 connections, 20K messages/day)")
    meter = f"{tier} Unit"
    f = (f"armRegionName eq '{region}' and serviceName eq 'SignalR' and "
         f"skuName eq '{tier}' and meterName eq '{meter}'")
    price   = client.lowest_consumption_price(f)
    monthly = round(price * 30 * int(capacity), 4) if price else None
    return _result(res, monthly, f"Tier={tier}, Units={capacity} (~30 days)")


def price_batch_account(res: dict, client: PricesClient, region: str) -> dict:
    return _result(res, 0.0, "Batch account is free — compute pool VMs billed at standard VM rates")


def price_log_analytics_workspace(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.OperationalInsights/workspaces — Log Analytics Workspace.
    The workspace object itself is FREE to create.
    Cost is entirely data-driven: ~$2.30/GB ingested above the 5GB/day free tier.
    Since ingestion volume is unknown at template time, this returns $0 with a warning note.
    At 10GB/day ingested: ~$345/month. At 1GB/day: free.
    """
    return _result(res, 0.0,
        "Workspace is free — data ingestion ~$2.30/GB above 5GB/day free tier (estimate separately)")


def price_app_configuration(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Standard")
    if sku_name.lower() == "free":
        return _result(res, 0.0, "Tier=Free (10 requests/sec, 1K keys, 1 replica)")
    meter = f"{sku_name} Instance"
    f = (f"armRegionName eq '{region}' and contains(productName, 'App Configuration') and "
         f"skuName eq '{sku_name}' and meterName eq '{meter}'")
    price   = client.lowest_consumption_price(f)
    monthly = round(price * 30, 4) if price else None
    return _result(res, monthly, f"Tier={sku_name} (~30 days)")


def price_cognitive_services(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.CognitiveServices/accounts — Azure AI / Cognitive Services.
    Pricing is entirely usage-based (per API call, per image, per character, per token).
    A fixed $0 is returned; the note explains the usage-based model.
    kind field (e.g. TextAnalytics, ComputerVision, OpenAI, FormRecognizer) is captured for context.
    """
    kind     = res.get("kind", res.get("properties", {}).get("kind", "CognitiveServices"))
    sku_name = res.get("sku", {}).get("name", "S0")
    return _result(res, 0.0,
        f"Kind={kind}, SKU={sku_name} — usage-based pricing (per API call/token/image — estimate separately)")


def price_search_service(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Search/searchServices — Azure AI Search (formerly Cognitive Search).
    Pricing is per Search Unit (SU) × hours.

    Azure Retail Prices API naming (discovered by inspection):
      TF sku_name   → API skuName          → API meterName
      basic         → 'Basic'              → 'Basic Unit'
      standard      → 'Standard S1'        → 'Standard S1 Unit'
      standard2     → 'Standard S2'        → 'Standard S2 Unit'
      standard3     → 'Standard S3'        → 'Standard S3 Unit'
      storage_opt_l1→ 'Storage Optimized L1'→ 'Storage Optimized L1 Unit'
      storage_opt_l2→ 'Storage Optimized L2'→ 'Storage Optimized L2 Unit'

    Note: 'CC' suffix variants = cross-cloud (Gov/China) — exclude those.
    """
    sku_name   = res.get("sku", {}).get("name", "standard").lower()
    replicas   = res.get("properties", {}).get("replicaCount", 1)
    partitions = res.get("properties", {}).get("partitionCount", 1)
    search_units = max(1, replicas * partitions)

    if sku_name == "free":
        return _result(res, 0.0, "Tier=Free (1 SU, 3 indexes, 50MB storage)")

    # Map TF sku_name → exact API skuName (as returned by Azure Retail Prices API)
    sku_api_map = {
        "basic":                "Basic",
        "standard":             "Standard S1",
        "standard2":            "Standard S2",
        "standard3":            "Standard S3",
        "storage_optimized_l1": "Storage Optimized L1",
        "storage_optimized_l2": "Storage Optimized L2",
    }
    api_sku  = sku_api_map.get(sku_name, "Standard S1")
    # Meter name pattern: '{api_sku} Unit'  (e.g. 'Standard S2 Unit', 'Basic Unit')
    meter    = f"{api_sku} Unit"
    f = (f"armRegionName eq '{region}' and serviceName eq 'Azure Cognitive Search' and "
         f"skuName eq '{api_sku}' and meterName eq '{meter}'")
    price = client.lowest_consumption_price(f)
    if price:
        monthly = round(price * HOURS_PER_MONTH * search_units, 4)
        return _result(res, monthly,
            f"Tier={sku_name}, SUs={search_units} (replicas={replicas}×partitions={partitions})")

    # API fallback — rates validated against the Azure Retail Prices API output
    fallback = {
        "Basic":                0.101,
        "Standard S1":          0.336,
        "Standard S2":          1.344,
        "Standard S3":          2.688,
        "Storage Optimized L1": 3.839,
        "Storage Optimized L2": 7.677,
    }
    price = fallback.get(api_sku, 0.336)
    monthly = round(price * HOURS_PER_MONTH * search_units, 2)
    return _result(res, monthly, f"Tier={sku_name}, SUs={search_units} (hardcoded fallback)")


def price_stream_analytics(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.StreamAnalytics/streamingjobs — Azure Stream Analytics.
    Priced per Streaming Unit (SU) per hour. Default 3 SUs.
    Standard SU: ~$0.031/SU/hr. Query API first; hardcoded fallback.
    """
    streaming_units = res.get("properties", {}).get("sku", {}).get("capacity", 3)
    f = (f"armRegionName eq '{region}' and serviceName eq 'Stream Analytics' and "
         f"meterName eq 'Standard Streaming Units'")
    price = client.lowest_consumption_price(f)
    if not price:
        price = 0.031  # $0.031/SU/hr hardcoded
        monthly = round(price * HOURS_PER_MONTH * int(streaming_units), 2)
        return _result(res, monthly, f"SUs={streaming_units} (hardcoded $0.031/SU/hr)")
    monthly = round(price * HOURS_PER_MONTH * int(streaming_units), 4)
    return _result(res, monthly, f"SUs={streaming_units}")
