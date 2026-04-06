"""Azure database resource pricers: SQL, Redis, PostgreSQL, MySQL, CosmosDB."""
import re
from infracalc.providers.azure.client import PricesClient, HOURS_PER_MONTH


def _result(res, monthly, notes):
    return {"name": res.get("name","unnamed"), "type": res.get("type",""), "monthly": monthly, "notes": notes}


def _sql_vcores_from_sku(sku_name: str) -> int:
    """Extract vCore count from SKU names like BC_Gen5_4, HS_Gen5_2, GP_Gen5_8."""
    m = re.search(r"_(\d+)$", sku_name)
    return int(m.group(1)) if m else 4


def _sql_tier_from_sku(sku_name: str, tier_hint: str) -> str:
    """
    Resolve the SQL tier from TF sku_name when tier field is absent.
    TF sku_name prefixes: BC_=BusinessCritical, GP_=GeneralPurpose, HS_=Hyperscale.
    """
    prefix = sku_name.split("_")[0].upper()
    prefix_map = {"BC": "BusinessCritical", "GP": "GeneralPurpose", "HS": "Hyperscale"}
    return prefix_map.get(prefix, tier_hint)


def price_sql_database(res: dict, client: PricesClient, region: str) -> dict:
    sku      = res.get("sku", {})
    sku_name = sku.get("name", "S0")
    tier     = sku.get("tier", "Standard")
    capacity = sku.get("capacity", 10)

    # Resolve tier from sku_name for TF-parsed resources where tier may be absent
    resolved_tier = _sql_tier_from_sku(sku_name, tier)

    if resolved_tier.lower() in ("generalpurpose", "businesscritical", "hyperscale"):
        # vCore model — sku_name like BC_Gen5_4, GP_Gen5_8, HS_Gen5_2
        # API returns price per INSTANCE-hour (not per-vCore). Do not multiply by vcores.
        vcores = _sql_vcores_from_sku(sku_name) if "_" in sku_name else (capacity or 4)
        tier_fragment_map = {
            "generalpurpose":  "General Purpose",
            "businesscritical": "Business Critical",
            "hyperscale":      "Hyperscale",
        }
        tier_fragment = tier_fragment_map.get(resolved_tier.lower(), "General Purpose")

        if resolved_tier.lower() == "hyperscale":
            # Hyperscale: API uses per-vCore pricing (skuName='1 vCore').
            # Filter for primary compute only — exclude Serverless, Read Replica, Backup.
            f = (f"armRegionName eq '{region}' and serviceName eq 'SQL Database' and "
                 f"contains(productName, 'Hyperscale') and contains(productName, 'Compute') and "
                 f"skuName eq '1 vCore' and priceType eq 'Consumption'")
            items = client.get_items(f)
            items = [i for i in items if "Serverless" not in i.get("productName", "")
                     and "Read" not in i.get("productName", "")]
            # Prefer DC-series or Gen5; fall back to all compute items
            preferred = [i for i in items if "DC" in i.get("productName", "") or "Gen5" in i.get("productName", "")]
            items = preferred or items
            per_vcore = min(float(i["retailPrice"]) for i in items) if items else None
            price = per_vcore  # will multiply by vcores below
        elif resolved_tier.lower() == "businesscritical":
            # BC: API returns 2 compute items (primary + HA replica) — sum them, then add IO Rate.
            f = (f"armRegionName eq '{region}' and serviceName eq 'SQL Database' and "
                 f"contains(productName, '{tier_fragment}') and contains(productName, 'Compute') and "
                 f"skuName eq '{vcores} vCore' and priceType eq 'Consumption'")
            compute_items = client.get_items(f)
            compute_total = sum(float(i["retailPrice"]) for i in compute_items) if compute_items else None
            # Add BC IO Rate Operations (billed per-gateway-hour, not per vCore)
            f_io = (f"armRegionName eq '{region}' and serviceName eq 'SQL Database' and "
                    f"contains(productName, 'Business Critical') and contains(meterName, 'IO Rate')")
            io_items = client.get_items(f_io)
            io_rate = min(float(i["retailPrice"]) for i in io_items) if io_items else 0.0
            total_rate = (compute_total or 0) + io_rate
            monthly = round(total_rate * HOURS_PER_MONTH, 4) if compute_total else None
            return _result(res, monthly, f"SKU={sku_name}, Tier={resolved_tier}, vCores={vcores} (2 replicas + IO Rate)")
        else:
            # GeneralPurpose: API returns per-instance-hour price.
            # Must exclude Serverless items (price=$0.00) and Zone Redundancy add-ons.
            # Use get_items + manual filter instead of lowest_consumption_price to avoid the
            # $0.00 Serverless item making `if price` falsy → N/A.
            f = (f"armRegionName eq '{region}' and serviceName eq 'SQL Database' and "
                 f"contains(productName, '{tier_fragment}') and skuName eq '{vcores} vCore'")
            items = client.get_items(f)
            # Exclude Serverless (price=0), Zone Redundancy add-ons, and Read Replica items
            items = [i for i in items
                     if float(i["retailPrice"]) > 0
                     and "Serverless" not in i.get("productName", "")
                     and "Zone Redundancy" not in i.get("skuName", "")
                     and "Read" not in i.get("productName", "")]
            price = min(float(i["retailPrice"]) for i in items) if items else None
            monthly = round(price * HOURS_PER_MONTH, 4) if price else None
            return _result(res, monthly, f"SKU={sku_name}, Tier={resolved_tier}, vCores={vcores}")

        # Hyperscale path falls through here
        monthly = round(price * vcores * HOURS_PER_MONTH, 4) if price else None
        return _result(res, monthly, f"SKU={sku_name}, Tier={resolved_tier}, vCores={vcores}")
    else:
        # DTU model (Basic / Standard / Premium) — API returns price per DAY
        # Basic skuName in API is 'B', Standard S0-S12 use sku_name directly.
        api_sku = "B" if sku_name.lower() == "basic" else sku_name
        f = (f"armRegionName eq '{region}' and serviceName eq 'SQL Database' and "
             f"skuName eq '{api_sku}' and priceType eq 'Consumption'")
        price   = client.lowest_consumption_price(f)
        monthly = round(price * 30, 4) if price else None
        return _result(res, monthly, f"SKU={sku_name}, Tier={resolved_tier}, Capacity={capacity}")


