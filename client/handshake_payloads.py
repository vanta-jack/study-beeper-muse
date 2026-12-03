"""Noise handshake payloads used by muse.ai (module 782532 in the web bundle).

msg1 payload: protobuf {1: bytes client_nonce(32)}
msg2 payload: either a plain attestation blob ("standard" VM) or an RV challenge
  {1: attestation, 2: state(1=unprovisioned,2=provisioned), 3: vm_nonce(32), 4: vm_proof(32), 5: chip_binding}
msg3 payload: empty for standard VMs; RV challenges need the notary token plus the
  account recovery key (not implemented here).
"""
import os


def client_nonce():
    return os.urandom(32)


def message1_payload(nonce):
    assert len(nonce) == 32
    return b"\x0a\x20" + nonce


def _varint(b, i):
    v = s = 0
    while True:
        c = b[i]; i += 1
        v |= (c & 0x7F) << s; s += 7
        if not c & 0x80:
            return v, i


def decode_message2_payload(p):
    """Return a non-secret summary of the msg2 payload."""
    fields, i = {}, 0
    try:
        while i < len(p):
            tag, i = _varint(p, i)
            num, wt = tag >> 3, tag & 7
            if wt == 0:
                fields[num], i = _varint(p, i)
            elif wt == 2:
                n, i = _varint(p, i)
                fields[num] = p[i:i + n]; i += n
                if i > len(p):
                    raise ValueError
            else:
                raise ValueError
        state = fields.get(2)
        if 1 in fields and state in (1, 2) and len(fields.get(3, b"")) == 32:
            return {"kind": "rv_challenge", "state": {1: "unprovisioned", 2: "provisioned"}[state],
                    "attestation_len": len(fields[1]), "has_vm_proof": 4 in fields, "has_chip_binding": 5 in fields}
    except (ValueError, IndexError):
        pass
    return {"kind": "standard", "attestation_len": len(p)}
