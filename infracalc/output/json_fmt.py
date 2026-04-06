"""JSON output formatter."""
import json


class JsonFormatter:
    def render(self, results: list[dict], currency: str, region: str, source: str, output_file=None, print_stdout=True):
        output = json.dumps({
            "source":   source,
            "region":   region,
            "currency": currency,
            "resources": results,
            "total_monthly": sum(r["monthly"] for r in results if r["monthly"] is not None),
        }, indent=2, default=str)

        if print_stdout:
            print(output)

        if output_file:
            with open(output_file, "w", encoding="utf-8") as f:
                f.write(output)
