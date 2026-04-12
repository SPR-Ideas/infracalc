"""AWS managed service pricers: MSK, DynamoDB, SQS, SNS, CloudFront, Kinesis."""
from infracalc.providers.aws.client import AWSPricingClient, HOURS_PER_MONTH


def _result(res, monthly, notes):
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


def price_msk_cluster(res: dict, client: AWSPricingClient, region: str) -> dict:
    """MSK (Managed Streaming for Kafka) — broker-hours + EBS storage per broker."""
    props       = res.get("properties", {})
    num_brokers = int(props.get("numberOfBrokerNodes", 3))
    bng         = props.get("brokerNodeGroupInfo", [{}])
    if isinstance(bng, list):
        bng = bng[0] if bng else {}
    instance_type  = bng.get("instanceType", "kafka.m5.large")
    ebs_volume_gb  = int(bng.get("ebsVolumeSize", 0))

    # MSK pricing encodes instance type in the usagetype field (e.g. "USE1-Kafka.m5.large")
    # rather than an instanceType attribute — match via usagetype suffix.
    # Strip the "kafka." prefix to get the suffix used in usagetype (e.g. "m5.large")
    it_suffix = instance_type.replace("kafka.", "").replace("express.", "Express.")
    products  = client.get_products(
        "AmazonMSK", region, {},
        product_family="Managed Streaming for Apache Kafka",
    )
    broker_price = next(
        (item["price"] for _, item in products
         if item["attrs"].get("usagetype", "").endswith(f"Kafka.{it_suffix}")
         or item["attrs"].get("usagetype", "").endswith(f"kafka.{it_suffix}")),
        None,
    )

    # Fallback rates per broker-hr (us-east-1, June 2024)
    if not broker_price:
        _fallback = {
            "kafka.t3.small":   0.0456, "kafka.m5.large":   0.2100,
            "kafka.m5.xlarge":  0.4200, "kafka.m5.2xlarge": 0.8400,
            "kafka.m5.4xlarge": 1.6800, "kafka.m5.8xlarge": 3.3600,
            "kafka.m7g.large":  0.2040,
        }
        broker_price = _fallback.get(instance_type, 0.2100)

    # EBS gp2 storage: $0.10/GB-month per broker
    storage_price_per_gb = next(
        (item["price"] for _, item in products
         if "Storage.GP2" in item["attrs"].get("usagetype", "")),
        0.10,
    )
    broker_monthly  = broker_price * HOURS_PER_MONTH * num_brokers
    storage_monthly = storage_price_per_gb * ebs_volume_gb * num_brokers
    monthly = round(broker_monthly + storage_monthly, 2)
    return _result(
        res, monthly,
        f"InstanceType={instance_type}, Brokers={num_brokers}, "
        f"EBS={ebs_volume_gb}GB/broker (${broker_price:.4f}/hr + ${storage_price_per_gb:.3f}/GB-mo)"
    )


def price_dynamodb_table(res: dict, client: AWSPricingClient, region: str) -> dict:
    """
    DynamoDB — usage-based (on-demand or provisioned).
    Returns $0 as the table itself has no fixed cost; only read/write units are billed.
    """
    props        = res.get("properties", {})
    billing_mode = props.get("billingMode", "PROVISIONED")
    return _result(res, 0.0, f"DynamoDB {billing_mode} — cost depends on R/W usage")


def price_sqs_queue(res: dict, client: AWSPricingClient, region: str) -> dict:
    """SQS — fully usage-based per million requests. No fixed cost."""
    return _result(res, 0.0, "SQS — $0.40/million requests (first 1M/month free)")


def price_sns_topic(res: dict, client: AWSPricingClient, region: str) -> dict:
    """SNS — usage-based per million publishes. No fixed cost."""
    return _result(res, 0.0, "SNS — $0.50/million publishes; delivery costs vary by endpoint")


def price_kinesis_stream(res: dict, client: AWSPricingClient, region: str) -> dict:
    """Kinesis Data Streams — $0.015/shard-hour."""
    props       = res.get("properties", {})
    shard_count = int(props.get("shardCount", 1))

    price = client.get_ondemand_price(
        "AmazonKinesis", region, {}, product_family="Kinesis Streams"
    )
    if not price:
        price = 0.015  # $0.015/shard-hr us-east-1

    monthly = round(price * HOURS_PER_MONTH * shard_count, 2)
    return _result(res, monthly, f"Shards={shard_count}, ${price}/shard-hr")


def price_cloudfront_distribution(res: dict, client: AWSPricingClient, region: str) -> dict:
    """CloudFront — usage-based. No fixed monthly cost."""
    return _result(res, 0.0, "CloudFront — cost depends on data transfer and requests")
