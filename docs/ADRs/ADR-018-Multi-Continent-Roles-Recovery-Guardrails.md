# ADR-018 --- Multi-Continent Roles, Recovery Tiers, Identity Model, and Free-Tier Guardrails

**Status:** Accepted (palu Wawan 2026-12-21)\
**Date:** 2026-12-21

## Context

The cluster is a deliberate three-continent federation on free-tier
infrastructure, glued by a Cloudflare Mesh overlay (ADR-017, formerly
WARP):

- **Asia** --- Oracle OCI Always Free (4 OCPU / 24 GB / 200 GB total,
  intentionally split into two nodes: one control-plane, one worker).
- **America** --- GCP free tier (e2-micro, ~952 MiB RAM, 2 vCPU).
- **Europe** --- VPSFree (lowest spec), intentionally etcd-only.

etcd is the critical core, coordinated across all three voters. On
2026-12-21 a load storm on gcp-na-00 (full control-plane stack on a
952 MiB box caused permanent swap thrash) starved etcd's WAN
heartbeats and dropped quorum. Emergency slimming of gcp-na-00
(etcd+kubelet only) restored service but deviated from the intended
design. A governance discussion (Wawan--Wewen, 2026-12-21) locked the
target design recorded here, including the identity model and Mesh
enrollment mechanism.

This ADR extends ADR-005 (etcd topology), ADR-010 (resource-constrained
node policy), ADR-015 (HA/failure model) and ADR-017 (overlay); where
numbers conflict, this ADR wins.

## Decision

### 1. Node roles and canonical naming (continent-first)

Registry names are `<continent>-<vendor>-<idx>`; legacy names remain
aliases during transition. SSOT: DNS TXT metadata (`_meta.*.identity`,
§8 amendment 2026-12-30); `registry/identities.yaml` is a generated
snapshot of it.

| Canonical | Legacy | Continent | Role |
|---|---|---|---|
| asia-oci-00 | oci-sea-00 | Asia | control-plane + etcd voter |
| asia-oci-01 | oci-sea-01 | Asia | general-purpose worker (crossplane-provisioned) |
| america-gcp-00 | gcp-na-00 | America | full control-plane + etcd voter, **no user workload** |
| europe-vpsfree-00 | vpsfree-eu-00 | Europe | etcd voter **only** (no k8s components) |
| asia-onprem-00 | onprem-sea-00 | Asia | worker (currently offline) |

The 2026-12-21 slimming of gcp-na-00 was an emergency state; the full
control-plane was restored the same day under the guardrails in §3.
Physical rename of existing k8s Node objects is deferred to natural
rebuild (T1/T3) --- kubelet identity is cert-bound
(`CN=system:node:<name>`); new nodes join directly under canonical
names, and DNS aliases (§8) make canonical names authoritative from day
one.

### 2. etcd member naming

Members follow the continent-first convention: `asia-etcd`,
`america-etcd`, `europe-etcd`. **Rolling rename EXECUTED 2026-12-23
(rolling, one voter at a time, convergence gate per step, zero
quorum loss):** final names live as `asia-etcd` (.34),
`america-etcd` (.28), `europe-etcd` (.17). Learnings baked in:
(a) the `.28` unit is `Type=notify` — default `TimeoutStartSec`
kill-looped the rejoining member mid-snapshot; fixed with
`TimeoutStartSec=900` drop-in (apply to any `Type=notify` voter
on slow/loaded hosts); (b) `OOMScoreAdjust=-900` +
CPU/IOWeight drop-ins now verified present on **all three**
voters (.17 and .34 were missing them, §3a drift fixed).
`/etc/etcd/etcd.yaml` on all voters now genuinely carries the
final `initial-cluster` (three generations of drift
— `etcd-sea`, `vpsfree-eu-00` — removed).

### 3. GCP free-tier guardrails

Applied first on gcp-na-00, then rolled to all etcd voters:

- **(a) etcd systemd protection (applied 2026-12-21 on gcp-na-00):**
  `OOMScoreAdjust=-900`, `CPUWeight=1000`, `IOWeight=1000`.
- **(b) Control-plane on gcp-na-00 (restored 2026-12-21):**
  kube-apiserver static pod with container limits (`memory: 512Mi`,
  requests `cpu: 250m / memory: 256Mi`) and flags
  `--max-requests-inflight=200 --max-mutating-requests-inflight=100`;
  scheduler and controller-manager requests `cpu: 50m / memory: 64Mi`.
- **(c) kubelet on gcp-na-00:** `--system-reserved=cpu=100m,memory=200Mi`,
  `--eviction-hard=memory.available<100Mi`.
