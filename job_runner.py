#!/usr/bin/env python3
from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import sys
import traceback

# Least-privilege OmniRoute inference credential. The secret stays in a 0600
# runtime file and is never copied into compose, logs, prompts, or the Trading workspace.
_credential_file = pathlib.Path(os.getenv("TRADINGAGENTS_OMNIROUTE_CREDENTIAL_FILE", "/data/secrets/omniroute-credential.json"))
if not os.environ.get("OPENAI_COMPATIBLE_API_KEY") and _credential_file.is_file():
    try:
        _credential = json.loads(_credential_file.read_text(encoding="utf-8"))
        if _credential.get("api_key"):
            os.environ["OPENAI_COMPATIBLE_API_KEY"] = str(_credential["api_key"])
    except Exception:
        pass

from tradingagents.default_config import build_default_config
from tradingagents.graph.trading_graph import TradingAgentsGraph
from tradingagents.portfolio import PortfolioContext
from tradingagents.backtest import run_backtest, summarize

DATA = pathlib.Path(os.getenv("TRADINGAGENTS_DATA_DIR", "/data"))
DEPTH = {
    "fast": {
        "analysts": ("market", "news", "fundamentals"),
        "max_debate_rounds": 1,
        "max_risk_discuss_rounds": 1,
        "max_tool_rounds": 8,
    },
    "balanced": {
        "analysts": ("market", "social", "news", "fundamentals"),
        "max_debate_rounds": 1,
        "max_risk_discuss_rounds": 1,
        "max_tool_rounds": 12,
    },
    "deep": {
        "analysts": ("market", "social", "news", "fundamentals"),
        "max_debate_rounds": 2,
        "max_risk_discuss_rounds": 2,
        "max_tool_rounds": 16,
    },
}


def atomic(path: pathlib.Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def base_config(
    depth: str,
    *,
    memory_log: str | None = None,
    results_dir: str | None = None,
) -> tuple[dict, tuple[str, ...]]:
    d = DEPTH[depth]
    cfg = build_default_config()
    cfg.update({
        "llm_provider": "openai_compatible",
        "backend_url": os.environ["TRADINGAGENTS_LLM_BACKEND_URL"],
        "quick_think_provider": "openai_compatible",
        "deep_think_provider": "openai_compatible",
        "quick_think_backend_url": os.environ["TRADINGAGENTS_QUICK_THINK_BACKEND_URL"],
        "deep_think_backend_url": os.environ["TRADINGAGENTS_DEEP_THINK_BACKEND_URL"],
        "quick_think_llm": os.environ.get("TRADINGAGENTS_QUICK_THINK_LLM", "Flash"),
        "deep_think_llm": os.environ.get("TRADINGAGENTS_DEEP_THINK_LLM", "Coding"),
        "output_language": os.environ.get("TRADINGAGENTS_OUTPUT_LANGUAGE", "French"),
        "checkpoint_enabled": True,
        "llm_max_retries": 4,
        "max_tokens": 8192,
        "max_debate_rounds": d["max_debate_rounds"],
        "max_risk_discuss_rounds": d["max_risk_discuss_rounds"],
        "max_tool_rounds": d["max_tool_rounds"],
        "max_recur_limit": 100,
        "results_dir": results_dir or str(DATA / "results"),
        "data_cache_dir": str(DATA / "cache"),
        "memory_log_path": memory_log or str(DATA / "memory" / "trading_memory.md"),
        "memory_log_max_entries": 500,
    })
    return cfg, d["analysts"]


def compact_state(state: dict) -> dict:
    keys = (
        "final_trade_decision",
        "market_report",
        "fundamentals_report",
        "news_report",
        "sentiment_report",
        "investment_plan",
        "trader_investment_plan",
    )
    out = {}
    for k in keys:
        v = state.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v[:12000]
    return out


def run_analysis(spec: dict) -> dict:
    p = spec["params"]
    scope = p.get("memory_scope", "general")
    memory_log = str(DATA / "memory" / ("paperfund_memory.md" if scope == "paperfund" else "trading_memory.md"))
    cfg, analysts = base_config(p["depth"], memory_log=memory_log)
    portfolio = None
    if p.get("portfolio_json"):
        portfolio = PortfolioContext.model_validate(json.loads(p["portfolio_json"]))

    ta = TradingAgentsGraph(selected_analysts=analysts, config=cfg)
    state, signal = ta.propagate(
        p["ticker"],
        p["analysis_date"],
        asset_type=p["asset_type"],
        portfolio=portfolio,
    )
    report_dir = ta.save_reports(state, p["ticker"], html=True)
    return {
        "status": "completed",
        "ticker": p["ticker"],
        "analysis_date": p["analysis_date"],
        "asset_type": p["asset_type"],
        "depth": p["depth"],
        "signal": signal,
        "report_dir": str(report_dir),
        "summary": compact_state(state),
    }


def run_bt(spec: dict) -> dict:
    p = spec["params"]
    job_id = spec["job_id"]
    run_root = DATA / "results" / "backtest-jobs" / job_id
    cfg, analysts = base_config(
        p["depth"],
        memory_log=str(run_root / "trading_memory.md"),
        results_dir=str(run_root),
    )
    result = run_backtest(
        p["tickers"],
        p["dates"],
        cfg,
        asset_type=p["asset_type"],
        selected_analysts=analysts,
        run_id=job_id,
    )
    summary_text = summarize(result).render()
    return {
        "status": "completed",
        "depth": p["depth"],
        "asset_type": p["asset_type"],
        "report_dir": str(run_root),
        "backtest_summary": summary_text,
        "summary": {
            "cells_requested": p["cells"],
            "cells_run": result.cells_run,
            "skipped": result.skipped,
            "failures": result.failures[:20],
            "settlement_failures": result.settlement_failures[:20],
        },
    }


def run_settlement(spec: dict) -> dict:
    scope = spec.get("params", {}).get("memory_scope", "general")
    memory_log = str(DATA / "memory" / ("paperfund_memory.md" if scope == "paperfund" else "trading_memory.md"))
    cfg, analysts = base_config("fast", memory_log=memory_log)
    ta = TradingAgentsGraph(selected_analysts=analysts, config=cfg)
    result = ta.settle_all_pending(wait=True)
    return {
        "status": "completed",
        "summary": {
            "settled": len(result.settled),
            "failed": len(result.failed),
        },
    }


def main() -> int:
    spec_path = pathlib.Path(sys.argv[1]).resolve()
    jobs_root = (DATA / "jobs").resolve()
    if not str(spec_path).startswith(str(jobs_root) + os.sep):
        raise ValueError("spec must be inside the jobs directory")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    result_path = pathlib.Path(spec["result_file"])

    try:
        kind = spec["kind"]
        if kind == "analysis":
            out = run_analysis(spec)
        elif kind == "backtest":
            out = run_bt(spec)
        elif kind == "settlement":
            out = run_settlement(spec)
        else:
            raise ValueError(f"unknown job kind {kind}")
        out["job_id"] = spec["job_id"]
        out["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        atomic(result_path, out)
        return 0
    except Exception as exc:
        atomic(result_path, {
            "job_id": spec.get("job_id"),
            "status": "failed",
            "error": f"{type(exc).__name__}: {exc}",
            "trace_tail": traceback.format_exc()[-6000:],
            "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        })
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
