//! Rust parity of scripts/ws_subscribe.py — proves the Rust hot path can ingest WS market data.
//!
//! Subscribes to BTCUSDT aggTrade + depth20@100ms via combined-stream URL,
//! decodes each message, and prints a compact line per event.

use std::time::{Duration, Instant};

use futures_util::StreamExt;
use serde::Deserialize;
use serde_json::Value;
use tokio_tungstenite::connect_async;
use tracing::{info, warn};

const WS_URL: &str =
    "wss://stream.binancefuture.com/stream?streams=btcusdt@aggTrade/btcusdt@depth20@100ms";

#[derive(Deserialize)]
struct Envelope {
    stream: String,
    data: Value,
}

fn fmt_trade(d: &Value) -> Option<String> {
    let qty: f64 = d.get("q")?.as_str()?.parse().ok()?;
    let px: f64 = d.get("p")?.as_str()?.parse().ok()?;
    let side = if d.get("m")?.as_bool().unwrap_or(false) { "SELL" } else { "BUY " };
    Some(format!("trade {side} qty={qty:>9.5} px={px:>10.2}"))
}

fn fmt_depth(d: &Value) -> Option<String> {
    let bids = d.get("b")?.as_array()?;
    let asks = d.get("a")?.as_array()?;
    if bids.is_empty() || asks.is_empty() {
        return Some(format!("depth bids={} asks={}", bids.len(), asks.len()));
    }
    let bid: f64 = bids[0].get(0)?.as_str()?.parse().ok()?;
    let ask: f64 = asks[0].get(0)?.as_str()?.parse().ok()?;
    let spread = ask - bid;
    Some(format!(
        "bid={bid:>10.2}  ask={ask:>10.2}  spread={spread:>5.2}  bids={:>3}  asks={:>3}",
        bids.len(),
        asks.len()
    ))
}

#[tokio::main(flavor = "multi_thread", worker_threads = 2)]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::from_default_env()
            .add_directive("info".parse()?))
        .with_target(false)
        .init();

    let duration_secs: u64 = std::env::var("WS_DURATION_S")
        .ok()
        .and_then(|s| s.parse().ok())
        .unwrap_or(0);

    info!("connecting to {}", WS_URL);
    let (ws, _resp) = connect_async(WS_URL).await?;
    info!("connected");
    let (_write, mut read) = ws.split();

    let start = Instant::now();
    let mut trade_count: u64 = 0;
    let mut depth_count: u64 = 0;

    while let Some(msg) = read.next().await {
        let msg = match msg {
            Ok(m) => m,
            Err(e) => {
                warn!("ws error: {e}");
                break;
            }
        };
        if !msg.is_text() {
            continue;
        }
        let raw = msg.into_text()?;
        let env: Envelope = match serde_json::from_str(&raw) {
            Ok(v) => v,
            Err(e) => {
                warn!("decode err: {e}");
                continue;
            }
        };
        if env.stream.ends_with("@aggTrade") {
            trade_count += 1;
            if let Some(line) = fmt_trade(&env.data) {
                info!("{line}");
            }
        } else if env.stream.contains("@depth") {
            depth_count += 1;
            if depth_count % 10 == 1 {
                if let Some(line) = fmt_depth(&env.data) {
                    info!("{line}");
                }
            }
        }

        if duration_secs > 0 && start.elapsed() >= Duration::from_secs(duration_secs) {
            info!("duration elapsed — totals: trades={trade_count} depth={depth_count}");
            return Ok(());
        }
    }

    Ok(())
}
