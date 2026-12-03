"""Noise WebSocket to the Muse VM gateway + HTTP-over-Noise requests."""
import asyncio, json, uuid, urllib.parse
import websockets
import zstandard

from noise import XXInitiator
import envelope

GATEWAY_WS = "wss://hatch.metaaivm.com/v1/noise"
APP_ID, APP_VERSION = "hatch-web", "2"


def ws_url(vm_id, auth_token, notary_token=None):
    q = {"vm_id": vm_id, "auth_token": auth_token}
    if notary_token:
        q["notary_token"] = notary_token
    q.update(app_id=APP_ID, app_version=APP_VERSION, request_id=str(uuid.uuid4()))
    return GATEWAY_WS + "?" + urllib.parse.urlencode(q)


class MuseNoise:
    def __init__(self, ws, send_cs, recv_cs, msg2_payload):
        self.ws, self.send_cs, self.recv_cs = ws, send_cs, recv_cs
        self.msg2_payload = msg2_payload
        self.asm = envelope.Reassembler()
        self.next_stream = 1

    @classmethod
    async def connect(cls, vm_id, auth_token, notary_token, msg1_payload, log=print):
        ws = await websockets.connect(ws_url(vm_id, auth_token, notary_token), origin="https://muse.ai",
                                      max_size=None, open_timeout=20)
        log("ws: open")
        hs = XXInitiator()
        await ws.send(hs.write_message1(msg1_payload))
        log(f"noise: msg1 sent (payload {len(msg1_payload)}B)")
        m2 = await asyncio.wait_for(ws.recv(), 20)
        # Known gap: msg2 carries the VM's SEV-SNP attestation, which the web client verifies and
        # this read-only research client does not. See WORKING-THEORY.md "Known gaps".
        p2 = hs.read_message2(m2)
        log(f"noise: msg2 ok ({len(m2)}B, payload {len(p2)}B, server static {hs.rs.hex()[:16]}…)")
        await ws.send(hs.write_message3(b""))
        send_cs, recv_cs = hs.split()
        log("noise: msg3 sent, transport keys split")
        return cls(ws, send_cs, recv_cs, p2)

    async def request(self, verb, path, service="daemon", body=b"", headers=(), timeout=20):
        sid = self.next_stream
        self.next_stream += 2
        hdrs = [("x-app-id", APP_ID), ("Accept-Encoding", "zstd")] + list(headers)
        if body:
            hdrs.append(("Content-Type", "application/json"))
        for frame in envelope.encode_request(service, sid, verb, path, hdrs, body):
            await self.ws.send(self.send_cs.encrypt(b"", frame))
        status, rh, chunks = None, {}, []
        while True:
            ct = await asyncio.wait_for(self.ws.recv(), timeout)
            sf = self.asm.feed(self.recv_cs.decrypt(b"", ct))
            if sf is None or sf.stream_id != sid:
                continue
            kind = sf.WhichOneof("kind")
            if kind == "response":
                status = sf.response.status
                rh = {h.key.lower(): h.value for h in sf.response.headers}
                chunks.append(sf.response.body)
                if sf.response.end_body:
                    break
            elif kind == "body_chunk":
                chunks.append(sf.body_chunk.data)
                if sf.body_chunk.end_body:
                    break
            elif kind == "reset":
                raise RuntimeError(f"stream reset: code={sf.reset.code} reason={sf.reset.reason!r}")
        data = b"".join(chunks)
        if rh.get("content-encoding") == "zstd":
            data = zstandard.ZstdDecompressor().decompressobj().decompress(data)
        return status, rh, data

    async def close(self):
        await self.ws.close()
