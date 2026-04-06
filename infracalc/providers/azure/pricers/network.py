"""Azure network resource pricers: LB, PIP, App Gateway, Firewall, CDN."""
from infracalc.providers.azure.client import PricesClient, HOURS_PER_MONTH


def _result(res, monthly, notes):
    return {"name": res.get("name","unnamed"), "type": res.get("type",""), "monthly": monthly, "notes": notes}


def price_load_balancer(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Standard")
    if sku_name.lower() == "basic":
        return _result(res, 0.0, "SKU=Basic (Free)")
    monthly = round(0.025 * HOURS_PER_MONTH, 2)
    return _result(res, monthly, "SKU=Standard (hardcoded — not in Retail Prices API, base rate only)")


def price_public_ip(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Standard")
    alloc    = res.get("properties", {}).get("publicIPAllocationMethod", "Static")
    # Use the per-IP meter from 'IP Addresses' product (not 'Public IP Prefix')
    # Standard: 'Standard IPv4 Static Public IP' ($0.005/hr)
    # Basic static: 'Basic IPv4 Static Public IP' ($0.0036/hr)
    meter    = "Standard IPv4 Static Public IP" if sku_name.lower() == "standard" else "Basic IPv4 Static Public IP"
    f = f"armRegionName eq '{region}' and serviceName eq 'Virtual Network' and meterName eq '{meter}'"
    price   = client.lowest_consumption_price(f)
    monthly = round(price * HOURS_PER_MONTH, 4) if price else None
    return _result(res, monthly, f"SKU={sku_name}, Allocation={alloc}")


def price_app_gateway(res: dict, client: PricesClient, region: str) -> dict:
    sku  = res.get("properties", {}).get("sku", {})
    tier = sku.get("tier", "WAF_v2")
    cap  = sku.get("capacity", 1)
    product_map = {
        "WAF_v2":"Application Gateway WAF v2","Standard_v2":"Application Gateway Standard v2",
        "WAF_v1":"WAF Application Gateway","Standard_v1":"Application Gateway","Basic":"Application Gateway Basic v2",
    }
    product_name = product_map.get(tier, "Application Gateway WAF v2")
    f = (f"armRegionName eq '{region}' and serviceName eq 'Application Gateway' and "
         f"productName eq '{product_name}' and meterName eq 'Standard Fixed Cost'")
    items   = client.get_items(f)
    items   = [i for i in items if "Discounted" not in i.get("productName","")]
    price   = min(float(i["retailPrice"]) for i in items) if items else None
    # 'Standard Fixed Cost' is per-gateway-hour (NOT per capacity unit) — do NOT multiply by cap.
    # Capacity unit charges require a separate meter query (not modeled here).
    monthly = round(price * HOURS_PER_MONTH, 4) if price else None
    return _result(res, monthly, f"Tier={tier}, Capacity={cap} (fixed cost only — capacity unit charges not included)")


def price_firewall(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/azureFirewalls — Azure Firewall.
    The Azure Retail Prices API does not expose the VNet deployment meter reliably.
    Hardcoded from Azure Firewall pricing page (per-instance-hour, as of 2024):
      Standard: $1.25/hr  = ~$912.50/mo
      Premium:  $2.497/hr = ~$1,822.81/mo
      Basic:    $0.313/hr = ~$228.49/mo
    Data processing (~$0.016/GB) is not included.
    """
    tier = res.get("properties", {}).get("sku", {}).get("tier", "Standard")
    rate_map = {"Standard": 1.25, "Premium": 1.748, "Basic": 0.313}
    rate = rate_map.get(tier, 1.25)
    monthly = round(rate * HOURS_PER_MONTH, 2)
    return _result(res, monthly, f"Tier={tier} (hardcoded — data processing ~$0.016/GB not included)")


def price_bastion(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/bastionHosts — Azure Bastion.
    Not reliably available in Azure Retail Prices API.
    Hardcoded from Azure Bastion pricing page (as of 2024):
      Basic:    $0.19/hr = ~$138.70/mo
      Standard: $0.19/hr = ~$138.70/mo base (scale unit hours billed additionally)
    """
    sku = res.get("properties", {}).get("sku", {}).get("name", "Standard")
    rate_map = {"Basic": 0.19, "Standard": 0.19}
    rate = rate_map.get(sku, 0.19)
    monthly = round(rate * HOURS_PER_MONTH, 2)
    return _result(res, monthly, f"SKU={sku} (hardcoded — scale unit hours billed additionally for Standard)")


def price_vpn_gateway(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/virtualNetworkGateways — Azure VPN Gateway.
    The Azure Retail Prices API returns multiple meters for VPN Gateway (gateway hours,
    S2S tunnel hours, P2S connections) all sharing the same skuName. Querying without
    a meterName filter returns the cheapest meter (S2S tunnel at $0.01/hr), not the
    gateway hourly cost. Use hardcoded rates from the Azure VPN Gateway pricing page.
    S2S tunnel ($0.10/hr × N tunnels) and P2S connections are not modeled here.
    """
    sku = res.get("properties", {}).get("sku", {}).get("name", "VpnGw1")
    # Hardcoded gateway hourly rates ($/hr) from Azure pricing page
    rate_map = {
        "VpnGw1": 0.19, "VpnGw2": 0.49, "VpnGw3": 1.25,
        "VpnGw1AZ": 0.28, "VpnGw2AZ": 0.61, "VpnGw3AZ": 1.56,
        "Basic": 0.04,
    }
    rate = rate_map.get(sku, 0.19)
    monthly = round(rate * HOURS_PER_MONTH, 2)
    return _result(res, monthly, f"SKU={sku} (hardcoded — S2S tunnel $0.10/hr per tunnel not included)")


def price_nat_gateway(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/natGateways — Azure NAT Gateway.
    Standard: $0.045/hr per gateway + $0.045/GB data processed.
    Data processing not modeled here (requires usage assumptions).
    """
    f = (f"armRegionName eq '{region}' and serviceName eq 'NAT Gateway' and "
         f"meterName eq 'Gateway' and priceType eq 'Consumption'")
    price = client.lowest_consumption_price(f)
    if price:
        monthly = round(price * HOURS_PER_MONTH, 4)
        return _result(res, monthly, "Standard NAT Gateway (API — data processing $0.045/GB not included)")
    monthly = round(0.045 * HOURS_PER_MONTH, 2)
    return _result(res, monthly, "Standard NAT Gateway (hardcoded $0.045/hr — data processing not included)")


def price_ddos_protection_plan(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/ddosProtectionPlans — Azure DDoS Network Protection.
    Flat fee: $2,944/mo per plan (covers up to 100 public IPs).
    Not in Azure Retail Prices API — hardcoded from Azure DDoS pricing page.
    """
    monthly = 2944.00
    return _result(res, monthly, "DDoS Network Protection Plan (hardcoded — $2,944/mo per plan, up to 100 public IPs)")


def price_private_endpoint(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/privateEndpoints — Azure Private Endpoint.
    Charge: $0.01/hr per endpoint = $7.30/month base.
    Additional: $0.01/GB data processed (inbound + outbound separately).
    Not reliably in Retail Prices API — hardcoded from Azure Private Link pricing page.
    Data transfer not modeled (requires usage assumptions).
    """
    monthly = round(0.01 * HOURS_PER_MONTH, 2)   # $7.30/mo base
    return _result(res, monthly, "Hardcoded $0.01/hr — data transfer ($0.01/GB) not included")


def price_private_dns_zone(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/privateDnsZones — Azure Private DNS Zone.
    Charge: $0.50/zone/month (first 25 zones), $0.10/zone thereafter.
    Plus: $0.40/million DNS queries (first 1 billion/month free).
    DNS query volume not modeled (requires usage assumptions).
    Source: Azure DNS pricing page.
    """
    monthly = 0.50   # flat $0.50/zone/month (first 25 zones)
    return _result(res, monthly, "Hardcoded $0.50/zone/mo — DNS query charges ($0.40/million) not included")


def price_traffic_manager(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.Network/trafficManagerProfiles — Azure Traffic Manager.
    Pricing is usage-based: $0.36/million DNS queries + $0.018/endpoint/month (first 10 free).
    No fixed instance cost. Returns a nominal estimate based on a typical small profile.
    Hardcoded from Azure Traffic Manager pricing page (not in Retail Prices API).
    Assumption: 10M DNS queries/month + up to 5 additional endpoints.
    """
    routing = res.get("properties", {}).get("trafficRoutingMethod", "Performance")
    # Nominal estimate: 10M queries @ $0.36/million = $3.60 + endpoints at $0.018 each
    # First 1M queries free, first 10 endpoints free. Keep it simple: use $0 for small profiles.
    return _result(res, 0.0,
        f"RoutingMethod={routing} — usage-based ($0.36/million DNS queries + $0.018/extra endpoint/mo)")


def price_cdn(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Standard_Microsoft")
    product_map = {
        "Standard_Microsoft":"Azure CDN from Microsoft","Standard_Verizon":"Azure CDN from Verizon",
        "Premium_Verizon":"Azure CDN from Verizon","Standard_Akamai":"Azure CDN from Akamai",
    }
    product_name = product_map.get(sku_name, "Azure CDN from Microsoft")
    f = (f"productName eq '{product_name}' and meterName eq 'Standard Data Transfer' and priceType eq 'Consumption'")
    items   = client.query(f)
    price   = min(float(i["retailPrice"]) for i in items) if items else None
    monthly = round(price * 1024, 4) if price else None
    return _result(res, monthly, f"SKU={sku_name}, ~1TB egress")
