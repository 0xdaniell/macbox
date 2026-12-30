// Run as a reims-restore example on a disposable source checkout.
// Read the Apple manifest and ask TSS about the version using the same APIs as Reims.
// Never create a VM or retain tickets, nonces or device identifiers.
use anyhow::{Context, Result, ensure};
use reims_restore::{
    http::HttpRange,
    ipsw::read_member,
    manifest::{BuildManifest, VARIANT_ERASE, VARIANT_INSTALL},
    releases::{RELEASES, check_display},
    source::ReadAt,
    tss::{self, ApNonces, ApTicket, TssClient},
};
use std::sync::Arc;

fn main() -> Result<()> {
    let version = std::env::args().nth(1).context("expected a macOS version")?;
    let release = RELEASES.iter().find(|r| r.version == version).context("unknown release")?;
    let remote = Arc::new(HttpRange::open(release.url)?);
    ensure!(release.size == remote.len(), "unexpected archive size");
    let manifest = BuildManifest::parse(&read_member(remote, "BuildManifest.plist")?)?;
    ensure!(manifest.product_version()? == version && manifest.build_version()? == release.build,
            "unexpected build");
    let install = manifest.vma2_identity(VARIANT_INSTALL)?;
    let erase = manifest.vma2_identity(VARIANT_ERASE)?;
    ensure!(check_display(&version)?.is_none(), "display compatibility needs review");
    println!("macOS {version} {} ({} bytes), VirtualMac2,1 install and erase identities, display table OK",
             release.build, release.size);
    let client = TssClient::new();
    let device = tss::random_ecid()?;
    let nonces = ApNonces::generate()?;
    client.ap_ticket(&install, ApTicket::Boot, device, &nonces)?;
    client.ap_ticket(&erase, ApTicket::Sfr, device, &nonces)?;
    client.cryptex1_ticket(&install, device, &nonces.ap_nonce)?;
    println!("Apple TSS returned boot, SFR and Cryptex1 tickets for this probe");
    Ok(())
}
