"""Framework-facing services used by the Streamlit UI.

This module intentionally has no Streamlit dependency so validation and report
discovery can be unit tested without starting a web server.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path

from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.llm_clients.api_key_env import get_api_key_env


ANALYSTS = ("market", "social", "news", "fundamentals")
_TICKER_RE = re.compile(r"^[A-Za-z0-9._\-\^=+]+$")


@dataclass(frozen=True)
class RunRequest:
    ticker: str
    analysis_date: str
    asset_type: str
    analysts: tuple[str, ...]
    provider: str
    quick_model: str
    deep_model: str
    debate_rounds: int = 1
    risk_rounds: int = 1
    output_language: str = "English"
    checkpoint_enabled: bool = True
    backend_url: str | None = None
    temperature: float | None = None
    max_retries: int | None = 6


@dataclass(frozen=True)
class RunResult:
    report_file: Path
    decision: str
    metadata_file: Path


def validate_request(request: RunRequest) -> None:
    """Fail early with messages that are useful in the browser."""
    ticker = request.ticker.strip()
    if not ticker or len(ticker) > 32 or not _TICKER_RE.fullmatch(ticker):
        raise ValueError("Ticker must be 1-32 characters using letters, numbers, . _ - ^ = or +.")
    if set(ticker) == {"."}:
        raise ValueError("Ticker cannot consist only of dots.")
    try:
        requested_date = date.fromisoformat(request.analysis_date)
    except ValueError as exc:
        raise ValueError("Analysis date must use YYYY-MM-DD.") from exc
    if requested_date > date.today():
        raise ValueError("Analysis date cannot be in the future.")
    if request.asset_type not in {"stock", "crypto"}:
        raise ValueError("Asset type must be stock or crypto.")
    if not request.analysts or any(item not in ANALYSTS for item in request.analysts):
        raise ValueError("Choose at least one valid analyst.")
    if not request.provider or not request.quick_model or not request.deep_model:
        raise ValueError("Provider, quick model, and deep model are required.")
    if not 1 <= request.debate_rounds <= 5 or not 1 <= request.risk_rounds <= 5:
        raise ValueError("Debate and risk rounds must be between 1 and 5.")
    if request.max_retries is not None and not 0 <= request.max_retries <= 20:
        raise ValueError("Maximum retries must be between 0 and 20.")


def provider_readiness(provider: str) -> tuple[bool, str]:
    """Return credential readiness without ever returning a secret value."""
    provider = provider.lower()
    env_name = get_api_key_env(provider)
    if provider == "ollama":
        return True, "No API key required; make sure the Ollama service is running."
    if provider == "bedrock":
        has_aws = bool(os.environ.get("AWS_PROFILE") or os.environ.get("AWS_ACCESS_KEY_ID"))
        return has_aws, "AWS credential chain detected." if has_aws else "AWS credentials not detected."
    if env_name is None:
        return True, "This provider does not expose a single API-key requirement."
    ready = bool(os.environ.get(env_name))
    return ready, f"{env_name} is {'available' if ready else 'missing'} in the container."


def build_config(request: RunRequest, reports_root: Path) -> dict:
    """Create a per-run config without mutating the process-wide defaults."""
    validate_request(request)
    config = DEFAULT_CONFIG.copy()
    config.update(
        {
            "llm_provider": request.provider.lower(),
            "quick_think_llm": request.quick_model.strip(),
            "deep_think_llm": request.deep_model.strip(),
            "backend_url": request.backend_url.strip() if request.backend_url else None,
            "max_debate_rounds": request.debate_rounds,
            "max_risk_discuss_rounds": request.risk_rounds,
            "output_language": request.output_language.strip() or "English",
            "checkpoint_enabled": request.checkpoint_enabled,
            "temperature": request.temperature,
            "llm_max_retries": request.max_retries,
            "results_dir": str(reports_root / "runtime"),
        }
    )
    return config


def execute_analysis(request: RunRequest, reports_root: Path) -> RunResult:
    """Run TradingAgents and persist a browser-readable report bundle."""
    from tradingagents.dataflows.utils import safe_ticker_component
    from tradingagents.graph.trading_graph import TradingAgentsGraph

    reports_root.mkdir(parents=True, exist_ok=True)
    config = build_config(request, reports_root)
    graph = TradingAgentsGraph(
        selected_analysts=request.analysts,
        debug=False,
        config=config,
    )
    final_state, decision = graph.propagate(
        request.ticker.strip().upper(),
        request.analysis_date,
        asset_type=request.asset_type,
    )

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    ticker = safe_ticker_component(request.ticker.strip().upper())
    run_dir = reports_root / "runs" / f"{ticker}_{request.analysis_date}_{stamp}"
    report_file = graph.save_reports(final_state, ticker, run_dir)
    metadata_file = run_dir / "run.json"
    metadata = asdict(request)
    metadata.update(
        {
            "ticker": ticker,
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "decision": str(decision),
            "report": report_file.name,
        }
    )
    metadata_file.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return RunResult(report_file=report_file, decision=str(decision), metadata_file=metadata_file)


def list_reports(reports_root: Path) -> list[dict]:
    """List reports newest first. Missing report directories are valid."""
    if not reports_root.exists():
        return []
    reports = []
    for report_file in reports_root.glob("runs/*/complete_report.md"):
        try:
            metadata = json.loads((report_file.parent / "run.json").read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            metadata = {}
        reports.append(
            {
                "path": report_file,
                "label": report_file.parent.name,
                "ticker": metadata.get("ticker", report_file.parent.name.split("_", 1)[0]),
                "created_at": metadata.get(
                    "created_at", datetime.fromtimestamp(report_file.stat().st_mtime).isoformat()
                ),
                "decision": metadata.get("decision", ""),
            }
        )
    return sorted(reports, key=lambda item: item["created_at"], reverse=True)


def read_report(report_file: Path, reports_root: Path) -> str:
    """Read only markdown files located beneath the configured reports root."""
    root = reports_root.resolve()
    candidate = report_file.resolve()
    if candidate.suffix.lower() != ".md" or root not in candidate.parents:
        raise ValueError("Invalid report path.")
    return candidate.read_text(encoding="utf-8")

