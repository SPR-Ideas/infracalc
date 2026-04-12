"""
Terraform template parser.

Accepts a Terraform plan JSON file (produced by `terraform show -json`)
and maps each resource_change to a NormalizedResource using ARM-style types
and property shapes so that existing Azure pricers work without modification.

Workflow (user does this before running infracost):
    terraform init
    terraform plan -out=tfplan
    terraform show -json tfplan > plan.json
    python -m infracalc plan.json --format terraform

Alternatively, pass a directory containing .tf files and the parser will
attempt to run terraform automatically (requires terraform on PATH).

Type mapping:
    azurerm_virtual_machine         → Microsoft.Compute/virtualMachines
    azurerm_linux_virtual_machine   → Microsoft.Compute/virtualMachines (Linux)
    azurerm_windows_virtual_machine → Microsoft.Compute/virtualMachines (Windows)
    azurerm_managed_disk            → Microsoft.Compute/disks
    azurerm_storage_account         → Microsoft.Storage/storageAccounts
    ... (see TF_TYPE_MAP below)

Field extraction:
    Each azurerm_* type has a corresponding field extractor that reads
    Terraform attribute names and builds the ARM-shaped `properties` dict
    that pricers expect.
"""
import json
import os
import re
import subprocess
import shutil
import tempfile
from typing import Optional, Callable

from infracalc.models.resource import NormalizedResource
from infracalc.parsers.base import BaseParser


# ── Type mapping: azurerm_* → Microsoft.*/  ────────────────────────────────────

TF_TYPE_MAP: dict[str, str] = {
    # Compute
    "azurerm_virtual_machine":              "Microsoft.Compute/virtualMachines",
    "azurerm_linux_virtual_machine":        "Microsoft.Compute/virtualMachines",
    "azurerm_windows_virtual_machine":      "Microsoft.Compute/virtualMachines",
    "azurerm_virtual_machine_scale_set":    "Microsoft.Compute/virtualMachineScaleSets",
    "azurerm_linux_virtual_machine_scale_set":   "Microsoft.Compute/virtualMachineScaleSets",
    "azurerm_windows_virtual_machine_scale_set": "Microsoft.Compute/virtualMachineScaleSets",
    "azurerm_managed_disk":                 "Microsoft.Compute/disks",
    # Storage
    "azurerm_storage_account":              "Microsoft.Storage/storageAccounts",
    # Databases
    "azurerm_mssql_database":               "Microsoft.Sql/servers/databases",
    "azurerm_postgresql_flexible_server":   "Microsoft.DBforPostgreSQL/flexibleServers",
    "azurerm_mysql_flexible_server":        "Microsoft.DBforMySQL/flexibleServers",
    "azurerm_cosmosdb_account":             "Microsoft.DocumentDB/databaseAccounts",
    "azurerm_redis_cache":                  "Microsoft.Cache/Redis",
    # Network
    "azurerm_lb":                           "Microsoft.Network/loadBalancers",
    "azurerm_public_ip":                    "Microsoft.Network/publicIPAddresses",
    "azurerm_application_gateway":          "Microsoft.Network/applicationGateways",
    "azurerm_firewall":                     "Microsoft.Network/azureFirewalls",
    "azurerm_virtual_network":              "Microsoft.Network/virtualNetworks",
    "azurerm_network_security_group":       "Microsoft.Network/networkSecurityGroups",
    # App / Web
    "azurerm_service_plan":                 "Microsoft.Web/serverfarms",
    "azurerm_app_service_plan":             "Microsoft.Web/serverfarms",
    "azurerm_linux_web_app":                "Microsoft.Web/sites",
    "azurerm_windows_web_app":              "Microsoft.Web/sites",
    # AKS / Containers
    "azurerm_kubernetes_cluster":           "Microsoft.ContainerService/managedClusters",
    "azurerm_kubernetes_cluster_node_pool": "Microsoft.ContainerService/managedClusters/agentPools",
    "azurerm_container_registry":           "Microsoft.ContainerRegistry/registries",
    # Messaging
    "azurerm_servicebus_namespace":         "Microsoft.ServiceBus/namespaces",
    "azurerm_eventhub_namespace":           "Microsoft.EventHub/namespaces",
    # Security / Config
    "azurerm_key_vault":                    "Microsoft.KeyVault/vaults",
    "azurerm_app_configuration":            "Microsoft.AppConfiguration/configurationStores",
    # Observability / Integration
    "azurerm_application_insights":         "Microsoft.Insights/components",
    "azurerm_api_management":               "Microsoft.ApiManagement/service",
    "azurerm_logic_app_workflow":           "Microsoft.Logic/workflows",
    "azurerm_signalr_service":              "Microsoft.SignalRService/SignalR",
    "azurerm_batch_account":                "Microsoft.Batch/batchAccounts",
    # CDN
    "azurerm_cdn_profile":                  "Microsoft.Cdn/profiles",
    # Free ARM resources — map so they route through FREE_RESOURCES in the provider
    "azurerm_mssql_server":                 "Microsoft.Sql/servers",
    "azurerm_private_endpoint":             "Microsoft.Network/privateEndpoints",
    "azurerm_resource_group":               "Microsoft.Resources/resourceGroups",
    "azurerm_route_table":                  "Microsoft.Network/routeTables",
    "azurerm_private_dns_zone":             "Microsoft.Network/privateDnsZones",
    "azurerm_log_analytics_workspace":      "Microsoft.OperationalInsights/workspaces",
    "azurerm_role_assignment":              "Microsoft.Authorization/roleAssignments",
    "azurerm_monitor_diagnostic_setting":   "Microsoft.Insights/diagnosticSettings",
    # Database extras
    "azurerm_cosmosdb_sql_database":        "Microsoft.DocumentDB/databaseAccounts/sqlDatabases",
    "azurerm_mssql_elasticpool":            "Microsoft.Sql/servers/elasticPools",
    # Network extras (priced)
    "azurerm_bastion_host":                 "Microsoft.Network/bastionHosts",
    "azurerm_virtual_network_gateway":      "Microsoft.Network/virtualNetworkGateways",
    "azurerm_nat_gateway":                  "Microsoft.Network/natGateways",
    "azurerm_network_ddos_protection_plan": "Microsoft.Network/ddosProtectionPlans",
    # Messaging extras
    "azurerm_eventhub_cluster":             "Microsoft.EventHub/clusters",
    # Analytics (workspace = free, compute billed separately)
    "azurerm_databricks_workspace":         "Microsoft.Databricks/workspaces",
    "azurerm_synapse_workspace":            "Microsoft.Synapse/workspaces",
    # Event Grid
    "azurerm_eventgrid_topic":              "Microsoft.EventGrid/topics",
    # AI / Cognitive Services
    "azurerm_cognitive_account":            "Microsoft.CognitiveServices/accounts",
    # Azure AI Search
    "azurerm_search_service":               "Microsoft.Search/searchServices",
    # Stream Analytics
    "azurerm_stream_analytics_job":         "Microsoft.StreamAnalytics/streamingjobs",
    # Traffic Manager
    "azurerm_traffic_manager_profile":      "Microsoft.Network/trafficManagerProfiles",
    # SQL Managed Instance
    "azurerm_mssql_managed_instance":       "Microsoft.Sql/managedInstances",
}

