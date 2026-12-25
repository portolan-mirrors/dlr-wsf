#!/usr/bin/env python3
"""Offline tests of the streaming copy in tools/mirror_data.py.

A fake DLR (``upstream.request_range``) and a fake S3 client stand in for
the network; PART is shrunk so a small file takes several parts.

Run: python3 tests/test_mirror_data.py
"""
import hashlib
import random
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import mirror_data  # noqa: E402
import upstream  # noqa: E402

failures = []
real_range = upstream.request_range


def check(ok: bool, what: str) -> None:
    print(("ok     " if ok else "error  ") + what)
    if not ok:
        failures.append(what)


class FakeDLR:
    """Serves ``blob`` with ``etag``; answers parts in a random order of
    delays, so part completion is out of order."""

    def __init__(self, blob: bytes, etag: str):
        self.blob, self.etag, self.calls = blob, etag, []

    def __call__(self, url, start, end, size, timeout=300):
        self.calls.append((start, end))
        # Earlier parts answer last, so completion is out of order.
        time.sleep(0.05 if start == 0 else random.random() / 200)
        return ({"ETag": f'"{self.etag}"',
                 "Content-Range": f"bytes {start}-{end}/{len(self.blob)}"},
                self.blob[start:end + 1])


class FakeS3:
    def __init__(self, fail_part: int | None = None):
        self.objects, self.parts, self.aborted = {}, {}, []
        self.fail_part = fail_part
        self.lock = threading.Lock()

    def put_object(self, Bucket, Key, Body, ContentType, IfNoneMatch=None):
        assert IfNoneMatch == "*", "writes must be create-only"
        self.objects[Key] = bytes(Body)

    def head_object(self, Bucket, Key):
        return {"ETag": '"' + hashlib.md5(self.objects[Key]).hexdigest() + '"'}

    def create_multipart_upload(self, Bucket, Key, ContentType):
        return {"UploadId": "u1"}

    def upload_part(self, Bucket, Key, UploadId, PartNumber, Body):
        if PartNumber == self.fail_part:
            raise ValueError("boom")  # not transient: no retry
        with self.lock:
            self.parts[PartNumber] = bytes(Body)
        return {"ETag": '"' + hashlib.md5(bytes(Body)).hexdigest() + '"'}

    def complete_multipart_upload(self, Bucket, Key, UploadId, MultipartUpload,
                                  IfNoneMatch=None):
        assert IfNoneMatch == "*", "writes must be create-only"
        numbers = [p["PartNumber"] for p in MultipartUpload["Parts"]]
        assert numbers == sorted(numbers) == list(range(1, len(numbers) + 1)), numbers
        assert [p["ETag"] for p in MultipartUpload["Parts"]] == [
            '"' + hashlib.md5(self.parts[n]).hexdigest() + '"' for n in numbers]
        self.objects[Key] = b"".join(self.parts[n] for n in numbers)

    def abort_multipart_upload(self, Bucket, Key, UploadId):
        self.aborted.append(Key)


mirror_data.PART = 1000
mirror_data.GET_ATTEMPTS = 1
rng = random.Random(7)
blob = bytes(rng.randrange(256) for _ in range(4567))  # 5 parts, uneven tail
digest = hashlib.sha256(blob).hexdigest()
entry = {"url": "https://dlr.example/x.tif", "etag": "e1", "size": len(blob)}

# One part.
small = blob[:800]
upstream.request_range = FakeDLR(small, "e1")
s3 = FakeS3()
sha = mirror_data.transfer(dict(entry, size=len(small)), s3, "b", "k/small.tif")
check(sha == hashlib.sha256(small).hexdigest(), "a single-part file hashes its bytes")
check(s3.objects.get("k/small.tif") == small, "a single-part file is put whole")
check(upstream.request_range.calls == [(0, 799)], "a small file is one ranged GET of 0..size-1")

# Several parts, out-of-order completion, uneven tail.
upstream.request_range = FakeDLR(blob, "e1")
s3 = FakeS3()
sha = mirror_data.transfer(entry, s3, "b", "k/big.tif")
check(sha == digest, "the parts are hashed in order")
check(s3.objects.get("k/big.tif") == blob, "the multipart object equals the source")
check(mirror_data.multipart_etag(['"' + hashlib.md5(b"a").hexdigest() + '"',
                                  '"' + hashlib.md5(b"b").hexdigest() + '"'])
      == hashlib.md5(hashlib.md5(b"a").digest() + hashlib.md5(b"b").digest()).hexdigest()
      + "-2", "the multipart ETag is S3's")
check(sorted(upstream.request_range.calls)[-1] == (4000, 4566), "the last part is the tail")

# Hash only: nothing is uploaded.
upstream.request_range = FakeDLR(blob, "e1")
s3 = FakeS3()
check(mirror_data.transfer(entry, s3, None, None) == digest and not s3.objects,
      "hash-only streams without uploading")

# DLR replaced the file: its ETag no longer matches the state.
upstream.request_range = FakeDLR(blob, "e2")
s3 = FakeS3()
try:
    mirror_data.transfer(entry, s3, "b", "k/big.tif")
    check(False, "a changed ETag fails the copy")
