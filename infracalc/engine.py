"""
InfraCalc estimation engine.

Wires together: parser → NormalizedResource list → provider.estimate() → formatter.
"""
from typing import Optional
from colorama import Fore, Style, init as colorama_init

from infracalc.parsers import PARSERS, detect_format
from infracalc.providers.azure.provider import AzureProvider
from infracalc.providers.aws.provider import AWSProvider
from infracalc.output import FORMATTERS

colorama_init(autoreset=True)


def _fmt_cost_inline(val, currency: str) -> str:
    symbols = {"USD":"$","EUR":"€","GBP":"£","JPY":"¥","INR":"₹"}
    sym = symbols.get(currency, currency + " ")
    if val is None:  return "N/A"
    if val == 0.0:   return "Free"
    return f"{sym}{val:,.2f}/mo"


def _detect_cloud(resources: list) -> str:
    """Infer cloud provider from the parsed resources."""
    for r in resources:
        if r.cloud in ("aws", "azure"):
            return r.cloud
    return "azure"


def run(
    template_path:   str,
    params_path:     Optional[str],
    region:          Optional[str],
    currency:        str,
    template_format: Optional[str],
    out_format:      str,
    output_file:     Optional[str],
    provider:        Optional[str] = None,
):
    """
    Full estimation pipeline:
      1. Detect / use specified template format
      2. Parse template → List[NormalizedResource]
      3. Auto-detect cloud provider (or use --provider override)
      4. Price each resource via the appropriate provider
      5. Render results with the chosen formatter
    """
    import os, json

    # ── Step 1: resolve parser ──────────────────────────────────────────────────
    fmt         = template_format or detect_format(template_path)
    parser      = PARSERS[fmt]()

    # ── Step 2: load optional params ───────────────────────────────────────────
    params = None
    if params_path:
        with open(params_path, "r", encoding="utf-8") as f:
            params = json.load(f)

    # ── Step 3: parse (use a neutral default region; provider refines it below) ─
    source_name    = os.path.basename(template_path)
    parse_region   = region or "eastus"

    print(Fore.CYAN + Style.BRIGHT + "\n  InfraCalc v2 — Multi-Format Infrastructure Cost Estimator")
    print(Fore.CYAN + f"  Template : {template_path}  [{fmt.upper()}]")
    print(Fore.CYAN + f"  Currency : {currency}")

    resources = parser.parse(template_path, params, parse_region)
    print(Fore.CYAN + f"  Resources: {len(resources)}")

    # ── Step 4: resolve provider + effective region ─────────────────────────────
    cloud = provider or _detect_cloud(resources)
    if cloud == "aws":
        effective_region = region or "us-east-1"
        provider_obj     = AWSProvider(currency)
        cloud_label      = "AWS"
    else:
        effective_region = region or "eastus"
        provider_obj     = AzureProvider(currency)
        cloud_label      = "Azure"

    print(Fore.CYAN + f"  Provider : {cloud_label}  |  Region: {effective_region}\n")

    # ── Step 5: price each resource ─────────────────────────────────────────────
    results: list[dict] = []
    for res in resources:
        # Inject the effective region into each resource if not already set
        if not res.location or res.location == "eastus" and cloud == "aws":
            res.location = effective_region

        print(Fore.WHITE + f"  Pricing  {res.type}/{res.name} ...", end="", flush=True)
        result = provider_obj.estimate(res)
        results.append(result)

        if result["monthly"] is None:
            print(Fore.YELLOW + " N/A")
        elif result["monthly"] == 0.0:
            print(Fore.CYAN + " Free")
        else:
            print(Fore.GREEN + f" {_fmt_cost_inline(result['monthly'], currency)}")

    # ── Step 6: render ──────────────────────────────────────────────────────────
    FormatterClass = FORMATTERS.get(out_format, FORMATTERS["table"])
    FormatterClass().render(results, currency, effective_region, source_name, output_file=output_file)
