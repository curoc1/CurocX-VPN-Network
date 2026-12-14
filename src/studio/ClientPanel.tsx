import {useState,type ReactNode} from 'react'
import {Monitor,FileSearch,Server,ArrowRight} from 'lucide-react'
import {summarize} from './profileSummary'
import {DesktopStatus} from './Desktop'
import './ClientPanel.css'
import {Observer} from './Observer'
import {ProfileCompare} from './ProfileCompare'

function Profile(){
 const [data,set]=useState<ReturnType<typeof summarize>|null>()
 return <section className="workCard"><h2><FileSearch/>Profilim neyi kapsıyor?</h2>
 <p>Bir WireGuard dosyası seç. Dosya bu cihazda okunur. Anahtarlar görüntülenmez, bağlantın değişmez.</p>
 <label className="cxFile">WireGuard profili seç (.conf)
 <input type="file" accept=".conf" onChange={async e=>{
 const f=e.target.files?.[0];e.target.value=''
 if(!f)return
 try{if(f.size>262144)throw Error();set(summarize(await f.text()))}catch{set(null)}
 }}/></label>
 {data===null&&<p role="alert">Dosya okunamadı. En fazla 256 KB boyutunda bir WireGuard .conf dosyası seç.</p>}
 {data&&<div aria-live="polite">
 <h3>{data.v4&&data.v6?'IPv4 ve IPv6 için varsayılan rota':data.v4?'IPv4 için varsayılan rota':data.v6?'IPv6 için varsayılan rota':data.routes?'Belirli ağlar için rotalar':'Rota bulunamadı'}</h3>
 <p>{data.peers} eş bağlantısı · {data.routes} rota · {data.dns?'DNS ayarı var':'DNS belirtilmemiş'}</p>
 {(!data.privateKey||!data.peers||data.publicKeys!==data.peers)&&<p>Eksik veya yinelenen alan olabilir. Özel anahtar ve her eşin açık anahtar alanını kontrol et.</p>}
 {data.commands&&<p className="cxWarn">Bu dosya komut içeriyor. Kaynağını doğrulamadan çalıştırma.</p>}
 <p>Bu özet dosyadaki alanları gösterir. Anahtar geçerliliği ve etkin sistem rotaları kontrol edilmedi.</p>
 <button onClick={()=>set(undefined)}>Özeti temizle</button></div>}</section>
}

export function ClientPanel({children,go,standalone}:{children:ReactNode,go:(i:number)=>void,standalone:boolean}){
 const [active,select]=useState(0)
 return <div className="clientHub">
 <div className="clientNav">{['Bağlantım','Profil kontrolü','Sunucu kurulumu','Sistem izleme','Profil karşılaştır'].map((name,i)=>
 <button key={i} aria-pressed={i===active} onClick={()=>select(i)}>{name}</button>)}</div>
 <div className="workGrid drawer vpnPage">
 {active===0&&<section className="workCard"><h2><Monitor/>Bu bilgisayar</h2><DesktopStatus/></section>}
 {active===1&&<Profile/>}
 {active<2&&<aside className="cxActions"><h3>Ne yapmak istiyorsun?</h3>
 {([['İşlem ve hizmetleri izle',3],['İki profili karşılaştır',4],['Bir profili incele',1],['Açık bağlantıları gör',9],['Gecikmeyi ölç',12],['Sunucu kurulumuna git',2]] as const).filter(([,n])=>n!==active).map(([name,n])=>
 <button key={n} onClick={()=>n<5?select(n):go(n)}>{name}<ArrowRight size={16}/></button>)}</aside>}
 </div>
 {active===3&&<Observer/>}
 <div hidden={active!==4}><ProfileCompare/></div>
 <div hidden={active!==2}><div className="workGrid drawer vpnPage">
 {standalone?<section className="workCard"><h2><Server/>Masaüstü araçlarını aç</h2>
 <p>Windows paketini çıkardığın klasörde <b>Tum-Araclar.cmd</b> dosyasını aç. İlk açılışta internet gerekir. Ardından VPN ve sunucu bölümüne dön.</p>
 <a href="https://github.com/curoc1/CurocX-VPN-Network/archive/refs/heads/windows-v1.3.2.zip" target="_blank" rel="noopener noreferrer">Windows paketini indir ↗</a></section>:children}
 </div></div></div>
}
