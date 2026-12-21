"""Menjalankan SIMANGGA lewat HTTPS (NFR-09, Proposal 3.1 butir 3).

Membuat sertifikat self-signed sekali (storage/tls/) yang berlaku untuk localhost dan IP laptop
di jaringan lokal, lalu menjalankan API + antarmuka web di https://<ip>:8443.
HTTPS juga membuat kamera langsung (live preview) bisa dipakai di browser ponsel.

    python -m apps.api.serve_https            # port 8443
    python -m apps.api.serve_https --port 9443

Di produksi gunakan sertifikat resmi (mis. Let's Encrypt) di reverse proxy (Proposal 4.4).
"""
import argparse
import datetime as dt
import ipaddress
import socket

import uvicorn

from services import config


def local_ips():
    ips = {"127.0.0.1"}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        ips.update(i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    return sorted(ips)


def ensure_cert():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    d = config.STORAGE_DIR / "tls"
    d.mkdir(parents=True, exist_ok=True)
    cert, key = d / "cert.pem", d / "key.pem"
    ips = local_ips()
    marker = d / "ips.txt"
    if cert.exists() and key.exists() and marker.exists() and marker.read_text() == ",".join(ips):
        return cert, key, ips
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "SIMANGGA lokal")])
    san = [x509.DNSName("localhost")] + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
    now = dt.datetime.now(dt.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
         .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
         .not_valid_after(now + dt.timedelta(days=825))
         .add_extension(x509.SubjectAlternativeName(san), critical=False)
         .sign(k, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                    serialization.NoEncryption()))
    cert.write_bytes(c.public_bytes(serialization.Encoding.PEM))
    marker.write_text(",".join(ips))
    return cert, key, ips


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8443)
    a = ap.parse_args()
    cert, key, ips = ensure_cert()
    print("\nSIMANGGA (HTTPS) bisa dibuka di:")
    for i in ips:
        print(f"   https://{'localhost' if i == '127.0.0.1' else i}:{a.port}")
    print("Browser akan memperingatkan sertifikat self-signed: pilih 'Advanced' -> 'Proceed'.\n")
    uvicorn.run("apps.api.main:app", host="0.0.0.0", port=a.port, ssl_certfile=str(cert), ssl_keyfile=str(key))


if __name__ == "__main__":
    main()
