//! Run the packaged server in isolation. No remote providers are contacted.
use std::io::{BufRead, BufReader};
use std::net::UdpSocket;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};
use serde_json::Value;

struct ChildGuard(Child);
impl Drop for ChildGuard {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

#[test]
fn rust_server_reports_live_sockets_and_blocks_cross_origin_reads() {
    let socket = UdpSocket::bind("127.0.0.1:0").unwrap();
    let port = socket.local_addr().unwrap().port();
    let mut server = ChildGuard(Command::new(env!("CARGO_BIN_EXE_curocx-network"))
        .arg("serve").env("STUDIO_PORT", "0").stdout(Stdio::piped()).spawn().unwrap());
    let mut url = String::new();
    BufReader::new(server.0.stdout.take().unwrap()).read_line(&mut url).unwrap();
    let base = url.trim();
    assert!(base.starts_with("http://127.0.0.1:"));
    let client = reqwest::blocking::Client::builder().no_proxy()
        .timeout(Duration::from_secs(5)).build().unwrap();
    let get = |path: &str| client.get(format!("{base}{path}"))
        .header("Sec-Fetch-Site", "same-origin");
    assert_eq!(get("api/sockets").send().unwrap().status(), 403);
    assert_eq!(get("api/history").header("Origin", "https://example.invalid")
        .send().unwrap().status(), 403);
    assert_eq!(get("ip-city/index.json").send().unwrap().status(), 404);
    assert!(get("").send().unwrap().text().unwrap().contains("data-runtime=\"rust\""));
    let started = Instant::now();
    loop {
        let res = get("api/sockets").header("X-Studio", "read").send().unwrap();
        if res.status() == 200 {
            let frame = res.json::<Value>().unwrap();
            assert!(frame["rows"].as_array().unwrap().iter().any(|row|
                row["pid"] == std::process::id() && row["protocol"] == "UDP"
                    && row["local"]["port"] == port));
            break;
        }
        assert_eq!(res.status(), 503);
        assert!(started.elapsed() < Duration::from_secs(10));
        std::thread::sleep(Duration::from_millis(100));
    }
}
