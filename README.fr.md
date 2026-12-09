<p align="center"><img src="docs/logo.svg" width="900" alt="Cloud9 TradingAgents MCP"></p>

# Cloud9-TradingAgents-MCP

**Moteur TradingAgents officiel non modifié, avec neuf outils MCP, jobs persistants et image GHCR précompilée.**

[English](README.md) · Français · [简体中文](README.zh-CN.md)

![Diagramme des neuf outils](docs/tools.svg)

Le projet [TauricResearch/TradingAgents](https://github.com/TauricResearch/TradingAgents) fournit le moteur d'analyse, distribué en Apache-2.0. Le pont Cloud9 est un **MCP indépendant**, non un fork du moteur. Le conteneur installe la dernière release officielle stable de la famille Python 0.x depuis GitHub. La référence qualifiée est v0.7.1. Le moteur TypeScript 1.x n'est pas encore compatible avec ce pont à neuf outils. Une nouvelle version majeure impose une revue de migration et bloque la publication rolling ; la CI continue de vérifier la famille compatible.

## Fonctionnalités Cloud9 conservées

- tradingagents_status : état du moteur et des modèles.
- tradingagents_start_analysis : lancement asynchrone d'analyses.
- tradingagents_start_backtest : simulations historiques bornées.
- tradingagents_start_settlement : consolidation des mémoires et bilans.
- tradingagents_get_job et tradingagents_wait_job : suivi d'un job sans répéter les appels LLM.
- tradingagents_get_report : consultation des résultats et rapports.
- tradingagents_list_jobs : liste des jobs.
- tradingagents_cancel_job : annulation d'un calcul.

La mémoire et les rapports restent dans le volume /data. Les analyses ne déplacent aucun fonds réel.

## Maintenance

GitHub Actions construit les images et valide les **neuf noms et schémas MCP**, un véritable échange HTTP MCP et des tests en lecture seule. L'image ne contient aucune URL personnelle, aucun token, aucune donnée utilisateur. Mise à jour de production après sauvegarde du volume et vérification de conformité : simple Docker pull, sans compilation locale.

## Installation

Cloner https://github.com/GodsQuantum/Cloud9-TradingAgents-MCP, copier .env.example vers .env, configurer un modèle compatible OpenAI dans son réseau privé et lancer docker compose -f compose.example.yaml up -d. Endpoint : http://127.0.0.1:18770/mcp. Ne pas exposer directement sans authentification.

Pont MCP indépendant sous MIT ; moteur TradingAgents officiel sous Apache-2.0.
