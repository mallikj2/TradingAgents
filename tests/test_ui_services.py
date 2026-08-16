import json
from datetime import date, timedelta

import pytest

from ui.services import RunRequest, build_config, list_reports, read_report, validate_request


def request(**overrides):
    values = {
        "ticker": "AAPL",
        "analysis_date": (date.today() - timedelta(days=1)).isoformat(),
        "asset_type": "stock",
        "analysts": ("market", "social", "news", "fundamentals"),
        "provider": "google",
        "quick_model": "gemini-3.1-flash-lite",
        "deep_model": "gemini-3.5-flash",
    }
    values.update(overrides)
    return RunRequest(**values)


def test_build_config_is_per_run_and_sets_persistent_results(tmp_path):
    config = build_config(request(), tmp_path)
    assert config["llm_provider"] == "google"
    assert config["results_dir"] == str(tmp_path / "runtime")
    assert config["checkpoint_enabled"] is True


@pytest.mark.parametrize("ticker", ["", "../AAPL", "AAPL/USD", ".", "A" * 33])
def test_rejects_unsafe_tickers(ticker):
    with pytest.raises(ValueError):
        validate_request(request(ticker=ticker))


def test_rejects_future_date():
    future = (date.today() + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError, match="future"):
        validate_request(request(analysis_date=future))


def test_report_library_reads_only_under_root(tmp_path):
    run_dir = tmp_path / "runs" / "AAPL_20260101_120000"
    run_dir.mkdir(parents=True)
    report = run_dir / "complete_report.md"
    report.write_text("# AAPL", encoding="utf-8")
    (run_dir / "run.json").write_text(
        json.dumps({"ticker": "AAPL", "created_at": "2026-01-01T12:00:00"}),
        encoding="utf-8",
    )

    reports = list_reports(tmp_path)
    assert reports[0]["ticker"] == "AAPL"
    assert read_report(report, tmp_path) == "# AAPL"

    outside = tmp_path.parent / "outside.md"
    outside.write_text("secret", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid report path"):
        read_report(outside, tmp_path)

