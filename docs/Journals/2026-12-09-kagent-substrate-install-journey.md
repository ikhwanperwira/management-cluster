# Journal: Installing kagent + Agent Substrate on the Management Cluster (8–9 Dec 2026)

A chronological account of bringing the agent platform up on what is,
frankly, a weird little cluster — and of every assumption that had to
die along the way. Written so the next person (probably future us)
knows which traps are architectural and which were self-inflicted.

## The stage

Four nodes, four providers, one overlay (ADR-017: Cloudflare WARP):

```mermaid
flowchart LR
    subgraph nodes
        OCI["oci-sea-00<br/>control-plane, arm64<br/>2 CPU / 11.5 GiB allocatable<br/>cri-o 1.35 — ONLY schedulable node"]
        GCP["gcp-na-00<br/>control-plane, x86_64<br/>952 MiB RAM — cordoned"]
        EU["euserv-eu-00<br/>external etcd only<br/>cross-geo WARP raft"]
        ONP["onprem-sea-00<br/>Armbian worker<br/>kubelet 1.35 — cordoned"]
    end
    WARP{{"Cloudflare WARP Team<br/>100.96.0.0/16 overlay"}}
    OCI --- WARP
    GCP --- WARP
    EU --- WARP
    ONP --- WARP
```

Everything we were about to install — a gRPC control plane, an
embedded OpenFGA, a node agent, a worker pool — had to fit on the one
orange box.

## Chapter 1 — The compatibility gate we planned for

Substrate's security model is certificate-first: pod identity, service
DNS names, and PostgreSQL client certs are all delivered through
`ClusterTrustBundle` projections issued by the podcertificate
controller. That API requires Kubernetes ≥ 1.37 for the full feature
set we needed.

So before touching any chart, we upgraded the control plane in two
steps, 1.35.1 → 1.36.7 → 1.37.3, snapshotting etcd
(`/var/lib/etcd-snapups/pre-upgrade-136-20261208-1833.db`) between
steps. Post-upgrade API discovery confirmed the new resources:

```mermaid
flowchart TD
    A["Start: CP at 1.35.1"] --> B["Upgrade to 1.36.7<br/>etcd snapshot first"]
    B --> C["Upgrade to 1.37.3"]
    C --> D{"API discovery:<br/>certificates.k8s.io/v1<br/>ClusterTrustBundle present?"}
    D -- yes --> E["Gate passed —<br/>proceed to charts"]
    D -- no --> F["Stop — platform<br/>cannot run"]
    style E fill:#cdeccd
```

