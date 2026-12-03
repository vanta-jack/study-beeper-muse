"""hatch.noise envelope + ingress_rev_proxy transport framing, built from recovered descriptors."""
import os, secrets
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory

PROTO_DIR = os.path.join(os.path.dirname(__file__), "..", "proto")
_pool = descriptor_pool.DescriptorPool()
for _n in ("noise_transport.proto", "noise_envelope.proto"):
    _fd = descriptor_pb2.FileDescriptorProto()
    _fd.ParseFromString(open(os.path.join(PROTO_DIR, _n + ".desc"), "rb").read())
    _pool.Add(_fd)


def _cls(name):
    return message_factory.GetMessageClass(_pool.FindMessageTypeByName(name))


NoiseTransportFrame = _cls("ingress_rev_proxy.NoiseTransportFrame")
ServiceRequest = _cls("hatch.noise.ServiceRequest")
ServiceResponse = _cls("hatch.noise.ServiceResponse")
ServiceFrame = _cls("hatch.noise.ServiceFrame")
ApplicationRequest = _cls("hatch.noise.ApplicationRequest")

SERVICES = {"daemon": 0, "sentinel": 1, "vault": 2, "authd": 3, "ssh_access": 4, "yolk": 5}
MAX_CHUNK = 65489


def encode_request(service, stream_id, verb, path, headers=(), body=b"", end_body=True):
    req = ApplicationRequest(verb=verb, path=path, body=body, end_body=end_body)
    for k, v in headers:
        req.headers.add(key=k, value=v)
    frame = ServiceFrame(stream_id=stream_id, request=req)
    sr = ServiceRequest(service=SERVICES[service], payload=frame.SerializeToString()).SerializeToString()
    return chunk(sr)


def chunk(data):
    cid = int.from_bytes(secrets.token_bytes(8), "little", signed=True)
    n = max(1, -(-len(data) // MAX_CHUNK))
    if n > 256:
        raise ValueError("payload too large for noise framing")
    return [NoiseTransportFrame(chunk_id=cid, chunk_index=i, total_chunks=n,
                                payload=data[i * MAX_CHUNK:(i + 1) * MAX_CHUNK]).SerializeToString()
            for i in range(n)]


class Reassembler:
    def __init__(self):
        self.pending = {}

    def feed(self, raw):
        f = NoiseTransportFrame.FromString(raw)
        total = f.total_chunks if f.HasField("total_chunks") else 1
        idx = f.chunk_index if f.HasField("chunk_index") else 0
        cid = f.chunk_id if f.HasField("chunk_id") else 0
        parts = self.pending.setdefault(cid, {})
        parts[idx] = f.payload
        if len(parts) < total:
            return None
        del self.pending[cid]
        data = b"".join(parts[i] for i in range(total))
        resp = ServiceResponse.FromString(data)
        return ServiceFrame.FromString(resp.payload)
