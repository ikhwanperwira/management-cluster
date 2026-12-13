# Post-Mortem: ATE Substrate Legacy Artifacts (12–14 Dec 2026)

## Context

On 12–14 December 2026 we ran a deep build-and-recovery cycle on the management cluster:

1. **Built a BYO kagent harness** (`ikhwanperwira/kagent-adk-cot`, image tags cot-1 through cot-7) exposing the model's internal monologue (reasoning summaries) as first-class `genai.Part{Thought: true}` parts, plus a vendor-neutral NTP-derived `Current Time:` injection.
2. **Built a BYO kagent UI** (`kagent-ui` cot-1..cot-2) with a collapsible Thinking block, an Asia/Jakarta timestamp chip on each message bubble, a same-kind fold of streaming thought parts (bubble-spam fix), and BYO-harness file-attachment enablement.
3. **Recovered the entire control plane** after a ~2-hour degradation: the `kube-controller-manager-oci-sea-00` and `kube-scheduler-oci-sea-00` static pods were stuck in CrashLoopBackOff (lease renewal timeouts). The root cause was the **eu-00 etcd follower getting stuck in `etcdserver: no leader`** — host alive, but its etcd state refused to accept the cluster leader. Restart-recovery: `member remove` + wipe data-dir + `member add` (same peer URLs) → synced and healthy.
4. **Iteratively deleted the entire experiment scaffolding** (Agent/AgentTemplate CRs) to return to a clean starting state, only to discover that **12 suspended Actors and 10 ActorTemplates were left hanging in the ATE substrate layer** long after the Kagent CRs were gone — the Kagent API itself showed zero agents/sessions while substrate still held them.

The first three were handled with a combination of patch-series via GitOps (management-cluster repo), upstream builds via GitHub Actions, and helm-release pinning. The fourth issue — the substrate legacy artifacts — needed a separate, phased plan that surfaced a second problem: the local CLI (kubectl-ate) also could not authenticate against the ATE API server.

---

## Two related incidents and their resolutions

### 1) kagent.eu/etcd follower stall → whole-cluster control plane degradation

**Symptoms**
- Flux kustomization reconcile kept failing with `etcdserver: request timed out`.
- `kube-controller-manager` / `kube-scheduler` pods at oci-sea-00 went into CrashLoopBackOff every ~3 minutes (lease renewals → `context deadline exceeded`).
- New Deployment rollouts (e.g. kagent-ui) got "stuck" — no scheduler + no deploy controller.

**Investigation chain**
1. `apiserver healthz 200` → `etcdclient retried unary invoker failed` in apiserver logs.
2. etcd TLS-secured probing (via client certs at `/etc/etcd/pki/*`) showed eu-00 returns `"etcdserver: no leader"` with a 2+ second apply latency.
3. `kube-controller-manager` / `kube-scheduler` were failing only on lease renews — write operations hitting etcd.
4. **Callback:** `ADR-005` had recorded eu-00 as "unavailable since July 2026", which was false: the host is alive; the Node k8s record is stale and must not be read as evidence of host death.

**Resolution**
- Removed eu-00 from the cluster via `etcdctl member remove <member-id>`.
- Wiped its stale etcd data directory (`/var/lib/etcd/member`) and started fresh with the same peer-endpoints.
- Re-added it via `etcdctl member add etcd-eu --peer-urls=https://100.96.0.2:2380`.
- After ~30s of sync, all 3 members (`sea`, `na`, `eu`) reported `healthy`; lease renewals resumed; flux finished reconciling; the pending kagent-ui rollout completed.
- ADR-005 was amended to remove the outdated "unavailable" claim and replace it with a note that a stale k8s Node does not equal a dead host.

**Lesson**
- **Node-object staleness ≠ node death.** Always validate liveness at the infra layer (TCP/TLS reachability) before writing ADR claims.
- **etcd probes must carry client certs** (`ETCDCTL_CACERT/CERT/KEY` from `/etc/etcd/pki/*`). Without them the client sees EOF and might lead the reader to think the service is dead.
- The whole recovery arc should be written in the Journal; any deviation from the GitOps-persistent manifests must be captured there as well (ADR/Journal).

### 2) ATE substrate legacy artifacts (12 suspended Actors + 10 ActorTemplates) — and the auth problem that followed

