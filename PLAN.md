# Implementation Plan — Binance Futures Algo Trading Bot

Working from [The Architecture of Production-Ready Algorithmic Trading Systems on Binance.md](The Architecture of Production-Ready Algorithmic Trading Systems on Binance.md).

**Locked decisions:**
- Futures Testnet first (`testnet.binancefuture.com`)
- Python orchestration + Rust hot path
- **Symbol:** BTCUSDT only for initial deployment
- **Leverage:** 1x throughout testnet phase (minimize blast radius while plumbing matures)
- **FIX:** deferred as Phase 10a opt-in. WS for all market data, REST for order routing. Trigger to revisit: OBI strategy losing PnL to execution lag or poor queue position
- **Strategy approach:** Layered ecosystem, not isolated picks (see "Strategy Layer Roles" below)
- Plumbing-before-strategy sequencing

---

## Strategy Layer Roles

The bot synthesizes three layers rather than choosing between them. Each has a distinct role and priority:

| Layer | Role | Function |
|---|---|---|
| **Foundation — OBI / Microstructure** | Execution baseline | Models Order Book Imbalance to minimize adverse selection. Provides risk-neutral returns and the safe execution envelope every higher layer relies on. Without this, directional strategies bleed to toxic liquidity. |
| **Middle — Directional ML (LSTM / PPO)** | Predictive foresight | Self-adaptive retraining (DRL optimized for Sharpe) forecasts sequential patterns and adapts to regime shifts without manual intervention. Modulates position direction and sizing. |
| **Top — Event-Driven (Whale Flow / LLM Sentiment)** | Capital rotation signal | On-chain telemetry and LLM-parsed narratives identify smart-money rotations and front-run sentiment shifts before they hit price. Modulates strategy on/off and risk appetite. |

**Composition principle:** OBI is always on as the execution layer. ML and event-driven signals are *overlays* that bias the OBI quoter's behavior (quote skew, size, side bias, halt) — they do not become standalone strategies that bypass OBI.

---

## Signal Composition Architecture

```
[OBI signal]       ─┐
[LSTM forecast]    ─┼─→ [Composer] ──→ position_target ──→ [Risk] ──→ [Executor (Rust)]
[PPO action]       ─┤        │                                            │
[Whale flow]       ─┤        │                                            │
[LLM sentiment]    ─┘        └─→ regime weights                           │
                                                                          │
[OBI execution advisor] ──────────────────────────────────────────────────┘
                       (informs HOW to execute: post-only vs take, quote skew, slice size)
```

OBI plays both roles: a *signal* into the composer and an *execution advisor* for the dispatcher. This is intentional — it lets the microstructure model both express opinions and shape execution simultaneously.

---

## Architectural Layout

```
trading-bot02/
├── infra/                  # Linux tuning scripts, systemd units, chrony/PTP config
├── rust-engine/            # Rust crate — WS parser + REST/FIX dispatcher (no GC)
│   ├── src/ws/             # Binance Futures WS multiplexer (1024 streams/conn)
│   ├── src/codec/          # SBE codecs (generated from spot_prod_latest.xml) — Phase 10b
│   ├── src/dispatch/       # Signed order submission (Ed25519)
│   └── src/ipc/            # gRPC/UDS bridge to Python orchestrator
├── py-orchestrator/        # Python — signals, ML, risk, OMS state, telemetry
│   ├── signals/
│   │   ├── base/           # Signal ABC, SignalEvent contract
│   │   ├── obi/            # Order Book Imbalance — foundation layer
│   │   ├── ml/             # LSTM, PPO — middle layer
│   │   ├── events/         # Whale flow, FinBERT/LLM sentiment — top layer
│   │   └── composer/       # Signal aggregator → position_target
│   ├── risk/               # Circuit breakers, drawdown, position limits
│   ├── oms/                # SQLite-WAL state, reconciliation, idempotency
│   ├── telemetry/          # Prometheus exporters, structured logging
│   └── research/           # Backtester, hyperopt, GA optimizer, Jupyter
├── data/                   # QuestDB ingestion adapters + schema, on-chain feeds
├── config/                 # YAML/TOML configs per environment (testnet/main)
└── ops/                    # Docker compose, Grafana dashboards, alert rules
```