# ── AWS TF type map: aws_* → AWS::Service::Resource ──────────────────────────
AWS_TF_TYPE_MAP: dict[str, str] = {
    # Compute
    "aws_instance":                         "AWS::EC2::Instance",
    "aws_autoscaling_group":                "AWS::AutoScaling::AutoScalingGroup",
    "aws_ebs_volume":                       "AWS::EC2::Volume",
    # Database
    "aws_db_instance":                      "AWS::RDS::DBInstance",
    "aws_rds_cluster":                      "AWS::RDS::DBCluster",
    "aws_elasticache_cluster":              "AWS::ElastiCache::CacheCluster",
    "aws_elasticache_replication_group":    "AWS::ElastiCache::ReplicationGroup",
    # Serverless
    "aws_lambda_function":                  "AWS::Lambda::Function",
    # Storage
    "aws_s3_bucket":                        "AWS::S3::Bucket",
    # Networking
    "aws_lb":                               "AWS::ElasticLoadBalancingV2::LoadBalancer",
    "aws_alb":                              "AWS::ElasticLoadBalancingV2::LoadBalancer",
    "aws_elb":                              "AWS::ElasticLoadBalancing::LoadBalancer",
    "aws_nat_gateway":                      "AWS::EC2::NatGateway",
    "aws_eip":                              "AWS::EC2::EIP",
    # Containers
    "aws_eks_cluster":                      "AWS::EKS::Cluster",
    "aws_eks_node_group":                   "AWS::EKS::Nodegroup",
    "aws_ecr_repository":                   "AWS::ECR::Repository",
    # Free (VPC-level)
    "aws_vpc":                              "AWS::EC2::VPC",
    "aws_subnet":                           "AWS::EC2::Subnet",
    "aws_security_group":                   "AWS::EC2::SecurityGroup",
    "aws_internet_gateway":                 "AWS::EC2::InternetGateway",
    "aws_route_table":                      "AWS::EC2::RouteTable",
    "aws_vpc_endpoint":                     "AWS::EC2::VPCEndpoint",
    # Free (IAM/Monitoring)
    "aws_iam_role":                         "AWS::IAM::Role",
    "aws_iam_policy":                       "AWS::IAM::Policy",
    "aws_iam_instance_profile":             "AWS::IAM::InstanceProfile",
    "aws_cloudwatch_log_group":             "AWS::CloudWatch::LogGroup",
    "aws_cloudwatch_metric_alarm":          "AWS::CloudWatch::Alarm",
    # Containers (free cluster)
    "aws_ecs_cluster":                      "AWS::ECS::Cluster",
    # Managed services
    "aws_msk_cluster":                      "AWS::MSK::Cluster",
    "aws_dynamodb_table":                   "AWS::DynamoDB::Table",
    "aws_sqs_queue":                        "AWS::SQS::Queue",
    "aws_sns_topic":                        "AWS::SNS::Topic",
    "aws_kinesis_stream":                   "AWS::Kinesis::Stream",
    "aws_cloudfront_distribution":          "AWS::CloudFront::Distribution",
}

