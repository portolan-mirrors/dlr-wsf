<!-- ops-sync:begin — synced from portolan-sdi/portolan-ops. Edit there, not here. -->
# Portolan agent norms

All agents MUST read this document before starting work, with no exceptions, ever. (Claude Code does not read `AGENTS.md` but imports this file via a one-line `CLAUDE.md`.) Most of this content is synced downstream from `portolan-ops`. Put repo-specific instructions in `AGENTS.md`, never in `CLAUDE.md`, which the sync overwrites.

## Ground rules

Before you start work, read [norms/repos.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/repos.md). Also read each norm the task touches: [norms/ci.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/ci.md) for a workflow or CI change, [norms/prose.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/prose.md) for prose you publish, and [norms/docs.md](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/docs.md) for docs. The [policies](https://github.com/portolan-sdi/portolan-ops/blob/main/policies/) cover contribution, conduct, AI use, and security. Read the policy a task touches. Report a vulnerability as [SECURITY.md](https://github.com/portolan-sdi/portolan-ops/blob/main/policies/SECURITY.md) says.

The [portolan-spec](https://github.com/portolan-sdi/portolan-spec) repo is the absolute ground truth for the Portolan spec. All other tools are downstream of it.

Before documenting any command, flag, or API, verify that it exists.

Use conventional commits always.

All tickets and PRs MUST follow the [templates](https://github.com/portolan-sdi/portolan-ops/blob/main/templates/).

GitHub applies issue forms only in the web UI. With `gh issue create`, write each form field as a `### <field label>` heading, in the form's order. Include each field the selected form requires. When the form has a Priority field, give one of `P0` to `P3` from the [priority rubric](https://github.com/portolan-sdi/portolan-ops/blob/main/norms/repos.md#priority). Pass the form's type label with `--label`, and pass the body with `--body-file`.

## Org-wide facts

The canonical homepage is <https://www.portolan-sdi.org/>.

Community discussion happens in the [Portolan Google Group](https://groups.google.com/g/portolan) and the [Portolan channel](https://cloudnativegeo.slack.com/archives/C0A1JBH9529) in Cloud-Native Geo Slack. Planning happens in [org-level GitHub projects](https://github.com/orgs/portolan-sdi/projects/1).

Files between `ops-sync` markers are synced from [portolan-ops](https://github.com/portolan-sdi/portolan-ops). They are overwritten on every sync run. To change one, edit it in portolan-ops.

One canonical home per fact. If a value like a color, URL, or policy line exists in portolan-ops, link to it rather than copying it.
<!-- ops-sync:end -->

# DLR World Settlement Footprint: git-backed Portolan mirror

The tools and the tracked metadata of a Portolan catalog of DLR's World
Settlement Footprint products (WSF 2019, WSF Evolution, WSF 3D), published to
Source Cooperative at `s3://portolan-mirrors/dlr-wsf` and served at
<https://data.source.coop/portolan-mirrors/dlr-wsf/catalog.json>. Tracking
issue: [portolan-data#120](https://github.com/portolan-sdi/portolan-data/issues/120).
Contact: nissim@radiant.earth.

### Why the GeoTIFFs are copied

DLR's server (`download.geoservice.dlr.de`) answers ranged GETs and serves
valid COGs, but sends no CORS headers, so a browser cannot read them. The
mirror copies every tile, global mosaic, README and tile thumbnail byte for
byte to `<prefix>/<collection>/data/` (about 62 GB); DLR's originals stay as
`source` and `thumbnail-source` assets. The one exception is the WSF Evolution
IDC score (about 0.6 TB): an upstream auxiliary file, deliberately not mirrored.
Items name it in a `related` link with `wsf:upstream_auxiliary: true`, never in
an asset, and a browser cannot read it on DLR's server (no CORS). Do not turn it
into an asset or copy it without the maintainer's decision.

### DLR throttles

DLR answers HTTP 429 when one client sends too much: a header scan and a
copy at once tripped it. `tools/upstream.py` paces every request
(`DLR_RATE`, default 10 per second), caps connections (`DLR_CONNECTIONS`,
default 4) and pauses every thread on a 429; the HTTP adapter never retries a
429 itself (it did once, and turned throttling into a storm). The first copy
ran with `DLR_RATE=5 DLR_CONNECTIONS=4` at 11 to 18 MB/s with no 429, about
two hours for 62 GB. Do not raise these, and do not spread a copy over
several machines to get around the limit.

### Edit the generator, not its output

`tools/build_catalog.py` writes every STAC object, the collection and root
`README.md` files, the subcatalog `README.md` and `AGENTS.md` files, and the
styles; `tools/make_overview.py` and `tools/make_thumbnail.py` write the
overviews and thumbnails. The collection and root `AGENTS.md` files are
hand-written. DLR's statements (citations, licence, value meanings) live in
`tools/products.py`, quoted from DLR's pages and READMEs. Item JSON, the
subcatalogs, `items.parquet` and `overview.tif` are git-ignored: they are
built and published, never committed.

### State

`work/state/<collection>.json` holds every DLR file of a collection with its
size, ETag, listing date, sha256, copy mark and GeoTIFF header; it is
published at `sync/` in the bucket. `tools/build_catalog.py --from-published`
rebuilds the tree from it, so a fresh clone needs no DLR request. Never
hand-edit a state file.

### Sync

`.github/workflows/sync.yml` runs weekly: `tools/sync.py --from-published`
re-lists DLR's folders, HEADs what moved (everything on the first run of a
month), copies and hashes new or replaced files (at most 30 GB a run), rebuilds
the overview of a collection whose mosaic changed, then publishes the catalog
and the state. A failure opens the "Scheduled sync failed" issue: read the
run log; a 429 storm means DLR throttled the runner, and the next run
retries.

### Publishing

CI publishes with the org's OIDC role: `sync.yml` after a change upstream and
`publish.yml` on every push to main. To publish by hand from the VM (the
`source-coop-proxy` AWS profile runs `source-coop creds`):

```bash
env -u AWS_PROFILE .venv/bin/python tools/sync.py --via-proxy --max-copy-bytes 100e9
env -u AWS_PROFILE .venv/bin/python tools/publish.py --via-proxy --confirm \
  && env -u AWS_PROFILE .venv/bin/python tools/publish_state.py --via-proxy --confirm
```

`tools/publish.py` runs `tools/preflight.py` first, uploads only changed
catalog files and never deletes. This repository does not use
`portolan push`.

### Validation

`python3 tests/run_all.py` after a build. `tests/test_doc_queries.py` runs the
documented queries (published URLs, or `DOCS_BASE=catalog` before a publish).
Do not run `portolan check` with the data scope: it would read every tile.
