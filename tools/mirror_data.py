"""Copy DLR's files to the bucket and hash every file the catalog names.

DLR's download server answers ranged GETs but sends no CORS headers, so a
browser cannot read its GeoTIFFs. This mirror therefore hosts byte-for-byte
copies of the tiles, global mosaics, READMEs and DLR's thumbnails (``kind:
copy`` in the state) under ``<write_prefix>/<collection>/data/``. The IDC
score, about 0.6 TB, (``kind: ref``) is neither copied nor hashed: items name
it in an upstream auxiliary link, which a browser cannot read.

Every byte is streamed: DLR -> sha256 -> bucket. Nothing is written to disk,
so a GitHub runner with 14 GB of disk can copy a 20.8 GB mosaic. A file above
PART bytes is fetched as ranged parts on a small pool and uploaded as a
multipart upload; the parts are hashed in order. Every response must carry the
ETag the state recorded, so a file DLR replaces during the copy fails instead
of mixing two versions.

The work list is ``upstream.pending(state)``: files whose ETag moved since
they were copied or hashed. A rerun after a failure resumes; the state is
saved every few files.

    python tools/mirror_data.py                       # dry run: the plan and its size
    python tools/mirror_data.py --via-proxy --confirm # from this VM
    python tools/mirror_data.py --confirm             # CI, with the OIDC role

``--max-copy-bytes`` (default 30 GB) refuses a plan that would copy more,
before any transfer: a sync that suddenly wants to copy a whole new product should be
looked at by a person first.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish  # noqa: E402
import upstream  # noqa: E402

PART = 64 * 1024 * 1024
FILE_WORKERS = 6
PART_WORKERS = 4
SAVE_EVERY = 50
GET_ATTEMPTS = 6
CONTENT_TYPES = {".tif": "image/tiff; application=geotiff; profile=cloud-optimized",
                 ".png": "image/png", ".jpg": "image/jpeg",
                 ".txt": "text/plain; charset=utf-8"}


def data_key(collection: str, rel: str, entry: dict | None = None) -> str:
    """The key under write_prefix that a copied file lives at.

    The first copy of a file lives at ``<collection>/data/<DLR path>``. A
    file DLR replaces later is copied to a new key, ``<collection>/data/v/
    <ETag>/<DLR path>``, recorded as the entry's ``key``: the bytes the
    published catalog describes stay in place until a rebuilt catalog that
    names the new key is published.
    """
    if entry and entry.get("key"):
        return entry["key"]
    return f"{collection}/data/{rel.split('/files/', 1)[1]}"


def candidate_keys(collection: str, rel: str, entry: dict, tries: int = 20):
    """The keys a copy of ``entry`` at its current ETag may go to, in order.

    DLR's path first, only for a file never copied before; then keys
    versioned by the ETag (``v/<ETag>/``, ``v/<ETag>-2/``, ...). A key the
    file used before is skipped. mirror_data writes with ``If-None-Match: *``
    and moves to the next key when the bucket already holds one, so no object
    a published catalog may name is ever overwritten.
    """
    used = set(entry.get("used_keys", []))
    path = rel.split('/files/', 1)[1]
    if not entry.get("mirrored_etag") and not used:
        yield data_key(collection, rel)
    tag = re.sub(r"[^A-Za-z0-9-]", "", entry["etag"])
    for n in range(1, tries + 1):
        key = f"{collection}/data/v/{tag}{'' if n == 1 else f'-{n}'}/{path}"
        if key not in used:
            yield key


class KeyTaken(RuntimeError):
    """The bucket already holds an object at the key (HTTP 412)."""


def key_free(client, bucket: str, key: str) -> bool:
    """True if the bucket holds no object at ``key``."""
    try:
        client.head_object(Bucket=bucket, Key=key)
        return False
    except Exception as exc:  # noqa: BLE001 - only a 404 means free
        if publish.status_of(exc) in (404, "404", "NoSuchKey", "NotFound"):
            return True
        raise


def public_url(config: dict, collection: str, rel: str, entry: dict | None = None) -> str:
    return f"{config['public_base'].rstrip('/')}/{data_key(collection, rel, entry)}"


class ChangedUpstream(RuntimeError):
    """DLR served bytes with another ETag than the state recorded."""


def get_range(url: str, etag: str, start: int, end: int, size: int) -> bytes:
    """Bytes start..end (inclusive) of url, checked against the recorded ETag
    and size. Always a ranged GET (a whole small file is the range 0..size-1),
    so the server's answer is checked before its body is read."""
    for attempt in range(1, GET_ATTEMPTS + 1):
        try:
            try:
                headers, data = upstream.request_range(url, start, end, size)
            except upstream.RangeChanged as exc:
                raise ChangedUpstream(f"{url}: {exc}") from exc
            got = headers.get("ETag", "").strip('"')
            if got != etag:
                raise ChangedUpstream(f"{url}: ETag is {got!r}, the state has {etag!r}")
            total = headers.get("Content-Range", "").rpartition("/")[2]
            if total != str(size):
                raise ChangedUpstream(f"{url}: size is {total}, the state has {size}")
            return data
        except ChangedUpstream:
            raise
        except Exception as exc:  # noqa: BLE001 - retried, then raised
            if attempt == GET_ATTEMPTS:
                raise
            print(f"  retry GET {url} [{start}-{end}] after {exc} ({attempt})", flush=True)
            time.sleep(min(60, 2 ** attempt))
    raise AssertionError("unreachable")