- **(d)** `low-resource=true:NoSchedule` taint remains (ADR-010); zero
  user workload is permitted on gcp-na-00.
- **(e)** Swap stays enabled with `failSwapOn: false` (ADR-010) but swap
  usage is monitored passively; swap thrash on an etcd voter is a
  quorum-risk incident.
- **(f)** Periodic reboot on gcp-na-00 as memory reset (box is 952 MB):
  **1×/day at 19:00 UTC** via `/root/graceful-reboot.sh` (reduced from
  2×/day on 2026-12-23). The script transfers etcd leadership away
  first when this voter holds it (target: asia-etcd), avoiding leader
  churn mid-proposal; reboot then proceeds regardless (fail-open —
  memory reset is its purpose).

### 4. Free-tier lifecycle

Free-tier nodes are best-effort, no vendor SLA. Sudden loss is
mitigated by design (3 voters tolerate 1 loss) and by the recovery
tiers in §5. Quota/billing terms are reviewed periodically; a free-tier
node disappearing or becoming billable is an accepted operational risk,
not an emergency.

### 5. Recovery tiers

- **T1 --- single node loss:** automatic rebuild via crossplane
  `Machine` claims + automated join (proven 2026-12-21 with asia-oci-01).
- **T2 --- quorum loss:** guided runbook from scheduled etcd snapshots
  (snapshot-to-R2 job to be created).
- **T3 --- total loss:** documented bootstrap from the git repos +
  escrowed secrets, with deterministic names (§8: `initial-cluster`
  by-name). Full "auto" recovery of etcd is explicitly out of scope.

Target RTO: T1 minutes, T2 < 1 hour, T3 < 1 day.

### 6. Central secret management

- `management-cluster` (GitHub, **public**, zero plaintext secrets) ---
  desired state incl. ADRs and `registry/identities.yaml`.
- `secret-management-cluster` (GitHub, **private**) --- all
  cross-vendor secrets as SOPS+age ciphertext (see §9 for the
  Cloudflare token hierarchy).
- The age root key is escrowed outside the blast radius (two offline
  locations). GitHub is a replaceable mirror: multi-remote mirroring +
  encrypted R2 snapshots are the safety net; decentralized git (e.g.
  Radicle) is deferred.
- The legacy `SECRET.env` lives on a host inside the blast radius;
  migrating it into the SOPS store is a priority action.

### 7. Drift reconciliation

All runtime drift must return to the repo (ADR-016): flannel
`hostAliases` for `control-plane.warp` (fixed 2026-12-21, to be
replaced by the identity name in §8), per-API-server local etcd
endpoints, and the permanent flannel MTU fix (job 112). ADRs record
decision state; narrative history lives in INGESTION diaries.

### 8. Identity model (abstract) and DNS

**Identity is an abstract platform concept, not limited to nodes.** A
node is one `kind` of identity; future kinds include agents (e.g.
platform assistants) and services. Kind is registry metadata, not DNS
structure. Scope of this ADR: identity is the only formalized
platform primitive for now; relation, state, and event are observed
in practice (mesh peering, etcd data, diaries/queue) but deliberately
not yet formalized as platform concepts.

A platform identity is more than a name: it is the bundle of unique
name + DNS record + Mesh IP + bound credentials (e.g. kubelet cert
`CN=system:node:<name>`). Two entities never share an identity.

Node identity is **derived**, not standalone: it is composed from
infrastructure primitives, whose domains are sibling API groups
after `platform` --- **compute** (`compute.platform.mip.my.id`,
containing kinds such as `server`), **network**
(`network.platform.mip.my.id`) and **storage**
(`storage.platform.mip.my.id`). Platform API objects reference
identities by name: the claim `server.compute.platform.mip.my.id/
asia-oci-01` is the compute primitive from which node identity
`asia-oci-01` derives; the registry records this derivation
(`derived_from` field). Resource references are written lowercase
by convention.

- **Namespace:** flat `identity.platform.mip.my.id` --- one pattern for
  every kind: `<id-name>.identity.platform.mip.my.id`. No continent
  level in DNS: continent is carried by the id-name
  (continent-first, §1) and registry metadata; anti-affinity is a
  policy concern, not a DNS structure. `platform.mip.my.id` is the
  internal root namespace (future siblings: `service.platform`,
  `data.platform`, ...); apex `mip.my.id` stays free for public use.
- **Zone:** `mip.my.id` is hosted on Cloudflare (verified 2026-12-21,
  NS abby/glen.ns.cloudflare.com). Records are DNS-only (grey-cloud);
  Mesh IPs are in 100.96.0.0/12 (CGNAT-like, non-routable publicly).
