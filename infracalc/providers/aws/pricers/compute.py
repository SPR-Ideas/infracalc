"""AWS compute pricers: EC2 instances, EBS volumes, Auto Scaling Groups."""
from infracalc.providers.aws.client import AWSPricingClient, HOURS_PER_MONTH


def _result(res: dict, monthly, notes: str) -> dict:
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


# EBS volume type → (AWS service, productFamily, volumeApiName)
_EBS_TYPE_MAP = {
    "gp2":      ("AmazonEC2", "Storage", "gp2"),
    "gp3":      ("AmazonEC2", "Storage", "gp3"),
    "io1":      ("AmazonEC2", "Storage", "io1"),
    "io2":      ("AmazonEC2", "Storage", "io2"),
    "st1":      ("AmazonEC2", "Storage", "st1"),
    "sc1":      ("AmazonEC2", "Storage", "sc1"),
    "standard": ("AmazonEC2", "Storage", "standard"),
}


def price_ec2_instance(res: dict, client: AWSPricingClient, region: str) -> dict:
    props         = res.get("properties", {})
    instance_type = props.get("instanceType", "t3.micro")
    os_type       = props.get("operatingSystem", "Linux")

    price = client.get_ondemand_price(
        "AmazonEC2", region,
        {
            "instanceType":    instance_type,
            "operatingSystem": os_type,
            "tenancy":         "Shared",
            "preInstalledSw":  "NA",
            "capacitystatus":  "Used",
        },
        product_family="Compute Instance",
    )

    if not price:
        # Fallback: try without preInstalledSw/capacitystatus (some regions omit these)
        price = client.get_ondemand_price(
            "AmazonEC2", region,
            {"instanceType": instance_type, "operatingSystem": os_type, "tenancy": "Shared"},
            product_family="Compute Instance",
        )

    monthly = round(price * HOURS_PER_MONTH, 2) if price else None
    return _result(res, monthly, f"InstanceType={instance_type}, OS={os_type}, OnDemand")


def price_ebs_volume(res: dict, client: AWSPricingClient, region: str) -> dict:
    props       = res.get("properties", {})
    volume_type = props.get("volumeType", "gp2")
    size_gb     = int(props.get("sizeGB", 8))

    price = client.get_ondemand_price(
        "AmazonEC2", region,
        {"volumeApiName": volume_type},
        product_family="Storage",
    )

    monthly = round(price * size_gb, 2) if price else None
    return _result(res, monthly, f"Type={volume_type}, Size={size_gb}GB")


def price_autoscaling_group(res: dict, client: AWSPricingClient, region: str) -> dict:
    props         = res.get("properties", {})
    instance_type = props.get("instanceType", "t3.micro")
    desired       = int(props.get("desiredCapacity", 1))
    os_type       = props.get("operatingSystem", "Linux")

    price = client.get_ondemand_price(
        "AmazonEC2", region,
        {
            "instanceType":    instance_type,
            "operatingSystem": os_type,
            "tenancy":         "Shared",
            "preInstalledSw":  "NA",
            "capacitystatus":  "Used",
        },
        product_family="Compute Instance",
    )

    monthly = round(price * HOURS_PER_MONTH * desired, 2) if price else None
    return _result(res, monthly, f"InstanceType={instance_type}, DesiredCapacity={desired}, OS={os_type}")
