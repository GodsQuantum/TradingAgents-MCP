<p align="center"><img src="docs/logo.svg" width="900" alt="Cloud9 TradingAgents MCP"></p>

# Cloud9-TradingAgents-MCP

**官方 TradingAgents 研究引擎，加上九个独立的 MCP 工具、持久化任务和 GitHub 预构建 GHCR 镜像。**

[English](README.md) · [Français](README.fr.md) · 简体中文

![九个 MCP 工具架构](docs/tools.svg)

[TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) 是采用 Apache-2.0 的官方上游引擎。Cloud9 并未 fork 或修改它的源码，而是使用最新正式稳定版，在独立 Python MCP 层实现下列功能。

- tradingagents_status：引擎与模型状态。
- tradingagents_start_analysis：异步分析。
- tradingagents_start_backtest：限制规模的历史模拟。
- tradingagents_start_settlement：汇总和保存研究记忆。
- tradingagents_get_job、tradingagents_wait_job：持续查询已有任务，无需重复调用大模型。
- tradingagents_get_report、tradingagents_list_jobs：查看报告与历史任务。
- tradingagents_cancel_job：取消计算任务，不涉及真实金融交易。

GitHub Actions 验证九个工具的名称和完整输入参数 Schema 哈希、真实 MCP HTTP 握手及只读命令，兼容性构建成功才发布 GHCR 镜像。已验证的 Python 0.x 基线是 v0.7.1。TypeScript 1.x 尚未通过九工具接口验证；上游主版本变更时，继续验证兼容系列，并要求迁移审核、暂停滚动发布。Docker 卷 /data 保存任务、报告和缓存，升级不会自动删除数据。仓库和镜像不包含任何个人密钥、私有域名或用户历史。

安装：克隆 https://github.com/GodsQuantum/Cloud9-TradingAgents-MCP，将 .env.example 复制为 .env，配置自己的私有 LLM 地址和模型，然后运行 docker compose -f compose.example.yaml up -d。MCP 地址：http://127.0.0.1:18770/mcp。请通过身份认证网关访问。

独立 MCP 适配器采用 MIT，官方引擎采用 Apache-2.0。并非 TauricResearch 官方发行版。
