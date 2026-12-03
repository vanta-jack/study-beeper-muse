"""Offline checks: Noise XX round-trip against a local responder, envelope framing, payload codecs."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "client"))

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
import envelope, handshake_payloads as hp
from noise import XXInitiator, SymmetricState, _dh, _pub


class XXResponder:
    def __init__(self):
        self.ss = SymmetricState(); self.ss.mix_hash(b"")
        self.s = X25519PrivateKey.generate()

    def read1(self, m):
        self.re = m[:32]; self.ss.mix_hash(self.re)
        return self.ss.decrypt_and_hash(m[32:])

    def write2(self, payload):
        self.e = X25519PrivateKey.generate(); pe = _pub(self.e); self.ss.mix_hash(pe)
        self.ss.mix_key(_dh(self.e, self.re))
        c = self.ss.encrypt_and_hash(_pub(self.s))
        self.ss.mix_key(_dh(self.s, self.re))
        return pe + c + self.ss.encrypt_and_hash(payload)

    def read3(self, m):
        self.rs = self.ss.decrypt_and_hash(m[:48])
        self.ss.mix_key(_dh(self.e, self.rs))
        return self.ss.decrypt_and_hash(m[48:])


class T(unittest.TestCase):
    def test_xx_roundtrip(self):
        i, r = XXInitiator(), XXResponder()
        n = hp.client_nonce()
        self.assertEqual(r.read1(i.write_message1(hp.message1_payload(n))), b"\x0a\x20" + n)
        self.assertEqual(i.read_message2(r.write2(b"att" * 30)), b"att" * 30)
        self.assertEqual(r.read3(i.write_message3(b"")), b"")
        self.assertEqual(i.ss.h, r.ss.h)
        isend, irecv = i.split(); rk1, rk2 = r.ss.split()
        self.assertEqual(rk1.decrypt(b"", isend.encrypt(b"", b"ping")), b"ping")
        self.assertEqual(irecv.decrypt(b"", rk2.encrypt(b"", b"pong")), b"pong")

    def test_envelope_chunking_and_reassembly(self):
        big = os.urandom(envelope.MAX_CHUNK * 2 + 10)
        sf = envelope.ServiceFrame(stream_id=7); sf.response.status = 200; sf.response.body = big; sf.response.end_body = True
        frames = envelope.chunk(envelope.ServiceResponse(payload=sf.SerializeToString()).SerializeToString())
        self.assertEqual(len(frames), 3)
        a = envelope.Reassembler(); out = None
        for f in reversed(frames):
            out = a.feed(f) or out
        self.assertEqual(out.stream_id, 7); self.assertEqual(out.response.body, big)

    def test_request_encoding(self):
        (f,) = envelope.encode_request("daemon", 1, "GET", "/api/session/list", [("x-app-id", "hatch-web")])
        sr = envelope.ServiceRequest.FromString(envelope.NoiseTransportFrame.FromString(f).payload)
        req = envelope.ServiceFrame.FromString(sr.payload).request
        self.assertEqual((sr.service, req.verb, req.path, req.end_body), (0, "GET", "/api/session/list", True))

    def test_msg2_payload_kinds(self):
        self.assertEqual(hp.decode_message2_payload(os.urandom(70))["kind"] in ("standard", "rv_challenge"), True)
        rv = b"\x0a\x03abc" + b"\x10\x02" + b"\x1a\x20" + b"n" * 32 + b"\x22\x20" + b"p" * 32
        self.assertEqual(hp.decode_message2_payload(rv)["state"], "provisioned")


if __name__ == "__main__":
    unittest.main()