except mirror_data.ChangedUpstream:
    check(True, "a changed ETag fails the copy")
check(s3.aborted == ["k/big.tif"] and "k/big.tif" not in s3.objects,
      "a failed multipart copy is aborted, not completed")

# A size change with the same ETag is caught by Content-Range.
upstream.request_range = FakeDLR(blob + b"x", "e1")
try:
    mirror_data.transfer(entry, FakeS3(), "b", "k/big.tif")
    check(False, "a changed size fails the copy")
except mirror_data.ChangedUpstream:
    check(True, "a changed size fails the copy")

# An upload failure aborts the multipart upload.
upstream.request_range = FakeDLR(blob, "e1")
s3 = FakeS3(fail_part=3)
try:
    mirror_data.transfer(entry, s3, "b", "k/big.tif")
    check(False, "a failed part fails the copy")
except ValueError:
    check(True, "a failed part fails the copy")
check(s3.aborted == ["k/big.tif"], "a failed part aborts the multipart upload")

# Keys: the first copy keeps DLR's path; anything else gets a versioned key.
rel = "https://download.geoservice.dlr.de/WSF2019/files/WSF2019_v1_0_0.tif"


def first_keys(entry, n=3):
    out = []
    for k in mirror_data.candidate_keys("wsf-2019", rel, entry):
        out.append(k)
        if len(out) == n:
            return out
    return out


check(first_keys({"etag": "abc-1"}, 2) == ["wsf-2019/data/WSF2019_v1_0_0.tif",
                                           "wsf-2019/data/v/abc-1/WSF2019_v1_0_0.tif"],
      "a first copy tries DLR's path, then a versioned key")
check(first_keys({"etag": "def-2", "mirrored_etag": "abc-1"}, 1)
      == ["wsf-2019/data/v/def-2/WSF2019_v1_0_0.tif"],
      "a replacement goes to a versioned key, leaving the published bytes in place")
check(first_keys({"etag": "g-3", "used_keys": ["wsf-2019/data/v/g-3/WSF2019_v1_0_0.tif"]}, 1)
      == ["wsf-2019/data/v/g-3-2/WSF2019_v1_0_0.tif"],
      "a reappearing file with a used ETag key gets a new suffix")
check(mirror_data.data_key("wsf-2019", rel, {"key": "wsf-2019/data/v/def-2/WSF2019_v1_0_0.tif"})
      == "wsf-2019/data/v/def-2/WSF2019_v1_0_0.tif", "the catalog names the recorded key")

# Writes are create-only: a taken key raises KeyTaken.


class Taken(Exception):
    response = {"ResponseMetadata": {"HTTPStatusCode": 412}}


class TakenS3(FakeS3):
    def put_object(self, **kw):
        assert kw.get("IfNoneMatch") == "*"
        raise Taken()

    def head_object(self, Bucket, Key):
        return {"ETag": '"0123456789abcdef0123456789abcdef"'}


class Lost(Exception):
    response = {"ResponseMetadata": {"HTTPStatusCode": 524}}


class LostResponseS3(FakeS3):
    """The first put lands but its answer is lost (524); the retry gets 412."""

    def __init__(self):
        super().__init__()
        self.puts = 0

    def put_object(self, **kw):
        self.puts += 1
        if self.puts == 1:
            super().put_object(**kw)
            raise Lost()
        raise Taken()



upstream.request_range = FakeDLR(small, "e1")
try:
    mirror_data.transfer(dict(entry, size=len(small)), TakenS3(), "b", "k/small.tif")
    check(False, "a taken key is not overwritten")
except mirror_data.KeyTaken:
    check(True, "a taken key is not overwritten")
mirror_data.publish.UPLOAD_ATTEMPTS = 3
real_sleep = mirror_data.time.sleep
mirror_data.time.sleep = lambda s: None
upstream.request_range = FakeDLR(small, "e1")
s3 = LostResponseS3()
try:
    got = mirror_data.transfer(dict(entry, size=len(small)), s3, "b", "k/small.tif")
    check(got == hashlib.sha256(small).hexdigest() and s3.puts == 2
          and len(upstream.request_range.calls) == 1,
          "a 412 on the retry of a write that landed is a success, with one download")
except mirror_data.KeyTaken:
    check(False, "a 412 on the retry of a write that landed is a success, with one download")


class Gone(Exception):
    response = {"ResponseMetadata": {"HTTPStatusCode": 404}}


class LostCompleteS3(FakeS3):
    """The first completion lands but its answer is lost; the retry gets 404."""

    def __init__(self):
        super().__init__()
        self.completes = 0

    def complete_multipart_upload(self, **kw):
        self.completes += 1
        if self.completes == 1:
            super().complete_multipart_upload(**kw)
            raise Lost()
        raise Gone()

    def head_object(self, Bucket, Key):
        tags = ['"' + hashlib.md5(self.parts[n]).hexdigest() + '"' for n in sorted(self.parts)]
        return {"ETag": '"' + mirror_data.multipart_etag(tags) + '"'}


