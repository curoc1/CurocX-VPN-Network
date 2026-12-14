use sha2::{Digest, Sha256};
use std::fs;
use std::io::{self, Cursor, Read};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Duration;
use zip::ZipArchive;

const URL: &str = "https://files.pythonhosted.org/packages/2f/8c/ba75190f8d8169e996f723f4ef090aa78a002a192585de96ddcb0ab07df2/uv-0.11.12-py3-none-win_amd64.whl";
const DIGEST: &str = "8c0d17c5a6c9519244271b5e454b8748127bb848b6bb30250c417ac7405de28e";
const LOCK: &[u8] = include_bytes!("../requirements-windows.lock");

fn unpack(data: &[u8]) -> io::Result<Vec<u8>> {
    if format!("{:x}", Sha256::digest(data)) != DIGEST {
        return Err(io::Error::other("Kurulum paketi dogrulanamadi."));
    }
    let mut archive=ZipArchive::new(Cursor::new(data))?;
    let mut bytes=Vec::new();
    for i in 0..archive.len() {
        let mut f=archive.by_index(i)?;
        if f.name().ends_with(".data/scripts/uv.exe") {
            f.read_to_end(&mut bytes)?;
            return Ok(bytes)
        }
    }
    Err(io::Error::other("uv.exe bulunamadi."))
}

fn installer(root: &Path) -> io::Result<PathBuf> {
    let cache=root.join("uv-0.11.12.whl");
    let bytes=match fs::read(&cache).ok().and_then(|b|unpack(&b).ok()) {
        Some(exe)=>exe,
        None=>{
            let client=reqwest::blocking::Client::builder()
                .redirect(reqwest::redirect::Policy::none()).timeout(Duration::from_secs(600))
                .build().map_err(io::Error::other)?;
            let response=client.get(URL).send().and_then(|r|r.error_for_status()).map_err(io::Error::other)?;
            let mut data=Vec::new();
            response.take(40_000_000).read_to_end(&mut data)?;
            let exe=unpack(&data)?;
            fs::write(cache,&data)?;
            exe
        }
    };
    let path=root.join("uv.exe");
    fs::write(&path,bytes)?;
    Ok(path)
}

fn run(cmd: &mut Command) -> io::Result<()> {
    if cmd.status()?.success() {Ok(())} else {Err(io::Error::other("Islem tamamlanamadi."))}
}

pub fn desktop(prepare_only:bool,repair:bool)->io::Result<()> {
    if !Path::new("studio_window.py").is_file() || !Path::new("prepare_desktop.py").is_file() {
        return Err(io::Error::other("Tum araclar icin Windows paketini tamamen cikarin."));
    }
    let root=std::env::current_dir()?.join(".studio.local");
    fs::create_dir_all(&root)?;
    let python=root.join("venv/Scripts/python.exe");
    let marker=root.join("ready");
    let wanted=format!("{}:{:x}:{}",env!("CARGO_PKG_VERSION"),Sha256::new().chain_update(LOCK).chain_update(include_bytes!("../dashboard.zip")).finalize(),root.display());
    let ready=!repair && python.is_file() && Path::new("dist-global/index.html").is_file()
        && Path::new("ip-city/index.json").is_file() && fs::read_to_string(&marker).ok().as_ref()==Some(&wanted);
    if !ready {
        fs::write(&marker,"")?;
        println!("[1/4] Kurulum araci dogrulaniyor. Ilk acilista internet gerekiyor.");
        let uv=installer(&root)?;
        let make=||{
            let mut cmd=Command::new(&uv);
            cmd.arg("--no-config").env("UV_PYTHON_INSTALL_DIR",root.join("python"))
               .env("UV_PYTHON_BIN_DIR",root.join("tools"))
               .env("UV_HTTP_TIMEOUT","600").env("UV_NO_PROGRESS","1");
            cmd
        };
        println!("[2/4] Uygulama icin ozel Python 3.11 ortami hazirlaniyor.");
        if !python.exists() {
            run(make().args(["venv","--python","3.11","--managed-python"]).arg(root.join("venv")))?;
        }
        println!("[3/4] Masaustu bilesenleri indiriliyor. Bu adim birkac dakika surebilir.");
        let lock=root.join("requirements.lock");
        fs::write(&lock,LOCK)?;
        let mut pip=make();
        pip.args(["pip","install","--python"]).arg(&python)
            .args(["--require-hashes","--only-binary",":all:","-r"]).arg(&lock);
        if repair {pip.arg("--reinstall");}
        run(&mut pip)?;
        println!("[4/4] Harita ve uygulama dosyalari dogrulaniyor.");
        run(Command::new(&python).args(["-B","prepare_desktop.py"]))?;
        run(Command::new(&python).args(["-B","-c","import PySide6.QtWebEngineWidgets, psutil, httpx, numpy, paramiko, websockets, paho.mqtt, PIL, qrcode"]))?;
        fs::write(marker,wanted)?;
    }
    if prepare_only {return Ok(())}
    run(Command::new(&python).args(["-B","studio_window.py"]))
}

#[test]
fn rejects_corrupt_installer_before_unpacking() {
    assert!(unpack(b"invalid archive").is_err());
}
