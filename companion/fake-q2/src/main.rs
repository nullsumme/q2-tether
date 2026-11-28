//! `fake-q2 --card <dir>`: a fake Q2 on this machine, for developing the app without a device.
//!
//! The link listens on `--port` (default 7474) and discovery on UDP 7475, like a real Q2. The pairing code is
//! printed when a pairing starts and is also at `GET /_fake/pairing`; `POST /_fake/journal` with an event
//! (`{"type": "played", "path": "…"}`) makes something happen on the "player"; `POST /_fake/firmware` with
//! `{"answer": "ok"}` or `{"answer": "cancel"}` answers a firmware install's confirmation (or `--firmware-auto`).

use std::net::SocketAddr;
use std::path::PathBuf;
use std::time::Duration;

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
    /// The installed firmware's version (hello's "version").
    #[arg(long, default_value = "V044i")]
    version: String,
    /// Be an older Q2: no "firmware" feature (and no version) in hello.
    #[arg(long)]
    no_firmware: bool,
    /// Answer a firmware install's confirmation by itself after 3 s: ok (flashes) or cancel (declines).
    #[arg(long, value_parser = ["ok", "cancel"])]
    firmware_auto: Option<String>,
    /// How long a flash keeps the link away, in seconds.
    #[arg(long, default_value_t = 8)]
    flash_secs: u64,
    /// The battery level it reports (percent).
    #[arg(long, default_value_t = 80)]
    battery: u8,
    /// Report the battery as not charging.
    #[arg(long)]
    unplugged: bool,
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
        version: a.version,
        firmware: !a.no_firmware,
        firmware_auto: a
            .firmware_auto
            .map(|s| (if s == "ok" { fake_q2::Answer::Ok } else { fake_q2::Answer::Cancel }, Duration::from_secs(3))),
        flash_time: Duration::from_secs(a.flash_secs),
    };
    let q2 = fake_q2::FakeQ2::start(opts).await?;
    q2.set_battery(a.battery, !a.unplugged);
    println!("fake Q2 {} listening on {}", q2.device_id(), q2.addr());
    if let Some(d) = q2.discovery_addr() {
        println!("discovery on udp {d}");
    }
    tokio::signal::ctrl_c().await?;
    Ok(())
}
