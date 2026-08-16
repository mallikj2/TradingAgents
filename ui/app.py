"""Streamlit entry point for the local TradingAgents research console."""

from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

import streamlit as st

from tradingagents.default_config import DEFAULT_CONFIG
from tradingagents.llm_clients.model_catalog import MODEL_OPTIONS, get_model_options
from ui.services import (
    ANALYSTS,
    RunRequest,
    execute_analysis,
    list_reports,
    provider_readiness,
    read_report,
)


REPORTS_ROOT = Path(os.environ.get("TRADINGAGENTS_UI_REPORTS_DIR", "reports"))
ANALYST_LABELS = {
    "market": "Market / technical",
    "social": "Sentiment",
    "news": "News",
    "fundamentals": "Fundamentals",
}


st.set_page_config(page_title="TradingAgents Console", page_icon="📈", layout="wide")
st.markdown(
    """
    <style>
      .block-container {max-width: 1240px; padding-top: 2rem;}
      [data-testid="stMetricValue"] {font-size: 1.35rem;}
      .ta-subtle {color: #64748b; margin-top: -0.6rem;}
      .ta-card {border: 1px solid rgba(100,116,139,.28); border-radius: 14px;
                padding: 1rem 1.15rem; background: rgba(15,23,42,.025);}
    </style>
    """,
    unsafe_allow_html=True,
)


def model_picker(provider: str, mode: str, key: str) -> str:
    options = get_model_options(provider, mode)
    labels = [label for label, _ in options]
    values = [value for _, value in options]
    selected_label = st.selectbox(
        f"{mode.title()} model",
        labels,
        index=0,
        key=f"{key}_select",
        help="Quick models serve analyst/tool steps; deep models serve the two manager decisions.",
    )
    selected = values[labels.index(selected_label)]
    if selected == "custom":
        return st.text_input("Custom model ID", key=f"{key}_custom").strip()
    return selected


def new_analysis_page() -> None:
    st.title("TradingAgents Research Console")
    st.markdown(
        '<p class="ta-subtle">Configure, run, and review the multi-agent workflow without the interactive CLI.</p>',
        unsafe_allow_html=True,
    )

    default_provider = str(DEFAULT_CONFIG.get("llm_provider", "google")).lower()
    providers = list(MODEL_OPTIONS)
    if default_provider not in providers:
        default_provider = "google" if "google" in providers else providers[0]

    provider = st.selectbox(
        "LLM provider",
        providers,
        index=providers.index(default_provider),
        format_func=lambda item: item.replace("_", " ").title(),
        help="Changing the provider refreshes the model choices below.",
    )

    with st.form("analysis_form"):
        left, middle, right = st.columns([1.15, 1, 1])
        with left:
            ticker = st.text_input("Ticker", value="AAPL", max_chars=32).strip().upper()
            analysis_date = st.date_input(
                "Analysis date",
                value=date.today() - timedelta(days=1),
                max_value=date.today(),
                help="Use a completed market day for repeatable research tests.",
            )
            asset_type = st.radio("Asset type", ("stock", "crypto"), horizontal=True)
        with middle:
            analysts = st.multiselect(
                "Analysts",
                ANALYSTS,
                default=list(ANALYSTS),
                format_func=lambda item: ANALYST_LABELS[item],
            )
            debate_rounds = st.slider("Research debate rounds", 1, 5, 1)
            risk_rounds = st.slider("Risk debate rounds", 1, 5, 1)
        with right:
            quick_model = model_picker(provider, "quick", "quick")
            deep_model = model_picker(provider, "deep", "deep")

        with st.expander("Advanced settings"):
            a, b, c = st.columns(3)
            with a:
                checkpoint = st.toggle("Checkpoint / resume", value=True)
                output_language = st.text_input(
                    "Report language", value=str(DEFAULT_CONFIG.get("output_language", "English"))
                )
            with b:
                use_temperature = st.toggle("Set temperature", value=False)
                temperature = st.slider("Temperature", 0.0, 2.0, 0.0, 0.1, disabled=not use_temperature)
            with c:
                max_retries = st.number_input("LLM retries", 0, 20, 6)
                default_url = "http://ollama:11434/v1" if provider == "ollama" else ""
                backend_url = st.text_input("Custom backend URL", value=default_url)

        acknowledged = st.checkbox(
            "I understand this is research output, not financial advice or an automated trade."
        )
        submitted = st.form_submit_button("Run analysis", type="primary", use_container_width=True)

    ready, readiness = provider_readiness(provider)
    (st.success if ready else st.warning)(readiness)

    if not submitted:
        st.info("Recommended first test: AAPL, all analysts, one debate round, one risk round.")
        return

    if not acknowledged:
        st.warning("Confirm the research-use acknowledgement before running an analysis.")
        return

    request = RunRequest(
        ticker=ticker,
        analysis_date=analysis_date.isoformat(),
        asset_type=asset_type,
        analysts=tuple(analysts),
        provider=provider,
        quick_model=quick_model,
        deep_model=deep_model,
        debate_rounds=debate_rounds,
        risk_rounds=risk_rounds,
        output_language=output_language,
        checkpoint_enabled=checkpoint,
        backend_url=backend_url or None,
        temperature=temperature if use_temperature else None,
        max_retries=int(max_retries),
    )

    if not ready:
        st.error("Add the required credential to .env and restart the UI container.")
        return

    try:
        with st.status(f"Running {ticker} analysis…", expanded=True) as status:
            st.write("Building the selected analyst graph")
            st.write("Fetching market context and running agent debates")
            result = execute_analysis(request, REPORTS_ROOT)
            status.update(label="Analysis complete", state="complete", expanded=False)
        st.session_state["last_report"] = str(result.report_file)
        st.success(f"Decision: {result.decision}")
        report = read_report(result.report_file, REPORTS_ROOT)
        st.markdown(report)
        st.download_button(
            "Download complete report",
            data=report,
            file_name=result.report_file.name,
            mime="text/markdown",
        )
    except Exception as exc:  # Streamlit needs the provider's actionable message.
        st.error(f"Analysis failed: {exc}")
        with st.expander("Technical details"):
            st.exception(exc)


