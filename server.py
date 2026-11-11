#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import time
import datetime as dt
import inspect
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import uuid
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from mcp.server.fastmcp.server import TransportSecuritySettings

DATA = pathlib.Path(os.getenv("TRADINGAGENTS_DATA_DIR", "/data"))
JOBS = DATA / "jobs"
RESULTS = DATA / "results"
MAX_BACKTEST_CELLS = int(os.getenv("TRADINGAGENTS_MAX_BACKTEST_CELLS", "80"))
RUNNER = "/app/job_runner.py"
TICKER_RE = re.compile(r"^[A-Za-z0-9.^=_-]{1,32}$")

for p in (JOBS, RESULTS, DATA / "cache", DATA / "memory"):
    p.mkdir(parents=True, exist_ok=True)

# Detached worker children must not accumulate as zombies; durable result files
# are the source of truth for completion state.
signal.signal(signal.SIGCHLD, signal.SIG_IGN)


def _atomic_json(path: pathlib.Path, payload: dict[str, Any]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _load(path: pathlib.Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _job_dir(job_id: str) -> pathlib.Path:
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise ValueError("invalid job_id")
    return JOBS / job_id


def _job_file(job_id: str) -> pathlib.Path:
    return _job_dir(job_id) / "job.json"


def _pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _refresh(job: dict[str, Any]) -> dict[str, Any]:
    result = pathlib.Path(job.get("result_file") or "")
    changed = False
    if result.is_file():
        try:
            payload = _load(result)
            job["status"] = payload.get("status", "completed")
            job["finished_at"] = payload.get("finished_at")
            changed = True
        except Exception:
            job["status"] = "unknown"
            changed = True
    elif job.get("status") == "running" and not _pid_alive(job.get("pid")):
        job["status"] = "interrupted"
        job["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
        changed = True
    if changed:
        try:
            _atomic_json(_job_file(job["job_id"]), job)
        except Exception:
            pass
    return job


def _active_job() -> dict[str, Any] | None:
    for fp in sorted(JOBS.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            j = _refresh(_load(fp))
        except Exception:
            continue
        if j.get("status") == "running" and _pid_alive(j.get("pid")):
            return j
    return None


def _valid_date(value: str | None) -> str:
    if not value:
        return dt.date.today().isoformat()
    try:
        d = dt.date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("analysis_date must be YYYY-MM-DD") from exc
    if d > dt.date.today():
        raise ValueError("analysis_date cannot be in the future")
    return d.isoformat()


def _valid_ticker(value: str) -> str:
    value = value.strip().upper()
    if not TICKER_RE.fullmatch(value):
        raise ValueError("ticker must be a normal market symbol (max 32 chars)")
    return value


def _launch(kind: str, params: dict[str, Any]) -> dict[str, Any]:
    active = _active_job()
    if active:
        return {
            "accepted": False,
            "reason": "another TradingAgents job is already running",
            "active_job_id": active.get("job_id"),
            "active_kind": active.get("kind"),
        }

    job_id = uuid.uuid4().hex
    root = JOBS / job_id
    root.mkdir(parents=True, exist_ok=False)
    spec = {
        "job_id": job_id,
        "kind": kind,
        "params": params,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "result_file": str(root / "result.json"),
        "log_file": str(root / "runner.log"),
    }
    spec_file = root / "spec.json"
    _atomic_json(spec_file, spec)

    log = open(root / "runner.log", "ab", buffering=0)
    proc = subprocess.Popen(
        [sys.executable, RUNNER, str(spec_file)],
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
    )
    log.close()
    job = {
        **spec,
        "status": "running",
        "pid": proc.pid,
        "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    _atomic_json(root / "job.json", job)
    return {
        "accepted": True,
        "job_id": job_id,
        "kind": kind,
        "status": "running",
        "poll_with": "tradingagents_get_job",
    }


transport_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=True,
    allowed_hosts=["127.0.0.1:*", "localhost:*", "tradingagents-mcp:*"] +
      [h.strip() for h in os.getenv("MCP_ALLOWED_HOSTS","").split(",") if h.strip()],
    allowed_origins=[],
)
mcp = FastMCP(
    name="tradingagents-read",
    instructions=(
        "Independent multi-agent investment committee. It researches, debates, risk-reviews, "
        "backtests and reports; it never submits live orders. Jobs are asynchronous: start a "
        "bounded job, poll it, then read its report. Use only for deep committee analysis, "
        "not simple quotes or routine factual lookups."
    ),
    transport_security=transport_security,
)


@mcp.tool()
def tradingagents_status() -> dict[str, Any]:
    """Return engine/version/gateway health and the currently running job, if any."""
    import tradingagents
    import urllib.request

    gateway = {"ok": False}
    try:
        base = os.getenv("TRADINGAGENTS_LLM_BACKEND_URL", "").rstrip("/")
        models_url = base + "/models" if base.endswith("/v1") else base + "/v1/models"
        headers = {}
        credential_file = pathlib.Path(
            os.getenv("TRADINGAGENTS_OMNIROUTE_CREDENTIAL_FILE", "/data/secrets/omniroute-credential.json")
        )
        if credential_file.is_file():
            credential = json.loads(credential_file.read_text(encoding="utf-8"))
            if credential.get("api_key"):
                headers["Authorization"] = "Bearer " + str(credential["api_key"])
        req = urllib.request.Request(models_url, headers=headers)
        with urllib.request.urlopen(req, timeout=5) as resp:
            gateway = {
                "ok": 200 <= resp.status < 300,
                "mode": "direct_openai_compatible",
                "endpoint": base,
            }
    except Exception as exc:
        gateway = {"ok": False, "error": type(exc).__name__}
    active = _active_job()
    return {
        "engine": "TauricResearch/TradingAgents",
        "version": getattr(tradingagents, "__version__", "unknown"),
        "upstream_commit": os.getenv("TRADINGAGENTS_UPSTREAM_COMMIT"),
        "quick_model": os.getenv("TRADINGAGENTS_QUICK_THINK_LLM"),
        "deep_model": os.getenv("TRADINGAGENTS_DEEP_THINK_LLM"),
        "gateway": gateway,
        "active_job": None if not active else {
            "job_id": active.get("job_id"),
            "kind": active.get("kind"),
            "started_at": active.get("started_at"),
        },
        "real_money_execution": False,
        "max_backtest_cells": MAX_BACKTEST_CELLS,
    }


@mcp.tool()
def tradingagents_start_analysis(
    ticker: str,
    analysis_date: str = "",
    asset_type: str = "stock",
    depth: str = "balanced",
    portfolio_json: str = "",
    memory_scope: str = "general",
) -> dict[str, Any]:
    """Start an independent hedge-fund-style committee analysis and return a job_id immediately."""
    ticker = _valid_ticker(ticker)
    analysis_date = _valid_date(analysis_date or None)
    asset_type = asset_type.lower().strip()
    if asset_type not in {"stock", "crypto"}:
        raise ValueError("asset_type must be stock or crypto")
    depth = depth.lower().strip()
    if depth not in {"fast", "balanced", "deep"}:
        raise ValueError("depth must be fast, balanced or deep")
    if len(portfolio_json) > 65536:
        raise ValueError("portfolio_json is too large")
    if portfolio_json:
        parsed = json.loads(portfolio_json)
        if not isinstance(parsed, dict):
            raise ValueError("portfolio_json must encode an object")
    memory_scope = memory_scope.lower().strip()
    if memory_scope not in {"general", "paperfund"}:
        raise ValueError("memory_scope must be general or paperfund")
    return _launch("analysis", {
        "ticker": ticker,
        "analysis_date": analysis_date,
        "asset_type": asset_type,
        "depth": depth,
        "portfolio_json": portfolio_json,
        "memory_scope": memory_scope,
    })


@mcp.tool()
def tradingagents_start_backtest(
    tickers: str,
    start_date: str,
    end_date: str,
    every_n_days: int = 7,
    depth: str = "fast",
    asset_type: str = "stock",
) -> dict[str, Any]:
    """Start a bounded point-in-time backtest. Tickers is comma-separated; maximum 80 cells."""
    symbols = [_valid_ticker(x) for x in tickers.split(",") if x.strip()]
    symbols = list(dict.fromkeys(symbols))
    if not symbols or len(symbols) > 12:
        raise ValueError("provide 1-12 tickers")
    start = dt.date.fromisoformat(start_date)
    end = dt.date.fromisoformat(end_date)
    if start > end or end > dt.date.today():
        raise ValueError("invalid date range")
    if every_n_days < 1 or every_n_days > 31:
        raise ValueError("every_n_days must be 1..31")
    dates = []
    d = start
    while d <= end:
        dates.append(d.isoformat())
        d += dt.timedelta(days=every_n_days)
    cells = len(symbols) * len(dates)
    if cells > MAX_BACKTEST_CELLS:
        raise ValueError(f"backtest would create {cells} cells; maximum is {MAX_BACKTEST_CELLS}")
    depth = depth.lower().strip()
    if depth not in {"fast", "balanced", "deep"}:
        raise ValueError("depth must be fast, balanced or deep")
    asset_type = asset_type.lower().strip()
    if asset_type not in {"stock", "crypto"}:
        raise ValueError("asset_type must be stock or crypto")
    return _launch("backtest", {
        "tickers": symbols,
        "dates": dates,
        "asset_type": asset_type,
        "depth": depth,
        "cells": cells,
    })


@mcp.tool()
def tradingagents_start_settlement(memory_scope: str = "general") -> dict[str, Any]:
    """Settle due decisions in the selected persistent TradingAgents memory log and generate reflections."""
    memory_scope = memory_scope.lower().strip()
    if memory_scope not in {"general", "paperfund"}:
        raise ValueError("memory_scope must be general or paperfund")
    return _launch("settlement", {"memory_scope": memory_scope})


@mcp.tool()
def tradingagents_get_job(job_id: str) -> dict[str, Any]:
    """Return status and compact result metadata for an asynchronous TradingAgents job."""
    fp = _job_file(job_id)
    if not fp.is_file():
        raise ValueError("job not found")
    job = _refresh(_load(fp))
    out = {k: job.get(k) for k in (
        "job_id", "kind", "status", "created_at", "started_at", "finished_at"
    )}
    result_file = pathlib.Path(job.get("result_file") or "")
    if result_file.is_file():
        result = _load(result_file)
        meta = {
            k: result.get(k) for k in (
                "status", "signal", "ticker", "analysis_date", "asset_type", "depth",
                "report_dir", "error"
            ) if k in result
        }
        summary = result.get("summary")
        if isinstance(summary, dict) and isinstance(summary.get("final_trade_decision"), str):
            meta["decision_excerpt"] = summary["final_trade_decision"][:2000]
        if isinstance(result.get("backtest_summary"), str):
            meta["backtest_summary"] = result["backtest_summary"][:3000]
        out["result"] = meta
    if out.get("status") == "running":
        out["efficient_follow_up"] = (
            "If waiting for this analysis result, use tradingagents_wait_job "
            "with the same job_id; its internal status checks do not require "
            "repeated LLM inference. Never relaunch the same analysis while running."
        )
    return out


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
async def tradingagents_wait_job(
    job_id: str,
    max_wait_seconds: int = 25,
    poll_interval_seconds: int = 2,
) -> dict[str, Any]:
    """Wait once for an existing TradingAgents job instead of asking the LLM to poll repeatedly.

    READ-ONLY: does not start, cancel, or modify trading or brokerage orders.
    Best for long-running TradingAgents analyses. If terminal=True,
    read the final report with tradingagents_get_report. If terminal=False,
    the same job is still running; call this tool again only if the
    caller genuinely needs to wait for its result.
    """
    wait_cap = max(0, min(int(max_wait_seconds), 45))
    interval = max(1, min(int(poll_interval_seconds), 6))
    start = time.monotonic()
    deadline = start + wait_cap
    checks = 0
    while True:
        # This existing tool validates the job ID and never starts new work.
        current = tradingagents_get_job(job_id)
        checks += 1
        done = current.get("status") not in ("running", "queued", "pending")
        remaining = deadline - time.monotonic()
        if done or remaining <= 0:
            return {
                **current,
                "terminal": bool(done),
                "waited_seconds": round(time.monotonic() - start, 2),
                "internal_status_checks": checks,
                "next_tool_if_completed": "tradingagents_get_report" if done else "tradingagents_wait_job",
            }
        await asyncio.sleep(min(interval, remaining))


@mcp.tool()
def tradingagents_get_report(job_id: str, max_chars: int = 18000) -> dict[str, Any]:
    """Read the saved committee report for a completed analysis/backtest without rerunning it."""
    max_chars = max(1000, min(int(max_chars), 24000))
    fp = _job_file(job_id)
    if not fp.is_file():
        raise ValueError("job not found")
    job = _refresh(_load(fp))
    result_file = pathlib.Path(job.get("result_file") or "")
    if not result_file.is_file():
        return {"job_id": job_id, "status": job.get("status"), "report": None}
    result = _load(result_file)
    report_dir = result.get("report_dir")
    chunks = []
    if report_dir:
        root = pathlib.Path(report_dir)
        resolved = root.resolve()
        if str(resolved).startswith(str(DATA.resolve())):
            if root.is_file():
                text = root.read_text(encoding="utf-8", errors="replace")
                chunks.append(f"## {root.name}\n{text}")
            elif root.is_dir():
                preferred = [
                    "complete_report.md", "final_trade_decision.md", "portfolio_management_report.md",
                    "risk_debate_state.md", "investment_debate_state.md", "market_report.md",
                    "fundamentals_report.md", "news_report.md", "sentiment_report.md",
                ]
                files = []
                seen = set()
                for name in preferred:
                    p = root / name
                    if p.is_file():
                        files.append(p)
                        seen.add(p)
                for p in sorted(root.glob("*.md")):
                    if p not in seen:
                        files.append(p)
                for p in files:
                    text = p.read_text(encoding="utf-8", errors="replace")
                    chunks.append(f"## {p.name}\n{text}")
                    if sum(len(x) for x in chunks) >= max_chars:
                        break
    report = "\n\n".join(chunks)
    raw_summary = result.get("summary")
    if isinstance(raw_summary, dict):
        # Avoid duplicating every analyst report in model context. The detailed
        # material is already available through the bounded report field.
        compact_summary = {}
        for key in ("final_trade_decision", "investment_plan", "trader_investment_plan"):
            value = raw_summary.get(key)
            if isinstance(value, str) and value.strip():
                compact_summary[key] = value[:4000]
        summary = compact_summary
    else:
        summary = raw_summary or result.get("backtest_summary")
    return {
        "job_id": job_id,
        "status": result.get("status", job.get("status")),
        "signal": result.get("signal"),
        "summary": summary,
        "report": report[:max_chars],
        "truncated": len(report) > max_chars,
        "report_dir": report_dir,
    }


@mcp.tool()
def tradingagents_list_jobs(limit: int = 10) -> list[dict[str, Any]]:
    """List recent TradingAgents jobs and their status."""
    limit = max(1, min(int(limit), 25))
    rows = []
    fps = sorted(JOBS.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for fp in fps[:limit]:
        try:
            j = _refresh(_load(fp))
        except Exception:
            continue
        rows.append({k: j.get(k) for k in (
            "job_id", "kind", "status", "created_at", "started_at", "finished_at"
        )})
    return rows


@mcp.tool()
def tradingagents_cancel_job(job_id: str) -> dict[str, Any]:
    """Cancel a running compute job. This never touches a brokerage or real-money account."""
    fp = _job_file(job_id)
    if not fp.is_file():
        raise ValueError("job not found")
    job = _refresh(_load(fp))
    pid = job.get("pid")
    if job.get("status") != "running" or not _pid_alive(pid):
        return {"job_id": job_id, "cancelled": False, "status": job.get("status")}
    os.killpg(pid, signal.SIGTERM)
    job["status"] = "cancelled"
    job["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    _atomic_json(fp, job)
    return {"job_id": job_id, "cancelled": True, "status": "cancelled"}


def _serve(host: str, port: int, path: str) -> None:
    settings = getattr(mcp, "settings", None)
    if settings is not None:
        for attr, value in (("host", host), ("port", port), ("streamable_http_path", path)):
            if hasattr(settings, attr):
                setattr(settings, attr, value)
    params = inspect.signature(mcp.run).parameters
    takes_kwargs = any(p.kind is p.VAR_KEYWORD for p in params.values())
    if "host" in params or takes_kwargs:
        mcp.run(
            transport="streamable-http", host=host, port=port,
            streamable_http_path=path
        )
    else:
        mcp.run(transport="streamable-http")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=18770)
    ap.add_argument("--path", default="/mcp")
    args = ap.parse_args()
    _serve(args.host, args.port, args.path)