def with_retries(what: str, call):
    for attempt in range(1, publish.UPLOAD_ATTEMPTS + 1):
        try:
            return call()
        except Exception as exc:  # noqa: BLE001 - retry decision below
            if not publish.is_transient(exc) or attempt == publish.UPLOAD_ATTEMPTS:
                raise
            print(f"  retry {what} after {publish.status_of(exc) or type(exc).__name__} "
                  f"({attempt})", flush=True)
            time.sleep(min(60, 2 ** attempt))


def conditional(key: str, call, client, bucket: str, s3_etag: str):
    """A create-only write: KeyTaken if the bucket already holds ``key``.

    A 412 (or, for a multipart completion, a 404 NoSuchUpload) can also
    answer a retry of this very write whose first attempt landed but lost its
    response (here or in botocore's own retries). The
    object is then ours if its ETag is the one these bytes produce
    (``s3_etag``: the MD5 of a single put, or the multipart ETag of these
    parts). The Source Cooperative gateway drops user metadata, so the ETag
    is the only mark that survives.
    """
    try:
        return with_retries(key, call)
    except Exception as exc:  # noqa: BLE001 - only 412 and 404 are looked into
        status = publish.status_of(exc)
        # 404 NoSuchUpload: a retried CompleteMultipartUpload whose first
        # attempt completed the upload.
        if status not in (412, 404):
            raise
        try:
            head = with_retries(key, lambda: client.head_object(Bucket=bucket, Key=key))
        except Exception:  # noqa: BLE001 - no object: the original error stands
            if status == 412:
                raise KeyTaken(key) from exc
            raise exc
        if head.get("ETag", "").strip('"') == s3_etag:
            return None
        if status == 412:
            raise KeyTaken(key) from exc
        raise


def multipart_etag(part_etags: list[str]) -> str:
    """S3's ETag of a multipart object: MD5 of the parts' MD5s, ``-<count>``."""
    md5s = b"".join(bytes.fromhex(t.strip('"')) for t in part_etags)
    return f"{hashlib.md5(md5s).hexdigest()}-{len(part_etags)}"


def transfer(entry: dict, client, bucket: str | None, key: str | None) -> str:
    """Stream one file: return its sha256 hex; upload it when bucket is given."""
    url, etag, size = entry["url"], entry["etag"], entry["size"]
    ctype = CONTENT_TYPES.get(Path(url).suffix, "application/octet-stream")
    digest = hashlib.sha256()
    if size <= PART:
        data = get_range(url, etag, 0, size - 1, size)
        digest.update(data)
        if bucket:
            conditional(key, lambda: client.put_object(
                Bucket=bucket, Key=key, Body=data, ContentType=ctype, IfNoneMatch="*"),
                client, bucket, hashlib.md5(data).hexdigest())
        return digest.hexdigest()

    ranges = [(s, min(s + PART, size) - 1) for s in range(0, size, PART)]
    upload_id = None
    if bucket:
        upload_id = with_retries(key, lambda: client.create_multipart_upload(
            Bucket=bucket, Key=key, ContentType=ctype))["UploadId"]

    def part(i: int):
        data = get_range(url, etag, *ranges[i], size)
        tag = None
        if bucket:
            tag = with_retries(f"{key} part {i + 1}", lambda: client.upload_part(
                Bucket=bucket, Key=key, UploadId=upload_id, PartNumber=i + 1,
                Body=data))["ETag"]
        return data, tag

    parts = []
    try:
        with ThreadPoolExecutor(PART_WORKERS) as pool:
            window: deque = deque()
            nxt = 0
            while nxt < len(ranges) or window:
                # Keep at most 2 x PART_WORKERS parts in memory.
                while nxt < len(ranges) and len(window) < 2 * PART_WORKERS:
                    window.append(pool.submit(part, nxt))
                    nxt += 1
                data, tag = window.popleft().result()
                digest.update(data)
                parts.append({"PartNumber": len(parts) + 1, "ETag": tag})
        if bucket:
            conditional(key, lambda: client.complete_multipart_upload(
                Bucket=bucket, Key=key, UploadId=upload_id,
                MultipartUpload={"Parts": parts}, IfNoneMatch="*"),
                client, bucket, multipart_etag([p["ETag"] for p in parts]))
    except BaseException:
        if upload_id:
            try:
                client.abort_multipart_upload(Bucket=bucket, Key=key, UploadId=upload_id)
            except Exception:  # noqa: BLE001 - the original error matters more
                pass
        raise
    return digest.hexdigest()


