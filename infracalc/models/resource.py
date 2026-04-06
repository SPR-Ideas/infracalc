"""
NormalizedResource — the canonical intermediate representation.

Every parser (ARM, Bicep, Terraform) converts its native format into this
dataclass. Every pricer consumes only this type — neither layer knows about
the other's format.
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class NormalizedResource:
    """
    Cloud-agnostic resource representation produced by all parsers.

    Fields:
        cloud      : Cloud provider identifier — "azure" (default) or "aws" (future).
        type       : Resource type in ARM notation, e.g. "Microsoft.Compute/virtualMachines".
                     Terraform parser maps azurerm_* → ARM notation before populating this.
        name       : Resource display name.
        location   : Deployment region (e.g. "eastus"). May be empty for global resources.
        sku        : SKU / size string extracted from the template (e.g. "Standard_D4s_v3").
        kind       : Resource sub-kind where applicable (e.g. "StorageV2", "web").
        properties : Normalized dict of resource-specific fields, shaped like ARM `properties`.
                     Pricer functions read from this dict using ARM field paths so they work
                     identically whether the source was ARM, Bicep, or Terraform.
        tags       : Key-value tags from the template (informational only).
        raw        : Original resource dict before normalization (for debugging / fallback).
    """
    cloud:      str             = "azure"
    type:       str             = ""
    name:       str             = ""
    location:   str             = ""
    sku:        dict            = field(default_factory=dict)
    kind:       str             = ""
    properties: dict            = field(default_factory=dict)
    tags:       dict            = field(default_factory=dict)
    raw:        dict            = field(default_factory=dict)

    def to_arm_dict(self) -> dict:
        """
        Return an ARM-shaped dict so existing pricer functions can consume this
        resource without modification.  Pricers call res.get("properties", {}),
        res.get("sku", {}), res.get("kind"), etc. — all of which this satisfies.
        """
        return {
            "name":       self.name,
            "type":       self.type,
            "location":   self.location,
            "kind":       self.kind,
            "sku":        self.sku,
            "properties": self.properties,
            "tags":       self.tags,
        }
