"""Abstract base class for all template parsers."""
from abc import ABC, abstractmethod
from typing import Optional
from infracalc.models.resource import NormalizedResource


class BaseParser(ABC):
    """
    Every parser implements a single method: parse().

    Contract:
        - Accepts a path to a template file (or directory for Terraform HCL).
        - Optionally accepts parameter overrides.
        - Returns a list of NormalizedResource objects.
        - Must NOT perform any pricing logic.
        - Must NOT make network calls (except Bicep's az bicep build shell-out,
          which is a local compilation step, not a remote API call).
    """

    @abstractmethod
    def parse(
        self,
        path: str,
        params: Optional[dict] = None,
        location: str = "eastus",
    ) -> list[NormalizedResource]:
        """
        Parse a template and return normalized resources.

        Args:
            path     : Path to the template file or directory.
            params   : Optional parameter overrides (format varies by parser).
            location : Default region when the template doesn't specify one.

        Returns:
            List of NormalizedResource objects ready for pricing.
        """
        ...