upstream.request_range = FakeDLR(blob, "e1")
s3 = LostCompleteS3()
got = mirror_data.transfer(entry, s3, "b", "k/big.tif")
check(got == digest and s3.completes == 2 and len(upstream.request_range.calls) == 5,
      "a 404 on the retry of a completion that landed is a success, each part read once")
mirror_data.time.sleep = real_sleep
upstream.request_range = real_range

# The range reader rejects a wrong answer before reading the body.


class Resp:
    def __init__(self, status, headers, body=b""):
        self.status_code, self.headers, self.closed = status, headers, False
        self.raw = self
        self.body = body

    def read(self, n, decode_content=False):
        self.read_n = n
        return self.body[:n]

    def close(self):
        self.closed = True


class Sess:
    def __init__(self, resp):
        self.resp = resp

    def get(self, url, **kw):
        return self.resp


upstream.request_range = real_range
real_session = upstream.session
for resp, what in ((Resp(200, {}, b"y" * 10 ** 6), "a 200 to a ranged GET is rejected"),
                   (Resp(206, {"Content-Range": "bytes 10-19/100"}, b"z" * 10),
                    "a 206 for another offset is rejected")):
    upstream.session = lambda r=resp: Sess(r)
    try:
        upstream.request_range("https://x", 0, 9, 100)
        check(False, what)
    except ValueError:
        check(not hasattr(resp, "read_n") and resp.closed, what + " unread and closed")
ok = Resp(206, {"Content-Range": "bytes 0-9/100"}, b"a" * 50)
upstream.session = lambda: Sess(ok)
try:
    upstream.request_range("https://x", 0, 9, 100)
    check(False, "a body longer than the range is rejected")
except ValueError:
    check(ok.read_n == 11, "a body longer than the range is rejected after at most n+1 bytes")
for headers, what in (({"Content-Range": "bytes 0-9/99"}, "a wrong total size"),
                      ({"Content-Range": "bytes 0-9/100", "Content-Length": "4000"},
                       "a wrong Content-Length")):
    resp = Resp(206, headers, b"q" * 10)
    upstream.session = lambda r=resp: Sess(r)
    try:
        upstream.request_range("https://x", 0, 9, 100)
        check(False, what + " is rejected")
    except ValueError:
        check(not hasattr(resp, "read_n"), what + " is rejected before the body is read")
calls = []


for cr in ("bytes 0-9/999", "bytes 0-7/8"):
    calls.clear()

    class CountSess(Sess):
        def get(self, url, cr=cr, **kw):
            calls.append(url)
            return Resp(206, {"Content-Range": cr, "ETag": '"e1"'}, b"q" * 10)

    upstream.session = lambda: CountSess(None)
    try:
        mirror_data.get_range("https://x", "e1", 0, 9, 100)
        check(False, f"a changed total size ({cr}) is an upstream change")
    except mirror_data.ChangedUpstream:
        check(len(calls) == 1, f"a changed total size ({cr}) stops after one request")
upstream.session = real_session

# Thumbnails are copied (DLR sends no CORS headers); the IDC score is not.
import build_catalog  # noqa: E402

rel = "WSF_EVO/files/WSFevolution_v1_0_0/WSFevolution_v1_0_0_thumbnail.png"
entry = {"url": f"{upstream.HOST}/{rel}", "size": 10, "sha256": "ab" * 32, "etag": "e",
         "kind": "copy", "role": "thumb", "hashed_etag": "e"}
th = build_catalog.thumb_asset("wsf-evolution", rel, entry)
check(th["thumbnail"]["href"] == f"{build_catalog.PUBLIC}/wsf-evolution/data/"
      "WSFevolution_v1_0_0/WSFevolution_v1_0_0_thumbnail.png",
      "an item thumbnail points at the mirrored copy")
check(th["thumbnail-source"]["href"] == entry["url"]
      and th["thumbnail-source"]["roles"] == ["source"],
      "DLR's thumbnail stays as a source asset")
state = {"files": {rel: entry,
                   "WSF_EVO/files/idcscore/IDC_Score_0_0.tif": {
                       "kind": "ref", "role": "idc", "etag": "i", "size": 5}}}
todo = upstream.pending(state)
check(todo["copy"] == [rel], "a thumbnail not yet mirrored is pending a copy; the IDC score is not")
legacy = dict(entry, kind="link")
check(upstream.pending({"files": {rel: legacy}})["copy"] == [rel],
      "a thumbnail an old state records as a link is still pending a copy")
try:
    build_catalog.check_state("wsf-evolution", {"files": {rel: legacy}, "synced": "x"})
    check(False, "a state with an uncopied thumbnail is refused")
except SystemExit:
    check(True, "a state with an uncopied thumbnail is refused")
build_catalog.check_state("wsf-evolution", {"files": {rel: dict(legacy, mirrored_etag="e")},
                                            "synced": "x"})
check(True, "a state whose thumbnail copy is recorded builds")

if failures:
    raise SystemExit(f"FAILED: {len(failures)} check(s)")
print("OK: mirror_data transfer")
