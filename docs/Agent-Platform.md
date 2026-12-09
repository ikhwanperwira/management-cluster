# Agent Platform (kagent + Agent Substrate)

GitOps-managed agent platform on the management cluster. All resources
are reconciled by Flux from this repository (ADR-016). Everything is
pinned to `oci-sea-00` (nodeSelector + `control-plane:NoSchedule`
toleration) per the scheduling contract (ADR-003/ADR-004); revisit when
`onprem-sea-00` returns to service.

## Layout

- `namespace/kagent` — kagent namespace (label `ate.dev/api-access=true`),
  OCI HelmRepository (ghcr.io/kagent-dev), HelmReleases
  `kagent-crds` (1.0.1) and `kagent` (1.0.1), plus the internal
  PostgreSQL (Deployment + PVC on `local-path`).
- `namespace/ate-system` — HelmReleases `substrate-crds` (1.0.0) and
  `substrate` (1.0.0, control plane + RustFS snapshot store + the
  `atelet` node-agent DaemonSet). There is deliberately no separate
  `substrate-atelet` HelmRelease: the umbrella `substrate` chart already
  renders the same DaemonSet (with RustFS env wired), and two releases
  owning one object clobbered each other's spec.
- `namespace/podcertificate-controller-system` — HelmRelease
  `substrate-podcert` (1.0.0).

## Bootstrap (imperative, one-time — NOT in git)

1. **Passwords + connection-string Secrets.** Generate random passwords
   and create the secrets (values never enter this repo):

   ```bash
   NS=kagent
   SVC=agent-platform-postgres.$NS.svc.cluster.local
   AP=$(openssl rand -base64 24 | tr -dc 'a-zA-Z0-9' | head -c 24)
   KO=$(openssl rand -base64 24 | tr -dc 'a-zA-Z0-9' | head -c 24)
   KR=$(openssl rand -base64 24 | tr -dc 'a-zA-Z0-9' | head -c 24)
   SO=$(openssl rand -base64 24 | tr -dc 'a-zA-Z0-9' | head -c 24)
   SR=$(openssl rand -base64 24 | tr -dc 'a-zA-Z0-9' | head -c 24)
   kubectl create secret generic agent-platform-postgres -n $NS \
     --from-literal=adminPassword=$AP --from-literal=kagentOwnerPassword=$KO \
     --from-literal=kagentReadwritePassword=$KR --from-literal=substrateOwnerPassword=$SO \
     --from-literal=substrateReadwritePassword=$SR
   kubectl create secret generic kagent-postgres-owner -n $NS \
     --from-literal=ownerConnectionString="postgres://kagent_owner:$KO@$SVC:5432/kagent?sslmode=disable"
   kubectl create secret generic kagent-postgres-readwrite -n $NS \
     --from-literal=readWriteConnectionString="postgres://kagent_readwrite:$KR@$SVC:5432/kagent?sslmode=disable"
   kubectl -n ate-system create secret generic substrate-postgres-owner \
     --from-literal=ownerConnectionString="postgres://substrate_owner:$SO@$SVC:5432/substrate?sslmode=disable"
   kubectl -n ate-system create secret generic substrate-postgres-readwrite \
     --from-literal=readWriteConnectionString="postgres://substrate_readwrite:$SR@$SVC:5432/substrate?sslmode=disable"
   ```

   Keep a copy of the five passwords in the office secret store.

2. **kubectl-ate plugin** (linux-arm64) per the Substrate release page.

3. **PostgreSQL grants for the runtime role.** Substrate migrates as
   `substrate_owner`, but `ate-api-server` runs its queries (including the
   embedded OpenFGA datastore) as `substrate_readwrite`; a fresh database
   grants it nothing, which surfaces as opaque OpenFGA `Code(4000)` errors.
   After the first migration run:

   ```sql
   GRANT USAGE ON SCHEMA substrate TO substrate_readwrite;
   GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA substrate TO substrate_readwrite;
   GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA substrate TO substrate_readwrite;
   GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA substrate TO substrate_readwrite;
   ALTER DEFAULT PRIVILEGES FOR ROLE substrate_owner IN SCHEMA substrate
     GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO substrate_readwrite;
   ALTER DEFAULT PRIVILEGES FOR ROLE substrate_owner IN SCHEMA substrate
     GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO substrate_readwrite;
   ALTER DEFAULT PRIVILEGES FOR ROLE substrate_owner IN SCHEMA substrate
     GRANT EXECUTE ON FUNCTIONS TO substrate_readwrite;
   ```

4. **CA/JWT pools + `ate-api-authentication` ConfigMap** — follow the
   Substrate Helm-install guide (`ate.dev` docs): create the CA pools
   (`kubectl ate admin make-ca-pool ...` for service-dns / postgres /
   pod-identity / actor-id / egress-mitm) and the authentication
   ConfigMap for the in-cluster issuer. These hold private keys and
   therefore can never be committed to this repo.

5. **Model configuration** — the default ModelConfig is set in-repo to
   `kimi-k3` on the Tencent TokenHub OpenAI-compatible endpoint
   (`providers.openAI.*` in the kagent HelmRelease). The key itself
   never enters Git: create the `kagent-openai` Secret out-of-band
   (`OPENAI_API_KEY`), matching the office opencode provider config.

## Bring-up notes

- **Privileged ports on `oci-sea-00`.** cri-o 1.35 does not honor
  `NET_BIND_SERVICE` for non-root containers, which breaks Substrate's
  native `:443` listeners (ate-api-server, worker atunnel). Fix is a
  host drop-in `/etc/crio/crio.conf.d/20-unprivileged-ports.conf`:

  ```ini
  [crio.runtime]
  default_sysctls = ["net.ipv4.ip_unprivileged_port_start=0"]
  ```

  then `systemctl restart crio` (containers persist via conmon; the
  sysctl applies to newly created pod network namespaces). Verified
  2026-12-09: a non-root, zero-capability pod binds `:443`. This file
  is host config and deliberately lives outside this repo; record it
  in the node build runbook when one exists.

## Verification

```bash
kubectl -n ate-system get pods
kubectl -n kagent get pods
kubectl -n kagent port-forward svc/kagent-ui 8082:8080   # UI
kubectl -n kagent port-forward svc/kagent-controller 8083:8083
```

Rollback: revert the platform PR and delete namespaces `kagent`,
`ate-system`, `podcertificate-controller-system` plus the bootstrap
secrets.

## Capacity note

Baseline requests ≈ 1.5–2 CPU / ~3.5 GiB on `oci-sea-00` (2 CPU /
11.5 GiB allocatable). The single worker pool runs 1 replica
(1 CPU / 1 GiB request per active sandbox is the chart default for
agents; suspended actors cost ~0). `ate-api-server` is pinned to 1
replica via the HelmRelease postRenderer because the chart default of 2
would exceed node allocatable CPU; revisit on bigger nodes. If the node
saturates, scale `substrateWorkerPool.replicas` down or trim component
requests in this repo.
