"""Single-purpose SSH setup. Passwords are used only for the current request."""
import base64, ipaddress, os, re, secrets, socket, subprocess, threading, time
from pathlib import Path
import paramiko
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

import openvpn_setup

SCRIPT = Path(__file__).with_name("wireguard.sh").read_text(encoding="utf-8-sig")
LOCK = threading.Lock()
plans = {}
SSH_IDENTITY_ERROR = "Sunucu kimliği bilinmiyor veya değişmiş. Sunucu sağlayıcındaki parmak izini doğrulayıp OpenSSH ile güvenilir bağlantı kur."
SSH_TIMEOUT = "SSH zaman aşımı. Sunucu durumunu doğrulamadan kurulumu tekrarlama."
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
errors = {
    20:"Kurulum girdisi geçersiz.", 21:"Yönetici yetkisi gerekiyor.",
    22:"systemd kullanan Debian veya Ubuntu ve ağ araçları gerekiyor.",
    23:"cxstudio zaten mevcut veya kurulum sürüyor. Üzerine yazılmadı.",
    24:"UDP portu kullanımda. Başka bir port seç.",
    25:"10.77.89.0/30 sunucudaki bir ağla çakışıyor.",
    26:"WireGuard paketi kurulamadı. Paket depolarını kontrol et.",
    27:"WireGuard servisi doğrulanamadı. Yeni yapılandırma geri alınmaya çalışıldı."
}

def validate(data):
    host,user,key = (data.get(k) for k in ("host","user","key"))
    if not all(isinstance(s,str) for s in (host,user,key)):
        raise ValueError("Sunucu ve kullanıcı bilgileri eksik.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if len(host)>253 or not all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',x) for x in host.split('.')):
            raise ValueError("IP veya alan adı gir. Adresin başına https ekleme.")
        host = host.lower()
    else:
        if getattr(ip, 'scope_id', None):
            raise ValueError("Kapsam etiketi olmayan bir IPv6 adresi gir.")
        host = str(ip)
    if not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_-]{0,31}',user):
        raise ValueError("SSH kullanıcı adını kontrol et.")
    port,udp = data.get("port"),data.get("udp")
    if type(port)!=int or not 1<=port<=65535 or type(udp)!=int or not 1024<=udp<=65535:
        raise ValueError("SSH veya VPN portunu kontrol et.")
    if key:
        root=Path.home()/".ssh"
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,120}',key) or key.lower() in ('config','authorized_keys','known_hosts') or key.endswith('.pub'):
            raise ValueError("Yalnızca .ssh klasöründeki özel anahtarın dosya adını gir.")
        file=root/key
        if not file.is_file() or file.resolve().parent!=root.resolve():
            raise ValueError("Anahtar .ssh klasöründe bulunamadı.")
    return host,user,key,port,udp

