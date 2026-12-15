# CurocX VPN & Network

[![Rust network engine](https://img.shields.io/badge/Rust-network_engine-b7410e?logo=rust)](rust/main.rs) **v1.3.5 · Windows x64 · Turkish interface**

[Download Windows v1.3.5 installer (.exe)](https://github.com/curoc1/CurocX-VPN-Network/releases/download/v1.3.5/CurocX-Network-Setup-1.3.5-x64.exe) · [Windows v1.0.0](https://github.com/curoc1/CurocX-VPN-Network/archive/refs/heads/windows-v1.0.0.zip) · [Original source release](https://github.com/curoc1/CurocX-VPN-Network/releases/tag/v1.0.0)

[Product page](https://curocx.com/CurocxNetwork) · [Feature coverage and limitations](https://github.com/curoc1/CurocX-VPN-Network/blob/desktop/docs/coverage.md)

Windows 1.3.5 corrects the CurocX wordmark across all six themes and the Windows installer. Windows 1.3.4 verifies installed files before launch, remembers the selected theme between sessions and offers **Yeniden dene** if the measurement process stops. The Windows application uses the existing Rust 1.3.2 engine.

Version 1.3.2 includes six theme-aware vector wordmarks. [Choose a theme on the product page](https://www.curocx.com/CurocxNetwork/). Version 1.3.1 added a local process and parent view, TCP/UDP counts, selected Windows service and network adapter diagnostics, and side-by-side WireGuard field summaries. Open **VPN ve sunucu → Sistem izleme** or **Profil karşılaştır**. The comparison history holds up to eight summaries in memory.

## Windows 1.3

Run **CurocX-Network-Setup-1.3.5-x64.exe** and choose **Kur ve aç** (or **Güncelle ve aç** for an upgrade). The window uses .NET Framework 4.8 and Microsoft Edge WebView2 Runtime. The installer places the Rust dashboard, map data and supporting files in your Windows user profile. Use the **CurocX Network** desktop shortcut to start. For the optional Qt tools, open **CurocX Tüm Araçlar** in the Start menu. The first launch of those tools downloads additional packages. The installer is unsigned. [Release details and SHA-256](https://github.com/curoc1/CurocX-VPN-Network/releases/tag/v1.3.5).

**VPN ve sunucu → Bağlantım** reads the CurocX tunnel and exports a status report without addresses or keys. **Profil kontrolü** summarizes WireGuard fields locally and never executes configuration commands. It does not activate a profile. Desktop search uses **Ctrl+K**.

The dashboard adds a two-target latency history with CSV, Wi-Fi channel counts, linked packet-header and byte selection, and Postman v2.1 template exchange. Templates omit scripts, authentication and parameter values. Check URLs before sharing. Capture inspection is local and limited to recognized headers.

Which app opened a connection? Where might the remote server be? How much traffic is crossing the network adapter? CurocX brings those questions into one Windows workspace.

![Network Studio overview with a 3D globe, application connections and traffic history](docs/overview.png)

*The screenshot uses sample traffic, application names and endpoints for privacy. The running application reads Windows counters and socket tables.*

## Source layout

This branch holds the Python/Qt desktop, the editable React/Three.js dashboard and the Rust engine. The [standalone release](https://github.com/curoc1/CurocX-VPN-Network/tree/main) runs the dashboard from a native Rust server. To reproduce its bundled frontend here, use a Git checkout, install the dependencies below, run `npm.cmd run build` then `py -3.11 build_dashboard.py`. The archive contains the compiled client and static files. The Rust executable embeds it at compile time. Run `cargo run --release --locked -- open` to test the standalone mode. For an integration test run `py -3.11 check_standalone.py target/release/curocx-network.exe`. Add `--web` when PySide6 is installed.

## Try it in three minutes after setup

1. Open **Genel bakış** and choose your active network adapter. Compare the upload and download graphs with the number of open TCP connections.
2. Select an application, then **Canlı soketlere git** to inspect its local and remote endpoints. Use the protocol filter or export the filtered table as CSV.
3. Open **Araçlar → Gecikme ölçümü** and start a loopback measurement. The chart shows response time, variation and missed replies. Loopback measures your own machine. The optional Astra target measures an external path.

## Rust network engine

The [Rust code](rust/) reads Windows interface counters and TCP/UDP tables, matches processes by PID and groups active connections by application and estimated location. The worker communicates with Studio through local pipes. It does not open a listening port. Python hosts the Qt modules and loopback API. React and Three.js render the dashboard.

Look for **Rust · Yerel ölçüm** in the status bar. **Python · Yerel ölçüm** indicates that the compatibility sampler is active. Set `STUDIO_ENGINE=python` before launch to select it explicitly. Windows may expose additional virtual switches to the Rust sampler.

### Run Rust independently

From the repository root on Windows x64 with stable Rust, MSVC build tools and the Windows SDK installed, run the following commands. The CLI works without Python or Node.js. Geographic estimates require the restored ip-city dataset. Treat socket output as private.

```powershell
cargo test --locked
cargo run --locked --release -- snapshot
cargo run --locked --release -- sockets
```

## Build the desktop app from source

Install the Rust prerequisites above for native monitoring. Use 64-bit Python 3.11 with the Python launcher, Node.js 22 and a WebGL-capable graphics adapter. Extract the entire project first. Run **Setup-Windows.cmd** once to create a virtual environment, install dependencies, build the interface and launch Studio. For subsequent launches use **Start-Studio.cmd**.

For a manual setup, run the following in PowerShell from the project directory.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
npm.cmd run build
cargo build --locked --release
.\.venv\Scripts\python.exe studio_window.py
```

For the browser interface only, run `.venv\Scripts\python.exe studio.py` and open [localhost](http://127.0.0.1:4390/). The desktop app uses a separate loopback port and adds nine Qt modules.

The build restores bundled globe models, textures and the local IP index from the checksummed volumes in `assets/`. Keep the volumes together. This step requires no download.

## How it works

| Component | Purpose |
| --- | --- |
| Rust and Windows IP Helper | Measure adapter throughput, enumerate sockets, group processes and locate destinations |
| Python, Qt and psutil | Host desktop tools, serve the local API and provide fallback sampling |
| React, TypeScript and Three.js | Render the dashboard, application details, traffic charts and globe |
| Local DB-IP index | Estimate destination coordinates without uploading the socket list |
| Satellite.js and a web worker | Compute time-dependent satellite positions from orbital elements |
| PySide6 and Qt WebEngine | Host the web interface alongside native API, Wi-Fi, terminal, tunnel and diagnostic tools |

![The six tools in the browser workspace](docs/tools.png)

The browser API client supports HTTP and GraphQL within browser CORS rules. The packet viewer reads PCAP and PCAPNG headers locally, up to 32 MiB and 50,000 packets. Wi-Fi analysis depends on Windows permissions and an available wireless adapter.

## What v1 measures

- Adapter graphs show total throughput. Application rankings count connections and do not measure bytes per process.
- Connection arcs join estimated locations. A VPN can change the visible exit. The 50 km circle is a scale reference. IP location errors can be larger.
- Aircraft and ship motion uses reported speed and course for up to 20 and 40 seconds respectively. Satellite positions are SGP4 estimates. Source outages, delays and incomplete coverage are possible.
- Speed, quota and access rules in the browser are inactive drafts. No kernel driver or live capture runtime is bundled.
- The SSH setup flow includes WireGuard and OpenVPN provisioning for a server you administer. Confirming installation changes the remote system. The release checks cover local validation and test connections. A production VPN deployment was not verified. Other engine choices are experimental or planning options.

## Privacy and data sources

Studio listens on loopback. Treat socket exports, API requests, local databases, terminal history and VPN profiles as private. Native modules may save data under their own data directories. Do not expose the local service through a public proxy.

The network layer queries IPWho.is or ipify for the public exit. These services see the requesting IP. Destination lookups use [DB-IP](https://db-ip.com/) locally. Globe layers request regional data using the map center from [CurocX Astra](https://test.curocx.com/) and vessel tiles from [Open Waters](https://openwaters.io/). Orbital data comes from [CelesTrak](https://celestrak.org/). Other sources include [OpenSky](https://opensky-network.org/) and [Natural Earth](https://www.naturalearthdata.com/). See the included [country data notice](public/data/countries-LICENSE-MPL-2.0.txt) and [Space Radar license](public/models/space-radar-license.txt).

## Verification

```powershell
npm.cmd test
cargo test --locked --release
.\.venv\Scripts\python.exe -B check_engine.py
.\.venv\Scripts\python.exe -B -m unittest discover
.\.venv\Scripts\python.exe -B studio_window.py --verify
.\.venv\Scripts\python.exe -B check_window.py
```

The optional Edge checks use a running browser server and may write local screenshots. Start it with the browser command above, then run `node toolbox-check.mjs` and `node rules-check.mjs` in another terminal. Live data tests depend on external providers.

**Roadmap** · The next major version will focus on interface design and consistent navigation across the desktop and browser tools.


## Build the Windows installer

With the Windows distribution commit available locally, run `python installer/build.py "C:\Program Files (x86)\NSIS\makensis.exe"` using Python 3.11, NSIS 3, .NET Framework 4.8 and Microsoft.Web.WebView2 1.0.3179.45 restored in your NuGet cache. The build uses the pinned Windows release tree. For a test extraction without shortcuts or registry entries, run the installer with `--extract "C:\path\to\new-folder"`. The uninstaller removes packaged files and leaves user settings, data and generated caches intact.