**Inter-process boundary:** Rust engine ↔ Python via gRPC over Unix Domain Socket. Rust owns the WS firehose and order submission; Python owns decisions and state. Decoupling enforces that a Python crash never strands a position.

---

## Phase 0 — Prerequisites (out-of-band, do before coding)

| Item | Notes |
|---|---|
| Binance Futures Testnet account | GitHub OAuth → generate test API key + secret |
| Ed25519 keypair | Generate locally; upload public to Binance, keep private offline |
| VPS provisioning | Tokyo or London region, bare-metal or HFE compute (Vultr/DigitalOcean) |
| Static IP whitelisted on key | Mandatory — uncovers any cloud-egress surprises early |
| Tooling | Python 3.12, Rust stable, `protoc`, `sbe-tool`, Docker, `chrony` |

**Gate:** Don't start Phase 1 until you can `curl` the testnet REST endpoint from your VPS and see your account.

---

## Phase 1 — Skeleton & Config (1–2 days)

- Initialize git repo, monorepo layout above, pre-commit hooks (ruff, clippy, rustfmt).
- `config/` with environment-keyed loader. Testnet endpoints per spec:
  - REST: `https://testnet.binancefuture.com`
  - WS Futures: `wss://testnet.binancefuture.com/ws-fapi/v1`
  - Mainnet split (when ready): `/public`, `/market`, `/private` per spec §"WebSocket API Architecture"
- Per-environment leverage cap config; testnet default = 1.
- Secrets loader: read Ed25519 private key from disk (never env-var, never repo).
- Single `make dev` / `make test` entrypoint.

**Exit criteria:** Empty project boots; configs load; secrets resolve; CI green.

---

## Phase 2 — Python Connectivity Stub (2–3 days)

Prove auth and the wire end-to-end before touching Rust.

- Python `httpx` REST client with Ed25519 request signer.
- Python `websockets` client subscribing to BTCUSDT `aggTrade` + `depth@100ms`.
- `X-MBX-USED-WEIGHT-1M` parser → log + Prometheus gauge.
- Heartbeat handler: respond to ping frames within window.
- Canary: place + cancel a 0.001 BTCUSDT testnet limit order at 1x leverage, assert ExecutionReport.

**Exit criteria:** A 60-minute Python-only test holds a WS connection, places + cancels orders without disconnect or 418.

---

## Phase 3 — Rust Hot Path (5–7 days)

Migrate the latency-sensitive layers to Rust. Python stays for orchestration.

- `tokio` + `tokio-tungstenite` WS client; one connection multiplexes streams.
- LOB reconstructor — apply diff depth updates against snapshot per Binance algorithm; ring-buffer for top-N levels.
- Order dispatcher — Ed25519 sign + REST submission, returns ExecutionReport.
- gRPC server (via `tonic`) exposing:
  - `Subscribe(streams) → stream<MarketEvent>`
  - `PlaceOrder(req) → OrderAck`
  - `CancelOrder(id) → CancelAck`
- Python `grpcio` client wires into the orchestrator.

**Why now, not later:** Once strategies depend on the Python WS path, ripping it out is painful. Move the boundary while it's cheap.

**Exit criteria:** Rust engine sustains 24h on testnet under simulated load; Python issues 100 round-trip orders via gRPC with p99 latency under a measured baseline.

---

## Phase 4 — OMS, State, Idempotency (3–4 days)

The bot must survive crashes without leaking positions.

