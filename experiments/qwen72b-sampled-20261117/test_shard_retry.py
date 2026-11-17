"""A transient TLS outage during mmap must preserve the pending shard and its exact resume offset."""
import hashlib
import io
import json
from pathlib import Path
import ssl
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import model_store


class RangeResponse(io.BytesIO):
    status=206

    def __init__(self,payload,start):
        super().__init__(payload[start:])
        self.headers={'Content-Range':f'bytes {start}-{len(payload)-1}/{len(payload)}'}

    def read1(self,n):
        return self.read(n)


class ShardRetryTest(unittest.TestCase):
    def test_tls_recovery_and_durable_sha(self):
        payload=b'original BF16 fixture'*4001
        name='weight.safetensors'
        digest=hashlib.sha256(payload).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cache=root/'weights'
            cache.mkdir()
            start=23
            (cache/(name+'.part')).write_bytes(payload[:start])
            store=model_store.Shards.__new__(model_store.Shards)
            store.entries={name:dict(name=name,size=len(payload),sha256=digest)}
            store.receipts=root/'verified'
            responses=[URLError(ssl.SSLEOFError()) for _ in range(9)]
            responses.append(RangeResponse(payload,start))
            with patch.object(model_store,'WORK',root),patch.object(model_store,'CACHE',cache), \
                 patch.object(model_store.time,'sleep'),patch.object(model_store,'urlopen',side_effect=responses) as fetch:
                self.assertEqual(store.ready(name).read_bytes(),payload)
            self.assertEqual(fetch.call_count,10)
            for call in fetch.call_args_list:
                self.assertEqual(call.args[0].get_header('Range'),f'bytes={start}-{len(payload)-1}')
            proof=json.loads((store.receipts/(name+'.json')).read_bytes())
            self.assertEqual(proof['sha256'],digest)

    def test_permanent_error_stops_without_publishing(self):
        name='missing.safetensors'
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cache=root/'weights'
            cache.mkdir()
            store=model_store.Shards.__new__(model_store.Shards)
            store.entries={name:dict(name=name,size=128,sha256='unused')}
            store.receipts=root/'verified'
            with patch.object(model_store,'WORK',root),patch.object(model_store,'CACHE',cache), \
                 patch.object(model_store,'urlopen',side_effect=HTTPError('https://example.invalid',404,'absent',{},None)) as fetch:
                with self.assertRaises(HTTPError):store.ready(name)
            self.assertEqual(fetch.call_count,1)
            self.assertFalse((cache/name).exists())


if __name__=='__main__':unittest.main()
