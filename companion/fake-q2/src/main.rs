//! `fake-q2 --card <dir>`: a fake Q2 on this machine, for developing the app without a device.
//!
//! The link listens on `--port` (default 7474) and discovery on UDP 7475, like a real Q2. The pairing code is
//! printed when a pairing starts and is also at `GET /_fake/pairing`; `POST /_fake/journal` with an event
//! (`{"type": "played", "path": "…"}`) makes something happen on the "player".

use std::net::SocketAddr;
use std::path::PathBuf;

use clap::Parser;

#[derive(Parser)]
#[command(about = "A fake Shanling Q2 running the Tether link, over a folder as its card")]
struct Args {
    /// The folder that plays the card (created if missing).
    #[arg(long)]
    card: PathBuf,
    /// Where paired clients are kept (default: <card>/.tether/fake-data).
    #[arg(long)]
    data: Option<PathBuf>,
    /// The Q2's name.
    #[arg(long, default_value = "Pocket")]
    name: String,
    /// The address to listen on.
    #[arg(long, default_value = "0.0.0.0")]
    bind: std::net::IpAddr,
    /// The link's TCP port.
    #[arg(long, default_value_t = 7474)]
    port: u16,
    /// The discovery UDP port (0 turns discovery off).
    #[arg(long, default_value_t = 7475)]
    discovery_port: u16,
    /// The card's size in GB.
    #[arg(long, default_value_t = 64)]
    capacity_gb: u64,
}

#[tokio::main]
async fn main() -> std::io::Result<()> {
    let a = Args::parse();
    std::fs::create_dir_all(&a.card)?;
    let opts = fake_q2::Options {
        card: a.card,
        data: a.data,
        name: a.name,
        http: SocketAddr::new(a.bind, a.port),
        discovery: (a.discovery_port != 0).then(|| SocketAddr::new(a.bind, a.discovery_port)),
        capacity: a.capacity_gb * 1_000_000_000,
    };
    let q2 = fake_q2::FakeQ2::start(opts).await?;
    println!("fake Q2 {} listening on {}", q2.device_id(), q2.addr());
    if let Some(d) = q2.discovery_addr() {
        println!("discovery on udp {d}");
    }
    tokio::signal::ctrl_c().await?;
    Ok(())
}
