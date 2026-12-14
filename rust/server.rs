use crate::{assets, diagnostics, feeds, sample, wifi, Geo, Rates};
use serde_json::{json, Value};
use std::collections::{HashMap, VecDeque};
use std::io;
use std::path::Path;
use std::sync::{Arc, Mutex, RwLock};
use std::thread;
use std::time::{Duration, Instant};
use tiny_http::{Header, Method, Request, Response, Server};

#[derive(Default)]
struct State {
    frame: Option<Value>,
    history: VecDeque<Value>,
}

struct Studio {
    host: String,
    files: assets::Site,
    state: RwLock<State>,
    cooldown: Mutex<HashMap<String,Instant>>,
}

fn collect(app: &Studio) {
    let mut rates = Rates::default();
    let mut geo = Geo::new(Path::new("ip-city"));
    loop {
        let start = Instant::now();
        let latest = sample(&mut rates, &mut geo).ok();
        {
            let mut state = app.state.write().unwrap();
            if let Some(frame) = &latest {
                let s = &frame["snapshot"];
                if state.history.len() >= 900 { state.history.pop_front(); }
                state.history.push_back(json!({"at":s["at"],"interfaces":s["interfaces"],"apps":null}));
            }
            state.frame = latest;
        }
        thread::sleep(Duration::from_secs(1).saturating_sub(start.elapsed()));
    }
}

fn field<'a>(req: &'a Request, name: &'static str) -> Option<&'a str> {
    req.headers().iter().find(|h|h.field.equiv(name)).map(|h|h.value.as_str())
}

type Answer = Result<(Vec<u8>, &'static str, Option<String>),u16>;
const JSON: &str = "application/json";
fn reply(data: &Value) -> Answer {
    Ok((serde_json::to_vec(data).map_err(|_|500u16)?, JSON, None))
}

impl Studio {
    fn route(&self, req: &Request) -> Answer {
        let origin = format!("http://{}",self.host);
        if field(req,"Host") != Some(self.host.as_str()) ||
           field(req,"Origin").is_some_and(|o|o!=origin) ||
           !matches!(field(req,"Sec-Fetch-Site"),None|Some("none"|"same-origin")) {
            return Err(403);
        }
        if req.method()!=&Method::Get { return Err(405); }
        let (path,query) = req.url().split_once('?').unwrap_or((req.url(),""));
        if !path.starts_with("/api/") {
            let key = if path=="/" {"/index.html"} else {path};
            let bytes=self.files.get(key).ok_or(404u16)?;
            let mime=match key.rsplit('.').next().unwrap_or("") {
                "html"=>"text/html; charset=utf-8", "css"=>"text/css", "js"=>"text/javascript",
                "json"=>JSON,"svg"=>"image/svg+xml","webp"=>"image/webp","glb"=>"model/gltf-binary",
                "txt"=>"text/plain", _=>"application/octet-stream"
            };
            return Ok((bytes.clone(),mime,None));
        }
        if path=="/api/health" {
            return reply(&json!({"service":"Network Studio","mode":"local","engine":"rust","version":env!("CARGO_PKG_VERSION")}));
        }
        if field(req,"Sec-Fetch-Site")!=Some("same-origin") {return Err(403);}
        if (path=="/api/sockets" || path=="/api/inventory" || path.starts_with("/api/measure/")) && field(req,"X-Studio")!=Some("read") {
            return Err(403);
        }
        match path {
            "/api/inventory"=>reply(&diagnostics::inventory().map_err(|_|503u16)?),
            "/api/client"=>reply(&diagnostics::client()),
            "/api/measure/local"|"/api/measure/astra"|"/api/measure/wifi"=>{
                let wifi=path.ends_with("/wifi");
                {
                    let mut times=self.cooldown.lock().unwrap();
                    let now=Instant::now();
                    if times.get(path).is_some_and(|t|*t>now) {return Err(429);}
                    times.insert(path.into(),now+Duration::from_millis(if wifi {5000} else {750}));
                }
                if wifi {reply(&wifi::measure())}
                else {reply(&diagnostics::ping(path.ends_with("/astra")).map_err(|_|503u16)?)}
            }
            "/api/snapshot"|"/api/sockets"|"/api/history"=>{
                let state=self.state.read().unwrap();
                if path=="/api/history" {return reply(&json!(state.history));}
                let f=state.frame.as_ref().ok_or(503u16)?;
                reply(&f[&path[5..]])
            }
            _ if path.starts_with("/api/country/")=>{
                let code=&path["/api/country/".len()..];
                if code.len()!=2 || !code.bytes().all(|b|b.is_ascii_uppercase()){return Err(404);}
                let state=self.state.read().unwrap();
                let f=state.frame.as_ref().ok_or(503u16)?;
                reply(f["countries"].get(code).unwrap_or(&json!([])))
            }
            _=>{
                let (data,date)=feeds::get(path,query)?;
                Ok((data,if path.starts_with("/api/tiles/") {"application/octet-stream"} else {JSON},date))
            }
        }
    }

    fn serve(&self, req:Request) {
        let (status,body,mime,date)=match self.route(&req) {
            Ok((data,m,d))=>(200,data,m,d),
            Err(n)=>(n,Vec::new(),"text/plain",None)
        };
        let mut res=Response::from_data(body).with_status_code(status);
        for (key,value) in [
            ("Content-Type",mime),("Cache-Control","no-store"),("X-Frame-Options","DENY"),
            ("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),
            ("Content-Security-Policy","default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; worker-src 'self' blob:; connect-src 'self' blob: https: http:; frame-ancestors 'none'"),
        ] {res.add_header(Header::from_bytes(key,value).unwrap());}
        if let Some(date)=date {
            if !date.contains(['\r','\n']) {
                if let Ok(h)=Header::from_bytes("X-Observed-Date",date){res.add_header(h);}
            }
        }
        let _=req.respond(res);
    }
}

pub fn run(open:bool)->io::Result<()> {
    let files=assets::load()?;
    let port=std::env::var("STUDIO_PORT").unwrap_or_else(|_|"0".into())
        .parse::<u16>().map_err(|_|io::ErrorKind::InvalidInput)?;
    let server=Arc::new(Server::http(("127.0.0.1",port)).map_err(io::Error::other)?);
    let host=server.server_addr().to_string();
    let app=Arc::new(Studio{host:host.clone(),files,state:Default::default(),cooldown:Default::default()});
    let sampler=app.clone();
    thread::spawn(move ||collect(&sampler));
    for _ in 0..12 {
        let (http,worker)=(server.clone(),app.clone());
        thread::spawn(move ||for req in http.incoming_requests(){worker.serve(req)});
    }
    let url=format!("http://{host}/");
    println!("{url}");
    if open {
        let root=std::env::var_os("SystemRoot").ok_or(io::ErrorKind::NotFound)?;
        std::process::Command::new(Path::new(&root).join("explorer.exe")).arg(url).spawn()?;
    }
    for req in server.incoming_requests() {app.serve(req);}
    Ok(())
}
