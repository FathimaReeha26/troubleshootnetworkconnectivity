"""Base check interface and ordered check registry."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Any

from netdiag.models import CheckResult
from netdiag.platform.base import PlatformAdapter

CHECK_ORDER: list[str] = [
    "interfaces",
    "gateway",
    "ip_reachability",
    "dns",
    "routing_mtu",
    "http",
    "proxy_vpn",
    "traceroute",
]


class BaseCheck(ABC):
    """Abstract base class for all diagnostic checks."""

    name: str = ""
    description: str = ""
    optional: bool = False

    def execute(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        """Run the check and record wall-clock duration in milliseconds."""
        start = time.perf_counter()
        result = self.run(adapter, **kwargs)
        if result.duration_ms <= 0.0:
            result.duration_ms = (time.perf_counter() - start) * 1000.0
        return result

    @abstractmethod
    def run(self, adapter: PlatformAdapter, **kwargs: Any) -> CheckResult:
        """Perform the check and return a structured CheckResult."""
