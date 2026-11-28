//! Finding Q2s on the network: a `TETHER?1` datagram to the broadcast addresses, answers collected for a moment.

use std::collections::HashMap;
use std::net::{IpAddr, Ipv4Addr, SocketAddr};
use std::time::Duration;

use serde::Serialize;
use tokio::net::UdpSocket;

use super::types::Announcement;

/// The discovery port.
pub const DISCOVERY_PORT: u16 = 7475;
const QUERY: &[u8] = b"TETHER?1";

/// A Q2 that answered.
#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct Found {
    pub device_id: String,
    pub name: String,
    /// `ip:port` of its link.
    pub host: String,
    /// Its protocol version.
    pub tether: u32,
}

/// Broadcasts on every IPv4 interface and collects answers for `wait`.
pub async fn discover(wait: Duration) -> std::io::Result<Vec<Found>> {
    let mut targets = vec![SocketAddr::from((Ipv4Addr::BROADCAST, DISCOVERY_PORT))];
    for iface in if_addrs::get_if_addrs().unwrap_or_default() {
        if let if_addrs::IfAddr::V4(v4) = &iface.addr
            && let Some(b) = v4.broadcast
            && !iface.is_loopback()
        {
            targets.push(SocketAddr::from((b, DISCOVERY_PORT)));
        }
    }
    discover_at(&targets, wait).await
}

/// Sends the query to `targets` and collects answers for `wait`, one per device id.
pub async fn discover_at(targets: &[SocketAddr], wait: Duration) -> std::io::Result<Vec<Found>> {
    let sock = UdpSocket::bind((Ipv4Addr::UNSPECIFIED, 0)).await?;
    sock.set_broadcast(true)?;
    for t in targets {
        if let Err(e) = sock.send_to(QUERY, t).await {
            tracing::debug!("discovery to {t}: {e}");
        }
    }
    let mut found: HashMap<String, Found> = HashMap::new();
    let deadline = tokio::time::Instant::now() + wait;
    let mut buf = [0u8; 1024];
    while let Ok(Ok((n, from))) = tokio::time::timeout_at(deadline, sock.recv_from(&mut buf)).await {
        let Ok(a) = serde_json::from_slice::<Announcement>(&buf[..n]) else { continue };
        let ip = match from.ip() {
            IpAddr::V6(v6) => v6.to_ipv4_mapped().map(IpAddr::V4).unwrap_or(IpAddr::V6(v6)),
            v4 => v4,
        };
        let host = SocketAddr::new(ip, a.port).to_string();
        found.insert(a.device_id.clone(), Found { device_id: a.device_id, name: a.name, host, tether: a.tether });
    }
    let mut out: Vec<Found> = found.into_values().collect();
    out.sort_by(|a, b| a.name.cmp(&b.name).then(a.device_id.cmp(&b.device_id)));
    Ok(out)
}
