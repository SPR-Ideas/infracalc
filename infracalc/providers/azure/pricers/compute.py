"""Azure compute resource pricers: VMs, VMSS, Managed Disks."""
import re
from infracalc.providers.azure.client import PricesClient, HOURS_PER_MONTH


def _result(res: dict, monthly, notes: str) -> dict:
    return {"name": res.get("name", "unnamed"), "type": res.get("type", ""), "monthly": monthly, "notes": notes}


def _vm_sku_name(vm_size: str) -> str:
    name = re.sub(r"^Standard_", "", vm_size, flags=re.I)
    name = re.sub(r"^Basic_",    "", name,    flags=re.I)
    return name.replace("_", " ")


def _vm_price_by_os(client: PricesClient, region: str, sku_name: str, is_windows: bool) -> float | None:
    items = client.get_items(
        f"armRegionName eq '{region}' and skuName eq '{sku_name}' and serviceName eq 'Virtual Machines'"
    )
    items = [i for i in items if not any(x in i.get("skuName","") for x in ("Spot","Low Priority"))]
    items = [i for i in items if i.get("type") != "DevTest"]
    if is_windows:
        items = [i for i in items if "Windows" in i.get("productName","")]
    else:
        items = [i for i in items if "Windows" not in i.get("productName","")]
    return min(float(i["retailPrice"]) for i in items) if items else None


def _disk_monthly_cost(disk_type: str, disk_gb: int, region: str, client: PricesClient) -> float | None:
    tier_table = [
        (4,"P1","E1","S4"),(8,"P2","E2","S4"),(16,"P3","E3","S4"),(32,"P4","E4","S6"),
        (64,"P6","E6","S6"),(128,"P10","E10","S10"),(256,"P15","E15","S15"),
        (512,"P20","E20","S20"),(1024,"P30","E30","S30"),(2048,"P40","E40","S40"),
        (4096,"P50","E50","S50"),(8192,"P60","E60","S60"),(16384,"P70","E70","S70"),(32768,"P80","E80","S80"),
    ]
    disk_type_map = {
        "Premium_LRS":     ("Premium SSD Managed Disks",  "LRS", lambda r: r[1]),
        "Premium_ZRS":     ("Premium SSD Managed Disks",  "ZRS", lambda r: r[1]),
        "StandardSSD_LRS": ("Standard SSD Managed Disks", "LRS", lambda r: r[2]),
        "StandardSSD_ZRS": ("Standard SSD Managed Disks", "ZRS", lambda r: r[2]),
        "Standard_LRS":    ("Standard HDD Managed Disks", "LRS", lambda r: r[3]),
        "UltraSSD_LRS":    ("Ultra Disk",                 "LRS", lambda r: r[1]),
    }
    product_name, redundancy, tier_fn = disk_type_map.get(disk_type, ("Premium SSD Managed Disks","LRS",lambda r: r[1]))
    row  = next((r for r in tier_table if disk_gb <= r[0]), tier_table[-1])
    tier = tier_fn(row)
    sku_name = f"{tier} {redundancy}"
    meter    = f"{tier} {redundancy} Disk"
    f = (f"armRegionName eq '{region}' and productName eq '{product_name}' and "
         f"skuName eq '{sku_name}' and meterName eq '{meter}'")
    return client.lowest_consumption_price(f)


def price_virtual_machine(res: dict, client: PricesClient, region: str) -> dict:
    props      = res.get("properties", {})
    vm_size    = props.get("hardwareProfile", {}).get("vmSize", "Standard_D2s_v3")
    os_type    = props.get("storageProfile", {}).get("osDisk", {}).get("osType", "Linux")
    sku_name   = _vm_sku_name(vm_size)
    is_windows = "windows" in os_type.lower()
    price      = _vm_price_by_os(client, region, sku_name, is_windows)
    monthly    = round(price * HOURS_PER_MONTH, 4) if price else None
    disk_cfg   = props.get("storageProfile", {}).get("osDisk", {})
    disk_type  = disk_cfg.get("managedDisk", {}).get("storageAccountType", "Premium_LRS")
    disk_gb    = disk_cfg.get("diskSizeGB", 128)
    disk_cost  = _disk_monthly_cost(disk_type, disk_gb, region, client)
    notes = f"Size={vm_size}, OS={'Windows' if is_windows else 'Linux'}"
    if disk_cost:
        monthly = (monthly or 0) + disk_cost
        notes  += f", OSDisk={disk_type}({disk_gb}GB)"
    return _result(res, monthly, notes)


def price_vmss(res: dict, client: PricesClient, region: str) -> dict:
    props      = res.get("properties", {})
    profile    = props.get("virtualMachineProfile", {})
    vm_size    = profile.get("hardwareProfile", {}).get("vmSize", "Standard_D2s_v3")
    capacity   = res.get("sku", {}).get("capacity", 1)
    os_type    = profile.get("storageProfile", {}).get("osDisk", {}).get("osType", "Linux")
    sku_name   = _vm_sku_name(vm_size)
    is_windows = "windows" in os_type.lower()
    price      = _vm_price_by_os(client, region, sku_name, is_windows)
    monthly    = round(price * HOURS_PER_MONTH * int(capacity), 4) if price else None
    return _result(res, monthly, f"Size={vm_size}, Instances={capacity}, OS={'Windows' if is_windows else 'Linux'}")


def price_disk(res: dict, client: PricesClient, region: str) -> dict:
    disk_type = res.get("sku", {}).get("name", "Premium_LRS")
    disk_gb   = res.get("properties", {}).get("diskSizeGB", 128)
    monthly   = _disk_monthly_cost(disk_type, disk_gb, region, client)
    return _result(res, monthly, f"Type={disk_type}, Size={disk_gb}GB")