# AWS TF-only free/wiring types (no cost)
AWS_FREE_TYPES: set[str] = {
    "aws_subnet",
    "aws_route_table",
    "aws_route_table_association",
    "aws_main_route_table_association",
    "aws_security_group",
    "aws_security_group_rule",
    "aws_internet_gateway",
    "aws_vpc_endpoint",
    "aws_iam_role",
    "aws_iam_role_policy",
    "aws_iam_role_policy_attachment",
    "aws_iam_policy",
    "aws_iam_instance_profile",
    "aws_cloudwatch_log_group",
    "aws_cloudwatch_metric_alarm",
    "aws_ecs_cluster",
    "aws_key_pair",
    "aws_lb_listener",
    "aws_lb_target_group",
    "aws_lb_target_group_attachment",
    "aws_autoscaling_attachment",
    "aws_launch_template",
    "aws_s3_bucket_policy",
    "aws_s3_bucket_acl",
    "aws_s3_bucket_versioning",
    "aws_s3_bucket_server_side_encryption_configuration",
    "aws_db_subnet_group",
    "aws_db_parameter_group",
    "aws_elasticache_subnet_group",
    "aws_elasticache_parameter_group",
    "aws_eks_addon",
    "aws_ecr_lifecycle_policy",
}

# ── TF-only glue types that have no billable ARM equivalent ───────────────────
# These are infrastructure wiring resources (associations, integrations, links).
# They appear in TF plans but carry zero cost — shown as "Free" in output.
TF_FREE_TYPES: set[str] = {
    # Subnet management
    "azurerm_subnet",
    "azurerm_subnet_network_security_group_association",
    "azurerm_subnet_route_table_association",
    "azurerm_subnet_service_endpoint_storage_policy",
    # VNet integrations / peering
    "azurerm_app_service_virtual_network_swift_connection",
    "azurerm_virtual_network_peering",
    "azurerm_app_service_slot_virtual_network_swift_connection",
    # Private DNS linkage
    "azurerm_private_dns_zone_virtual_network_link",
    "azurerm_private_dns_a_record",
    "azurerm_private_dns_cname_record",
    # Policy / RBAC assignments
    "azurerm_role_definition",
    "azurerm_management_lock",
    # Key Vault access
    "azurerm_key_vault_access_policy",
    "azurerm_key_vault_secret",
    "azurerm_key_vault_certificate",
    # App Service config
    "azurerm_app_service_custom_hostname_binding",
    "azurerm_linux_web_app_slot",
    "azurerm_windows_web_app_slot",
    # NOTE: azurerm_kubernetes_cluster_node_pool is NOT free — moved to TF_TYPE_MAP
    # so it routes to price_aks_node_pool() for VM-rate pricing.
    # Storage sub-resources
    "azurerm_storage_container",
    "azurerm_storage_blob",
    "azurerm_storage_queue",
    "azurerm_storage_table",
    # Database sub-resources
    "azurerm_mssql_firewall_rule",
    "azurerm_mssql_virtual_network_rule",
    "azurerm_postgresql_flexible_server_database",
    "azurerm_postgresql_flexible_server_firewall_rule",
    # Monitoring / alerts
    "azurerm_monitor_action_group",
    "azurerm_monitor_metric_alert",
    "azurerm_monitor_activity_log_alert",
    # Misc wiring
    "azurerm_network_interface",
    "azurerm_network_interface_security_group_association",
    "azurerm_nat_gateway_public_ip_association",
    # Function Apps — the app itself has no fixed cost; cost is on the service plan
    "azurerm_linux_function_app",
    "azurerm_windows_function_app",
    "azurerm_network_interface_backend_address_pool_association",
    "azurerm_lb_backend_address_pool",
    "azurerm_lb_probe",
    "azurerm_lb_rule",
    "azurerm_lb_nat_rule",
}


# ── Field extractors: TF attributes → ARM-shaped properties ───────────────────

def _extract_vm(tf_attrs: dict, tf_type: str) -> tuple[dict, dict, str]:
    """Returns (sku_dict, properties_dict, kind_str)"""
    vm_size = (
        tf_attrs.get("size")              # azurerm_linux/windows_virtual_machine
        or tf_attrs.get("vm_size")        # azurerm_virtual_machine
        or "Standard_D2s_v3"
    )
    is_windows = "windows" in tf_type.lower()
    os_type = "Windows" if is_windows else "Linux"
    return (
        {},
        {
            "hardwareProfile": {"vmSize": vm_size},
            "storageProfile": {
                "osDisk": {
                    "osType": os_type,
                    "managedDisk": {"storageAccountType": tf_attrs.get("os_disk", [{}])[0].get("storage_account_type", "Premium_LRS") if isinstance(tf_attrs.get("os_disk"), list) else "Premium_LRS"},
                    "diskSizeGB": tf_attrs.get("os_disk", [{}])[0].get("disk_size_gb", 30) if isinstance(tf_attrs.get("os_disk"), list) else 30,
                }
            },
        },
        "",
    )


