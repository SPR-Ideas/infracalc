"""
InfraCalc CLI entry point.

Usage:
    python -m infracalc template.json
    python -m infracalc template.bicep
    python -m infracalc plan.json --format terraform
    python -m infracalc template.json --params params.json --location westus2
    python -m infracalc template.json --output-format csv --output estimate.csv
"""
import argparse
import sys

try:
    from colorama import Fore, init as colorama_init
    colorama_init(autoreset=True)
except ImportError:
    class Fore:  # noqa
        RED = ""


def main():
    parser = argparse.ArgumentParser(
        prog="infracalc",
        description="Estimate cloud infrastructure cost from IaC templates before provisioning.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Template formats supported:
  ARM JSON   — Azure Resource Manager templates
  Bicep      — Azure Bicep (requires: az bicep install)
  Terraform  — Terraform plan JSON (terraform show -json tfplan > plan.json)

Examples:
  python -m infracalc templates/webapp_stack.json
  python -m infracalc templates/webapp_stack.json --params params.json
  python -m infracalc template.bicep --location westus2 --currency EUR
  python -m infracalc plan.json --format terraform
  python -m infracalc plan.json --output-format csv --output estimate.csv
  python -m infracalc plan.json --output-format json
        """,
    )
    parser.add_argument("template",
                        help="Path to template file (ARM .json, .bicep, Terraform plan .json, or .tf directory)")
    parser.add_argument("--format",        "-f",  dest="template_format",
                        choices=["arm","bicep","terraform"],
                        help="Force template format (auto-detected if omitted)")
    parser.add_argument("--provider",      "-P",
                        choices=["azure","aws"],
                        help="Cloud provider (auto-detected from resource types if omitted)")
    parser.add_argument("--params",        "-p",
                        help="Path to parameters file (ARM params JSON or flat key=value JSON)")
    parser.add_argument("--location",      "-l",  default=None,
                        help="Cloud region (default: eastus for Azure, us-east-1 for AWS)")
    parser.add_argument("--currency",      "-c",  default="USD",
                        help="Currency code, e.g. USD EUR GBP (default: USD)")
    parser.add_argument("--output-format", "-o",  dest="out_format",
                        choices=["table","json","csv"], default="table",
                        help="Output format (default: table)")
    parser.add_argument("--output",              dest="output_file",
                        help="Save output to file")

    args = parser.parse_args()

    try:
        from infracalc.engine import run
        run(
            template_path    = args.template,
            params_path      = args.params,
            region           = args.location,
            currency         = args.currency,
            template_format  = args.template_format,
            out_format       = args.out_format,
            output_file      = args.output_file,
            provider         = args.provider,
        )
    except FileNotFoundError as e:
        print(Fore.RED + f"\n[ERROR] File not found: {e}\n")
        sys.exit(1)
    except ValueError as e:
        print(Fore.RED + f"\n[ERROR] {e}\n")
        sys.exit(1)
    except RuntimeError as e:
        print(Fore.RED + f"\n[ERROR] {e}\n")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n  Interrupted.")
        sys.exit(0)


if __name__ == "__main__":
    main()