- **Collective names** (multi-A, continent-agnostic, for
  bootstrap/discovery):
  `voters.identity.platform.mip.my.id` (all etcd voters) and
  `control-plane.identity.platform.mip.my.id` (all control-planes).
- **Discovery** is served by DNS identity records + live state via
  `kubectl get nodes` / `etcdctl member list`; the generated registry
  snapshot exists for audit/history, never as an operational query
  path.
- **Naming/root of trust:** the Cloudflare account holds naming (zone)
  and enrollment (Mesh API, §9). Cryptographic trust (etcd CA, k8s
  PKI) remains internal; Cloudflare never holds private key material.
  etcd peer URLs move to by-name (re-IP tolerant) once DNS records
  exist; the `/etc/hosts control-plane.warp` hack is retired in favor
  of `control-plane.identity.platform.mip.my.id`.

**Amendment 2026-12-30 (Wawan directive, DECISIONS 2026-12-30):**
SSOT for identity state flips from `registry/identities.yaml` to
**DNS TXT metadata records**: `_meta.<id>.identity.platform.mip.my.id`
(semicolon `key=value`; carries kind/cc/vendor/asn/roles/mesh/pub/
frozen/status/legacy/derived). The git registry becomes a **derived,
auto-generated reference snapshot** rendered FROM DNS by
`scripts/identity-dns-sync.py` (commit-on-change → history, diff,
drift detection) and must never be hand-edited. Naming pattern
finalized as **`<cc>-<vendor>-<id>`**: cc = ISO 3166-1 alpha-2 from
measured GeoIP evidence, vendor = alias mapped from measured ASN;
derive once at registration, freeze, record evidence (ASN, public IP,
timestamp) in the TXT; names are never live-looked-up; onprem is the
sole permanent exception (never derived from ISP — ISP can change,
identity must survive). Identity ≠ role: roles are metadata fields,
never part of the name.

### 9. Mesh enrollment via Cloudflare Mesh API

Cloudflare Mesh (rebranded WARP Connector + peer-to-peer, launched
2026-04-14) is the enrollment mechanism, replacing MDM file seeding
(`reg.json` / `reg_mdm_orgs.json`):

1. `POST /accounts/{account_id}/warp_connector` `{"name": "<id-name>"}`
   -> node object.
2. `GET /accounts/{account_id}/warp_connector/{id}/token`
   -> connector token (just-in-time).
3. On the node: install `cloudflare-mesh` package (headless, >=
   2026.9, arm64+amd64), then
   `warp-cli --accept-tos connector new <TOKEN> && warp-cli connect`
   -> node receives its Mesh IP.

**Token hierarchy (governance):**

- **Root of trust:** the Cloudflare account (owner login + 2FA), held
  outside the blast radius.
- **Tier-1 escrow (SOPS+age in `secret-management-cluster`):** a
  single account-scoped API token `CLOUDFLARE_API_TOKEN` with
  `Cloudflare One Connectors Write` (or `Cloudflare One Connector:
  WARP Write`) + `Zero Trust Read` (+ `Zero Trust Write` if T3
  bootstrap must recreate device profiles). Scoped to this account
  only; revocable; TTL where possible. Account ID and team name are
  stored alongside.
- **Tier-2 ephemeral:** connector tokens are fetched just-in-time at
  enroll, injected into the bootstrap, and **never escrowed**; they
  are regenerable via the same endpoint.
- **Rotation:** revoke + reissue the tier-1 token; per-node connector
  tokens regenerate without touching other nodes.

Device profile requirement: Mesh nodes need a MASQUE device profile
with split-tunnel include of `100.96.0.0/12` (see Cloudflare Mesh
docs, "Required account settings").

## Consequences

- A full control-plane on gcp-na-00 will permanently live in swap on
  ~952 MiB RAM; this is accepted, with etcd protection (§3a) as the
  first priority and workload exclusion (§3d) as the hard rule.
- etcd-europe carries no k8s load, keeping raft stable on the weakest
  box.
- T1 automation depends on crossplane claim coverage; asia-oci-00 has
  no claim yet.
- Restoring the gcp control-plane without §3 guardrails is a repeat
  of the 2026-12-21 quorum-loss incident and is explicitly forbidden.
- The Cloudflare account is a single blast radius for enrollment +
  naming; mitigated by escrow + multi-remote mirror (§5/§6) and by
  keeping cryptographic trust internal (§8).
- Identity kinds beyond nodes (agents, services) inherit the same
  flat namespace and registry discipline without new DNS structure.
