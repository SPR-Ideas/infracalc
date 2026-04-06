"""Colorized table output using tabulate."""
try:
    from tabulate import tabulate
    from colorama import Fore, Style, init as colorama_init
    colorama_init(autoreset=True)
    _HAS_DEPS = True
except ImportError:
    _HAS_DEPS = False


def _fmt_cost(val, currency: str) -> str:
    symbols = {"USD":"$","EUR":"€","GBP":"£","JPY":"¥","INR":"₹"}
    sym = symbols.get(currency, currency + " ")
    if val is None:  return "N/A"
    if val == 0.0:   return "Free"
    return f"{sym}{val:,.2f}"


class TableFormatter:
    def render(self, results: list[dict], currency: str, region: str, source: str, output_file=None):
        if not _HAS_DEPS:
            raise RuntimeError("tabulate and colorama are required for table output. Run: pip install -r requirements.txt")

        priced   = [r for r in results if r["monthly"] is not None]
        unpriced = [r for r in results if r["monthly"] is None]
        total    = sum(r["monthly"] for r in priced)

        rows = []
        for r in sorted(results, key=lambda x: x["monthly"] or -1, reverse=True):
            rows.append([r["name"], r["type"], _fmt_cost(r["monthly"], currency), r["notes"]])

        print()
        print(Fore.CYAN + Style.BRIGHT + f"  InfraCalc Estimate — {source}")
        print(Fore.CYAN + f"  Region: {region}  |  Currency: {currency}")
        print(Fore.CYAN + "  " + "─" * 90)
        print(tabulate(rows, headers=["Resource Name","Type",f"Est. Monthly ({currency})","Notes"], tablefmt="rounded_outline"))
        print()
        print(Fore.GREEN + Style.BRIGHT + f"  Estimated Total (priced resources): {_fmt_cost(total, currency)} / month")
        if unpriced:
            print(Fore.YELLOW + f"  {len(unpriced)} resource(s) could not be priced (marked N/A above).")
        print()

        if output_file:
            from infracalc.output.csv_fmt import CsvFormatter
            CsvFormatter().render(results, currency, region, source, output_file=output_file, print_stdout=False)
            print(Fore.GREEN + f"  Saved to: {output_file}")