def _extract_vmss(tf_attrs: dict, tf_type: str) -> tuple[dict, dict, str]:
    # azurerm_virtual_machine_scale_set (old): sku is a dict with {name, capacity}
    # azurerm_linux/windows_virtual_machine_scale_set (new): sku is a plain string (the VM size)
    sku_raw = tf_attrs.get("sku")
    vm_size = (
        sku_raw.get("name") if isinstance(sku_raw, dict) else None
        or (sku_raw if isinstance(sku_raw, str) else None)
        or tf_attrs.get("vm_size")
        or "Standard_D2s_v3"
    )
    capacity = (
        tf_attrs.get("sku", {}).get("capacity") if isinstance(tf_attrs.get("sku"), dict) else None
        or tf_attrs.get("instances")
        or 1
    )
    is_windows = "windows" in tf_type.lower()
    os_type = "Windows" if is_windows else "Linux"
    return (
        {"capacity": capacity},
        {
            "virtualMachineProfile": {
                "hardwareProfile": {"vmSize": vm_size},
                "storageProfile": {"osDisk": {"osType": os_type}},
            }
        },
        "",
    )


def _extract_disk(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return (
        {"name": tf_attrs.get("storage_account_type", "Premium_LRS")},
        {"diskSizeGB": tf_attrs.get("disk_size_gb", 128)},
        "",
    )


def _extract_storage(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    # TF account_replication_type: LRS/GRS/ZRS → prefix with tier
    tier = tf_attrs.get("account_tier", "Standard")           # Standard / Premium
    repl = tf_attrs.get("account_replication_type", "LRS")    # LRS / GRS / ZRS / RAGRS
    arm_sku = f"{tier}_{repl}"
    kind = tf_attrs.get("account_kind", "StorageV2")
    return (
        {"name": arm_sku},
        {},
        kind,
    )


def _extract_sql(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_name = tf_attrs.get("sku_name", "S0")
    return (
        {"name": sku_name, "tier": tf_attrs.get("edition", "Standard")},
        {},
        "",
    )


def _extract_postgres_flexible(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return (
        {
            "name": tf_attrs.get("sku_name", "Standard_D2ds_v4"),
            "tier": tf_attrs.get("tier", "GeneralPurpose"),
        },
        {},
        "",
    )


def _extract_mysql_flexible(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return (
        {
            "name": tf_attrs.get("sku_name", "Standard_D2ds_v4"),
            "tier": tf_attrs.get("tier", "GeneralPurpose"),
        },
        {},
        "",
    )


def _extract_cosmosdb(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {"databaseAccountOfferType": "Standard"}, "")


def _extract_redis(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    # TF: family + capacity + sku_name
    family   = tf_attrs.get("family", "C")
    capacity = tf_attrs.get("capacity", 1)
    sku_name = tf_attrs.get("sku_name", "Standard")
    return (
        {},
        {"sku": {"name": sku_name, "family": family, "capacity": capacity}},
        "",
    )


def _extract_lb(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    # TF doesn't always have an explicit SKU; default Standard
    sku = tf_attrs.get("sku", "Standard")
    return ({"name": sku}, {}, "")


def _extract_public_ip(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku = tf_attrs.get("sku", "Standard")
    alloc = tf_attrs.get("allocation_method", "Static")
    return (
        {"name": sku},
        {"publicIPAllocationMethod": alloc},
        "",
    )


def _extract_app_gateway(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_block = tf_attrs.get("sku", [{}])
    sku_dict = sku_block[0] if isinstance(sku_block, list) and sku_block else (sku_block if isinstance(sku_block, dict) else {})
    tier     = sku_dict.get("tier", "WAF_v2")
    capacity = sku_dict.get("capacity", 1)
    return ({}, {"sku": {"tier": tier, "capacity": capacity}}, "")


def _extract_firewall(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_tier = tf_attrs.get("sku_tier", "Standard")
    return ({}, {"sku": {"tier": sku_tier}}, "")


def _extract_asp(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_name = tf_attrs.get("sku_name", "S1")
    # os_type="Linux" → properties.reserved=True (ARM convention)
    is_linux = tf_attrs.get("os_type", "Windows").lower() == "linux"
    return (
        {"name": sku_name, "tier": tf_attrs.get("tier", "Standard"), "capacity": tf_attrs.get("worker_count", 1)},
        {"reserved": is_linux},
        "",
    )


def _extract_aks(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    pools = []
    # Primary node pool
    primary = tf_attrs.get("default_node_pool", [{}])
    primary = primary[0] if isinstance(primary, list) and primary else (primary if isinstance(primary, dict) else {})
    if primary:
        pools.append({
            "name":   primary.get("name", "default"),
            "vmSize": primary.get("vm_size", "Standard_DS2_v2"),
            "count":  primary.get("node_count", 1),
        })
    return (
        {},
        {"agentPoolProfiles": pools},
        "",
    )


def _extract_aks_node_pool(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    """
    azurerm_kubernetes_cluster_node_pool — extra AKS node pool defined as a separate
    TF resource. Maps to Microsoft.ContainerService/managedClusters/agentPools.
    Produces agentPoolProfiles shape so price_aks_node_pool() works unchanged.
    """
    vm_size = tf_attrs.get("vm_size", "Standard_DS2_v2")
    count   = tf_attrs.get("node_count", 1)
    name    = tf_attrs.get("name", "pool")
    return (
        {},
        {"agentPoolProfiles": [{"name": name, "vmSize": vm_size, "count": count}]},
        "",
    )


def _extract_acr(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({"name": tf_attrs.get("sku", "Basic")}, {}, "")


def _extract_servicebus(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku = tf_attrs.get("sku", "Standard")
    cap = tf_attrs.get("capacity", 1)
    return ({"name": sku, "capacity": cap}, {}, "")


def _extract_eventhub(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku      = tf_attrs.get("sku", "Standard")
    capacity = tf_attrs.get("capacity", 1)
    return ({"name": sku, "capacity": capacity}, {}, "")


def _extract_keyvault(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku = tf_attrs.get("sku_name", "standard")
    return ({}, {"sku": {"name": sku}}, "")


def _extract_app_config(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku = tf_attrs.get("sku", "Standard")
    return ({"name": sku}, {}, "")


def _extract_app_insights(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    kind = tf_attrs.get("application_type", "web")
    return ({}, {}, kind)


def _extract_apim(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_name = tf_attrs.get("sku_name", "Developer")
    # TF sku_name encodes both tier and unit count: "Standard_2", "Developer_1", "Premium_3"
    sku_parts = re.match(r"^([A-Za-z_]+?)(?:_(\d+))?$", sku_name)
    clean_sku = sku_parts.group(1) if sku_parts else sku_name
    # Prefer the embedded capacity from sku_name; fall back to sku_capacity attr
    embedded_cap = int(sku_parts.group(2)) if sku_parts and sku_parts.group(2) else None
    capacity = embedded_cap or tf_attrs.get("sku_capacity", 1)
    return (
        {"name": clean_sku, "capacity": capacity},
        {},
        "",
    )


def _extract_logic_app(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {}, "")  # Consumption by default in TF azurerm_logic_app_workflow


def _extract_signalr(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_block = tf_attrs.get("sku", [{}])
    sku_dict  = sku_block[0] if isinstance(sku_block, list) and sku_block else (sku_block if isinstance(sku_block, dict) else {})
    name      = sku_dict.get("name", "Standard_S1")
    capacity  = sku_dict.get("capacity", 1)
    return ({"name": name, "capacity": capacity}, {}, "")


def _extract_batch(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {}, "")


def _extract_cdn(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_block = tf_attrs.get("sku", [{}])
    sku_dict  = sku_block[0] if isinstance(sku_block, list) and sku_block else (sku_block if isinstance(sku_block, dict) else {})
    sku_name  = sku_dict.get("name", "Standard_Microsoft") if isinstance(sku_dict, dict) else tf_attrs.get("sku", "Standard_Microsoft")
    return ({"name": sku_name}, {}, "")


def _extract_cosmosdb_sql_db(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    throughput = tf_attrs.get("throughput", 400)
    return ({}, {"throughput": throughput}, "")


def _extract_mssql_elasticpool(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku_block = tf_attrs.get("sku", [{}])
    sku_dict  = sku_block[0] if isinstance(sku_block, list) and sku_block else (sku_block if isinstance(sku_block, dict) else {})
    name     = sku_dict.get("name", "GP_Gen5")
    tier     = sku_dict.get("tier", "GeneralPurpose")
    capacity = sku_dict.get("capacity", 4)
    return ({"name": name, "tier": tier, "capacity": capacity}, {}, "")


def _extract_bastion(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku = tf_attrs.get("sku", "Standard")
    return ({}, {"sku": {"name": sku}}, "")


def _extract_vpn_gateway(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku = tf_attrs.get("sku", "VpnGw1")
    return ({}, {"sku": {"name": sku}}, "")


def _extract_eventhub_cluster(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    # TF sku_name = "Dedicated_1" → capacity=1 CU
    sku_name = tf_attrs.get("sku_name", "Dedicated_1")
    m = re.search(r"(\d+)$", sku_name)
    cu = int(m.group(1)) if m else 1
    return ({"name": "Dedicated", "capacity": cu}, {}, "")


def _extract_databricks(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    sku = tf_attrs.get("sku", "standard")
    return ({"name": sku}, {}, "")


def _extract_cognitive_account(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    """azurerm_cognitive_account — kind (TextAnalytics, ComputerVision, OpenAI, …) + sku_name"""
    kind     = tf_attrs.get("kind", "CognitiveServices")
    sku_name = tf_attrs.get("sku_name", "S0")
    return ({"name": sku_name}, {"kind": kind}, kind)


def _extract_search_service(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    """azurerm_search_service — sku, replica_count, partition_count"""
    sku_name   = tf_attrs.get("sku", "standard")
    replicas   = tf_attrs.get("replica_count", 1)
    partitions = tf_attrs.get("partition_count", 1)
    return (
        {"name": sku_name},
        {"replicaCount": replicas, "partitionCount": partitions},
        "",
    )


def _extract_stream_analytics(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    """azurerm_stream_analytics_job — streaming_units"""
    sus = tf_attrs.get("streaming_units", 3)
    return ({}, {"sku": {"capacity": sus}}, "")


def _extract_traffic_manager(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    """azurerm_traffic_manager_profile — traffic_routing_method"""
    routing = tf_attrs.get("traffic_routing_method", "Performance")
    return ({}, {"trafficRoutingMethod": routing}, "")


def _extract_mssql_managed_instance(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    """azurerm_mssql_managed_instance — sku_name (GP_Gen5_8, BC_Gen5_16, …)"""
    sku_name = tf_attrs.get("sku_name", "GP_Gen5_8")
    # Derive tier from prefix: GP_ → GeneralPurpose, BC_ → BusinessCritical
    prefix_map = {"GP": "GeneralPurpose", "BC": "BusinessCritical"}
    prefix = sku_name.split("_")[0].upper()
    tier = prefix_map.get(prefix, "GeneralPurpose")
    storage_gb = tf_attrs.get("storage_size_in_gb", 32)
    return ({"name": sku_name, "tier": tier}, {"storageGB": storage_gb}, "")


# ── AWS extractor functions ────────────────────────────────────────────────────

def _extract_aws_instance(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    instance_type = tf_attrs.get("instance_type", "t3.micro")
    ami           = tf_attrs.get("ami", "")
    os_type       = "Windows" if "windows" in ami.lower() else "Linux"
    root_vol      = tf_attrs.get("root_block_device", [{}])
    root_vol      = root_vol[0] if isinstance(root_vol, list) and root_vol else {}
    vol_type      = root_vol.get("volume_type", "gp2")
    vol_size      = root_vol.get("volume_size", 8)
    return (
        {},
        {"instanceType": instance_type, "operatingSystem": os_type,
         "rootVolumeType": vol_type, "rootVolumeSize": vol_size},
        "",
    )


def _extract_aws_asg(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    # ASG may reference a launch_template; extract instance_type if present
    lt = tf_attrs.get("launch_template", [{}])
    lt = lt[0] if isinstance(lt, list) and lt else {}
    instance_type  = lt.get("instance_type") or tf_attrs.get("instance_type", "t3.micro")
    desired        = tf_attrs.get("desired_capacity", 1)
    return ({}, {"instanceType": instance_type, "desiredCapacity": desired, "operatingSystem": "Linux"}, "")


def _extract_ebs_volume(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {"volumeType": tf_attrs.get("type", "gp2"), "sizeGB": tf_attrs.get("size", 8)}, "")


def _extract_aws_db_instance(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return (
        {},
        {
            "instanceClass": tf_attrs.get("instance_class", "db.t3.micro"),
            "engine":        tf_attrs.get("engine", "mysql"),
            "multiAZ":       tf_attrs.get("multi_az", False),
        },
        "",
    )


def _extract_aws_rds_cluster(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {"engine": tf_attrs.get("engine", "aurora-mysql")}, "")


def _extract_elasticache_cluster(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return (
        {},
        {
            "nodeType":      tf_attrs.get("node_type", "cache.t3.micro"),
            "engine":        tf_attrs.get("engine", "redis"),
            "numCacheNodes": tf_attrs.get("num_cache_nodes", 1),
        },
        "",
    )


def _extract_elasticache_rg(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return (
        {},
        {
            "nodeType":               tf_attrs.get("node_type", "cache.t3.micro"),
            "replicasPerNodeGroup":   tf_attrs.get("replicas_per_node_group", 1),
            "numNodeGroups":          tf_attrs.get("num_node_groups", 1),
        },
        "",
    )


def _extract_lambda(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {"memorySize": tf_attrs.get("memory_size", 128)}, "")


def _extract_aws_lb(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    lb_type = tf_attrs.get("load_balancer_type", "application")
    return ({}, {"loadBalancerType": lb_type}, "")


def _extract_aws_nat(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {}, "")


def _extract_aws_eks_cluster(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    return ({}, {}, "")


def _extract_aws_eks_node_group(tf_attrs: dict, _tf_type: str) -> tuple[dict, dict, str]:
    instance_types = tf_attrs.get("instance_types", ["t3.medium"])
    instance_type  = instance_types[0] if instance_types else "t3.medium"
    scaling        = tf_attrs.get("scaling_config", [{}])
    scaling        = scaling[0] if isinstance(scaling, list) and scaling else {}
    desired        = scaling.get("desired_size", 1)
    return ({}, {"instanceType": instance_type, "desiredSize": desired, "operatingSystem": "Linux"}, "")


# ── AWS extractor registry ─────────────────────────────────────────────────────
AWS_TF_EXTRACTORS: dict[str, Callable] = {
    "aws_instance":                      _extract_aws_instance,
    "aws_autoscaling_group":             _extract_aws_asg,
    "aws_ebs_volume":                    _extract_ebs_volume,
    "aws_db_instance":                   _extract_aws_db_instance,
    "aws_rds_cluster":                   _extract_aws_rds_cluster,
    "aws_elasticache_cluster":           _extract_elasticache_cluster,
    "aws_elasticache_replication_group": _extract_elasticache_rg,
    "aws_lambda_function":               _extract_lambda,
    "aws_lb":                            _extract_aws_lb,
    "aws_alb":                           _extract_aws_lb,
    "aws_elb":                           lambda a, t: ({}, {}, ""),
    "aws_nat_gateway":                   _extract_aws_nat,
    "aws_eip":                           lambda a, t: ({}, {}, ""),
    "aws_eks_cluster":                   _extract_aws_eks_cluster,
    "aws_eks_node_group":                _extract_aws_eks_node_group,
    "aws_ecr_repository":                lambda a, t: ({}, {}, ""),
    # Managed services
    "aws_msk_cluster":                   lambda a, t: ({}, {
        "numberOfBrokerNodes": a.get("number_of_broker_nodes", 3),
        "brokerNodeGroupInfo": a.get("broker_node_group_info", [{"instance_type": "kafka.m5.large"}]),
    }, ""),
    "aws_dynamodb_table":                lambda a, t: ({}, {"billingMode": a.get("billing_mode", "PROVISIONED")}, ""),
    "aws_sqs_queue":                     lambda a, t: ({}, {}, ""),
    "aws_sns_topic":                     lambda a, t: ({}, {}, ""),
    "aws_kinesis_stream":                lambda a, t: ({}, {"shardCount": a.get("shard_count", 1)}, ""),
    "aws_cloudfront_distribution":       lambda a, t: ({}, {}, ""),
}

# Registry: azurerm_* tf_type → extractor function
TF_EXTRACTORS: dict[str, Callable] = {
    "azurerm_virtual_machine":               _extract_vm,
    "azurerm_linux_virtual_machine":         _extract_vm,
    "azurerm_windows_virtual_machine":       _extract_vm,
    "azurerm_virtual_machine_scale_set":     _extract_vmss,
    "azurerm_linux_virtual_machine_scale_set":  _extract_vmss,
    "azurerm_windows_virtual_machine_scale_set": _extract_vmss,
    "azurerm_managed_disk":                  _extract_disk,
    "azurerm_storage_account":               _extract_storage,
    "azurerm_mssql_database":                _extract_sql,
    "azurerm_postgresql_flexible_server":    _extract_postgres_flexible,
    "azurerm_mysql_flexible_server":         _extract_mysql_flexible,
    "azurerm_cosmosdb_account":              _extract_cosmosdb,
    "azurerm_redis_cache":                   _extract_redis,
    "azurerm_lb":                            _extract_lb,
    "azurerm_public_ip":                     _extract_public_ip,
    "azurerm_application_gateway":           _extract_app_gateway,
    "azurerm_firewall":                      _extract_firewall,
    "azurerm_virtual_network":               lambda a, t: ({}, {}, ""),
    "azurerm_network_security_group":        lambda a, t: ({}, {}, ""),
    "azurerm_service_plan":                  _extract_asp,
    "azurerm_app_service_plan":              _extract_asp,
    "azurerm_linux_web_app":                 lambda a, t: ({}, {}, ""),
    "azurerm_windows_web_app":               lambda a, t: ({}, {}, ""),
    "azurerm_kubernetes_cluster":            _extract_aks,
    "azurerm_kubernetes_cluster_node_pool":  _extract_aks_node_pool,
    "azurerm_container_registry":            _extract_acr,
    "azurerm_servicebus_namespace":          _extract_servicebus,
    "azurerm_eventhub_namespace":            _extract_eventhub,
    "azurerm_key_vault":                     _extract_keyvault,
    "azurerm_app_configuration":             _extract_app_config,
    "azurerm_application_insights":          _extract_app_insights,
    "azurerm_api_management":                _extract_apim,
    "azurerm_logic_app_workflow":            _extract_logic_app,
    "azurerm_signalr_service":               _extract_signalr,
    "azurerm_batch_account":                 _extract_batch,
    "azurerm_cdn_profile":                   _extract_cdn,
    # Database extras
    "azurerm_cosmosdb_sql_database":         _extract_cosmosdb_sql_db,
    "azurerm_mssql_elasticpool":             _extract_mssql_elasticpool,
    # Network extras
    "azurerm_bastion_host":                  _extract_bastion,
    "azurerm_virtual_network_gateway":       _extract_vpn_gateway,
    "azurerm_nat_gateway":                   lambda a, t: ({}, {}, ""),
    "azurerm_network_ddos_protection_plan":  lambda a, t: ({}, {}, ""),
    # Messaging extras
    "azurerm_eventhub_cluster":              _extract_eventhub_cluster,
    # Analytics
    "azurerm_databricks_workspace":          _extract_databricks,
    "azurerm_synapse_workspace":             lambda a, t: ({}, {}, ""),
    # Event Grid
    "azurerm_eventgrid_topic":               lambda a, t: ({}, {}, ""),
    # AI / Cognitive Services
    "azurerm_cognitive_account":             _extract_cognitive_account,
    # Azure AI Search
    "azurerm_search_service":                _extract_search_service,
    # Stream Analytics
    "azurerm_stream_analytics_job":          _extract_stream_analytics,
    # Traffic Manager
    "azurerm_traffic_manager_profile":       _extract_traffic_manager,
    # SQL Managed Instance
    "azurerm_mssql_managed_instance":        _extract_mssql_managed_instance,
}


class TerraformParser(BaseParser):
    """
    Parses a Terraform plan JSON file (or HCL directory) into NormalizedResource objects.

    Accepts:
        - A pre-generated plan JSON file (recommended):
              terraform show -json tfplan > plan.json
              python -m infracalc plan.json
        - A directory containing .tf files (will auto-run terraform plan):
              python -m infracalc ./my-terraform-dir/
    """

    def parse(
        self,
        path: str,
        params: Optional[dict] = None,
        location: str = "eastus",
    ) -> list[NormalizedResource]:
        import os

        if os.path.isdir(path):
            plan_json_str = self._run_terraform_plan(path)
            plan = json.loads(plan_json_str)
        else:
            with open(path, "r", encoding="utf-8") as f:
                plan = json.load(f)

        return self._parse_plan(plan, location)

    # ── Internal ───────────────────────────────────────────────────────────────

    def _parse_plan(self, plan: dict, default_location: str) -> list[NormalizedResource]:
        results: list[NormalizedResource] = []

        resource_changes = plan.get("resource_changes", [])
        for change in resource_changes:
            # Skip destroys and no-ops
            actions = change.get("change", {}).get("actions", [])
            if not actions or actions == ["no-op"] or actions == ["delete"]:
                continue

            tf_type  = change.get("type", "")
            tf_name  = change.get("name", "unnamed")
            tf_attrs = change.get("change", {}).get("after") or {}

            # ── AWS resource? ──────────────────────────────────────────────────
            if tf_type.startswith("aws_"):
                aws_type = AWS_TF_TYPE_MAP.get(tf_type)
                if not aws_type:
                    if tf_type in AWS_FREE_TYPES:
                        results.append(NormalizedResource(
                            cloud="aws", type=tf_type, name=tf_name,
                            location=tf_attrs.get("region", default_location) or default_location,
                            kind="_aws_free", raw={"type": tf_type, "name": tf_name},
                        ))
                    else:
                        results.append(NormalizedResource(
                            cloud="aws", type=tf_type, name=tf_name,
                            location=tf_attrs.get("region", default_location) or default_location,
                            raw={"type": tf_type, "name": tf_name, "properties": tf_attrs},
                        ))
                    continue

                extractor = AWS_TF_EXTRACTORS.get(tf_type, lambda a, t: ({}, {}, ""))
                sku_dict, props_dict, kind = extractor(tf_attrs, tf_type)
                location = tf_attrs.get("region", default_location) or default_location

                results.append(NormalizedResource(
                    cloud="aws",
                    type=aws_type,
                    name=tf_name,
                    location=location,
                    sku=sku_dict,
                    kind=kind,
                    properties=props_dict,
                    tags=tf_attrs.get("tags") or {},
                    raw={"type": tf_type, "name": tf_name, "attrs": tf_attrs},
                ))
                continue

            # ── Azure resource ─────────────────────────────────────────────────
            arm_type = TF_TYPE_MAP.get(tf_type)
            if not arm_type:
                if tf_type in TF_FREE_TYPES:
                    # Known free glue resource — show as Free rather than N/A
                    results.append(NormalizedResource(
                        cloud="azure",
                        type=tf_type,
                        name=tf_name,
                        location=tf_attrs.get("location", default_location) or default_location,
                        sku={},
                        kind="_tf_free",   # sentinel consumed by AzureProvider
                        properties={},
                        raw={"type": tf_type, "name": tf_name, "attrs": tf_attrs},
                    ))
                else:
                    # Genuinely unknown — surface as N/A so user knows to check manually
                    results.append(NormalizedResource(
                        cloud="azure",
                        type=tf_type,
                        name=tf_name,
                        location=tf_attrs.get("location", default_location) or default_location,
                        raw={"type": tf_type, "name": tf_name, "properties": tf_attrs},
                    ))
                continue

            extractor = TF_EXTRACTORS.get(tf_type, lambda a, t: ({}, {}, ""))
            sku_dict, props_dict, kind = extractor(tf_attrs, tf_type)

            location = tf_attrs.get("location", default_location) or default_location

            results.append(NormalizedResource(
                cloud="azure",
                type=arm_type,
                name=tf_name,
                location=location,
                sku=sku_dict,
                kind=kind,
                properties=props_dict,
                tags=tf_attrs.get("tags") or {},
                raw={"type": tf_type, "name": tf_name, "attrs": tf_attrs},
            ))

        return results

    @staticmethod
    def _run_terraform_plan(directory: str) -> str:
        """
        Shell out: terraform init + plan + show -json.
        Uses a temp file for the binary plan. Requires terraform on PATH.
        """
        if not shutil.which("terraform"):
            raise RuntimeError(
                "terraform CLI not found on PATH.\n"
                "Install from: https://developer.hashicorp.com/terraform/downloads\n"
                "\nAlternatively, generate the plan JSON manually and pass it directly:\n"
                "  terraform plan -out=tfplan\n"
                "  terraform show -json tfplan > plan.json\n"
                "  python -m infracalc plan.json"
            )

        with tempfile.NamedTemporaryFile(suffix=".tfplan", delete=False) as tmp:
            plan_file = tmp.name

        try:
            subprocess.run(["terraform", "init", "-input=false"], cwd=directory, check=True, capture_output=True)
            subprocess.run(["terraform", "plan", "-input=false", f"-out={plan_file}"], cwd=directory, check=True, capture_output=True)
            result = subprocess.run(["terraform", "show", "-json", plan_file], cwd=directory, check=True, capture_output=True, text=True)
            return result.stdout
        finally:
            import os
            try:
                os.unlink(plan_file)
            except OSError:
                pass