def plan(collections: list[str]) -> list[tuple[str, str, bool]]:
    """(collection, rel, copy?) for every file that needs a copy or a hash."""
    out = []
    for c in collections:
        state = upstream.load(upstream.STATE / f"{c}.json")
        if not state:
            raise SystemExit(f"no state for {c}; run tools/upstream.py first")
        todo = upstream.pending(state)
        copy = set(todo["copy"])
        for rel in sorted(copy | set(todo["hash"])):
            out.append((c, rel, rel in copy))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("collections", nargs="*", default=list(upstream.COLLECTIONS))
    ap.add_argument("--confirm", action="store_true", help="transfer; default is a dry run")
    ap.add_argument("--via-proxy", action="store_true",
                    help="write through data.source.coop with source-coop CLI credentials")
    ap.add_argument("--max-copy-bytes", type=float, default=30e9)
    ap.add_argument("--hash-only", action="store_true",
                    help="only hash link files; copy nothing")
    args = ap.parse_args()

    config = publish.load_config()
    if args.via_proxy:
        config = publish.via_proxy(config)
    bucket, prefix = publish.split_s3_uri(config["write_prefix"])
    states = {c: upstream.load(upstream.STATE / f"{c}.json") for c in args.collections}
    work = plan(args.collections)
    if args.hash_only:
        work = [w for w in work if not w[2]]
    sizes = {(c, rel): states[c]["files"][rel]["size"] for c, rel, _ in work}
    copy_bytes = sum(sizes[(c, r)] for c, r, cp in work if cp)
    hash_bytes = sum(sizes[(c, r)] for c, r, cp in work if not cp)
    print(f"target s3://{bucket}/{prefix}: copy {sum(cp for *_, cp in work)} files "
          f"({copy_bytes / 1e9:.2f} GB), hash-only {sum(not cp for *_, cp in work)} files "
          f"({hash_bytes / 1e9:.2f} GB)", flush=True)
    if copy_bytes > args.max_copy_bytes:
        print(f"refusing: the copy exceeds --max-copy-bytes {args.max_copy_bytes / 1e9:.0f} GB",
              file=sys.stderr)
        return 2
    if not args.confirm or not work:
        print("dry run. re-run with --confirm to transfer." if work else "nothing to do")
        return 0

    session = publish.aws_session(config)
    local = threading.local()

    def client():
        if not hasattr(local, "c"):
            with lock:
                local.c = publish.s3_client(session, config)
        return local.c

    lock = threading.Lock()
    done = {"n": 0, "bytes": 0}
    t0 = time.time()

    def save():
        for c, state in states.items():
            upstream.write_json(upstream.STATE / f"{c}.json", state)

    def one(c: str, rel: str, copy: bool):
        entry = dict(states[c]["files"][rel])
        rel_key = None
        if copy:
            for rel_key in candidate_keys(c, rel, entry):
                key = f"{prefix}/{rel_key}"
                if not key_free(client(), bucket, key):
                    continue
                try:
                    sha = transfer(entry, client(), bucket, key)
                    break
                except KeyTaken:
                    continue
            else:
                raise RuntimeError(f"{rel}: every candidate key is taken")
        else:
            sha = transfer(entry, client(), None, None)
        if copy:
            got = client().head_object(Bucket=bucket, Key=key)["ContentLength"]
            if got != entry["size"]:
                raise RuntimeError(f"{key}: the bucket holds {got} bytes, DLR {entry['size']}")
        with lock:
            live = states[c]["files"][rel]
            if live["etag"] != entry["etag"]:
                raise ChangedUpstream(f"{rel} changed in the state during the copy")
            live["sha256"], live["hashed_etag"] = sha, entry["etag"]
            if copy:
                live["mirrored_etag"] = entry["etag"]
                live.pop("key", None)
                if rel_key != data_key(c, rel):
                    live["key"] = rel_key
                live["used_keys"] = sorted(set(live.get("used_keys", [])) | {rel_key})
            done["n"] += 1
            done["bytes"] += entry["size"]
            if done["n"] % SAVE_EVERY == 0:
                save()
                rate = done["bytes"] / 1e6 / (time.time() - t0)
                print(f"  {done['n']}/{len(work)} files, {done['bytes'] / 1e9:.1f} GB, "
                      f"{rate:.0f} MB/s", flush=True)

    # Largest first, so the long multipart copies start early.
    work.sort(key=lambda w: -sizes[(w[0], w[1])])
    failed = []
    with ThreadPoolExecutor(FILE_WORKERS) as pool:
        futures = {pool.submit(one, *w): w for w in work}
        for f in as_completed(futures):
            try:
                f.result()
            except Exception as exc:  # noqa: BLE001 - reported, the rest go on
                failed.append(futures[f][1])
                print(f"  FAILED {futures[f][1]}: {exc}", file=sys.stderr, flush=True)
    save()
    print(json.dumps({"done": done["n"], "failed": len(failed),
                      "gb": round(done["bytes"] / 1e9, 2),
                      "minutes": round((time.time() - t0) / 60, 1)}))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
