"""
AWS Price List API client.

Public API — no authentication required.
https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/{service}/current/{region}/index.json

Design:
  - First call for a (service, region) pair downloads the full pricing JSON.
  - A slim extracted version (attrs + on-demand price per SKU) is cached to
    ~/.infracalc/cache/aws/{service}/{region}.slim.json with a 7-day TTL.
  - Subsequent calls within the TTL skip the download entirely.
  - Raw files are deleted after extraction to save disk space.

EC2 pricing files can be ~400MB; S3/Lambda are <1MB. The slim files are
typically 1-5MB regardless of service, making subsequent runs fast.
"""
import json
import requests
from datetime import datetime, timedelta
from pathlib import Path

HOURS_PER_MONTH = 730  # standard industry assumption (365.25 / 12 * 24)
BASE_URL  = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws"
CACHE_DIR = Path.home() / ".infracalc" / "cache" / "aws"
CACHE_TTL = timedelta(days=7)


class AWSPricingClient:
    """
    Thin wrapper around the AWS Price List bulk-download API.

    Downloads per-service, per-region pricing files once, extracts a compact
    slim JSON, and caches it locally. All subsequent lookups use the slim file.
    In-memory caching ensures each (service, region) file is loaded only once
    per process invocation.
    """

    def __init__(self, currency: str = "USD"):
        self.currency = currency
        self._mem: dict[tuple, dict] = {}
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "infracalc/2.0"

    # ── Cache path helpers ─────────────────────────────────────────────────────

    @staticmethod
    def _slim_path(service: str, region: str) -> Path:
        return CACHE_DIR / service / f"{region}.slim.json"

    @staticmethod
    def _meta_path(service: str, region: str) -> Path:
        return CACHE_DIR / service / f"{region}.meta.json"

    # ── Cache validity ─────────────────────────────────────────────────────────

    def _is_valid(self, service: str, region: str) -> bool:
        slim = self._slim_path(service, region)
        meta = self._meta_path(service, region)
        if not slim.exists() or not meta.exists():
            return False
        fetched_at = datetime.fromisoformat(json.loads(meta.read_text())["fetched_at"])
        return datetime.utcnow() - fetched_at < CACHE_TTL

    # ── Download + slim extraction ─────────────────────────────────────────────

    def _fetch_and_slim(self, service: str, region: str) -> None:
        """Stream-download pricing JSON, extract slim version, save to cache."""
        url = f"{BASE_URL}/{service}/current/{region}/index.json"
        raw_path = CACHE_DIR / service / f"{region}.raw.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)

        print(f"\n  [InfraCalc] Downloading AWS {service} pricing for {region}...")
        print(f"  (Cached for 7 days — larger services like EC2 may take ~30s)")

        resp = self.session.get(url, timeout=300, stream=True)
        if resp.status_code == 404:
            raise ValueError(f"AWS pricing not available for {service} in {region}")
        resp.raise_for_status()

        downloaded = 0
        with open(raw_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=65_536):
                f.write(chunk)
                downloaded += len(chunk)
                mb = downloaded // (1024 * 1024)
                if mb > 0 and downloaded % (20 * 1024 * 1024) < 65_536:
                    print(f"  {mb}MB downloaded...", flush=True)

        print(f"  Processing pricing data...", flush=True)

        with open(raw_path, encoding="utf-8") as f:
            data = json.load(f)

        slim = self._extract_slim(data)
        self._slim_path(service, region).write_text(json.dumps(slim))
        self._meta_path(service, region).write_text(
            json.dumps({"fetched_at": datetime.utcnow().isoformat(), "service": service, "region": region})
        )

        raw_path.unlink()  # delete 400MB raw file — slim is all we need
        print(f"  Cached to ~/.infracalc/cache/aws/{service}/. Subsequent runs are instant.\n")

    @staticmethod
    def _extract_slim(data: dict) -> dict:
        """
        Flatten full pricing JSON into {sku: {attrs, price, family}} dict.
        Keeps only SKUs that have an on-demand USD price > 0.
        """
        products   = data.get("products", {})
        on_demand  = data.get("terms", {}).get("OnDemand", {})
        slim: dict = {}

        for sku, product in products.items():
            sku_terms = on_demand.get(sku, {})
            prices = [
                float(dim["pricePerUnit"].get("USD", 0) or 0)
                for term in sku_terms.values()
                for dim in term.get("priceDimensions", {}).values()
                if float(dim.get("pricePerUnit", {}).get("USD", 0) or 0) > 0
            ]
            if not prices:
                continue
            slim[sku] = {
                "attrs":  product.get("attributes", {}),
                "price":  min(prices),
                "family": product.get("productFamily", ""),
            }
        return slim

    # ── Public query interface ─────────────────────────────────────────────────

    def _load(self, service: str, region: str) -> dict:
        key = (service, region)
        if key not in self._mem:
            if not self._is_valid(service, region):
                self._fetch_and_slim(service, region)
            self._mem[key] = json.loads(self._slim_path(service, region).read_text())
        return self._mem[key]

    def get_products(
        self,
        service: str,
        region: str,
        attr_filters: dict[str, str],
        product_family: str | None = None,
    ) -> list[tuple[str, dict]]:
        """Return all (sku, item) pairs matching every attr_filter value."""
        slim = self._load(service, region)
        results = []
        for sku, item in slim.items():
            if product_family and item.get("family") != product_family:
                continue
            attrs = item["attrs"]
            if all(attrs.get(k) == v for k, v in attr_filters.items()):
                results.append((sku, item))
        return results

    def get_ondemand_price(
        self,
        service: str,
        region: str,
        attr_filters: dict[str, str],
        product_family: str | None = None,
    ) -> float | None:
        """Return the lowest on-demand hourly price matching the filters, or None."""
        products = self.get_products(service, region, attr_filters, product_family)
        return min(item["price"] for _, item in products) if products else None