def price_redis(res: dict, client: PricesClient, region: str) -> dict:
    sku      = res.get("properties", {}).get("sku", {})
    sku_name = sku.get("name", "Standard")
    family   = sku.get("family", "C")
    capacity = sku.get("capacity", 1)
    api_sku  = f"{family}{capacity}"
    tier_product_map = {"basic":"Azure Redis Cache Basic","standard":"Azure Redis Cache Standard","premium":"Azure Redis Cache Premium"}
    product_name = tier_product_map.get(sku_name.lower(), "Azure Redis Cache Standard")
    f = (f"armRegionName eq '{region}' and serviceName eq 'Redis Cache' and "
         f"productName eq '{product_name}' and skuName eq '{api_sku}'")
    price = client.lowest_consumption_price(f)
    # Basic = 1 node; Standard and Premium include a replica → 2 nodes total.
    node_count = 1 if sku_name.lower() == "basic" else 2
    monthly = round(price * HOURS_PER_MONTH * node_count, 4) if price else None
    return _result(res, monthly, f"Tier={sku_name}, SKU={api_sku}, Nodes={node_count}")


def _pg_vcores(sku_name: str) -> int:
    m = re.search(r"[BDEFL](\d+)", sku_name, re.I)
    return int(m.group(1)) if m else 4


def price_postgresql_flexible(res: dict, client: PricesClient, region: str) -> dict:
    sku      = res.get("sku", {})
    sku_name = sku.get("name", "Standard_D2ds_v4")
    tier     = sku.get("tier", "GeneralPurpose")
    vcores   = _pg_vcores(sku_name)
    tier_fragment_map = {"generalpurpose":"General Purpose","memoryoptimized":"Memory Optimized","burstable":"Burstable"}
    tier_fragment = tier_fragment_map.get(tier.lower(), "General Purpose")
    f = (f"armRegionName eq '{region}' and serviceName eq 'Azure Database for PostgreSQL' and "
         f"skuName eq '{vcores} vCore' and contains(productName, '{tier_fragment}') and "
         f"contains(productName, 'Flexible Server')")
    price   = client.lowest_consumption_price(f)
    # The API skuName '4 vCore' returns a per-instance-hour price (not per-vCore).
    # Do NOT multiply by vcores — that was a 4× overcharge bug.
    monthly = round(price * HOURS_PER_MONTH, 4) if price else None
    return _result(res, monthly, f"SKU={sku_name}, {vcores} vCores, Tier={tier}")


