"""The freshness thresholds loader (``config/freshness.yaml``)."""

from gtm_studio.adapters.freshness.config import FreshnessConfigError, load_freshness_rules

__all__ = ["FreshnessConfigError", "load_freshness_rules"]
