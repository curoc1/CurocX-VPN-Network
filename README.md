# CurocX VPN & Network

**Version 1.0.0 · Windows · Turkish interface**

Which app opened a connection? Where might the remote server be? How much traffic is crossing the network adapter? CurocX brings those questions into one Windows workspace.

![Network Studio overview with a 3D globe, application connections and traffic history](docs/overview.png)

*The screenshot uses sample traffic, application names and endpoints for privacy. The running application reads Windows counters and socket tables.*

## Try it in three minutes after setup

1. Open **Genel bakış** and choose your active network adapter. Compare the upload and download graphs with the number of open TCP connections.
2. Select an application, then **Canlı soketlere git** to inspect its local and remote endpoints. Use the protocol filter or export the filtered table as CSV.
3. Open **Araçlar → Gecikme ölçümü** and start a loopback measurement. The chart shows response time, variation and missed replies. Loopback measures your own machine. The optional Astra target measures an external path.

## Install on Windows

Use 64-bit Python 3.11 with the Python launcher, Node.js 22 and a WebGL-capable graphics adapter. Extract the entire project first. Run **Setup-Windows.cmd** once to create a virtual environment, install dependencies, build the interface and launch Studio. For subsequent launches use **Start-Studio.cmd**.

For a manual setup, run the following in PowerShell from the project directory.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --ignore-scripts
npm.cmd run build
.\.venv\Scripts\python.exe studio_window.py
```

For the browser interface only, run `.venv\Scripts\python.exe studio.py` and open [localhost](http://127.0.0.1:4390/). The desktop app uses a separate loopback port and adds nine Qt modules.

The build restores bundled globe models, textures and the local IP index from the checksummed volumes in `assets/`. Keep the volumes together. This step requires no download.

## How it works

| Component | Purpose |
| --- | --- |
| Python and psutil | Sample interface counters and associate TCP and UDP sockets with processes |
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
.\.venv\Scripts\python.exe -B -m unittest discover
.\.venv\Scripts\python.exe -B studio_window.py --verify
.\.venv\Scripts\python.exe -B check_window.py
```

The optional Edge checks use a running browser server and may write local screenshots. Start it with the browser command above, then run `node toolbox-check.mjs` and `node rules-check.mjs` in another terminal. Live data tests depend on external providers.

**Roadmap** · The next major version will focus on interface design and consistent navigation across the desktop and browser tools.
