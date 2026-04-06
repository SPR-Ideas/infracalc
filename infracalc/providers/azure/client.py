"""
Azure Retail Prices API client.

Public API — no authentication required.
https://prices.azure.com/api/retail/prices
"""
import requests
from typing import Any

PRICES_API   = "https://prices.azure.com/api/retail/prices"
HOURS_PER_MONTH = 730  # Azure standard


class PricesClient:
    """
    Thin wrapper around the Azure Retail Prices API with in-memory caching.

    All OData filter strings are cached so repeated queries within a single
    estimation run cost zero extra network round-trips.
    """

    def __init__(self, currency: str = "USD"):
        self.currency = currency
        self.session  = requests.Session()
        self.session.headers.update({"User-Agent": "infracalc/2.0"})
        self._cache: dict[str, list[dict]] = {}

    def query(self, odata_filter: str) -> list[dict]:
        """Fetch all pages for the given OData filter, with caching."""
        if odata_filter in self._cache:
            return self._cache[odata_filter]

        items: list[dict] = []
        url    = PRICES_API
        params: dict[str, Any] = {
            "$filter":    odata_filter,
            "currencyCode": self.currency,
            "api-version": "2023-01-01-preview",
        }

        while url:
            resp = self.session.get(url, params=params, timeout=15)
            resp.raise_for_status()
            data = resp.json()
            items.extend(data.get("Items", []))
            url    = data.get("NextPageLink")
            params = {}  # next-page URL already has params baked in

        self._cache[odata_filter] = items
        return items

    def get_items(self, odata_filter: str) -> list[dict]:
        """Return Consumption (PAYG) items for the filter, excluding DevTest."""
        items = self.query(odata_filter + " and priceType eq 'Consumption'")
        return [i for i in items if i.get("type") != "DevTest"]

    def lowest_consumption_price(self, odata_filter: str) -> float | None:
        """Return the lowest Consumption unit price, or None if no match."""
        items = self.get_items(odata_filter)
        if not items:
            return None
        return min(float(i["retailPrice"]) for i in items)
