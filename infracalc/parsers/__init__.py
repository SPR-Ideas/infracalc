"""
Parser registry — maps format names and file signatures to parser classes.

Auto-detection order:
  .bicep extension              → BicepParser
  .json with ARM $schema        → ARMParser
  .json with terraform_version  → TerraformParser
  directory with .tf files      → TerraformParser (will shell out terraform plan)
"""
from infracalc.parsers.arm import ARMParser
from infracalc.parsers.bicep import BicepParser
from infracalc.parsers.terraform import TerraformParser

PARSERS: dict[str, type] = {
    "arm":       ARMParser,
    "bicep":     BicepParser,
    "terraform": TerraformParser,
}

__all__ = ["ARMParser", "BicepParser", "TerraformParser", "PARSERS", "detect_format"]


def detect_format(path: str) -> str:
    """
    Infer template format from file extension and content.
    Returns one of: "arm", "bicep", "terraform".
    Raises ValueError if format cannot be determined.
    """
    import json
    import os

    # Directory → Terraform HCL workspace
    if os.path.isdir(path):
        tf_files = [f for f in os.listdir(path) if f.endswith(".tf")]
        if tf_files:
            return "terraform"
        raise ValueError(f"Directory '{path}' contains no .tf files")

    ext = os.path.splitext(path)[1].lower()

    if ext == ".bicep":
        return "bicep"

    if ext in (".tf",):
        return "terraform"

    if ext == ".json":
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            raise ValueError(f"Cannot parse '{path}' as JSON")

        # Terraform plan JSON
        if "terraform_version" in data or "planned_values" in data or "resource_changes" in data:
            return "terraform"

        # ARM template
        schema = data.get("$schema", "")
        if "management.azure.com" in schema or "schema.management.azure.com" in schema:
            return "arm"
        # ARM template without $schema but has typical ARM fields
        if "resources" in data and ("parameters" in data or "variables" in data):
            return "arm"

        raise ValueError(
            f"Cannot determine template format for '{path}'. "
            "Use --format arm|bicep|terraform to specify explicitly."
        )

    raise ValueError(
        f"Unrecognised file extension '{ext}'. "
        "Use --format arm|bicep|terraform to specify explicitly."
    )