- SQLite in WAL mode (per spec §"SQLite WAL for State Management").
- Tables: `orders` (client_order_id PK for idempotency), `positions`, `fills`, `risk_state`.
- Boot-time reconciliation: pull open orders + positions from Binance, diff against SQLite, resolve discrepancies before accepting new signals.
- Client order ID scheme: deterministic from (strategy_id, signal_hash, epoch_ms) so retries don't double-submit.

**Exit criteria:** Kill -9 the bot mid-order, restart, verify state matches Binance ground truth.

---

## Phase 5 — Market Data Layer (3–5 days)

- QuestDB via Docker; schema with native 2D array columns for L2 book snapshots (per spec §"QuestDB for Market Data").
- Rust engine writes via QuestDB ILP (InfluxDB line protocol) — non-blocking, doesn't compete with trading loop.
- Tick-level table: aggTrade, depthUpdate, markPrice.
- Snapshot table: periodic full-book persists for backtest reconstruction.
- Grafana panel: live depth heatmap, microprice, OBI.

**Exit criteria:** Replay a recorded testnet day in QuestDB; `ASOF JOIN` an order against the book state at submission time.

---

## Phase 6 — Risk Layer & Circuit Breakers (2–3 days)

Risk runs **between** the composer and the executor. Every order goes through it.

- Hard limits: per-symbol max position, gross exposure, max leverage (capped at 1x in testnet config), daily drawdown.
- Soft circuit breakers: error rate, latency spike, fill-rate anomaly → 300s "black-hole" halt (per spec §"Component Decoupling and Circuit Breakers").
- Kill switch: file-based + gRPC RPC; flips engine into cancel-all-and-flatten mode.

**Exit criteria:** Inject synthetic high-error scenario; verify breaker trips before reaching API ban thresholds.

---

## Phase 7 — Signal Framework + OBI Foundation Layer (4–6 days)

Build the composition infrastructure with the foundation layer as the first concrete signal. The framework matters more than this individual signal — Phases 7.5 and 7.6 plug into it.

- `Signal` ABC: `on_book(event) → SignalEvent | None`, `on_trade(event) → SignalEvent | None`, `on_fill(event)`.
- `SignalEvent` carries: direction, confidence (0..1), horizon, source_id.
- `Composer`: weighted aggregation → `PositionTarget(symbol, target_size, urgency, post_only_pref)`. Start with simple weighted sum, designed to be replaced by a regime-aware aggregator later.
- **OBI signal (foundation):** Compute order book imbalance over top-N levels. Emit directional SignalEvent when imbalance crosses thresholds.
- **OBI execution advisor:** Same OBI value also feeds the executor — skews quote prices, decides post-only vs take, picks slice size. Wires through the Risk Layer.
- Backtester harness: replays QuestDB ticks through the same `Signal` + `Composer` interfaces offline.

**Exit criteria:** Same code runs identical in backtest and on testnet; OBI baseline trades on BTCUSDT testnet for 24h with positive expected value (within backtest noise).

---

## Phase 7.5 — ML Overlay: LSTM Directional Forecast (5–8 days)

Add the middle layer as a second signal feeding the composer. Proves the composition framework actually composes.

- LSTM + Attention sequence model (per spec §"Deep Sequence Modeling") on minute-bar features.
- Frame as binomial classification (up/down sign) — spec cites 98.7% accuracy on this framing vs continuous regression.
- Inference path: prediction → SignalEvent with confidence = softmax probability.
- Training pipeline runs in `research/`; serialized model loaded by the live signal at boot.
- Composer now blends OBI + LSTM. Initial weights manually set; tune via Phase 10c if pursued.

**Exit criteria:** LSTM signal demonstrably shifts position bias in a backtest vs OBI-alone; live testnet PnL with overlay matches backtest within tolerance.

---

## Phase 7.6 — Event Overlay: Whale Flow + Sentiment (7–10 days)

Add the top layer. These signals are slower (minutes-to-hours horizon) and modulate strategy posture rather than tick-level decisions.

