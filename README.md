# InfraCalc — Cloud Infrastructure Cost Estimator

Estimate the monthly cost of your cloud infrastructure **before you deploy** — directly from IaC templates. No cloud login, no credentials required.

> **Current support:** Azure (45 pricers, ~98 resource types) — AWS and GCP providers are on the roadmap.

---

## Features

- **Multi-format** — ARM JSON, Bicep, and Terraform plan JSON
- **No auth required** — uses public cloud pricing APIs
- **Live prices** — fetched per region at runtime, no stale rate tables
- **45 active pricers** across Compute, Databases, Networking, Containers, AI/Search, Messaging, and more
- **Output formats** — pretty table, JSON, or CSV
- **Extensible** — provider/pricer architecture designed for multi-cloud from the ground up

---

## Quick Start

```bash
# Install
pip install infracalc

# Estimate from a Terraform plan
terraform plan -out tfplan
terraform show -json tfplan > tfplan.json
infracalc tfplan.json --format terraform

# Estimate from an ARM template
infracalc templates/webapp_stack.json

# Estimate from a Bicep file (requires az bicep)
infracalc infra/main.bicep --location westus2

# Export to CSV
infracalc tfplan.json --format terraform --output-format csv --output estimate.csv
```

---

## Installation

**From PyPI (recommended):**
```bash
pip install infracalc
```

**From source:**
```bash
git clone https://github.com/your-org/infracalc.git
cd infracalc
pip install -e .
```

**Requirements:** Python 3.10+

---

## Example Output

```
  InfraCalc Estimate — tfplan.json
  Region: eastus  |  Currency: USD
  ──────────────────────────────────────────────────────────────────────────────

  Resource Name   Type                                   Est. Monthly (USD)
  ─────────────── ────────────────────────────────────── ──────────────────
  plan            Microsoft.Web/serverfarms              $919.80
  cache           Microsoft.Cache/Redis                  $100.74
  db              Microsoft.Sql/servers/databases         $72.60
  lb              Microsoft.Network/loadBalancers          $18.25
  appinsights     Microsoft.Insights/components            $11.50
  sb              Microsoft.ServiceBus/namespaces           $9.81
  sql_pe          Microsoft.Network/privateEndpoints        $7.30
  lb_pip          Microsoft.Network/publicIPAddresses       $3.65
  kv              Microsoft.KeyVault/vaults                 $0.30
  rg, vnet, ...   (free resources)                         Free

  Estimated Total: $1,144.45 / month
```

---

## CLI Reference

```
infracalc <template> [options]

Arguments:
  template              Path to an ARM .json, .bicep, or Terraform plan .json

Options:
  -f, --format          Force format: arm | bicep | terraform (auto-detected)
  -p, --params          Path to parameters file (ARM)
  -l, --location        Cloud region / location (default: eastus)
  -c, --currency        Currency code: USD EUR GBP ... (default: USD)
  -o, --output-format   Output: table | json | csv (default: table)
      --output          Save output to file
```

---

## Supported Providers & Resource Types

### ☁️ Azure *(current)*

| Category | Resources |
|---|---|
| **Compute** | Virtual Machines, Scale Sets, Managed Disks |
| **App/Web** | App Service Plans, Web Apps, API Management, CDN, Logic Apps |
| **Containers** | AKS, AKS Node Pools, Container Registry |
| **Databases** | SQL Database, SQL Managed Instance, SQL Elastic Pool, PostgreSQL Flexible, MySQL Flexible, CosmosDB, Redis |
| **Networking** | Load Balancer, Public IP, Application Gateway, Firewall, VPN Gateway, Bastion, NAT Gateway, Private Endpoint, Private DNS, DDoS Protection, Traffic Manager |
| **Storage** | Storage Accounts |
| **Messaging** | Service Bus, Event Hub, Event Hub Cluster, Event Grid |
| **AI / Search** | Cognitive Services, Azure AI Search, Stream Analytics |
| **Monitoring** | Application Insights, Log Analytics Workspace, App Configuration |
| **Security** | Key Vault |
| **Analytics** | Databricks, Synapse, CosmosDB SQL Database |

> 45 active pricers · ~98 recognized Terraform resource types

### 🔜 Roadmap

| Provider | Status |
|---|---|
| **AWS** | Planned |
| **GCP** | Planned |

---

## Accuracy

Prices are fetched live from provider pricing APIs using exact SKU identifiers. Validated against the official [Infracost CLI](https://www.infracost.io/) — estimates are within **2–5%** for most resource types.

Known limitations:
- Usage-based charges (egress, requests, storage transactions) are estimated or excluded
- Some resources are usage-only (Traffic Manager, Event Grid) and return $0 fixed cost

---

## Supported Input Formats

### Terraform Plan JSON
```bash
terraform init && terraform plan -out tfplan
terraform show -json tfplan > tfplan.json
infracalc tfplan.json --format terraform
```

### ARM Template
```bash
infracalc templates/webapp_stack.json --params params.json --location eastus
```

### Bicep
```bash
infracalc infra/main.bicep --location westus2
# Requires: az bicep install
```

---

## Sample Templates

The `templates/` directory contains ready-to-run examples:

| File | Description |
|---|---|
| `templates/arm/webapp_stack.json` | Web app + SQL + Redis + Service Bus |
| `templates/arm/aks_microservices.json` | AKS cluster with node pools |
| `templates/arm/data_platform.json` | Databricks + Synapse + CosmosDB |
| `templates/arm/vm_tier.json` | Multi-tier VM deployment |
| `templates/terraform/sample1.json` — `sample14.json` | Terraform plan samples (14 scenarios) |

---

---

## License

[MIT](LICENSE)
