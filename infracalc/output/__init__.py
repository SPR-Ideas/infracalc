"""Output formatters registry."""
from infracalc.output.table    import TableFormatter
from infracalc.output.json_fmt import JsonFormatter
from infracalc.output.csv_fmt  import CsvFormatter

FORMATTERS: dict[str, type] = {
    "table": TableFormatter,
    "json":  JsonFormatter,
    "csv":   CsvFormatter,
}

__all__ = ["TableFormatter", "JsonFormatter", "CsvFormatter", "FORMATTERS"]
