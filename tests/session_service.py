"""Single-account HTTPS service for an isolated test VM. No external listeners."""
import base64
import hashlib
import hmac
import http.server
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import time

LIFETIME=6*3600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def boot_digest():
    # Keep the Ubuntu boot ID inside the private test VM.
    return digest(Path('/proc/sys/kernel/random/boot_id').read_text().strip())


class Session:
    """One login grant. Retain only digests. No renewal or implicit reauthentication."""
    def __init__(self,grant):
        self.grant=digest(grant)
        self.accepted=None
        self.login_boot=None
        self.checks=0
        self.revoked=False
        self.denied=0
        self.expiry=time.time()+LIFETIME

    def handle(self,path,credential,boot=None):
        if self.expiry<=time.time():
            return 410,{}
        if path=='/login' and not self.revoked and self.grant and hmac.compare_digest(self.grant,digest(credential)):
            self.grant=None
            self.login_boot=boot
            session=secrets.token_hex(32)
            self.accepted=digest(session)
            return 201,dict(session=session)
        if path=='/check' and self.accepted and hmac.compare_digest(self.accepted,digest(credential)):
            if self.revoked:
                self.denied+=1
                return 401,dict(revoked=True)
            self.checks+=1
            return 200,dict(visit=self.checks)
        return 403,{}

    def restarted(self,boot):
        return bool(self.login_boot and boot and boot!=self.login_boot)


class Request(http.server.BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(15)
        super().setup()

    def log_message(self,*args):
        pass

    def do_POST(self):
        header=self.headers.get('Authorization','')
        credential=header[7:] if header.startswith('Bearer ') and len(header)==71 else ''
        data=Path('server.json')
        session=Session('')
        session.__dict__.update(json.loads(data.read_text()))
        if Path('revoked').exists():
            session.revoked=True
        code,response=session.handle(self.path,credential,boot_digest())
        persist(session)
        if code==201:
            Path('grant').unlink(missing_ok=True)
        body=json.dumps(response).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def persist(session):
    tmp=Path('.next')
    tmp.write_text(json.dumps(vars(session)))
    tmp.replace('server.json')


def main(operation):
    os.umask(0o077)
    root=Path.home()/'.local/state/virt-ios-session'
    if operation=='init':
        root.mkdir(parents=True,mode=0o700,exist_ok=False)
    if root.resolve()!=root or root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o077:
        raise ValueError('Expected private test directory')
    os.chdir(root)
    if operation=='init':
        subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:P-256',
            '-nodes','-keyout','tls.key','-out','tls.pem','-days','1','-subj','/CN=Virt-IOS Session Test',
            '-addext','subjectAltName=IP:10.0.2.2','-addext','extendedKeyUsage=serverAuth'],
            stderr=subprocess.DEVNULL,check=True)
        cert=ssl.PEM_cert_to_DER_cert(Path('tls.pem').read_text())
        grant=secrets.token_hex(32)
        persist(Session(grant))
        Path('grant').write_text(grant)
        Path('pin').write_text(base64.b64encode(cert).decode())
    if operation=='config':
        if not json.loads(Path('server.json').read_text())['grant']:
            sys.exit('Login already consumed.')
        print(json.dumps(dict(Grant=Path('grant').read_text(),Pin=Path('pin').read_text(),
                              Port=int(Path('port').read_text()))))
    if operation=='revoke':
        Path('revoked').touch()
    if operation in ('status','revoke'):
        s=Session('')
        vars(s).update(json.loads(Path('server.json').read_text()))
        print(json.dumps(dict(issued=s.grant is None,checks=s.checks,revoked=s.revoked or Path('revoked').exists(),
                              restarted=s.restarted(boot_digest()),rejected_after_revocation=s.denied,
                              expired=s.expiry<=time.time())))
    if operation in ('init','serve'):
        port=int(Path('port').read_text()) if Path('port').exists() else 0
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain('tls.pem','tls.key')
        with http.server.HTTPServer(('127.0.0.1',port),Request) as service:
            Path('port').write_text(str(service.server_port))
            service.socket=context.wrap_socket(service.socket,server_side=True,do_handshake_on_connect=False)
            service.timeout=2
            saved=json.loads(Path('server.json').read_text())
            deadline=saved['expiry']
            if not saved['grant']:
                Path('grant').unlink(missing_ok=True)
            if deadline<=time.time():
                sys.exit('Test session expired.')
            Path('stop').unlink(missing_ok=True)
            print('Test service ready on Ubuntu loopback.',flush=True)
            while time.time()<deadline and not Path('stop').exists():
                service.handle_request()
    if operation=='stop':
        Path('stop').touch()


if __name__=='__main__':
    main(sys.argv[1])
