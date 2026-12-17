
import os
import ssl
import socket
import struct
import threading


MSG_BASES            = 0x01
MSG_CASCADE          = 0x02
MSG_ACK              = 0x04
MSG_HANDSHAKE        = 0x05

MSG_CASCADE_START    = 0x10
MSG_CASCADE_PARITY_REQ  = 0x11
MSG_CASCADE_PARITY_RESP = 0x12
MSG_CASCADE_END      = 0x13

MSG_PA_START         = 0x20
MSG_PA_ALGO          = 0x21
MSG_PA_END           = 0x22

MSG_KEYGEN_START     = 0x30
MSG_KEYGEN_ROUND     = 0x31
MSG_KEYGEN_BOB_READY = 0x32
MSG_KEYGEN_SIFT      = 0x33
MSG_KEYGEN_QBER      = 0x34
MSG_KEYGEN_DONE      = 0x35
MSG_KEYGEN_KEY_OK    = 0x36
MSG_KEYGEN_VERIFY    = 0x37

MSG_FILE             = 0x03
MSG_FILE_HEADER      = 0x40
MSG_FILE_CHUNK       = 0x41
MSG_FILE_END         = 0x42
MSG_FILE_ACK         = 0x43

CERTS_DIR = 'certs'


def _build_ssl_context(role: str) -> ssl.SSLContext:
    parceiro = 'bob' if role == 'alice' else 'alice'

    key_file      = os.path.join(CERTS_DIR, f'{role}.key')
    cert_file     = os.path.join(CERTS_DIR, f'{role}.crt')
    peer_cert     = os.path.join(CERTS_DIR, f'{parceiro}.crt')

    for f in (key_file, cert_file, peer_cert):
        if not os.path.exists(f):
            raise FileNotFoundError(
                f'Certificado nao encontrado: {f}\n'
                f'Execute: python gerar_certificados.py {role}'
            )

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER
                         if role == 'alice'
                         else ssl.PROTOCOL_TLS_CLIENT)

    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3

    ctx.load_cert_chain(certfile=cert_file, keyfile=key_file)

    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cafile=peer_cert)

    ctx.check_hostname = False

    return ctx


class QKDChannel:

    CHUNK_SIZE = 1_048_576

    def __init__(self, host: str, port: int, server: bool, role: str):
        self.host   = host
        self.port   = port
        self.server = server
        self.role   = role

        self._raw_socket  = None
        self._ssl_socket  = None
        self.conn         = None
        self._send_lock   = threading.Lock()
        self._read_thread = None
        self.handlers     = {}
        self.running      = False
        self.connected    = False

        self.peer_cn      = None
        self.tls_version  = None
        self.tls_cipher   = None

    def start(self):
        ctx = _build_ssl_context(self.role)

        if self.server:
            raw_srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            raw_srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            raw_srv.bind((self.host, self.port))
            raw_srv.listen(1)

            raw_conn, addr = raw_srv.accept()
            raw_srv.close()

            self._ssl_socket = ctx.wrap_socket(raw_conn, server_side=True)

        else:
            raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)

            for attempt in range(20):
                try:
                    raw_sock.connect((self.host, self.port))
                    break
                except ConnectionRefusedError:
                    import time
                    time.sleep(1)
            else:
                raise ConnectionRefusedError(
                    f'Nao foi possivel ligar a {self.host}:{self.port} apos 20 tentativas'
                )

            self._ssl_socket = ctx.wrap_socket(
                raw_sock,
                server_side=False,
                server_hostname='QKD-ALICE'
            )

        peer_cert = self._ssl_socket.getpeercert()
        if peer_cert:
            for field in peer_cert.get('subject', []):
                for key, val in field:
                    if key == 'commonName':
                        self.peer_cn = val
        self.tls_version = self._ssl_socket.version()
        self.tls_cipher  = self._ssl_socket.cipher()

        self._ssl_socket.setsockopt(
            socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        self._ssl_socket.setsockopt(
            socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * 1024 * 1024)

        self.conn      = self._ssl_socket
        self.running   = True
        self.connected = True

        self._read_thread = threading.Thread(
            target=self._read_loop, daemon=True)
        self._read_thread.start()

    def get_tls_info(self) -> dict:
        return {
            'versao':    self.tls_version,
            'cifra':     self.tls_cipher[0] if self.tls_cipher else None,
            'peer_cn':   self.peer_cn,
        }

    def register_handler(self, msg_type: int, handler):
        self.handlers[msg_type] = handler

    def _read_loop(self):
        while self.running:
            header = self._recv_exact(5)
            if header is None:
                self.connected = False
                break
            msg_type, payload_size = struct.unpack('!BI', header)
            payload = self._recv_exact(payload_size) if payload_size > 0 else b''
            if payload is None:
                self.connected = False
                break
            handler = self.handlers.get(msg_type)
            if handler:
                try:
                    handler(self, msg_type, payload)
                except Exception as e:
                    print(f'[QKDChannel] handler {msg_type:#x} erro: {e}')

    def _recv_exact(self, n: int) -> bytes:
        data = b''
        while len(data) < n:
            try:
                chunk = self.conn.recv(min(65536, n - len(data)))
            except Exception:
                return None
            if not chunk:
                return None
            data += chunk
        return data

    def send(self, msg_type: int, payload: bytes):
        header = struct.pack('!BI', msg_type, len(payload))
        with self._send_lock:
            try:
                self.conn.sendall(header + payload)
            except Exception as e:
                print(f'[QKDChannel] send {msg_type:#x} erro: {e}')
                self.connected = False

    def stop(self):
        self.running   = False
        self.connected = False
        try:
            if self._ssl_socket:
                self._ssl_socket.shutdown(socket.SHUT_RDWR)
                self._ssl_socket.close()
        except Exception:
            pass
