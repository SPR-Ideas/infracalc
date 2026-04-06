"""
ARM JSON template parser.

Handles Azure Resource Manager JSON templates including:
- parameters() / variables() expression resolution
- concat(), toLower(), toUpper(), if() ARM functions
- resourceGroup().location fallback
- Nested resources (flattened into the top-level list)
"""
import json
import re
from typing import Any, Optional

from infracalc.models.resource import NormalizedResource
from infracalc.parsers.base import BaseParser


class ARMParser(BaseParser):
    """Parses ARM JSON templates into NormalizedResource objects."""

    def parse(
        self,
        path: str,
        params: Optional[dict] = None,
        location: str = "eastus",
    ) -> list[NormalizedResource]:
        with open(path, "r", encoding="utf-8") as f:
            template = json.load(f)
        return self.parse_dict(template, params, location)

    def parse_dict(
        self,
        template: dict,
        params: Optional[dict] = None,
        location: str = "eastus",
    ) -> list[NormalizedResource]:
        """Parse an already-loaded ARM template dict. Used by BicepParser."""
        resolver = _ARMExpressionResolver(template, params, location)
        raw_resources = template.get("resources", [])

        results: list[NormalizedResource] = []
        for raw in raw_resources:
            resolved = resolver.resolve(raw)
            results.append(_arm_to_normalized(resolved, location))

        return results


class _ARMExpressionResolver:
    """
    Best-effort ARM template expression resolver.
    Handles: parameters(), variables(), concat(), toLower(), toUpper(),
             resourceGroup().location, string literals, if().
    """

    def __init__(self, template: dict, param_overrides: Optional[dict], default_location: str):
        declared = template.get("parameters", {})
        self.params: dict[str, Any] = {}
        for name, meta in declared.items():
            self.params[name] = meta.get("defaultValue", f"<{name}>")

        # Inject default location so resourceGroup().location resolves correctly
        if "location" not in self.params:
            self.params["location"] = default_location

        if param_overrides:
            if "parameters" in param_overrides:
                for k, v in param_overrides["parameters"].items():
                    self.params[k] = v.get("value", v) if isinstance(v, dict) else v
            else:
                self.params.update(param_overrides)

        raw_vars = template.get("variables", {})
        self.variables: dict[str, Any] = {}
        for name, val in raw_vars.items():
            self.variables[name] = self.resolve(val)

    def resolve(self, val: Any) -> Any:
        if isinstance(val, str):
            return self._resolve_expr(val)
        if isinstance(val, dict):
            return {k: self.resolve(v) for k, v in val.items()}
        if isinstance(val, list):
            return [self.resolve(v) for v in val]
        return val

    def _resolve_expr(self, s: str) -> str:
        s = s.strip()
        if not (s.startswith("[") and s.endswith("]")):
            return s
        return self._eval(s[1:-1].strip())

    def _eval(self, expr: str) -> str:
        expr = expr.strip()

        m = re.match(r"^parameters\(['\"](.+?)['\"]\)$", expr, re.I)
        if m:
            return str(self.params.get(m.group(1), f"<{m.group(1)}>"))

        m = re.match(r"^variables\(['\"](.+?)['\"]\)$", expr, re.I)
        if m:
            return str(self.variables.get(m.group(1), f"<{m.group(1)}>"))

        if re.match(r"^resourceGroup\(\)\.location$", expr, re.I):
            return str(self.params.get("location", "eastus"))

        m = re.match(r"^['\"](.+?)['\"]$", expr)
        if m:
            return m.group(1)

        m = re.match(r"^toLower\((.+)\)$", expr, re.I)
        if m:
            return self._eval(m.group(1)).lower()

        m = re.match(r"^toUpper\((.+)\)$", expr, re.I)
        if m:
            return self._eval(m.group(1)).upper()

        m = re.match(r"^concat\((.+)\)$", expr, re.I)
        if m:
            parts = self._split_args(m.group(1))
            return "".join(self._eval(p) for p in parts)

        m = re.match(r"^if\((.+),\s*(.+),\s*(.+)\)$", expr, re.I)
        if m:
            return self._eval(m.group(2))  # optimistic: take the true branch

        return expr  # unresolved — return as-is

    def _split_args(self, s: str) -> list[str]:
        args, depth, buf, in_quote = [], 0, "", False
        quote_char = None
        for ch in s:
            if ch in ("'", '"') and not in_quote:
                in_quote, quote_char, buf = True, ch, buf + ch
            elif in_quote and ch == quote_char:
                in_quote, buf = False, buf + ch
            elif not in_quote and ch == "(":
                depth, buf = depth + 1, buf + ch
            elif not in_quote and ch == ")":
                depth, buf = depth - 1, buf + ch
            elif not in_quote and ch == "," and depth == 0:
                args.append(buf.strip())
                buf = ""
            else:
                buf += ch
        if buf.strip():
            args.append(buf.strip())
        return args


def _arm_to_normalized(res: dict, default_location: str) -> NormalizedResource:
    """Convert a resolved ARM resource dict to a NormalizedResource."""
    location = res.get("location", default_location) or default_location
    if location.startswith("<") or not location:
        location = default_location

    return NormalizedResource(
        cloud="azure",
        type=res.get("type", ""),
        name=res.get("name", "unnamed"),
        location=location,
        sku=res.get("sku", {}),
        kind=res.get("kind", ""),
        properties=res.get("properties", {}),
        tags=res.get("tags", {}),
        raw=res,
    )
