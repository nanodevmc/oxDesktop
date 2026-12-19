use crate::logging::Logger;
use crate::protocol::{generate_relay_handshake, ClientHandshake, MsgSplitter};
use crate::routing::{mark_direct_tcp_dead, BackendConn, BackendStream};
use crate::tls::WsStream;
use ctr::cipher::StreamCipher;
use futures_util::{SinkExt, StreamExt};
use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Duration;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::sync::Mutex;
use tokio_tungstenite::tungstenite::Message;

// TCP EOF only closes the sender's half. Keep the pending read alive for
// a final response, but never leave a disconnected session parked forever.
async fn relay_until_close(
    upload: impl std::future::Future<Output = bool>,
    download: impl std::future::Future<Output = ()>,
) -> bool {
    tokio::pin!(download);
    tokio::select! {
        eof = upload => {
            if eof {
                let _ = tokio::time::timeout(Duration::from_secs(10), download).await;
            }
            false
        }
        _ = &mut download => true,
    }
}

fn unanswered_request(backend_closed: bool, sent: u64, received: u64) -> bool {
    backend_closed && sent != 0 && received == 0
}

pub async fn relay(
    client: TcpStream,
    peer: SocketAddr,
    mut handshake: ClientHandshake,
    backend: BackendConn,
    logger: Logger,
) {
    let dc_index = handshake.dc_index;
    let dc_id = handshake.dc_id;
    let relay = generate_relay_handshake(handshake.transport, dc_index);
    let mut to_server = relay.encrypt_to_server;
    let mut from_server = relay.decrypt_from_server;
    let _ = client.set_nodelay(true);
    let (mut client_read, mut client_write) = client.into_split();
    let mut up_bytes = 0u64;
    let mut down_bytes = 0u64;
    match backend.stream {
        BackendStream::Tcp(mut tcp) => {
            if let Err(error) = tcp.write_all(&relay.bytes).await {
                logger.warn(format!(
                    "[{peer}] {} relay handshake write failed: {error}",
                    backend.description
                )).await;
                return;
            }
            let (mut tcp_read, mut tcp_write) = tcp.into_split();
            let upload_logger = logger.clone();
            let download_logger = logger.clone();
            // Count both directions even though only one side finishes the select.
            let up_counter = Arc::new(std::sync::atomic::AtomicU64::new(0));
            let down_counter = Arc::new(std::sync::atomic::AtomicU64::new(0));
            let (up_seen, down_seen) = (up_counter.clone(), down_counter.clone());
            let backend_closed = relay_until_close(
                async {
                    let mut transferred = 0u64;
                    let mut buf = vec![0u8; 64 * 1024];
                    loop { let n = match client_read.read(&mut buf).await {
                        Ok(0) => return tcp_write.shutdown().await.is_ok(),
                        Err(error) => { upload_logger.warn(format!("[{peer}] client upload read failed: {error}")).await; break; },
                        Ok(n) => n
                    };
                        let mut clear = buf[..n].to_vec(); handshake.decrypt_from_client.apply_keystream(&mut clear);
                        to_server.apply_keystream(&mut clear); if let Err(error) = tcp_write.write_all(&clear).await {
                            upload_logger.warn(format!("[{peer}] client-to-backend write failed: {error}")).await;
                            break;
                        }
                        transferred += n as u64;
                        up_seen.store(transferred, std::sync::atomic::Ordering::Relaxed);
                    }
                    false
                },
                async {
                    let mut transferred = 0u64;
                    let mut buf = vec![0u8; 64 * 1024];
                    loop { let n = match tcp_read.read(&mut buf).await {
                        Ok(0) => { download_logger.info(format!("[{peer}] backend reached EOF" )).await; break; },
                        Err(error) => { download_logger.warn(format!("[{peer}] backend read failed: {error}")).await; break; },
                        Ok(n) => n
                    };
                        transferred += n as u64;
                        down_seen.store(transferred, std::sync::atomic::Ordering::Relaxed);
                        let mut clear = buf[..n].to_vec(); from_server.apply_keystream(&mut clear);
                        handshake.encrypt_to_client.apply_keystream(&mut clear); if let Err(error) = client_write.write_all(&clear).await {
                            download_logger.warn(format!("[{peer}] backend-to-client write failed: {error}")).await;
                            break;
                        }
                    }
                },
            ).await;
            up_bytes = up_counter.load(std::sync::atomic::Ordering::Relaxed);
            down_bytes = down_counter.load(std::sync::atomic::Ordering::Relaxed);
            // Telegram Desktop opens several connections and drops the
            // ones it does not need; only a close from Telegram's side with
            // nothing received says the route is blocked.
            if unanswered_request(backend_closed, up_bytes, down_bytes) {
                if let Some(address) = &backend.tcp_address {
                    logger.warn(format!(
                        "[{peer}] {} closed without any reply; {address} paused for 10 minutes",
                        backend.description
                    )).await;
                    mark_direct_tcp_dead(address);
                }
            }
        }
        BackendStream::WebSocket(ws) => {
            ws_relay(
                ws,
                &mut client_read,
                &mut client_write,
                &mut handshake,
                relay.bytes,
                to_server,
                from_server,
                &mut up_bytes,
                &mut down_bytes,
                logger.clone(),
                peer,
                &backend.description,
            )
            .await;
        }
    }
    logger.info(format!("[{peer}] DC{dc_id} stream closed ({up_bytes} bytes up, {down_bytes} bytes down; index {dc_index})")).await;
}

