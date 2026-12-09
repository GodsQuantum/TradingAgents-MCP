<p align="center"><img src="docs/logo.svg" width="900" alt="Cloud9 TradingAgents MCP"></p>

# Cloud9-TradingAgents-MCP

**The official TradingAgents research engine, wrapped in a portable, stateful, nine-tool MCP server with prebuilt GHCR images.**

English · [Français](README.fr.md) · [简体中文](README.zh-CN.md)

![Nine MCP tools](docs/tools.svg)

## Upstream and changes

[TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) is the official Apache-2.0 upstream. The image installs the latest stable release in the supported Python 0.x family from the official distribution without changing its source. The two Cloud9-owned Python files implement the extra MCP interface, not a fork of the engine.

| Function group | Included operations |
|---|---|
| Status | tradingagents_status |
| Launch and backtest | tradingagents_start_analysis, tradingagents_start_backtest |
| Memory | tradingagents_start_settlement |
| Lifecycle | tradingagents_get_job, tradingagents_wait_job, tradingagents_list_jobs, tradingagents_cancel_job |
| Reports | tradingagents_get_report |

Cloud9 adds asynchronous jobs with saved state, bounded backtest dimensions, safe ticker/date validation, waiting without repeated inference, report extraction, cancellation and a persistent data directory. Job launches are serialized and record a durable intent before spawning; an uncertain launch cannot silently spawn a duplicate. Job status and wait calls read durable result files without rewriting job metadata. Settlement completion reports the exact memory scope and settled/failed counts; an empty or provably too-recent pending set returns no_work without a model call. Calendar age alone never certifies market maturity. The engine performs research/simulation only; this wrapper contains no brokerage account order placement and no real-money execution.

## Release and safety model

- GitHub Actions verifies the latest supported stable release and builds the image, not the local server. The qualified Python baseline is v0.7.1. Upstream 1.x is TypeScript and is not qualified for this nine-tool bridge. When a different major release appears, CI validates the supported family, reports migration review required, and does not replace the rolling image.
- All **nine existing tool names and exact input-schema SHA256 hashes** must match the reference before GHCR publication.
- An actual MCP HTTP handshake and safe read-only status/list-jobs calls are checked against a test environment. No real model/API key is present during CI.
- The Docker volume /data persists jobs, reports and cache across image upgrades. Production updates should back up /data and compare MCP schemas before switching. GitHub source and image contain **no private model URLs, API keys, tokens, accounts or job history**.
- Docker runs as non-root UID 1000 and prevents privilege escalation.

## Install

Clone https://github.com/GodsQuantum/Cloud9-TradingAgents-MCP, copy .env.example to .env, set your own private compatible LLM endpoint and model names, then run docker compose -f compose.example.yaml up -d.

Default MCP endpoint: http://127.0.0.1:18770/mcp. The production server should be behind an authenticated gateway on a trusted network. The sample volume includes no jobs.

## Attribution

Cloud9 MCP adapter: MIT; official TradingAgents engine: Apache-2.0. The full engine remains unmodified and subject to its upstream license. This project is independent and not an official TauricResearch distribution.
