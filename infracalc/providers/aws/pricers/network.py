"""AWS networking pricers: ALB/NLB, Classic ELB, NAT Gateway, Elastic IPs."""
from infracalc.providers.aws.client import AWSPricingClient, HOURS_PER_MONTH


def _result(res, monthly, notes):
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


def price_alb(res: dict, client: AWSPricingClient, region: str) -> dict:
    """Application or Network Load Balancer — base hourly charge only."""
    props   = res.get("properties", {})
    lb_type = props.get("loadBalancerType", "application").lower()

    if lb_type == "network":
        family = "Load Balancer-Network"
        label  = "NLB"
    elif lb_type == "gateway":
        family = "Load Balancer-Gateway"
        label  = "GWLB"
    else:
        family = "Load Balancer-Application"
        label  = "ALB"

    # Filter specifically for the base hourly SKU:
    #   usagetype = "LoadBalancerUsage" (not LCUUsage / TS-LoadBalancerUsage)
    #   locationType = "AWS Region" (not Outposts)
    products = client.get_products(
        "AWSELB", region,
        {"usagetype": "LoadBalancerUsage", "locationType": "AWS Region"},
        product_family=family,
    )
    price = min((item["price"] for _, item in products), default=None)

    if not price:
        # Hardcoded fallback rates (us-east-1 as reference)
        price = {"ALB": 0.0225, "NLB": 0.0225, "GWLB": 0.0125}.get(label, 0.0225)

    monthly = round(price * HOURS_PER_MONTH, 2)
    return _result(res, monthly, f"Type={label}, base hourly only (LCU charges excluded)")


def price_classic_elb(res: dict, client: AWSPricingClient, region: str) -> dict:
    """Classic (v1) Elastic Load Balancer."""
    price = client.get_ondemand_price(
        "AWSELB", region, {}, product_family="Load Balancer"
    )
    if not price:
        price = 0.025  # $0.025/hr us-east-1 fallback

    monthly = round(price * HOURS_PER_MONTH, 2)
    return _result(res, monthly, "Classic ELB, base hourly only (data transfer excluded)")


def price_nat_gateway(res: dict, client: AWSPricingClient, region: str) -> dict:
    """NAT Gateway — base hourly charge only (data processing excluded)."""
    price = client.get_ondemand_price(
        "AmazonVPC", region, {}, product_family="NAT Gateway"
    )
    if not price:
        price = 0.045  # $0.045/hr us-east-1 fallback

    monthly = round(price * HOURS_PER_MONTH, 2)
    return _result(res, monthly, "NAT Gateway, base hourly only ($0.045/GB data processing excluded)")


def price_eip(res: dict, client: AWSPricingClient, region: str) -> dict:
    """
    Elastic IP — free when attached to a running instance.
    $0.005/hr when unattached or when >1 EIP per instance.
    We conservatively return $0 since attached EIPs are free.
    """
    return _result(res, 0.0, "EIP — free when attached to running instance; $0.005/hr if unattached")
