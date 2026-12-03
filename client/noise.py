"""Minimal Noise_XX_25519_AESGCM_SHA256 initiator (Noise spec rev 34), as used by muse.ai."""
import hashlib, hmac
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

PROTOCOL = b"Noise_XX_25519_AESGCM_SHA256"


def _pub(k):
    return k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def _dh(priv, pub):
    return priv.exchange(X25519PublicKey.from_public_bytes(pub))


def _hkdf(ck, ikm, n):
    tk = hmac.new(ck, ikm, hashlib.sha256).digest()
    out, prev = [], b""
    for i in range(1, n + 1):
        prev = hmac.new(tk, prev + bytes([i]), hashlib.sha256).digest()
        out.append(prev)
    return out


class CipherState:
    def __init__(self, key=None):
        self.k, self.n = key, 0

    def _nonce(self):
        return b"\x00" * 4 + self.n.to_bytes(8, "big")

    def encrypt(self, ad, pt):
        if self.k is None:
            return pt
        ct = AESGCM(self.k).encrypt(self._nonce(), pt, ad)
        self.n += 1
        return ct

    def decrypt(self, ad, ct):
        if self.k is None:
            return ct
        pt = AESGCM(self.k).decrypt(self._nonce(), ct, ad)
        self.n += 1
        return pt


class SymmetricState:
    def __init__(self):
        self.h = PROTOCOL.ljust(32, b"\x00") if len(PROTOCOL) <= 32 else hashlib.sha256(PROTOCOL).digest()
        self.ck = self.h
        self.cs = CipherState()

    def mix_hash(self, data):
        self.h = hashlib.sha256(self.h + data).digest()

    def mix_key(self, ikm):
        self.ck, k = _hkdf(self.ck, ikm, 2)
        self.cs = CipherState(k)

    def encrypt_and_hash(self, pt):
        ct = self.cs.encrypt(self.h, pt)
        self.mix_hash(ct)
        return ct

    def decrypt_and_hash(self, ct):
        pt = self.cs.decrypt(self.h, ct)
        self.mix_hash(ct)
        return pt

    def split(self):
        k1, k2 = _hkdf(self.ck, b"", 2)
        return CipherState(k1), CipherState(k2)


class XXInitiator:
    """-> e ; <- e, ee, s, es ; -> s, se"""

    def __init__(self, static=None, prologue=b""):
        self.ss = SymmetricState()
        self.ss.mix_hash(prologue)
        self.s = static or X25519PrivateKey.generate()
        self.e = None
        self.re = self.rs = None

    def write_message1(self, payload=b""):
        self.e = X25519PrivateKey.generate()
        pe = _pub(self.e)
        self.ss.mix_hash(pe)
        return pe + self.ss.encrypt_and_hash(payload)

    def read_message2(self, msg):
        if len(msg) < 96:
            raise ValueError(f"message 2 too short ({len(msg)} < 96)")
        self.re = msg[:32]
        self.ss.mix_hash(self.re)
        self.ss.mix_key(_dh(self.e, self.re))
        self.rs = self.ss.decrypt_and_hash(msg[32:80])
        self.ss.mix_key(_dh(self.e, self.rs))
        return self.ss.decrypt_and_hash(msg[80:])

    def write_message3(self, payload=b""):
        c = self.ss.encrypt_and_hash(_pub(self.s))
        self.ss.mix_key(_dh(self.s, self.re))
        return c + self.ss.encrypt_and_hash(payload)

    def split(self):
        send, recv = self.ss.split()
        return send, recv

    @property
    def handshake_hash(self):
        return self.ss.h
