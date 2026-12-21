import hashlib
import json
import unittest
from unittest.mock import patch
from websockets.datastructures import Headers
from websockets.legacy.client import Connect
from bridge.realtime import MODEL, Refused, Session, check_route, open_pinned, endpoint


def headers(nonce, account="reader"):
    result=Headers()
    result["X-Atlas-Selected-Route"]=hashlib.sha256(
        b"\x00".join(v.encode() for v in ("atlas-selected-route-v1",nonce,account,MODEL))
    ).hexdigest()
    return result


class Fake:
    def __init__(self, *, model=MODEL, sid="test", tool=False, route="reader", response="completed"):
        self.sent=[]
        self.response_headers=headers("1"*32,route)
        self.events=[{"type":"session.created","session":{"model":model,"id":"test"}}]
        self.sid=sid
        self.tool=tool
        self.response=response

    async def recv(self):
        return json.dumps(self.events.pop(0))

    async def send(self, raw):
        data=json.loads(raw)
        self.sent.append(data["type"])
        if data["type"]=="session.update":
            s=data["session"]
            s.update(model=MODEL,id=self.sid)
            if self.tool:s["tools"]=[{"type":"function"}]
            self.events.append({"type":"session.updated","session":s})
        if data["type"]=="input_audio_buffer.commit":
            self.events.append({"type":"input_audio_buffer.committed","item_id":"clip"})
        if data["type"]=="response.create":
            if data["response"]["input"]!=[{"type":"item_reference","id":"clip"}]:
                raise AssertionError("Unbounded context")
            self.events.extend([{"type":"response.created","response":{"id":"r"}},
               {"type":"response.output_text.delta","response_id":"r","delta":"draft"},
               {"type":"response.done","response":{"id":"r","status":self.response,"output":[
                   {"type":"message","role":"assistant","content":[{"type":"output_text","text":"שלום, hello"}]}
               ]}}])
        if data["type"]=="conversation.item.delete":
            self.events.append({"type":"conversation.item.deleted","item_id":"clip"})


class Tests(unittest.IsolatedAsyncioTestCase):
    def test_origin(self):
        self.assertTrue(endpoint("wss://example.invalid/").endswith("?model="+MODEL))
        for origin in ["ws://example.invalid","wss://me@example.invalid","wss://example.invalid/x",
                       "wss://example.invalid?model=other","wss://example.invalid#x","wss://example.invalid:8000"]:
            with self.assertRaises(Refused):
                endpoint(origin)

    def test_header(self):
        a,b="a"*32,"b"*32
        valid=headers(a)
        check_route(valid,a,"reader")
        for h in [Headers(),headers(b),headers(a,"different")]:
            with self.assertRaises(Refused):
                check_route(h,a,"reader")
        valid["X-Atlas-Selected-Route"]="a"*64
        with self.assertRaises(Refused):
            check_route(valid,a,"reader")

    async def test_no_frames_on_mismatched_account(self):
        fake=Fake(route="other")
        async def enter(_):return fake
        async def leave(*_):return False
        with patch.object(Connect,"__aenter__",enter),patch.object(Connect,"__aexit__",leave),\
                patch("secrets.token_hex",return_value="1"*32):
            with self.assertRaisesRegex(Refused,"route_unconfirmed"):
                async with open_pinned("wss://example.invalid","reader","x"*32) as client:
                    await client.transcribe(bytes(48000))
        self.assertFalse(fake.sent)

    async def test_no_audio_on_mismatch(self):
        for fake in [Fake(model="other"),Fake(tool=True),Fake(sid="changed")]:
            client=Session(fake)
            with self.assertRaises(Refused):
                await client.configure()
            with self.assertRaises(Refused):
                await client.transcribe(bytes(48000))
            self.assertNotIn("input_audio_buffer.append",fake.sent)

    async def test_clips(self):
        fake=Fake()
        client=Session(fake)
        await client.configure()
        for bad in [b"",bytes(4801),bytes(48000*31)]:
            with self.assertRaises(Refused):await client.transcribe(bad)
        for clip in [bytes(48000),bytes(24000)]:
            draft=await client.transcribe(clip)
            self.assertEqual(draft.text,"שלום, hello")
            self.assertEqual(draft.samples,len(clip)//2)
            self.assertEqual(draft.status,"machine_proposal")
            self.assertEqual(draft.digest,hashlib.sha256(clip).hexdigest())
            self.assertEqual(fake.sent[-1],"conversation.item.delete")
        self.assertEqual(fake.sent.count("input_audio_buffer.append"),6)

    async def test_incomplete_response_never_reused(self):
        fake=Fake(response="incomplete")
        client=Session(fake)
        await client.configure()
        with self.assertRaisesRegex(Refused,"incomplete_response"):
            await client.transcribe(bytes(48000))
        with self.assertRaisesRegex(Refused,"session_unavailable"):
            await client.transcribe(bytes(48000))
