"""Azure container resource pricers: AKS, Container Registry."""
from infracalc.providers.azure.client import PricesClient, HOURS_PER_MONTH
from infracalc.providers.azure.pricers.compute import _vm_sku_name, _vm_price_by_os


def _result(res, monthly, notes):
    return {"name": res.get("name","unnamed"), "type": res.get("type",""), "monthly": monthly, "notes": notes}


def _aks_os_disk_price(client: PricesClient, region: str, disk_size_gb: int = 128) -> float:
    """
    Return the monthly cost of a single AKS node OS disk (Premium SSD LRS).
    AKS default OS disk is 128 GB → P10 tier.  Looks up live price from the
    Azure Retail Prices API; falls back to 0 on lookup failure.
    """
    # 128 GB OS disk maps to P10 (up to 128 GiB).  Larger custom sizes would
    # map to higher tiers, but default AKS nodes always use 128 GB.
    disk_sku = "P10 LRS"
    f = (f"armRegionName eq '{region}' and serviceName eq 'Storage' and "
         f"skuName eq '{disk_sku}' and meterName eq '{disk_sku} Disk' and "
         f"contains(productName, 'Premium SSD Managed Disks')")
    price = client.lowest_consumption_price(f)
    return price or 0.0


def price_aks(res: dict, client: PricesClient, region: str) -> dict:
    props       = res.get("properties", {})
    agent_pools = props.get("agentPoolProfiles", [])
    disk_price  = _aks_os_disk_price(client, region)
    total       = 0.0
    notes_parts = []
    for pool in agent_pools:
        vm_size   = pool.get("vmSize", "Standard_DS2_v2")
        count     = int(pool.get("count", 1))
        sku_name  = _vm_sku_name(vm_size)
        vm_price  = _vm_price_by_os(client, region, sku_name, is_windows=False)
        if vm_price:
            total += vm_price * HOURS_PER_MONTH * count
        total += disk_price * count  # OS disk per node (P10 LRS, 128 GB)
        notes_parts.append(f"{pool.get('name','pool')}:{vm_size}x{count}")
    monthly = round(total, 4) if total else None
    return _result(res, monthly, "Pools=" + (", ".join(notes_parts) or "default") + " (incl. OS disk)")


def price_aks_node_pool(res: dict, client: PricesClient, region: str) -> dict:
    """
    Microsoft.ContainerService/managedClusters/agentPools — AKS extra node pool.
    Terraform azurerm_kubernetes_cluster_node_pool defines additional pools separately
    from the cluster resource. Each pool is priced at standard Linux VM rates × node count
    plus OS managed disk cost per node (P10 LRS, 128 GB default).
    """
    props       = res.get("properties", {})
    agent_pools = props.get("agentPoolProfiles", [])
    disk_price  = _aks_os_disk_price(client, region)
    total       = 0.0
    notes_parts = []
    for pool in agent_pools:
        vm_size   = pool.get("vmSize", "Standard_DS2_v2")
        count     = int(pool.get("count", 1))
        sku_name  = _vm_sku_name(vm_size)
        vm_price  = _vm_price_by_os(client, region, sku_name, is_windows=False)
        if vm_price:
            total += vm_price * HOURS_PER_MONTH * count
        total += disk_price * count  # OS disk per node (P10 LRS, 128 GB)
        notes_parts.append(f"{pool.get('name', 'pool')}:{vm_size}×{count}")
    monthly = round(total, 4) if total else None
    return _result(res, monthly, "NodePool: " + (", ".join(notes_parts) or "default") + " (incl. OS disk)")


def price_container_registry(res: dict, client: PricesClient, region: str) -> dict:
    sku_name = res.get("sku", {}).get("name", "Basic")
    meter    = f"{sku_name} Registry Unit"
    f = (f"armRegionName eq '{region}' and serviceName eq 'Container Registry' and "
         f"skuName eq '{sku_name}' and meterName eq '{meter}'")
    price   = client.lowest_consumption_price(f)
    monthly = round(price * 30, 4) if price else None
    return _result(res, monthly, f"SKU={sku_name} (~30 days)")
