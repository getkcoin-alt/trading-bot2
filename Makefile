.PHONY: help dev install check-auth ws canary oms-demo rust-build rust-ws clean

PY := .venv/bin/python
PIP := .venv/bin/pip
CARGO := /root/.cargo/bin/cargo
export PYTHONPATH := $(CURDIR)

help:
	@echo "make install     — create venv + install deps"
	@echo "make check-auth  — Phase 0 gate: signed REST call to testnet"
	@echo "make ws          — Phase 2a: stream live BTCUSDT depth + trades (Python)"
	@echo "make canary      — Phase 2b: place + cancel a BTCUSDT limit"
	@echo "make oms-demo    — Phase 4: end-to-end OMS lifecycle on testnet"
	@echo "make rust-build  — Phase 3: build rust-engine binaries (release)"
	@echo "make rust-ws     — Phase 3: stream live BTCUSDT via Rust hot path"
	@echo "make clean       — remove caches"

install:
	python3 -m venv .venv
	$(PIP) install --quiet -e .

check-auth:
	$(PY) scripts/check_auth.py

ws:
	$(PY) scripts/ws_subscribe.py

canary:
	$(PY) scripts/canary_order.py

oms-demo:
	$(PY) scripts/oms_demo.py

rust-build:
	cd rust-engine && $(CARGO) build --release

rust-ws:
	WS_DURATION_S=$${WS_DURATION_S:-0} ./rust-engine/target/release/ws-subscribe

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf .ruff_cache