**Symptoms**
- `kagent agent list` clear (2 old Agent CRs deleted).
- Yet the ATE dashboard showed **10 ActorTemplates** ("golden" snapshots per revision) and **12 suspended Actors** (`session-<uuid>`).
- `kubectl ate get actors -a kagent` rejected with `PermissionDenied` for the default identity (`system:serviceaccount:ate-system:ate-client`).

**Root cause analysis**
- **Auth model:** ATE's authorization is OpenFGA, not Kubernetes RBAC. The kubectl-ate binary does not automatically impersonate the controller SPIFFE identity; it forwards a generic principal (`system:serviceaccount:ate-system:ate-client`) which lacks permission.
- **Default token issuer mismatch:** a kubectl `create token` without `--audience` returns a generic token `issuer: kubernetes/serviceaccount` → also rejected as untrusted.
- **Solution path (ChatGPT-aligned):** create a **temporary, disposable identity**: namespace + serviceaccount + token with `--audience api.ate-system.svc`, and add that identity **temporarily** as a global bootstrap owner in the HelmRelease. Then use it to enumerate and delete.
- **Unexpected discovered detail:** the first provisioning attempt used SPIFFE format (`spiffe://cluster.local/ns/ate-users/sa/cleanup-operator`) which did not match the normalized principal received during JWT-claims. The working form was the plain service-account form (`system:serviceaccount:ate-users:cleanup-operator`). The normalized principal displayed as `user:system%3Aserviceaccount%3Aate-users%3Acleanup-operator` in the error message, which pointed at the correct form.

**Resolution — follow the ChatGPT plan strictly**
1. Add `system:serviceaccount:ate-users:cleanup-operator` as a temporary second bootstrap owner in `namespace/ate-system/helmrelease-substrate.yaml`, commit+push to `main`, wait for Flux to apply.
2. Create namespace `ate-users`, SA `cleanup-operator`, and a token:
   `kubectl create token cleanup-operator -n ate-users --audience api.ate-system.svc --duration 1h > cleanup-operator.token`
3. Verify listing works (`kubectl ate --token-file ... get actors -a kagent`).
4. **Inventory first, not blind deletion:** fetch both `actors` and `actorTemplates`, mapActor ↔ template associations, and skip anything that belongs to the active `cot-agent`. Exclusive single-instance of `cot-agent-5ff103c8374a` (active) and `foo-594a9502d6fb` (legacy from 9 Dec; no actors attached) — the remaining 10 actors all pointed at *orphan* templates (from the deleted `test-agent`/`wewen-cot` revisions).
5. **Delete **11 actors** (kubectl-ate delete actor \<name\> -a kagent), then **delete the 9 remaining orphan templates** — including `foo-*` — keeping only the active `cot-agent` template.
6. **Revoke** the temporary bootstrap owner, commit again, wait for Flux reconciliation.
7. Delete the temporary SA/namespace and remove the local tokenfile.

**Final state**
- `kubectl ate get actors -a kagent` → **0**
- `kubectl ate get actor-templates -a kagent` → **0**
- kagent `agent list` → **1** (`cot-agent`, Ready=True
- Bootstrap owners list back to single principal (`spiffe://cluster.local/ns/kagent/sa/kagent-controller`).
- All tables (`kagent.agent.revision`, runtime_revision reach their live count as expected without intervention)

**Lessons**
1. **Never ignore principals' exact text forms** — OpenFGA string matches are byte-exact after normalization; charging YourAccount. Distinct namespaces in changes.
2. **Becoming global bootstrap owner is a real privilege** — limit it to a temporary nonce and always revoke in a dedicated cleanup commit.
3. **Replication-level cleanup is not covered by the possible CR deletion.** kagent GC does not touch Substrate-suspended actors or golden templates implicitly by deleting an Agent CR; shutdown must flow through the ATE API.
4. **Inventory-driven deleting beats blind `session-*` pattern matching.** Five minutes of mapping actors↔template associations protected the active agent from over-zealous pruning.
5. **Convention:** this task also proved the valuable habit of consulting an external reviewer (ChatGPT) for the safe sequencing — the underlying patterns are stable (Kubernetes identity + OpenFGA permissions), but the dangerous order is subtle (session → refs → templates → revoke). Store those action plans in `docs/Journals/` for bluesprints.
