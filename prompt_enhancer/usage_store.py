"""Local numeric usage and budget store (never stores prompt text or secrets)."""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any


def resolve_usage_path() -> Path:
    """Return the path for ``usage.json``."""
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            appdata = os.environ.get("APPDATA", "") or str(Path.home())
            return Path(appdata) / "Prompt Enhancer" / "usage.json"
        xdg_data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
        return Path(xdg_data) / "prompt-enhancer" / "usage.json"
    return Path(__file__).resolve().parent.parent / "usage.json"


class UsageStore:
    """Tracks daily and monthly token/cost estimates atomically."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else resolve_usage_path()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.path.exists():
            return {"daily": {}, "monthly": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {
                    "daily": data.get("daily", {}) if isinstance(data.get("daily"), dict) else {},
                    "monthly": (
                        data.get("monthly", {}) if isinstance(data.get("monthly"), dict) else {}
                    ),
                }
        except (OSError, ValueError):
            pass
        return {"daily": {}, "monthly": {}}

    def _save(self, data: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=self.path.parent, prefix=".usage.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise

    def record(
        self,
        input_tokens: int | None,
        output_tokens: int | None,
        estimated_cost_usd: float | None,
        *,
        now: datetime | None = None,
    ) -> None:
        """Record a completed request's numeric usage."""
        ts = now or datetime.now()
        day_key = ts.strftime("%Y-%m-%d")
        month_key = ts.strftime("%Y-%m")
        data = self._load()

        for bucket_name, key in (("daily", day_key), ("monthly", month_key)):
            entry = data[bucket_name].setdefault(
                key,
                {"requests": 0, "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0},
            )
            entry["requests"] = int(entry.get("requests", 0)) + 1
            entry["input_tokens"] = int(entry.get("input_tokens", 0)) + int(input_tokens or 0)
            entry["output_tokens"] = int(entry.get("output_tokens", 0)) + int(output_tokens or 0)
            entry["estimated_cost_usd"] = round(
                float(entry.get("estimated_cost_usd", 0.0)) + float(estimated_cost_usd or 0.0),
                6,
            )
        self._save(data)

    def get_totals(self, *, now: datetime | None = None) -> tuple[float, float]:
        """Return ``(daily_estimated_usd, monthly_estimated_usd)``."""
        ts = now or datetime.now()
        data = self._load()
        day_cost = float(
            data["daily"].get(ts.strftime("%Y-%m-%d"), {}).get("estimated_cost_usd", 0.0)
        )
        month_cost = float(
            data["monthly"].get(ts.strftime("%Y-%m"), {}).get("estimated_cost_usd", 0.0)
        )
        return day_cost, month_cost

    def check_budget(
        self,
        cfg: dict[str, Any],
        projected_cost_usd: float | None,
        *,
        now: datetime | None = None,
    ) -> tuple[bool, str]:
        """Check per-request, daily, and monthly budgets.

        Returns ``(allowed, warning_message)``. ``0.0`` disables a limit.
        """
        if projected_cost_usd is None:
            return True, ""

        per_req = float(cfg.get("max_cost_per_request_usd", 0.0) or 0.0)
        if per_req > 0 and projected_cost_usd > per_req:
            return (
                False,
                f"Estimated request cost (${projected_cost_usd:.4f}) exceeds per-request limit "
                f"(${per_req:.4f}).",
            )

        day_used, month_used = self.get_totals(now=now)
        daily_limit = float(cfg.get("daily_budget_usd", 0.0) or 0.0)
        if daily_limit > 0 and (day_used + projected_cost_usd) > daily_limit:
            return (
                False,
                f"Daily budget exceeded: used ~${day_used:.4f} + est. ${projected_cost_usd:.4f} "
                f"> ${daily_limit:.4f}.",
            )

        monthly_limit = float(cfg.get("monthly_budget_usd", 0.0) or 0.0)
        if monthly_limit > 0 and (month_used + projected_cost_usd) > monthly_limit:
            return (
                False,
                f"Monthly budget exceeded: used ~${month_used:.4f} "
                f"+ est. ${projected_cost_usd:.4f} > ${monthly_limit:.4f}.",
            )

        return True, ""