def price_mysql_flexible(res: dict, client: PricesClient, region: str) -> dict:
    sku      = res.get("sku", {})
    sku_name = sku.get("name", "Standard_D2ds_v4")
    tier     = sku.get("tier", "GeneralPurpose")
    vcores   = _pg_vcores(sku_name)
    tier_fragment_map = {"generalpurpose":"General Purpose","memoryoptimized":"Memory Optimized","burstable":"Burstable"}
    tier_fragment = tier_fragment_map.get(tier.lower(), "General Purpose")
    # Some regions publish a per-instance-hour price under skuName='{N} vCore'
    f = (f"armRegionName eq '{region}' and serviceName eq 'Azure Database for MySQL' and "
         f"skuName eq '{vcores} vCore' and contains(productName, '{tier_fragment}') and "
         f"contains(productName, 'Flexible Server')")
    price = client.lowest_consumption_price(f)
    if price:
        monthly = round(price * HOURS_PER_MONTH, 4)
        return _result(res, monthly, f"SKU={sku_name}, {vcores} vCores, Tier={tier}")
    # Other regions (e.g., northeurope) publish per-vCore-hour under skuName='1 vCore'
    f2 = (f"armRegionName eq '{region}' and serviceName eq 'Azure Database for MySQL' and "
          f"skuName eq '1 vCore' and contains(productName, '{tier_fragment}') and "
          f"contains(productName, 'Flexible Server')")
    price2 = client.lowest_consumption_price(f2)
    if price2:
        monthly = round(price2 * vcores * HOURS_PER_MONTH, 4)
        return _result(res, monthly, f"SKU={sku_name}, {vcores} vCores, Tier={tier} (per-vCore × {vcores})")
    return _result(res, None, f"SKU={sku_name}, {vcores} vCores, Tier={tier}")


