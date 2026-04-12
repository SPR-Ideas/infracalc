"""AWS database pricers: RDS instances, Aurora clusters, ElastiCache."""
from infracalc.providers.aws.client import AWSPricingClient, HOURS_PER_MONTH

# Terraform engine values → AWS pricing API databaseEngine values
_RDS_ENGINE_MAP = {
    "mysql":          "MySQL",
    "postgres":       "PostgreSQL",
    "mariadb":        "MariaDB",
    "oracle-ee":      "Oracle",
    "oracle-se2":     "Oracle",
    "oracle-se1":     "Oracle",
    "sqlserver-ee":   "SQL Server",
    "sqlserver-se":   "SQL Server",
    "sqlserver-ex":   "SQL Server",
    "sqlserver-web":  "SQL Server",
    "aurora":         "Aurora MySQL",
    "aurora-mysql":   "Aurora MySQL",
    "aurora-postgresql": "Aurora PostgreSQL",
}

# Terraform cacheEngine → AWS pricing cacheEngine
_CACHE_ENGINE_MAP = {
    "redis":     "Redis",
    "memcached": "Memcached",
}


def _result(res, monthly, notes):
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


_AURORA_ENGINES = {"aurora", "aurora-mysql", "aurora-postgresql"}


def price_rds_instance(res: dict, client: AWSPricingClient, region: str) -> dict:
    props         = res.get("properties", {})
    instance_cls  = props.get("instanceClass", "db.t3.micro")
    engine        = props.get("engine", "mysql")
    multi_az      = props.get("multiAZ", False)

    api_engine  = _RDS_ENGINE_MAP.get(engine.lower(), "MySQL")
    # Aurora uses "Aurora" deployment option — Multi-AZ doesn't apply at instance level
    is_aurora   = engine.lower() in _AURORA_ENGINES
    if is_aurora:
        deployment = "Aurora"
    else:
        deployment = "Multi-AZ" if multi_az else "Single-AZ"

    price = client.get_ondemand_price(
        "AmazonRDS", region,
        {
            "instanceType":     instance_cls,
            "databaseEngine":   api_engine,
            "deploymentOption": deployment,
        },
        product_family="Database Instance",
    )

    if not price:
        # Fallback: skip deploymentOption filter
        price = client.get_ondemand_price(
            "AmazonRDS", region,
            {"instanceType": instance_cls, "databaseEngine": api_engine},
            product_family="Database Instance",
        )

    monthly = round(price * HOURS_PER_MONTH, 2) if price else None
    return _result(res, monthly, f"Class={instance_cls}, Engine={api_engine}, {deployment}")


def price_rds_cluster(res: dict, client: AWSPricingClient, region: str) -> dict:
    """Aurora cluster itself has no fixed hourly charge — cost is in cluster instances."""
    engine = res.get("properties", {}).get("engine", "aurora-mysql")
    return _result(res, 0.0, f"Aurora cluster ({engine}) — cost is per aws_rds_cluster_instance")


def price_elasticache_cluster(res: dict, client: AWSPricingClient, region: str) -> dict:
    props         = res.get("properties", {})
    node_type     = props.get("nodeType", "cache.t3.micro")
    engine        = props.get("engine", "redis")
    num_nodes     = int(props.get("numCacheNodes", 1))

    api_engine = _CACHE_ENGINE_MAP.get(engine.lower(), "Redis")

    price = client.get_ondemand_price(
        "AmazonElastiCache", region,
        {"instanceType": node_type, "cacheEngine": api_engine},
        product_family="Cache Instance",
    )

    monthly = round(price * HOURS_PER_MONTH * num_nodes, 2) if price else None
    return _result(res, monthly, f"NodeType={node_type}, Engine={api_engine}, Nodes={num_nodes}")


def price_elasticache_replication_group(res: dict, client: AWSPricingClient, region: str) -> dict:
    props         = res.get("properties", {})
    node_type     = props.get("nodeType", "cache.t3.micro")
    # replicas_per_node_group + 1 primary = total nodes per shard
    replicas      = int(props.get("replicasPerNodeGroup", 1))
    num_shards    = int(props.get("numNodeGroups", 1))
    total_nodes   = (replicas + 1) * num_shards

    price = client.get_ondemand_price(
        "AmazonElastiCache", region,
        {"instanceType": node_type, "cacheEngine": "Redis"},
        product_family="Cache Instance",
    )

    monthly = round(price * HOURS_PER_MONTH * total_nodes, 2) if price else None
    return _result(res, monthly, f"NodeType={node_type}, Shards={num_shards}, TotalNodes={total_nodes} (Redis)")
