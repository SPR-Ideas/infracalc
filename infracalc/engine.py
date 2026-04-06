"""
InfraCalc estimation engine.

Wires together: parser → NormalizedResource list → provider.estimate() → formatter.
"""
from typing import Optional
from colorama import Fore, Style, init as colorama_init

from infracalc.parsers import PARSERS, detect_format
from infracalc.providers.azure.provider import AzureProvider
from infracalc.output import FORMATTERS

colorama_init(autoreset=True)


def _fmt_cost_inline(val, currency: str) -> str:
    symbols = {"USD":"$","EUR":"€","GBP":"£","JPY":"¥","INR":"₹"}
    sym = symbols.get(currency, currency + " ")
    if val is None:  return "N/A"
    if val == 0.0:   return "Free"
    return f"{sym}{val:,.2f}/mo"


def run(
    template_path: str,
    params_path:   Optional[str],
    region:        str,
    currency:      str,
    template_format: Optional[str],
    out_format:    str,
    output_file:   Optional[str],
):
    """
    Full estimation pipeline:
      1. Detect / use specified template format
      2. Parse template → List[NormalizedResource]
      3. Price each resource via AzureProvider
      4. Render results with the chosen formatter
    """
    # ── Step 1: resolve parser ──────────────────────────────────────────────────
    fmt = template_format or detect_format(template_path)
    ParserClass = PARSERS[fmt]
    parser      = ParserClass()

    # ── Step 2: load optional params ───────────────────────────────────────────
    params = None
    if params_path:
        import json
        with open(params_path, "r", encoding="utf-8") as f:
            params = json.load(f)

    # ── Step 3: parse ───────────────────────────────────────────────────────────
    import os
    source_name = os.path.basename(template_path)

    print(Fore.CYAN + Style.BRIGHT + "\n  InfraCalc v2 — Multi-Format Infrastructure Cost Estimator")
    print(Fore.CYAN + f"  Template : {template_path}  [{fmt.upper()}]")
    print(Fore.CYAN + f"  Region   : {region}")
    print(Fore.CYAN + f"  Currency : {currency}")

    resources = parser.parse(template_path, params, region)
    print(Fore.CYAN + f"  Resources: {len(resources)}")
    print()

    # ── Step 4: price ───────────────────────────────────────────────────────────
    provider = AzureProvider(currency)
    results  = []

    for res in resources:
        print(Fore.WHITE + f"  Pricing  {res.type}/{res.name} ...", end="", flush=True)
        result = provider.estimate(res)
        results.append(result)

        if result["monthly"] is None:
            print(Fore.YELLOW + " N/A")
        elif result["monthly"] == 0.0:
            print(Fore.CYAN + " Free")
        else:
            print(Fore.GREEN + f" {_fmt_cost_inline(result['monthly'], currency)}")

    # ── Step 5: render ──────────────────────────────────────────────────────────
    FormatterClass = FORMATTERS.get(out_format, FORMATTERS["table"])
    formatter      = FormatterClass()
    formatter.render(results, currency, region, source_name, output_file=output_file)
