"""AWS container pricers: EKS clusters, EKS node groups, ECR repositories."""
from infracalc.providers.aws.client import AWSPricingClient, HOURS_PER_MONTH
from infracalc.providers.aws.pricers.compute import price_ec2_instance


def _result(res, monthly, notes):
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


def price_eks_cluster(res: dict, client: AWSPricingClient, region: str) -> dict:
    """EKS control plane — flat $0.10/hr per cluster."""
    # The cluster-hours SKU has usagetype ending in "AmazonEKS-Hours:perCluster"
    # product_family="Compute" matches thousands of EKS Auto Mode per-instance SKUs,
    # so we filter by usagetype suffix to get only the control-plane SKU.
    products = client.get_products("AmazonEKS", region, {}, product_family="Compute")
    price = next(
        (item["price"] for _, item in products
         if item["attrs"].get("usagetype", "").endswith("AmazonEKS-Hours:perCluster")
         and "Outposts" not in item["attrs"].get("usagetype", "")),
        None,
    )
    if not price:
        price = 0.10  # $0.10/hr fallback

    monthly = round(price * HOURS_PER_MONTH, 2)
    return _result(res, monthly, f"EKS control plane, ${price:.4f}/hr (worker nodes billed separately)")


def price_eks_node_group(res: dict, client: AWSPricingClient, region: str) -> dict:
    """EKS managed node group — priced as EC2 instances."""
    props         = res.get("properties", {})
    instance_type = props.get("instanceType", "t3.medium")
    desired       = int(props.get("desiredSize", 1))
    os_type       = props.get("operatingSystem", "Linux")

    # Reuse EC2 pricer by constructing a fake resource dict
    fake_res = {
        "name":       res.get("name", "unnamed"),
        "type":       "AWS::EC2::Instance",
        "properties": {"instanceType": instance_type, "operatingSystem": os_type},
    }
    ec2_result = price_ec2_instance(fake_res, client, region)
    per_node   = ec2_result.get("monthly")
    monthly    = round(per_node * desired, 2) if per_node else None
    return _result(res, monthly, f"InstanceType={instance_type}, DesiredNodes={desired}, OS={os_type}")


def price_ecr_repository(res: dict, client: AWSPricingClient, region: str) -> dict:
    """
    ECR repository itself has no fixed monthly cost.
    Pricing is per GB stored ($0.10/GB/month) + data transfer.
    """
    return _result(
        res, 0.0,
        "ECR repository — $0.10/GB/month storage + data transfer (usage-based)"
    )