async fn ws_relay(
    mut ws: WsStream,
    client_read: &mut tokio::net::tcp::OwnedReadHalf,
    client_write: &mut tokio::net::tcp::OwnedWriteHalf,
    handshake: &mut ClientHandshake,
    init: [u8; 64],
    mut to_server: crate::protocol::Aes256Ctr,
    mut from_server: crate::protocol::Aes256Ctr,
    up_bytes: &mut u64,
    down_bytes: &mut u64,
    logger: Logger,
    peer: SocketAddr,
    backend_description: &str,
) {
    if let Err(error) = ws.send(Message::Binary(init.to_vec().into())).await {
        logger.warn(format!(
            "[{peer}] {} relay handshake send failed: {error}",
            backend_description
        )).await;
        return;
    }
    let (sink, mut source) = ws.split();
    let sink = Arc::new(Mutex::new(sink));
    let mut splitter = MsgSplitter::new(handshake.transport);
    let upload_logger = logger.clone();
    let download_logger = logger;
    let backend_description = backend_description.to_string();
    let upload = async {
        let mut buf = vec![0u8; 64 * 1024];
        let mut pulse = tokio::time::interval(Duration::from_secs(25));
        pulse.tick().await;
        loop {
            let res = tokio::select! { r = client_read.read(&mut buf) => r, _ = pulse.tick() => {
                if let Err(error) = sink.lock().await.send(Message::Ping(Vec::new().into())).await {
                    upload_logger.warn(format!("[{peer}] {} websocket ping failed: {error}", backend_description)).await;
                    return false;
                }
                continue;
            }};
            let n = match res {
                Ok(0) => { upload_logger.info(format!("[{peer}] client upload reached EOF" )).await; break; },
                Err(error) => { upload_logger.warn(format!("[{peer}] client upload read failed: {error}")).await; return false; },
                Ok(n) => n,
            };
            *up_bytes += n as u64;
            let mut clear = buf[..n].to_vec();
            handshake.decrypt_from_client.apply_keystream(&mut clear);
            let mut encrypted = clear.clone();
            to_server.apply_keystream(&mut encrypted);
            for part in splitter.split(&encrypted, &clear) {
                if let Err(error) = sink
                    .lock()
                    .await
                    .send(Message::Binary(part.into()))
                    .await
                {
                    upload_logger.warn(format!("[{peer}] client-to-websocket write failed: {error}")).await;
                    return false;
                }
            }
        }
        for tail in splitter.flush() {
            if let Err(error) = sink.lock().await.send(Message::Binary(tail.into())).await {
                upload_logger.warn(format!("[{peer}] websocket tail flush failed: {error}")).await;
                return false;
            }
        }
        true
    };
    let download = async {
        while let Some(result) = source.next().await {
            let msg = match result {
                Ok(m) => m,
                Err(error) => {
                    download_logger.warn(format!("[{peer}] {} websocket read failed: {error}", backend_description)).await;
                    break;
                },
            };
            match msg {
                Message::Binary(bytes) => {
                    *down_bytes += bytes.len() as u64;
                    let mut clear = bytes.to_vec();
                    from_server.apply_keystream(&mut clear);
                    handshake.encrypt_to_client.apply_keystream(&mut clear);
                    if let Err(error) = client_write.write_all(&clear).await {
                        download_logger.warn(format!("[{peer}] websocket-to-client write failed: {error}")).await;
                        break;
                    }
                }
                Message::Ping(bytes) => {
                    if let Err(error) = sink.lock().await.send(Message::Pong(bytes)).await {
                        download_logger.warn(format!("[{peer}] websocket pong failed: {error}")).await;
                        break;
                    }
                }
                Message::Close(_) => {
                    download_logger.info(format!("[{peer}] {} websocket sent close frame", backend_description)).await;
                    break;
                },
                _ => {}
            }
        }
    };
    relay_until_close(upload, download).await;
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::protocol::Transport;
    use tokio::net::TcpListener;

    #[test]
    fn idle_or_cancelled_connections_do_not_disable_a_route() {
        assert!(!unanswered_request(true, 0, 0));
        assert!(!unanswered_request(false, 128, 0));
        assert!(!unanswered_request(true, 128, 64));
        assert!(unanswered_request(true, 128, 0));
    }

    async fn pair() -> (TcpStream, TcpStream) {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let (a, b) = tokio::join!(TcpStream::connect(listener.local_addr().unwrap()), listener.accept());
        (a.unwrap(), b.unwrap().0)
    }

    #[tokio::test]
    async fn tcp_half_close_preserves_delayed_reply() {
        let (mut client, incoming) = pair().await;
        let (outgoing, mut server) = pair().await;
        let transport = Transport::Intermediate;
        let keys = generate_relay_handshake(transport, 2);
        let handshake = ClientHandshake {
            dc_index: 2, dc_id: 2, is_media: false, transport,
            decrypt_from_client: keys.encrypt_to_server,
            encrypt_to_client: keys.decrypt_from_server,
        };
        let backend = BackendConn {
            stream: BackendStream::Tcp(outgoing),
            description: "loopback".into(), tcp_address: None,
        };
        let task = tokio::spawn(relay(incoming, client.local_addr().unwrap(),
            handshake, backend, Logger::new(None)));
        tokio::time::timeout(Duration::from_secs(3), async {
            client.write_all(&[1; 16]).await.unwrap();
            client.shutdown().await.unwrap();
            let mut data = Vec::new();
            server.read_to_end(&mut data).await.unwrap();
            assert_eq!(data.len(), 64 + 16);
            server.write_all(&[2; 32]).await.unwrap();
            server.shutdown().await.unwrap();
            data.clear();
            client.read_to_end(&mut data).await.unwrap();
            assert_eq!(data.len(), 32);
            task.await.unwrap();
        }).await.unwrap();
    }

    #[tokio::test]
    async fn upload_error_cancels_pending_read() {
        let result = relay_until_close(async { false }, std::future::pending());
        assert!(!tokio::time::timeout(Duration::from_secs(1), result).await.unwrap());
    }
}
