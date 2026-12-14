import { useRef, useState } from 'react'
import { KeyRound, Server, ShieldCheck } from 'lucide-react'
import './Setup.css'

type Reply = { ticket?: string; message: string; profile?: string; error?: boolean }
const engines = ['WireGuard', 'OpenVPN', 'OpenConnect', 'SoftEther', 'Tailscale', 'ZeroTier']
const supported = {
  WireGuard: { id: 'wireguard', port: '51820', service: 'wg-quick@cxstudio', package: 'wireguard-tools' },
  OpenVPN: { id: 'openvpn', port: '1194', service: 'openvpn-server@cxstudio-ovpn', package: 'openvpn' },
}

function engineSettings(engine: string) {
  if (engine === 'WireGuard' || engine === 'OpenVPN') return supported[engine]
}

export function useSetup() {
  const [fields, set] = useState({
    host: '', user: '', key: '', port: '22', udp: supported.WireGuard.port, engine: engines[0], method: 'agent',
  })
  const [reply, result] = useState<Reply>()
  const [busy, wait] = useState('')
  const active = useRef(false)

  function edit(key: keyof typeof fields, value: string) {
    result(undefined)
    set((previous) => ({
      ...previous,
      [key]: value,
      ...(key === 'engine' ? { udp: engineSettings(value)?.port ?? previous.udp } : {}),
    }))
  }

  async function request(password?: string) {
    const engine = engineSettings(fields.engine)
    if (active.current || !engine) return
    active.current = true
    const ticket = reply?.ticket
    const body = ticket ? { action: 'install', confirm: true, ticket } : {
      action: 'check',
      engine: engine.id,
      host: fields.host.trim(),
      user: fields.user.trim(),
      port: Number(fields.port),
      udp: Number(fields.udp),
      method: fields.method,
      key: fields.method === 'file' ? fields.key.trim() : '',
    }

    wait(ticket ? `${fields.engine} kuruluyor. Bu sayfayı açık tut.` : 'SSH erişimi kontrol ediliyor…')
    result(undefined)
    try {
      const pending = fetch('/api/provision', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Studio': 'setup' },
        cache: 'no-store',
        body: JSON.stringify({ ...body, password }),
      })
      password = undefined
      const response = await pending
      const answer = await response.json()
      result({ ...answer, error: !response.ok })
    } catch {
      result({
        message: ticket
          ? 'Yanıt alınamadı. Kurulumu tekrarlamadan önce sunucuyu kontrol et.'
          : 'Yerel servis yanıt vermedi.',
        error: true,
      })
    } finally {
      active.current = false
      wait('')
    }
  }

  return { fields, edit, reply, busy, request }
}