def password_host_keys(host, port):
    identity = host if port == 22 else f'[{host}]:{port}'
    user_ssh = Path.home() / '.ssh'
    system_ssh = Path(os.environ.get('ProgramData', r'C:\ProgramData')) / 'ssh' if os.name == 'nt' else Path('/etc/ssh')
    trusted = {}
    revoked = set()
    for path in (user_ssh / 'known_hosts', user_ssh / 'known_hosts2',
                 system_ssh / 'ssh_known_hosts', system_ssh / 'ssh_known_hosts2'):
        if not path.exists():
            continue
        try:
            result = subprocess.run(['ssh-keygen', '-F', identity, '-f', str(path)],
                                    capture_output=True, timeout=5, creationflags=NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            raise PermissionError("OpenSSH güvenilen sunucu kayıtlarını okuyamadı.") from None
        if result.returncode not in (0, 1) or result.stderr:
            raise PermissionError("OpenSSH güvenilen sunucu kayıtlarını okuyamadı.")
        for line in result.stdout.splitlines():
            if not line.strip() or line.lstrip().startswith(b'#'):
                continue
            fields = line.split()
            marker = fields.pop(0) if fields[0].startswith(b'@') else None
            if marker == b'@cert-authority':
                continue
            try:
                _, kind, key = fields[:3]
                key = base64.b64decode(key, validate=True)
                kind = kind.decode('ascii')
            except (ValueError, UnicodeError):
                raise PermissionError("OpenSSH güvenilen sunucu kayıtları geçersiz.") from None
            if marker == b'@revoked':
                revoked.add(key)
            elif marker is None:
                trusted.setdefault(kind, set()).add(key)
    return trusted, revoked


def password_ssh(host, user, port, password, command, payload, timeout):
    trusted, revoked = password_host_keys(host, port)
    if not trusted:
        raise PermissionError(SSH_IDENTITY_ERROR)

    deadline = time.monotonic() + timeout
    command_started = False
    try:
        with socket.create_connection((host, port), timeout=10) as stream, paramiko.Transport(stream) as transport:
            # Interrupt even an exec request that never receives an SSH acknowledgement.
            def close_socket():
                try:
                    stream.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

            timer = threading.Timer(max(0, deadline - time.monotonic()), close_socket)
            timer.daemon = True
            timer.start()
            try:
                options = transport.get_security_options()
                rsa_algorithms = ('rsa-sha2-256', 'rsa-sha2-512')
                algorithm_keys = {name: 'ssh-rsa' if name in rsa_algorithms else name
                                  for name in options.key_types if name != 'ssh-rsa'}
                options.key_types = tuple(name for name, kind in algorithm_keys.items() if kind in trusted)
                if not options.key_types:
                    raise PermissionError(SSH_IDENTITY_ERROR)
                transport.banner_timeout = 10
                transport.auth_timeout = 10
                transport.start_client(timeout=10)
                remote = transport.get_remote_server_key()
                key = remote.asbytes()
                if key in revoked or key not in trusted.get(remote.get_name(), ()):
                    raise PermissionError(SSH_IDENTITY_ERROR)
                transport.auth_password(user, password, fallback=False)
                if not transport.is_authenticated():
                    raise PermissionError("SSH parola doğrulaması tamamlanamadı.")

                with transport.open_session(timeout=10) as channel:
                    channel.settimeout(10)
                    command_started = True
                    channel.exec_command(command)
                    channel.sendall(payload)
                    channel.shutdown_write()
                    stdout, stderr = bytearray(), bytearray()
                    while True:
                        if channel.recv_ready():
                            stdout.extend(channel.recv(32768))
                        if channel.recv_stderr_ready():
                            stderr.extend(channel.recv_stderr(32768))
                        if len(stdout) + len(stderr) > 1024 * 1024:
                            raise ValueError("Sunucunun yanıtı boyut sınırını aştı.")
                        if time.monotonic() >= deadline:
                            raise TimeoutError()
                        if channel.recv_ready() or channel.recv_stderr_ready():
                            continue
                        if channel.exit_status_ready() and (channel.eof_received or channel.closed):
                            return channel.recv_exit_status(), bytes(stdout), bytes(stderr)
                        time.sleep(.025)
            finally:
                timer.cancel()
    except paramiko.AuthenticationException:
        raise PermissionError("SSH erişimi reddedildi. Kullanıcıyı, parolayı ve sunucunun parola ile giriş iznini kontrol et.") from None
    except PermissionError:
        raise
    except (OSError, EOFError, paramiko.SSHException) as exc:
        if isinstance(exc, TimeoutError) or time.monotonic() >= deadline:
            message = SSH_TIMEOUT
        else:
            message = "SSH bağlantısı tamamlanamadı. Adres, port ve sunucu durumunu kontrol et."
        if command_started:
            raise ValueError(message) from None
        raise PermissionError(message) from None


def key_ssh(host, user, key, port, command, payload, timeout):
    args=['ssh','-F','none','-T','-o','BatchMode=yes','-o','ConnectTimeout=10',
          '-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','ForwardAgent=no',
          '-o','ClearAllForwardings=yes','-o','PreferredAuthentications=publickey','-p',str(port)]
    if key:
        args+=['-o','IdentitiesOnly=yes','-i',str(Path.home()/'.ssh'/key)]
    try:
        r=subprocess.run(args+['-l',user,host,command],input=payload,capture_output=True,
                         timeout=timeout,creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise ValueError(SSH_TIMEOUT) from None
    except OSError:
        raise PermissionError("OpenSSH istemcisi başlatılamadı.") from None
    err=r.stderr.lower()
    if r.returncode == 255:
        if b'host key' in err or b'identification has changed' in err:
            raise PermissionError(SSH_IDENTITY_ERROR)
        if b'bad permissions' in err:
            raise PermissionError('OpenSSH anahtar dosyası izinlerini güvenli bulmadı.')
        if b'permission denied' in err:
            raise PermissionError("SSH erişimi reddedildi. Kullanıcıyı ve anahtarın SSH aracısında açık olduğunu kontrol et.")
    return r.returncode, r.stdout, r.stderr


def run(target, peer=None, *, password=None, engine='wireguard'):
    host,user,key,port,udp=target
    if peer is not None and not re.fullmatch(r'[A-Za-z0-9+/]+={0,2}', peer):
        raise ValueError("Kurulum girdisi geçersiz.")
    action=f'install {udp} {peer}' if peer is not None else f'check {udp}'
    command=('' if user=='root' else 'sudo -n ')+'bash -s -- '+action
    timeout=300 if peer is not None else 25
    script = openvpn_setup.SCRIPT if engine == 'openvpn' else SCRIPT
    if password is not None:
        status, stdout, stderr = password_ssh(host, user, port, password, command, script.encode(), timeout)
    else:
        status, stdout, stderr = key_ssh(host, user, key, port, command, script.encode(), timeout)
    if status:
        err=stderr.lower()
        if b'sudo:' in err:
            raise ValueError("Bu hesap parolasız sudo ile kurulumu çalıştıramıyor.")
        engine_errors = openvpn_setup.ERRORS if engine == 'openvpn' else errors
        raise ValueError(engine_errors.get(status,"SSH veya kurulum başarısız. Adres, port ve sunucu durumunu kontrol et."))
    if engine == 'openvpn':
        pattern = openvpn_setup.INSTALL_PATTERN if peer is not None else openvpn_setup.CHECK_PATTERN
    else:
        pattern=rb'CX_ACTIVE ([A-Za-z0-9+/]{43}=)' if peer is not None else rb'CX_READY (ubuntu|debian)'
    result=re.fullmatch(pattern,stdout.strip())
    if not result:
        raise ValueError("Sunucunun yanıtı doğrulanamadı.")
    if engine == 'openvpn' and peer is not None:
        return tuple(group.decode('ascii') for group in result.groups())
    return result[1].decode('ascii')

def private_file(path):
    if os.name=='nt':
        user=subprocess.check_output(['whoami'],creationflags=subprocess.CREATE_NO_WINDOW).decode('mbcs').strip()
        subprocess.run(['icacls',str(path),'/inheritance:r','/grant:r',user+':F'],
                       check=True,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        path.chmod(0o600)

def install(target, *, password=None):
    host,_,_,_,udp=target
    folder=Path.home()/'.curocx'/'studio-profiles'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    file=folder/('cx-'+secrets.token_hex(4)+'.conf')
    private=X25519PrivateKey.generate()
    public=base64.b64encode(private.public_key().public_bytes_raw()).decode()
    key=base64.b64encode(private.private_bytes_raw()).decode()
    endpoint=f'[{host}]' if ':' in host else host
    # Reserve the file exclusively before any change on the server.
    file.touch(mode=0o600,exist_ok=False)
    private_file(file)
    with file.open('w',encoding='ascii',newline='\n') as profile:
        profile.write(f'[Interface]\nPrivateKey = {key}\nAddress = 10.77.89.2/32\n')
        profile.flush()
        os.fsync(profile.fileno())
    try:
        server=run(target,public,password=password)
    except PermissionError:
        file.unlink(missing_ok=True)
        raise
    with file.open('a',encoding='ascii',newline='\n') as profile:
        profile.write(f'\n[Peer]\nPublicKey = {server}\nEndpoint = {endpoint}:{udp}\nAllowedIPs = 10.77.89.1/32\nPersistentKeepalive = 25\n')
    return dict(message="Sunucuda WireGuard servisi ve istemci kaydı doğrulandı. Tünel henüz denenmedi.",profile=str(file))

def checked_password(password, method):
    if method != 'password':
        if password is not None:
            raise ValueError("SSH kimlik doğrulama yöntemini kontrol et.")
        return None
    if not isinstance(password, str) or not 1 <= len(password) <= 256:
        raise ValueError("SSH parolasını gir. En fazla 256 karakter kullanabilirsin.")
    try:
        password.encode('utf-8')
    except UnicodeError:
        raise ValueError("SSH parolası okunamadı.") from None
    return password


def handle(data):
    if not isinstance(data,dict): raise ValueError("Geçersiz istek.")
    if not LOCK.acquire(False): raise ValueError("Başka bir SSH işlemi sürüyor.")
    try:
        candidate = data.pop('password', None)
        now=time.monotonic()
        for token,plan in list(plans.items()):
            if plan[0] <= now: plans.pop(token)
        if data.get('action')=='check':
            target=validate(data)
            engine=data.get('engine','wireguard')
            if engine not in ('wireguard','openvpn'):
                raise ValueError("Bu VPN motoru için otomatik kurulum kullanılamıyor.")
            method=data.get('method','file' if target[2] else 'agent')
            if method not in ('agent','file','password') or bool(target[2]) != (method == 'file'):
                raise ValueError("SSH kimlik doğrulama yöntemini kontrol et.")
            password=checked_password(candidate,method)
            system=run(target,password=password,engine=engine)
            ticket=secrets.token_urlsafe(24)
            plans[ticket]=(time.monotonic()+180,target,engine,method)
            return dict(ticket=ticket,message=f"SSH doğrulandı · {system.capitalize()} · Kuruluma hazır.")
        if data.get('action')=='install' and isinstance(data.get('ticket'),str):
            ticket=data['ticket']
            plan=plans.get(ticket)
            if plan and data.get('confirm') is True:
                _,target,engine,method=plan
                password=checked_password(candidate,method)
                plans.pop(ticket)
                if engine == 'openvpn':
                    return openvpn_setup.install(target, lambda target, csr: run(target,csr,engine=engine,password=password), private_file)
                return install(target,password=password)
        raise ValueError("Önce sunucu bağlantısını yeniden kontrol et.")
    except PermissionError as exc:
        raise ValueError(str(exc)) from None
    finally:
        LOCK.release()
