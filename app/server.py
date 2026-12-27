"""HTTPS certificate and web server."""
import ipaddress
import logging
import os
import socket
import ssl
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cheroot import wsgi
from cheroot.ssl.builtin import BuiltinSSLAdapter
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

log = logging.getLogger("tracker")


def addresses():
    """IPv4 addresses of this computer on the office network."""
    found = set()
    try:
        found |= {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))     # picks the outgoing interface; nothing is sent
            found.add(s.getsockname()[0])
    except OSError:
        pass
    return sorted(a for a in found if not a.startswith(("127.", "169.254.")))


def make_certificate(folder: Path, extra=()):
    """Self-signed certificate for this computer's names. It cannot be used to sign anything else."""
    host = socket.gethostname()
    names = dict.fromkeys(["localhost", host, host.lower(), f"{host.lower()}.local", "127.0.0.1", *addresses(), *extra])
    san = []
    for n in names:
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            try:
                san.append(x509.DNSName(n))
            except ValueError:
                log.warning("Skipping %r: not usable in a certificate", n)
    key = ec.generate_private_key(ec.SECP384R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Audit Tracker on {host}"[:64])])
    t = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(t - timedelta(days=1))
            .not_valid_after(t + timedelta(days=820))
            .add_extension(x509.SubjectAlternativeName(san), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(key, hashes.SHA256()))
    keyfile = folder / "certificate.key"
    keyfile.unlink(missing_ok=True)
    fd = os.open(keyfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (folder / "certificate.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def certificate_info(folder: Path):
    path = folder / "certificate.crt"
    if not path.exists():
        return None
    cert = x509.load_pem_x509_certificate(path.read_bytes())
    names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return {"until": cert.not_valid_after_utc, "days": (cert.not_valid_after_utc - datetime.now(timezone.utc)).days,
            "names": [str(n.value) for n in names]}


def ensure_certificate(folder: Path, extra=()):
    try:
        info = certificate_info(folder)
        if info and info["days"] > 0 and (folder / "certificate.key").exists():
            return
    except Exception:
        log.exception("The certificate could not be read, making a new one")
    make_certificate(folder, extra)
    log.info("Made a new HTTPS certificate")


class LazyTLS(BuiltinSSLAdapter):
    """Do the TLS handshake in a worker thread.

    The stock adapter does it in the accept loop, where one silent connection would hold up everybody.
    """
    def wrap(self, sock):
        s = self.context.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        return s, {"wsgi.url_scheme": "https", "HTTPS": "on"}


def _redirect_server(host, port, https_port):
    class Handler(BaseHTTPRequestHandler):
        timeout = 5
        server_version, sys_version = "tracker", ""

        def do_GET(self):
            name = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if not name or len(name) > 253 or not name.replace("-", "").replace(".", "").replace("_", "").isalnum():
                self.send_error(400)
                return
            self.send_response(302)
            self.send_header("Location", f"https://{name}:{https_port}/")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_HEAD = do_POST = do_GET

        def log_message(self, *a):
            pass
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True, name="http-redirect").start()
    return httpd


def real_visitor(app):
    """Behind Apache or nginx on this computer, take the visitor's address from what that server adds.

    Only the last address counts, which that server wrote itself, and only when the request came from this
    computer. Anything a visitor writes into the header is ignored, so nobody can hide or lock out others.
    """
    def wrapped(environ, start_response):
        if environ.get("REMOTE_ADDR") in ("127.0.0.1", "::1"):
            last = environ.get("HTTP_X_FORWARDED_FOR", "").rsplit(",", 1)[-1].strip()
            try:
                environ["REMOTE_ADDR"] = str(ipaddress.ip_address(last))
            except ValueError:
                pass
        return app(environ, start_response)
    return wrapped


def build_server(app, cfg, folder):
    if cfg["behind_web_server"]:
        app = real_visitor(app)
    server = wsgi.Server((cfg["host"], cfg["port"]), app, numthreads=32, timeout=10, request_queue_size=64,
                         server_name="tracker")
    server.max_request_header_size = 32 * 1024
    server.max_request_body_size = 64 * 1024 * 1024    # the app refuses above 12 MB with a readable page
    server.error_log = lambda msg="", level=20, traceback=False: log.debug("%s", msg)
    if cfg["https"]:
        ensure_certificate(folder, cfg["hostnames"])
        server.ssl_adapter = LazyTLS(str(folder / "certificate.crt"), str(folder / "certificate.key"))
        server.ssl_adapter.context.minimum_version = ssl.TLSVersion.TLSv1_2
    return server


def _quiet_dropped_connections(info):
    """A browser closing a connection early is normal and not worth a traceback."""
    if not isinstance(info.exc_value, OSError):
        sys.__unraisablehook__(info)


def run(app):
    from . import backup
    sys.unraisablehook = _quiet_dropped_connections
    cfg, folder = app.config["CFG"], app.config["FOLDER"]
    try:
        backup.backup(folder, cfg)
    except Exception:
        log.exception("Backup at start failed")
    backup.start_daily(folder, cfg)
    server = build_server(app, cfg, folder)
    server.prepare()        # opens the port, or fails with a clear error
    if cfg["https"] and cfg["http_redirect_port"]:
        try:
            _redirect_server(cfg["host"], cfg["http_redirect_port"], cfg["port"])
        except OSError as exc:
            log.warning("Port %s is in use, so http:// addresses will not redirect: %s", cfg["http_redirect_port"], exc)
    scheme = "https" if cfg["https"] else "http"
    log.info("Audit Tracker is running. Open %s", " or ".join(
        f"{scheme}://{a}:{cfg['port']}" for a in ["localhost", *addresses()]))
    try:
        server.serve()
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
        log.info("Audit Tracker stopped")
