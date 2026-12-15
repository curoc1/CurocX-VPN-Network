# CurocX VPN & Network

**Rust standalone edition · 1.3.5 · Windows x64 · Turkish interface**

[Download Windows x64 installer (.exe)](https://github.com/curoc1/CurocX-VPN-Network/releases/download/v1.3.5/CurocX-Network-Setup-1.3.5-x64.exe) · [Rust source](rust/) · [Dashboard source](https://github.com/curoc1/CurocX-VPN-Network/tree/desktop/src) · [Full Python/Qt desktop edition](https://github.com/curoc1/CurocX-VPN-Network/tree/desktop)

Watch network activity in a 3D globe, see which applications own open sockets and inspect the status of local VPN services. The Windows application runs a Rust server on an ephemeral loopback port and renders the dashboard in its own WPF window using Microsoft Edge WebView2. It requires no Python, Node.js or administrator privileges for ordinary monitoring.

![Studio dashboard with sample traffic and a 3D globe](docs/overview.png)

*The overview image uses sample data for privacy. It shows the original dashboard layout.*

[Product page](https://curocx.com/CurocxNetwork) · [Feature coverage and limitations](https://github.com/curoc1/CurocX-VPN-Network/blob/desktop/docs/coverage.md)

Windows 1.3.5 corrects the CurocX wordmark across all six themes and the Windows installer. Windows 1.3.4 verifies installed files before launch, remembers the selected theme between sessions and offers **Yeniden dene** if the measurement process stops. The Windows application uses the existing Rust 1.3.2 engine.

Version 1.3.2 includes six theme-aware vector wordmarks. [Choose a theme on the product page](https://www.curocx.com/CurocxNetwork/). Version 1.3.1 added a local process and parent view, TCP/UDP counts, selected Windows service and network adapter diagnostics, and side-by-side WireGuard field summaries. Open **VPN ve sunucu → Sistem izleme** or **Profil karşılaştır**. The comparison history holds up to eight summaries in memory.

## Windows 1.3

Run **CurocX-Network-Setup-1.3.5-x64.exe** and choose **Kur ve aç** (or **Güncelle ve aç** for an upgrade). The window uses .NET Framework 4.8 and Microsoft Edge WebView2 Runtime. The installer places the Rust dashboard, map data and supporting files in your Windows user profile. Use the **CurocX Network** desktop shortcut to start. For the optional Qt tools, open **CurocX Tüm Araçlar** in the Start menu. The first launch of those tools downloads additional packages. The installer is unsigned. [Release details and SHA-256](https://github.com/curoc1/CurocX-VPN-Network/releases/tag/v1.3.5).

**VPN ve sunucu → Bağlantım** reads the CurocX tunnel and exports a status report without addresses or keys. **Profil kontrolü** summarizes WireGuard fields locally and never executes configuration commands. It does not activate a profile. Desktop search uses **Ctrl+K**.

The dashboard adds a two-target latency history with CSV, Wi-Fi channel counts, linked packet-header and byte selection, and Postman v2.1 template exchange. Templates omit scripts, authentication and parameter values. Check URLs before sharing. Capture inspection is local and limited to recognized headers.

## Quick start

1. Run the Windows installer linked above.
2. Open **CurocX Network** from the desktop. The first launch checks the data packs and extracts the offline IP index.
3. In **Genel bakış**, select an adapter, then open **Canlı soketler** to inspect processes. Try **Araçlar → Gecikme ölçümü** for a loopback test.
4. Close the window to stop its Rust process.

The Windows installer has SHA-256 `00c9595e362e070c0fd73734f84c48cfe11c986c47f5d166109e699369b75190`. Build from source if you prefer.

## Build and test

Use stable Rust for Windows x64, MSVC build tools and the Windows SDK. Run these commands from the root of the source tree.

```powershell
cargo test --locked --release
cargo run --locked --release -- open
```

The `serve` command prints the local URL without opening a browser. Use `snapshot` for JSON throughput and application statistics, or `sockets` for the process and endpoint table. Socket output is sensitive. The first server launch restores the location index used by the CLI.

## Components and limits

- Rust implements the HTTP API, 15-minute counter history, TCP/UDP process mapping, offline IP lookup, fixed-target ICMP, Wi-Fi observations, globe data requests and read-only Windows service status. Wi-Fi data depends on Windows permissions.
- The embedded dashboard uses React, TypeScript, Three.js and Satellite.js. The browser handles capture-file analysis, API requests and visualization. To rebuild dashboard.zip, follow the [dashboard build instructions](https://github.com/curoc1/CurocX-VPN-Network/tree/desktop#source-layout). The [integration test](https://github.com/curoc1/CurocX-VPN-Network/blob/desktop/check_standalone.py) exercises the built executable.
- The Rust edition shows VPN status. SSH provisioning and nine Qt tools remain available in the [desktop download](https://github.com/curoc1/CurocX-VPN-Network/releases/download/v1.3.5/CurocX-Network-Setup-1.3.5-x64.exe). Rate rules are drafts. No kernel driver or live packet capture is bundled.
- Map positions are estimates. A 50 km circle is a scale reference. Satellite positions use orbital elements. Flight and ship coverage depends on the providers.

## Privacy and sources

The local service binds to 127.0.0.1. Socket lists and destination lookups stay local. Public exit lookups contact IPWho.is or ipify. Globe requests can send map center coordinates to CurocX Astra. Other data sources include Open Waters, CelesTrak, DB-IP and Natural Earth. API Studio sends requests to the destinations you choose. Do not expose the loopback server through a proxy.

See the [country data notice](https://github.com/curoc1/CurocX-VPN-Network/blob/desktop/public/data/countries-LICENSE-MPL-2.0.txt) and [Space Radar license](https://github.com/curoc1/CurocX-VPN-Network/blob/desktop/public/models/space-radar-license.txt).