We also verified the charts themselves could render: the `substrate`
HelmRelease needed `helm.toolkit.fluxcd.io/v2` (the cluster's CRD
serves only v2, not v2beta1) and `HelmRepository` at `source.toolkit.fluxcd.io/v1`.
Three fix PRs later (#3–#5), all six HelmReleases rendered.

*Lesson, recorded honestly: the gate we checked was the API server's.
The kubelet's was still ahead of us.*

## Chapter 2 — The kubelet we did not plan for

The install got surprisingly far on broken foundations. Substrate's
control plane pods came up, migrations ran — and then the node agent
(`atelet`, a DaemonSet) stuck at `Init:0/1` with:

```
MountVolume.SetUp failed for volume "podidentity":
unimplemented, ClusterTrustBundle projection is not supported in static kubelet mode
```

The API had served `ClusterTrustBundle` since Chapter 1. The **kubelet**
on the only schedulable node was still 1.35, and kubelet 1.35 cannot
project that volume type. Nothing in the pre-flight had checked the
kubelet — the compatibility gate stopped at the apiserver.

Mid-install, on the node running everything else including the office
chat bridge, we upgraded kubelet + kubectl to 1.37.3. Two pitfalls:

- kubeadm's upgrade-health-check Job failed on a flannel `subnet.env`
  race (cleaned and retried);
- after the swap, the apiserver refused to start: kubelet config still
  pointed `resolvConf` at `/run/systemd/resolve/resolv.conf`, which
  does not exist on this host. Fixed to `/etc/resolv.conf`
  (backup `config.yaml.bak-137`).

Node came back Ready on v1.37.3, and CTB volumes began to mount.

```mermaid
sequenceDiagram
    participant We as Operators
    participant API as API server (1.37.3)
    participant K as Kubelet (1.35)
    participant Pod as atelet pod
    We->>API: install charts — looks fine
    API-->>Pod: schedule atelet
    K->>Pod: mount podidentity CTB volume
    K-->>Pod: ERROR not supported in static kubelet mode
    Note over We,K: assumption killed:<br>apiserver ≥1.37 ⇒ platform compatible
    We->>K: upgrade kubelet to 1.37.3 mid-install
    K->>Pod: CTB projection works
```

*Lesson: for certificate-projected platforms, the compatibility gate
is max(apiserver, kubelet, etcd) on every schedulable node — checked
before the first chart, not after the first failure.*

## Chapter 3 — Storage, the easy part

Ran without drama, which deserves one paragraph: the rancher
local-path-provisioner (v0.0.32) was adopted into Flux with a pin to
`oci-sea-00` and a control-plane toleration (PR #1), and a raw 100 GiB
`/dev/sda` was formatted ext4 and mounted at
`/opt/local-path-provisioner` so PVs stop living on the root disk.
Smoke test: Bound / write / read. This is the chapter we wish the rest
resembled.

## Chapter 4 — The database permission iceberg

`ate-api-server` crash-looped at:

```
Failed to initialize OpenFGA authz: initializing OpenFGA store and model:
list stores: rpc error: code = Code(4000) desc = Internal Server Error
```

The investigation produced one genuine red herring and one real bug —
in that order.

**Red herring (ours):** queries against `information_schema` showed
*zero tables anywhere*, which made us believe the migration had run
into a different database. It had not; we had run those queries as
`psql -U postgres` **without `-d`**, which silently opens the
`postgres` database, not `substrate`. The schema was intact the whole
time.

**Real bug:** Substrate migrates as `substrate_owner`, but serves
queries — including the embedded OpenFGA datastore — as
`substrate_readwrite`. A fresh database grants the runtime role
*nothing*: schema `substrate` had an empty ACL, so every table was
invisible to it ("relation does not exist" → wrapped by OpenFGA as the
opaque 4000). The fix was a minimal grant set, plus default privileges
so future tables stay reachable:

```sql
GRANT USAGE ON SCHEMA substrate TO substrate_readwrite;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA substrate TO substrate_readwrite;
-- + sequences, functions, and ALTER DEFAULT PRIVILEGES FOR ROLE substrate_owner ...
```

The kagent controller independently hit the identical pattern an hour
later (`PostgreSQL schema "kagent" is not accessible`) — same fix on
the `kagent` database. One root cause, two schemas.

## Chapter 5 — Port 443 vs. cri-o, the chapter with a detour

The api-server died next at `listen tcp 0.0.0.0:443: bind: permission
denied`. It runs non-root with `drop: [ALL]` + `add: [NET_BIND_SERVICE]`
— the textbook answer, and it **does not work on this host's cri-o
1.35**: a minimal busybox pod reproduced it (non-root + the cap +
`:443` → permission denied). Running as root *with* the cap worked,
which is a cri-o quirk, not a Kubernetes rule.

First fix (wrong turn, PR #9): post-render the listener to `:8443` and
repoint the Service `api` targetPort. The pods went green and we
celebrated too early. Substrate's NetworkPolicy allows ingress to the
api-server **on port 443**, and every caller — ate-controller,
atenet-egress, atenet-router — dials `api.ate-system.svc:443`. Our
Service port was still 443, but nothing listened on it, and gRPC
retried until context deadline. (Flannel does not enforce
NetworkPolicy here, so the netpol mismatch never bit at the network
layer — it bit at the socket.)

```mermaid
flowchart TD
    subgraph before["The 8443 detour"]
        C1["ate-controller"] -->|":443"| S1["Service api :443"]
        S1 -->|targetPort 8443| P1["pod listens :8443 ✓"]
        N1["NetworkPolicy allows :443<br/>nothing listens there"]
        C1 -. "gRPC retries → deadline" .-> N1
    end
    subgraph after["The actual fix"]
        D["/etc/crio/crio.conf.d/<br/>20-unprivileged-ports.conf<br/>net.ipv4.ip_unprivileged_port_start=0"]
        D --> E["every NEW pod netns:<br/>all ports unprivileged"]
        E --> P2["pod listens :443 natively ✓<br/>callers + netpol unchanged"]
        C2["callers :443"] --> P2
    end
    style before fill:#f5d7d7
    style after fill:#cdeccd
```

Approved host change (not in this repo, recorded in
`docs/Agent-Platform.md`): a cri-o drop-in setting
`default_sysctls = ["net.ipv4.ip_unprivileged_port_start=0"]`, then
`systemctl restart crio`. All 29 containers re-attached via conmon; a
non-root, zero-capability test pod then bound `:443` — proof. PR #11
reverted the 8443 patches.

This one fix also unblocked the worker pool (Chapter 6), whose atunnel
hardcodes `--atunnel-listen-address=:443` with no capability-override
knob anywhere in the API.

## Chapter 6 — Chart quirks, three for three

**Dual-owner DaemonSet.** Both the umbrella `substrate` chart *and*
the standalone `substrate-atelet` chart render `DaemonSet/atelet` in
the same namespace. The two HelmReleases clobbered each other on every
reconcile: whichever ran last owned the spec, and it usually wasn't
the one with our node pin — so `atelet` drifted to `onprem-sea-00`,
whose kubelet cannot mount CTB volumes (Chapter 2's bug, recycled).
Fix (PR #10): delete the separate HelmRelease; the umbrella chart
renders the identical object with RustFS env vars already wired.

**A values key that reads fine and does nothing.** The tools
Deployment is rendered by the `kagent-tools` subchart, which consumes
`kagent-tools.nodeSelector` / `kagent-tools.tolerations`. Our values
said `tools:` — syntactically valid, silently ignored, and the pod
kept scheduling to the cordoned-onprem. The chart's own test suite
(`kagent-tests-nodeselector_test.yaml`) documents the right key; PR #12
was a one-line rename. *Lesson: when a values change provably does
nothing, grep the chart's tests for the value path before assuming the
cluster is at fault.*

**Hardcoded replicas on a 2-CPU node.** The api-server chart hardcodes
`replicas: 2`. Node allocatable CPU (2 cores) sat at ~96% requested,
so the rolling-update surge pod stayed Pending and every Helm upgrade
timed out `InProgress` — four releases in a row. PR #13 post-renders
`replicas: 1`, documented in the capacity note of `Agent-Platform.md`.

## Chapter 7 — Helm failed states and how to reset them

Every first install "failed": the Flux default timeout (5m) is shorter
than cold image pulls over WARP. A failed install/upgrade that exhausts
remediation retries becomes terminal (`cannot remediate failed
release`) and the HelmRelease stops trying. Two reset patterns, both
safe in practice:

| Situation | Reset |
|---|---|
| Release in storage, failed beyond retries | delete `sh.helm.release.v1.<name>.v*` secrets in the release namespace; helm-controller reinstalls and **adopts** existing resources (they carry matching `app.kubernetes.io/managed-by` + `meta.helm.sh/release-*` labels) |
| Status object itself poisoned | delete the `HelmRelease` object; kustomize-controller recreates it cleanly (no release in storage ⇒ no uninstall side effects) |

A related scheduling deadlock: a stuck rollout with `maxUnavailable: 0`
and an unschedulable surge pod never progresses. Scaling the
Deployment to 0 and back to 1 breaks the loop deterministically;
deleting individual old pods just gets them recreated.

One etcd note for the record: the external etcd on `euserv-eu-00`
rafts over cross-geo WARP (~250 ms–1.6 s). During the heaviest
thrash we saw one cluster-wide blip — `kube-scheduler` and
`kagent-controller` both lost leader election once and recovered on
their own.

## Epilogue — State at end of day 2

All five HelmReleases Ready: `kagent`, `kagent-crds`, `substrate`,
`substrate-crds`, `substrate-podcert`. WorkerPool `kagent-default`
1/1. Everything pinned to `oci-sea-00`; `onprem-sea-00` cordoned
pending its own kubelet 1.37 upgrade; `gcp-na-00` cordoned (952 MiB).

```mermaid
timeline
    title Install journey (9 Dec 2026, UTC)
    section Planned
        CP upgrade 1.35→1.37.3 : CTB APIs verified
        Charts render (PR 2–8) : apiVersions, dependsOn, concrete patch names
    section Discovered mid-flight
        Kubelet 1.37.3 upgrade : resolvConf pitfall
        PG grants (2 schemas) : OpenFGA 4000 root-caused
        cri-o unprivileged ports : 8443 detour, then reverted (PR 9→11)
    section Cleanup
        Single-owner atelet (PR 10) : kagent-tools key fix (PR 12) : replicas 1 (PR 13)
        All HRs green : dashboard live
```

**Pre-flight checklist distilled from the scars** (for the next
cluster, or for when `onprem-sea-00` rejoins):

1. kubelet ≥ platform-required version **on every schedulable node**,
   not just the apiserver.
2. Runtime role grants on every app schema, including default
   privileges — before the first pod starts.
3. Confirm the runtime honors `NET_BIND_SERVICE` for non-root
   containers, or pre-decide the unprivileged-ports sysctl policy.
4. `helm template` diff every umbrella chart against any standalone
   chart of the same project before installing both.
5. Grep chart tests for the exact values path before trusting a
   `values:` key.
6. Size replicas to node requests with surge headroom — 2 CPU and
   `replicas: 2` plus surge is a lie.
7. Raise the HelmRelease timeout above cold-pull time, and know the
   two failed-release reset moves before you need them.
