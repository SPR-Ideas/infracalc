"""
Azure resource pricers.

PRICERS maps lowercase ARM resource types to pricer functions.
Each pricer: (arm_dict, PricesClient, region_str) -> cost_dict

FREE_RESOURCES is a set of types that are always $0.
"""
from infracalc.providers.azure.pricers.compute   import price_virtual_machine, price_vmss, price_disk
from infracalc.providers.azure.pricers.storage   import price_storage_account
from infracalc.providers.azure.pricers.network   import (
    price_load_balancer, price_public_ip, price_app_gateway, price_firewall, price_cdn,
    price_private_endpoint, price_private_dns_zone,
    price_bastion, price_vpn_gateway, price_nat_gateway, price_ddos_protection_plan,
    price_traffic_manager,
)
from infracalc.providers.azure.pricers.database  import (
    price_sql_database, price_redis, price_postgresql_flexible,
    price_mysql_flexible, price_cosmosdb, price_cosmosdb_sql_database, price_sql_elastic_pool,
    price_databricks_workspace, price_synapse_workspace, price_eventgrid_topic,
    price_sql_managed_instance,
)
from infracalc.providers.azure.pricers.containers import price_aks, price_aks_node_pool, price_container_registry
from infracalc.providers.azure.pricers.messaging  import price_servicebus, price_eventhub, price_eventhub_cluster
from infracalc.providers.azure.pricers.platform   import (
    price_app_service_plan, price_app_insights, price_apim,
    price_logic_app, price_signalr, price_batch_account,
    price_app_configuration, price_keyvault, price_log_analytics_workspace,
    price_cognitive_services, price_search_service, price_stream_analytics,
)

PRICERS: dict = {
    "microsoft.compute/virtualmachines":              price_virtual_machine,
    "microsoft.compute/virtualmachinescalesets":      price_vmss,
    "microsoft.compute/disks":                        price_disk,
    "microsoft.storage/storageaccounts":              price_storage_account,
    "microsoft.sql/servers/databases":                price_sql_database,
    "microsoft.web/serverfarms":                      price_app_service_plan,
    "microsoft.containerservice/managedclusters":     price_aks,
    "microsoft.cache/redis":                          price_redis,
    "microsoft.network/loadbalancers":                price_load_balancer,
    "microsoft.network/publicipaddresses":            price_public_ip,
    "microsoft.network/applicationgateways":          price_app_gateway,
    "microsoft.network/azurefirewalls":               price_firewall,
    "microsoft.keyvault/vaults":                      price_keyvault,
    "microsoft.cdn/profiles":                         price_cdn,
    "microsoft.dbforpostgresql/flexibleservers":      price_postgresql_flexible,
    "microsoft.dbformysql/flexibleservers":           price_mysql_flexible,
    "microsoft.documentdb/databaseaccounts":          price_cosmosdb,
    "microsoft.servicebus/namespaces":                price_servicebus,
    "microsoft.eventhub/namespaces":                  price_eventhub,
    "microsoft.containerregistry/registries":         price_container_registry,
    "microsoft.insights/components":                  price_app_insights,
    "microsoft.apimanagement/service":                price_apim,
    "microsoft.logic/workflows":                      price_logic_app,
    "microsoft.signalrservice/signalr":               price_signalr,
    "microsoft.batch/batchaccounts":                  price_batch_account,
    "microsoft.appconfiguration/configurationstores": price_app_configuration,
    # Network — previously mis-classified as free
    "microsoft.network/privateendpoints":             price_private_endpoint,
    "microsoft.network/privatednszones":              price_private_dns_zone,
    # Network extras
    "microsoft.network/bastionhosts":                 price_bastion,
    "microsoft.network/virtualnetworkgateways":       price_vpn_gateway,
    "microsoft.network/natgateways":                  price_nat_gateway,
    "microsoft.network/ddosprotectionplans":          price_ddos_protection_plan,
    # AKS extra node pool (Terraform only — azurerm_kubernetes_cluster_node_pool)
    "microsoft.containerservice/managedclusters/agentpools": price_aks_node_pool,
    # Log Analytics — workspace is free but note flags data ingestion costs
    "microsoft.operationalinsights/workspaces":       price_log_analytics_workspace,
    # Database extras
    "microsoft.documentdb/databaseaccounts/sqldatabases": price_cosmosdb_sql_database,
    "microsoft.sql/servers/elasticpools":             price_sql_elastic_pool,
    # Messaging extras
    "microsoft.eventhub/clusters":                    price_eventhub_cluster,
    # Analytics (workspace = free; compute billed per usage)
    "microsoft.databricks/workspaces":                price_databricks_workspace,
    "microsoft.synapse/workspaces":                   price_synapse_workspace,
    # Event Grid
    "microsoft.eventgrid/topics":                     price_eventgrid_topic,
    # AI / Cognitive Services
    "microsoft.cognitiveservices/accounts":           price_cognitive_services,
    # Azure AI Search
    "microsoft.search/searchservices":                price_search_service,
    # Stream Analytics
    "microsoft.streamanalytics/streamingjobs":        price_stream_analytics,
    # Traffic Manager
    "microsoft.network/trafficmanagerprofiles":       price_traffic_manager,
    # SQL Managed Instance
    "microsoft.sql/managedinstances":                 price_sql_managed_instance,
}

FREE_RESOURCES: set = {
    "microsoft.network/virtualnetworks",
    "microsoft.network/networksecuritygroups",
    "microsoft.network/routetables",
    "microsoft.resources/resourcegroups",
    "microsoft.authorization/roleassignments",
    "microsoft.insights/diagnosticsettings",
    # SQL server container — databases inside it are priced, not the server itself
    "microsoft.sql/servers",
    # Removed from FREE_RESOURCES (have real costs — now in PRICERS above):
    #   microsoft.network/privateendpoints   → $0.01/hr each
    #   microsoft.network/privatednszones    → $0.50/zone/month
    #   microsoft.operationalinsights/workspaces → $0 but flags ingestion cost in note
}

__all__ = ["PRICERS", "FREE_RESOURCES"]