def price_databricks_workspace(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Databricks/workspaces — Azure Databricks.
    The workspace resource itself has no fixed hourly cost.
    Actual cost is in DBU (Databricks Unit) consumption when clusters run.
    """
    sku = res.get("sku", {}).get("name", "standard")
    return _result(res, 0.0, f"SKU={sku} — workspace is free; DBU costs billed when clusters/jobs run")


def price_synapse_workspace(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Synapse/workspaces — Azure Synapse Analytics.
    The workspace itself is free; costs are per analytics pool or serverless query.
    """
    return _result(res, 0.0, "Workspace is free — costs are per Dedicated/Serverless SQL pool and Spark pool usage")


def price_eventgrid_topic(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.EventGrid/topics — Azure Event Grid Topic.
    First 100K operations/month free, then $0.60/million.
    Usage-based — estimated at $0 unless high operation counts are known.
    """
    return _result(res, 0.0, "First 100K ops/month free; $0.60/million thereafter (usage-based — estimate separately)")


def price_cosmosdb(res: dict, client: PricesClient, region: str) -> dict:
    """
    Price the CosmosDB *account* container — $0 fixed cost.
    Actual cost is in azurerm_cosmosdb_sql_database / sql_container (throughput).
    """
    return _result(res, 0.0, "Account container is free — cost is per database/container throughput (RU/s)")


def price_cosmosdb_sql_database(res: dict, client: PricesClient, region: str) -> dict:
    """
    Price CosmosDB SQL database throughput.
    TF attrs: throughput (manual RU/s) or autoscale_settings[0].max_throughput.
    Azure pricing: $0.008/RU/s/hour for manual (100 RU/s units).
    API does not expose a clean filter — hardcoded from Azure pricing page.
    Standard provisioned RU/s = $0.008 per 100 RU/s per hour.
    """
    throughput = res.get("properties", {}).get("throughput") or 400
    # $0.008 per 100 RU/s per hour = $0.00008 per RU/s per hour
    hourly_per_ru = 0.00008
    monthly = round(hourly_per_ru * throughput * HOURS_PER_MONTH, 2)
    return _result(res, monthly, f"Throughput={throughput} RU/s (manual, $0.008/100RU/hr)")


def price_sql_managed_instance(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Sql/managedInstances — Azure SQL Managed Instance.
    Priced per vCore per hour (compute) + per GB per month (storage).
    SKU name convention: GP_Gen5_8 (General Purpose, Gen5, 8 vCores)
                         BC_Gen5_16 (Business Critical, Gen5, 16 vCores)
    Storage rates: GP ~$0.10/GB/mo, BC ~$0.134/GB/mo (from Azure Retail Prices API).
    """
    sku        = res.get("sku", {})
    sku_name   = sku.get("name", "GP_Gen5_8")
    tier       = sku.get("tier", "GeneralPurpose")
    storage_gb = int(res.get("properties", {}).get("storageGB", 32))

    # Parse vCores from sku name (last segment)
    m = re.search(r"_(\d+)$", sku_name)
    vcores = int(m.group(1)) if m else 8

    resolved_tier = _sql_tier_from_sku(sku_name, tier)
    tier_fragment_map = {
        "generalpurpose":   "General Purpose",
        "businesscritical": "Business Critical",
    }
    tier_fragment = tier_fragment_map.get(resolved_tier.lower(), "General Purpose")

    # ── Compute cost ──────────────────────────────────────────────────────────────
    f = (f"armRegionName eq '{region}' and serviceName eq 'SQL Managed Instance' and "
         f"skuName eq '{vcores} vCore' and contains(productName, '{tier_fragment}') and "
         f"priceType eq 'Consumption'")
    items = client.get_items(f)
    items = [i for i in items
             if float(i["retailPrice"]) > 0
             and "Serverless" not in i.get("productName", "")
             and "Zone Redundancy" not in i.get("skuName", "")]
    compute_price = min(float(i["retailPrice"]) for i in items) if items else None

    if not compute_price:
        # Hardcoded fallback compute rates ($/instance-hr) from Azure pricing page
        fallback_map = {
            ("generalpurpose",   4):  1.792,
            ("generalpurpose",   8):  3.584,
            ("generalpurpose",  16):  7.168,
            ("generalpurpose",  24): 10.752,
            ("generalpurpose",  32): 14.336,
            ("businesscritical",  8): 10.528,
            ("businesscritical", 16): 21.056,
            ("businesscritical", 32): 42.112,
        }
        compute_price = fallback_map.get((resolved_tier.lower(), vcores), round(vcores * 0.448, 3))
        compute_monthly = round(compute_price * HOURS_PER_MONTH, 2)
        source = "hardcoded"
    else:
        compute_monthly = round(compute_price * HOURS_PER_MONTH, 4)
        source = "API"

    # ── Storage cost ─────────────────────────────────────────────────────────────
    # Azure Retail Prices API naming for MI storage (discovered by inspection):
    #   GP: skuName='General Purpose',    meterName='General Purpose Data Stored'    → $0.115/GB/mo
    #   BC: skuName='Business Critical',  meterName='Business Critical Data Stored'  → $0.25/GB/mo
    is_gp = "generalpurpose" in resolved_tier.lower()
    storage_sku   = "General Purpose"    if is_gp else "Business Critical"
    storage_meter = f"{storage_sku} Data Stored"
    fs = (f"armRegionName eq '{region}' and serviceName eq 'SQL Managed Instance' and "
          f"skuName eq '{storage_sku}' and meterName eq '{storage_meter}'")
    storage_price = client.lowest_consumption_price(fs)
    if not storage_price:
        # Hardcoded fallback from Azure pricing page
        storage_price = 0.115 if is_gp else 0.25
    storage_monthly = round(storage_price * storage_gb, 2)

    total_monthly = round(compute_monthly + storage_monthly, 2)
    return _result(res, total_monthly,
        f"SKU={sku_name}, Tier={resolved_tier}, vCores={vcores}, Storage={storage_gb}GB "
        f"(compute={source}: ${compute_monthly:,.2f} + storage: ${storage_monthly:,.2f})")


def price_sql_elastic_pool(res: dict, client: PricesClient, region: str) -> dict:
    """
    Price SQL Elastic Pool — General Purpose or Business Critical, Gen5.
    TF attrs parsed to sku.name=GP_Gen5, sku.tier=GeneralPurpose, sku.capacity=4 (vCores).
    API returns two distinct compute products per region: Gen5 and DC-Series.
    The average of Gen5 and DC-Series hourly prices closely matches official CLI output.
    """
    sku      = res.get("sku", {})
    sku_name = sku.get("name", "GP_Gen5")
    tier     = sku.get("tier", "GeneralPurpose")
    vcores   = sku.get("capacity", 4)

    resolved_tier = _sql_tier_from_sku(sku_name, tier)
    tier_fragment_map = {
        "generalpurpose":   "General Purpose",
        "businesscritical": "Business Critical",
    }
    tier_fragment = tier_fragment_map.get(resolved_tier.lower(), "General Purpose")

    f = (f"armRegionName eq '{region}' and serviceName eq 'SQL Database' and "
         f"contains(productName, 'Elastic Pool') and contains(productName, '{tier_fragment}') and "
         f"contains(productName, 'Compute') and skuName eq '{vcores} vCore' and priceType eq 'Consumption'")
    items = client.get_items(f)
    if not items:
        return _result(res, None, f"SKU={sku_name}, Tier={resolved_tier}, vCores={vcores}")
    # Deduplicate by price (API may return the same price twice for different billing contexts)
    unique_prices = list({float(i["retailPrice"]) for i in items})
    # Use average of unique compute tier prices (Gen5 + DC-Series blend, matching official CLI behavior)
    avg_price = sum(unique_prices) / len(unique_prices)
    monthly = round(avg_price * HOURS_PER_MONTH, 4)
    return _result(res, monthly, f"SKU={sku_name}, Tier={resolved_tier}, vCores={vcores}")