- **Whale flow:** Glassnode / Whale Alert API ingestion → exchange-inflow detector → SignalEvent biases short-side weight for the 15-minute window post-transfer (per spec §"On-Chain Data").
- **Sentiment:** FinBERT processes a streaming feed of Twitter/Reddit/news per asset. Emits a slow-moving sentiment SignalEvent.
- Composer extension: regime weights now derived from event layer (e.g. high-volatility narrative → reduce post-only preference, tighten risk).
- **Self-adaptive retraining hooks (FreqAI pattern):** background process refreshes LSTM weights nightly using prior day's QuestDB data + fill outcomes.

**Exit criteria:** End-to-end three-layer system runs on testnet for a week; observable in Grafana that event signals correlate with measurable shifts in composer output.

---

## Phase 8 — Observability (2–3 days, parallel-izable)

- Prometheus client lib in both Python and Rust.
- **RED metrics:** order request rate, error rate by code (429/418/4xx/5xx), latency p50/p95/p99.
- **USE metrics:** CPU per isolated core, WS buffer saturation, gRPC queue depth.
- **Signal metrics:** per-layer SignalEvent rate, confidence distribution, composer weight history.
- Grafana dashboards: trading PnL, risk state, infra health, per-signal contribution.
- Alertmanager → page on: heartbeat loss > 5s, circuit breaker tripped, daily drawdown > threshold, used-weight > 80% of cap.

**Exit criteria:** A blind ops engineer can tell from Grafana alone whether the bot is healthy and which signal layer is driving current PnL.

---

## Phase 9 — Linux Tuning (1 day, after Phase 3)

Do this once the workload is real enough to measure.

- Install PREEMPT_RT kernel.
- `isolcpus=` kernel param for Rust engine cores; pin via `taskset`.
- IRQ pinning for NIC interrupts to non-isolated cores.
- `sysctl` tuning: `net.core.somaxconn=65535`, `net.ipv4.tcp_max_syn_backlog=8192`, TCP window scaling.
- `chrony` with hardware timestamping if NIC supports it (PTP if available).
- Measure latency before/after; keep the win, ditch any change that didn't help.

---

## Phase 10 — Infrastructure Opt-Ins (post-MVP)

Strategy layers all live in Phases 7.x. What remains here is infra-level optimization, triggered by measurement:

| Phase | Capability | Spec ref | Trigger |
|---|---|---|---|
| 10a | **FIX Order Entry** | §"The FIX API" | OBI strategy bleeding to execution lag / queue position; or REST/WS rate ceiling becoming binding |
| 10b | **SBE encoding** | §"Eliminating Serialization Overhead" | JSON parse time appears in flamegraphs |
| 10c | **CGA-Agent hyperopt** | §"Evolutionary Optimization" | Composer weights and per-signal hyperparams need systematic tuning across regimes |
| 10d | **Capital Connect / VIP onboarding** | §"Corporate Verification" | Live PnL justifies real capital scale |

---

## Critical Sequencing Rules

1. **Plumbing before strategy.** Phases 1–6 are non-negotiable before any signal code (Phase 7+).
2. **Risk layer is an enforcement point.** Wire it before the first live signal; never bypass it "just for this test."
3. **Idempotency before performance.** A duplicate order from a retry costs more than 10ms of latency saves.
4. **Composer is the integration point.** New signals plug in via the `Signal` ABC and `SignalEvent` contract — never wire a new strategy directly to the executor. This is how layers stay composable.
5. **OBI is foundational, not optional.** Even when the ML and event layers express strong opinions, position changes go through the OBI execution advisor for slicing and quote placement.
6. **Testnet PnL is not real PnL.** Spec explicitly warns Testnet market data does not reflect real conditions. Use it for plumbing validation; switch to Demo Trading or small-capital mainnet for strategy validation.
7. **Don't tune the kernel until you can measure.** Phase 9 lives after Phase 3 for a reason.
