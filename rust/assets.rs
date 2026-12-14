use serde_json::Value;
use sha2::{Digest,Sha256};
use std::collections::HashMap;
use std::io::{self, Cursor, Read};
use std::path::Path;
use std::fs;
use zip::ZipArchive;

pub type Site = HashMap<String, Vec<u8>>;

fn invalid() -> io::Error { io::Error::other("Invalid Studio data package") }

fn unpack(bytes: &[u8], kind: &str, site: &mut Site) -> io::Result<()> {
    let mut zip=ZipArchive::new(Cursor::new(bytes))?;
    let mut budget=120_000_000u64;
    for i in 0..zip.len() {
        let mut f=zip.by_index(i)?;
        let name=f.name().to_owned();
        if f.enclosed_name().is_none() || name.contains(['\\', ':']) || name.split('/').any(|p| matches!(p,"" | "." | "..")) {
            return Err(invalid());
        }
        let mut contents=Vec::new();
        (&mut f).take(budget+1).read_to_end(&mut contents)?;
        budget=budget.checked_sub(contents.len() as u64).ok_or_else(invalid)?;
        match kind {
            "geo" if name.starts_with("ip-city/") && (name.ends_with(".gz") || name=="ip-city/index.json") => {
                let file=Path::new(&name);
                if file.symlink_metadata().is_ok_and(|m| !m.is_file()) {return Err(invalid())}
                if fs::read(file).ok().as_deref()!=Some(&contents) {
                    fs::write(file,contents)?;
                }
            }
            "globe" | "orbit" => {
                let path=name.strip_prefix("public/").ok_or_else(invalid)?;
                if ![".json",".glb",".webp"].iter().any(|ext|path.ends_with(ext)){return Err(invalid())}
                site.insert(format!("/{path}"),contents);
            }
            "web" => {site.insert(format!("/{name}"),contents);}
            _=>return Err(invalid()),
        }
    }
    Ok(())
}

pub fn load() -> io::Result<Site> {
    let mut site=Site::new();
    let index:Value=serde_json::from_str(include_str!("../assets/manifest.json"))?;
    fs::create_dir_all("ip-city")?;
    if !fs::symlink_metadata("ip-city")?.is_dir(){return Err(invalid())}
    for kind in ["geo","globe","orbit"] {
        let mut data=Vec::new();
        for (i,part) in index[kind]["parts"].as_array().ok_or_else(invalid)?.iter().enumerate() {
            let path=format!("{kind}.{i:02}.pack");
            if part!=&path {return Err(invalid())}
            fs::File::open(Path::new("assets").join(path))?.take(3_000_000).read_to_end(&mut data)?;
        }
        if format!("{:x}",Sha256::digest(&data))!=index[kind]["sha256"] {return Err(invalid())}
        unpack(&data,kind,&mut site)?;
    }
    unpack(include_bytes!("../dashboard.zip"),"web",&mut site)?;
    Ok(site)
}

#[test]
fn dashboard_contains_standalone_entry() {
    let mut site=Site::new();
    unpack(include_bytes!("../dashboard.zip"),"web",&mut site).unwrap();
    let html=std::str::from_utf8(&site["/index.html"]).unwrap();
    assert!(html.contains("data-runtime=\"rust\""));
    assert!(site.keys().any(|k|k.ends_with(".js")&&html.contains(k)));
    assert!(site.keys().all(|k|!k.contains("ip-city")));
}