export function Setup({ state }: { state: ReturnType<typeof useSetup> }) {
  const { fields, edit, reply, busy, request } = state
  const passwordInput = useRef<HTMLInputElement>(null)
  const ready = Boolean(reply?.ticket)
  const engine = engineSettings(fields.engine)

  function submit() {
    if (busy) return
    const input = passwordInput.current
    if (!input) {
      if (fields.method !== 'password') void request()
      return
    }
    if (!input.reportValidity()) return
    const password = input.value
    input.value = ''
    void request(password)
  }

  return (
    <form className="setup" autoComplete="off" onSubmit={(event) => {
      event.preventDefault()
      if (!ready && !reply?.profile && engine) submit()
    }}>
      <fieldset disabled={Boolean(busy)}>
        <label>VPN motoru
          <select value={fields.engine} onChange={(event) => edit('engine', event.target.value)}>
            {engines.map((name) => <option key={name}>{name}</option>)}
          </select>
        </label>

        {engine ? (
          <>
            <p>Kendi Debian veya Ubuntu sunucunda özel bir tünel kur. Bu kurulum internet çıkışını değiştirmez.</p>
            <h3><Server size={17} aria-hidden="true" /> Sunucu</h3>
            <label>IP adresi veya alan adı
              <input
                required value={fields.host} maxLength={253} placeholder="vpn.example.org"
                onChange={(event) => edit('host', event.target.value)}
              />
            </label>
            <div className="pair">
              <label>SSH kullanıcısı
                <input required placeholder="ubuntu" value={fields.user} maxLength={32}
                  onChange={(event) => edit('user', event.target.value)} />
              </label>
              <label>SSH portu
                <input required type="number" min={1} max={65535} value={fields.port}
                  onChange={(event) => edit('port', event.target.value)} />
              </label>
            </div>
            <h3><KeyRound size={17} aria-hidden="true" /> SSH kimlik doğrulama</h3>
            <label>Bağlantı yöntemi
              <select value={fields.method} onChange={(event) => edit('method', event.target.value)}>
                <option value="agent">SSH aracısı veya varsayılan anahtar</option>
                <option value="file">.ssh klasöründen anahtar seç</option>
                <option value="password">Parolayla giriş</option>
              </select>
            </label>
            {fields.method === 'file' && (
              <label>Özel anahtar dosyasının adı
                <input required pattern="[a-zA-Z0-9_.\-]+" maxLength={121} autoComplete="off"
                  placeholder="id_ed25519" value={fields.key} onChange={(event) => edit('key', event.target.value)} />
              </label>
            )}
            {fields.method === 'password' && !reply?.profile && (
              <>
                <label>{ready ? 'Kurulum için SSH parolasını yeniden gir' : 'SSH parolası'}
                  <input
                    key={ready ? 'install-password' : 'check-password'} ref={passwordInput}
                    type="password" maxLength={256} autoComplete="off"
                    autoCapitalize="none" spellCheck={false} required
                  />
                </label>
                <p>Parola yalnızca bu SSH isteğinde kullanılır. Bağlantı kontrolü ve kurulum için ayrı ayrı girilir.</p>
              </>
            )}
            <p>Sunucunun doğrulanmış anahtarı OpenSSH’nin bilinen sunucular listesinde bulunmalı.</p>
            <details>
              <summary>Kurulum ayrıntıları</summary>
              <label>{fields.engine} UDP portu
                <input required type="number" min={1024} max={65535} value={fields.udp}
                  onChange={(event) => edit('udp', event.target.value)} />
              </label>
              <p>systemd ve root veya parolasız sudo gerekir. Sunucuya {engine.package} ve {engine.service} servisi
                kurulur. Seçtiğin UDP portunun güvenlik duvarından erişilebilir olması gerekir.</p>
            </details>
          </>
        ) : (
          <>
            <p>{fields.engine} için sunucu taslağı oluşturabilirsin.</p>
            <label>Sunucu adresi
              <input value={fields.host} onChange={(event) => edit('host', event.target.value)} />
            </label>
            <pre>{fields.engine} · {fields.host || 'Sunucu seçilmedi'} · Taslak</pre>
          </>
        )}
      </fieldset>

      {engine && (
        <>
          {busy && <p role="status">{busy}</p>}
          {reply && (
            <div className="answer" role="status" data-error={Boolean(reply.error)}>
              {reply.message}
              {reply.profile && <><p>Yerel istemci profili · Özel anahtar içerir, paylaşma.</p><code>{reply.profile}</code></>}
            </div>
          )}
          {ready ? (
            <>
              <p><strong>{fields.host}</strong> üzerinde UDP {fields.udp} ile {engine.service} servisini kurup açılışta çalışmasını etkinleştireceksin.</p>
              <button type="button" className="action" onClick={submit}>
                <ShieldCheck size={17} aria-hidden="true" /> {fields.engine} kurulumunu başlat
              </button>
            </>
          ) : !reply?.profile && (
            <button className="action" type="submit" disabled={Boolean(busy)}>Bağlantıyı kontrol et</button>
          )}
        </>
      )}
    </form>
  )
}
