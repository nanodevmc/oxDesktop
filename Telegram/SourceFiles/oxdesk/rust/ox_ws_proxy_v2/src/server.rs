use crate::config::Config;
use crate::http_proxy;
use crate::logging::Logger;
use crate::protocol::parse_client_handshake;
use crate::relay;
use crate::routing::{candidate_hosts, decode_cf_domains, get_dc_ips, race_backend_connection};
use crate::tls::create_verified_connector;
use crate::watchdog;
use std::net::SocketAddr;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::io::AsyncReadExt;
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::Semaphore;
use tokio_rustls::TlsConnector;

/// Connections in a row for which every route failed. Reset by any success.
static FAILED_IN_ROW: AtomicU32 = AtomicU32::new(0);

/// After this many total failures in a row the log gets a plain hint.
const FAILURE_HINT_AFTER: u32 = 3;
const FAILURE_HINT_EVERY: u32 = 50;

struct RouteGate {
    attempts: Semaphore,
    state: Mutex<(u32, Option<Instant>)>,
}

impl RouteGate {
    fn new() -> Self {
        Self {
            attempts: Semaphore::new(2),
            state: Mutex::new((0, None)),
        }
    }

    fn ready(&self, now: Instant) -> bool {
        let state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        state.1.map_or(true, |until| now >= until)
    }

    fn record(&self, success: bool, now: Instant) {
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        if success {
            *state = (0, None);
        } else {
            state.0 = state.0.saturating_add(1).min(4);
            state.1 = Some(now + Duration::from_secs(1 << state.0));
        }
    }
}

pub async fn run() -> Result<(), Box<dyn std::error::Error>> {
    let config = Config::parse(std::env::args().skip(1))
        .map_err(|error| format!("invalid arguments: {error}"))?;
    if let Some(pid) = config.parent_pid {
        watchdog::start_watchdog(pid);
    }
    let logger = Logger::new(config.log_file.clone());
    let connector = Arc::new(create_verified_connector());
    let cf_domains = Arc::new(decode_cf_domains());
    let gates = Arc::new((0..5).map(|_| RouteGate::new()).collect::<Vec<_>>());
    let listener = TcpListener::bind(SocketAddr::from(([127, 0, 0, 1], config.port))).await?;
    logger
        .info(format!("listening on 127.0.0.1:{}", config.port))
        .await;
    let secret = Arc::new(config.secret);
    loop {
        let (socket, peer) = listener.accept().await?;
        let secret = secret.clone();
        let connector = connector.clone();
        let cf_domains = cf_domains.clone();
        let logger = logger.clone();
        let gates = gates.clone();
        let port = config.port;
        tokio::spawn(async move {
            handle_client(
                socket, peer, port, secret, connector, cf_domains, gates, logger,
            )
            .await;
        });
    }
}

async fn handle_client(
    mut client: TcpStream,
    peer: SocketAddr,
    port: u16,
    secret: Arc<Vec<u8>>,
    connector: Arc<TlsConnector>,
    cf_domains: Arc<Vec<String>>,
    gates: Arc<Vec<RouteGate>>,
    logger: Logger,
) {
    let mut peek = [0u8; 16];
    let n = match client.peek(&mut peek).await {
        Ok(n) if n > 0 => n,
        _ => return,
    };
    if http_prefix(&peek[..n]) {
        if n < 8 && (b"CONNECT ".starts_with(&peek[..n]) || b"GET ".starts_with(&peek[..n])) {
            tokio::time::sleep(std::time::Duration::from_millis(15)).await;
        }
        if http_proxy::looks_like_http(&client).await {
            http_proxy::handle(client, peer, port, connector, logger).await;
            return;
        }
    }
    let mut raw = [0u8; 64];
    if client.read_exact(&mut raw).await.is_err() {
        return;
    }
    let handshake = match parse_client_handshake(raw, &secret) {
        Ok(value) => value,
        Err(error) => {
            logger
                .warn(format!("[{peer}] rejected MTProto handshake: {error}"))
                .await;
            return;
        }
    };
    let Some(dc) = standard_dc(handshake.dc_index) else {
        logger
            .warn(format!(
                "[{peer}] unsupported MTProto DC index {}",
                handshake.dc_index
            ))
            .await;
        return;
    };
    let hosts = candidate_hosts(dc, handshake.is_media);
    let gate = &gates[usize::from(dc - 1)];
    let permit = match tokio::time::timeout(Duration::from_secs(12), gate.attempts.acquire()).await
    {
        Ok(Ok(permit)) => permit,
        _ => return,
    };
    if !gate.ready(Instant::now()) {
        return;
    }
    let backend = race_backend_connection(
        dc,
        get_dc_ips(dc),
        &hosts,
        cf_domains,
        connector,
        &logger,
        peer,
    )
    .await;
    gate.record(backend.is_some(), Instant::now());
    drop(permit);
    match backend {
        Some(backend) => {
            FAILED_IN_ROW.store(0, Ordering::Relaxed);
            relay::relay(client, peer, handshake, backend, logger).await
        }
        None => {
            logger
                .warn(format!("[{peer}] no route available for DC{dc}"))
                .await;
            let failed = FAILED_IN_ROW.fetch_add(1, Ordering::Relaxed) + 1;
            if failed == FAILURE_HINT_AFTER
                || (failed > FAILURE_HINT_AFTER && failed % FAILURE_HINT_EVERY == 0)
            {
                logger
                    .warn(format!(
                        "{failed} connections in a row failed on every route, \
                         including direct TCP to Telegram. Check DNS, network, \
                         firewall / antivirus rules for oxWsProxy.exe and VPN \
                         routing, or turn the built-in proxy off."
                    ))
                    .await;
            }
        }
    }
}

fn standard_dc(index: i16) -> Option<u8> {
    let dc = index.unsigned_abs();
    (1..=5).contains(&dc).then_some(dc as u8)
}

fn http_prefix(bytes: &[u8]) -> bool {
    [
        b"GET ".as_slice(),
        b"POST ",
        b"HEAD ",
        b"PUT ",
        b"DELETE ",
        b"OPTIONS ",
        b"CONNECT ",
        b"PATCH ",
    ]
    .iter()
    .any(|prefix| prefix.starts_with(bytes) || bytes.starts_with(prefix))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn routes_only_supported_dc_indices() {
        assert_eq!(standard_dc(2), Some(2));
        assert_eq!(standard_dc(-4), Some(4));
        assert_eq!(standard_dc(201), None);
        assert_eq!(standard_dc(0), None);
        assert_eq!(standard_dc(i16::MIN), None);
    }

    #[test]
    fn failed_routes_back_off_and_recover() {
        let gate = RouteGate::new();
        let now = Instant::now();
        assert!(gate.ready(now));
        gate.record(false, now);
        assert!(!gate.ready(now + Duration::from_secs(1)));
        assert!(gate.ready(now + Duration::from_secs(2)));
        gate.record(true, now);
        assert!(gate.ready(now));
    }

    #[test]
    fn recognizes_supported_http_methods_only() {
        assert!(http_prefix(b"CONNECT "));
        assert!(http_prefix(b"GE"));
        assert!(!http_prefix(b"\xef\xef\xef\xef"));
    }
}