def reports_page() -> None:
    st.title("Report Library")
    reports = list_reports(REPORTS_ROOT)
    if not reports:
        st.info("No UI reports yet. Complete an analysis and it will appear here.")
        return

    c1, c2, c3 = st.columns(3)
    c1.metric("Saved runs", len(reports))
    c2.metric("Latest ticker", reports[0]["ticker"])
    c3.metric("Storage", str(REPORTS_ROOT))

    selected = st.selectbox(
        "Select a run",
        range(len(reports)),
        format_func=lambda index: f"{reports[index]['ticker']} · {reports[index]['created_at']}",
    )
    report_info = reports[selected]
    if report_info["decision"]:
        st.info(f"Decision: {report_info['decision']}")
    content = read_report(report_info["path"], REPORTS_ROOT)
    st.download_button(
        "Download report",
        data=content,
        file_name=report_info["path"].name,
        mime="text/markdown",
    )
    st.markdown(content)


def environment_page() -> None:
    st.title("Environment & Help")
    st.markdown("API keys are read from `.env` by Docker and are never displayed or saved by this UI.")
    providers = ["google", "openai", "anthropic", "ollama"]
    for provider in providers:
        ready, detail = provider_readiness(provider)
        st.write(("✅" if ready else "⚠️") + f" **{provider.title()}** — {detail}")

    st.subheader("Start locally")
    st.code("docker compose up --build tradingagents-ui", language="powershell")
    st.markdown("Then open [http://localhost:8501](http://localhost:8501).")
    st.subheader("Storage")
    st.code(
        "Windows: .\\reports\nContainer: /home/appuser/app/reports\nPersistent data: /home/appuser/.tradingagents",
        language="text",
    )
    st.warning("Research use only. Review source data and assumptions before acting on any output.")


page = st.sidebar.radio("Navigate", ("New analysis", "Reports", "Environment"))
st.sidebar.caption("TradingAgents v0.3.1 · local Docker UI")
if page == "New analysis":
    new_analysis_page()
elif page == "Reports":
    reports_page()
else:
    environment_page()
