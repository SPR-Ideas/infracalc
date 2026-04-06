"""
Bicep template parser.

Bicep compiles 1:1 to ARM JSON via `az bicep build`. This parser is a thin
shim: it shells out to the Azure CLI to compile the Bicep file, then delegates
all parsing to ARMParser. Zero pricing logic lives here.

Requirements:
    - Azure CLI (`az`) must be installed and on PATH.
    - The `bicep` extension must be installed: `az bicep install`.

If `az bicep` is not available, the parser raises a clear RuntimeError with
installation instructions rather than a cryptic subprocess error.
"""
import json
import subprocess
import shutil
from typing import Optional

from infracalc.models.resource import NormalizedResource
from infracalc.parsers.base import BaseParser
from infracalc.parsers.arm import ARMParser


class BicepParser(BaseParser):
    """Compiles a .bicep file to ARM JSON, then delegates to ARMParser."""

    def parse(
        self,
        path: str,
        params: Optional[dict] = None,
        location: str = "eastus",
    ) -> list[NormalizedResource]:
        self._check_az_bicep()
        arm_json_str = self._compile(path)
        template = json.loads(arm_json_str)
        arm_parser = ARMParser()
        return arm_parser.parse_dict(template, params, location)

    # ── Helpers ────────────────────────────────────────────────────────────────

    @staticmethod
    def _check_az_bicep() -> None:
        """Verify az and az bicep are available; raise with helpful message if not."""
        if not shutil.which("az"):
            raise RuntimeError(
                "Azure CLI ('az') not found on PATH.\n"
                "Install it from: https://learn.microsoft.com/en-us/cli/azure/install-azure-cli\n"
                "Then run: az bicep install"
            )
        # Quick check: 'az bicep version' exits 0 if bicep extension is installed
        result = subprocess.run(
            ["az", "bicep", "version"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Azure CLI Bicep extension not installed.\n"
                "Run: az bicep install"
            )

    @staticmethod
    def _compile(path: str) -> str:
        """
        Run `az bicep build --file <path> --stdout` and return the ARM JSON string.
        Raises RuntimeError on compilation failure with the compiler's error output.
        """
        result = subprocess.run(
            ["az", "bicep", "build", "--file", path, "--stdout"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"Bicep compilation failed for '{path}':\n{result.stderr}"
            )
        return result.stdout
