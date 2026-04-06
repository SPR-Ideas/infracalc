"""CSV output formatter."""
import csv
from io import StringIO


class CsvFormatter:
    def render(self, results: list[dict], currency: str, region: str, source: str, output_file=None, print_stdout=True):
        buf = StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Resource Name", "Type", f"Monthly Cost ({currency})", "Notes"])
        for r in results:
            writer.writerow([r["name"], r["type"], r["monthly"] if r["monthly"] is not None else "N/A", r["notes"]])
        output = buf.getvalue()

        if print_stdout:
            print(output)

        if output_file:
            with open(output_file, "w", encoding="utf-8", newline="") as f:
                f.write(output)
