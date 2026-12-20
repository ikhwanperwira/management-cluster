# Kubernetes Cluster Architecture Decision Records (ADRs)

This document contains the complete set of Architecture Decision Records
(ADR-001 through ADR-017) grounded in the Kubernetes cluster inventory.

### ADR-001 --- Kubernetes Cluster Topology

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

### Context

The Kubernetes cluster is distributed across multiple infrastructure
locations and providers.

**Current topology:**

| Node          | Location      | Arch  | Role                 | State                        |
|---------------|---------------|-------|----------------------|------------------------------|
| oci-sea-00    | OCI / SEA     | arm64 | control-plane + etcd | Ready, schedulable           |
| gcp-na-00     | GCP / NA      | amd64 | control-plane + etcd | Ready; low-resource taint (see ADR-010) |
| onprem-sea-00 | On-prem / SEA | arm64 | worker               | NotReady, SchedulingDisabled |

The cluster therefore combines cloud and on-prem infrastructure and
multiple CPU architectures.

The etcd cluster additionally has a third voting member, vpsfree-eu-00
(VPSFree / EU), which has no Kubernetes Node object — it serves as
external etcd only (see ADR-005).

### Decision

The Kubernetes cluster is operated as a distributed, multi-location
Kubernetes cluster with the node inventory and role assignments above
as the authoritative description of the current topology.

### Consequences

- Cluster architecture spans infrastructure providers and locations.
- Control-plane and workload placement cannot be assumed to be
  homogeneous.
- CPU architecture must be considered when scheduling workloads.
- Effective compute capacity is currently a single schedulable node
  (oci-sea-00); cordoned nodes provide etcd/control-plane redundancy
  roles but not workload capacity.

### ADR-002 --- Control-Plane Placement

**Status:** Accepted\
**Date:** 2026-08-26

### Context

gcp-na-00 and oci-sea-00 both operate Kubernetes control-plane
components and etcd.

Both nodes have:

-   node-role.kubernetes.io/control-plane=

-   node-role.kubernetes.io/etcd=

and both have:

-   node-role.kubernetes.io/control-plane:NoSchedule

The cluster therefore explicitly prevents ordinary workloads from being
scheduled onto control-plane nodes unless those workloads tolerate the
control-plane taint.

Several cluster-critical components currently tolerate this taint.

### Decision

Control-plane nodes are treated as dedicated control-plane
infrastructure by default.

The following nodes are control-plane nodes:

-   **gcp-na-00**

-   **oci-sea-00**

The standard control-plane taint remains the mechanism used to prevent
ordinary workloads from being scheduled there.

Cluster-system workloads may explicitly tolerate the control-plane taint
when their placement requires or permits execution on control-plane
nodes.

### Consequences

-   Ordinary application workloads do not automatically consume
    > control-plane capacity.

-   System workloads can intentionally run on control-plane nodes.

-   Scheduling behavior must be evaluated using both node taints and pod
    > tolerations.

-   A pod running on a control-plane node is not, by itself, evidence of
    > incorrect scheduling.

### ADR-003 --- Worker Placement and Workload Scheduling

**Status:** Accepted\
**Date:** 2026-08-26

### Context

onprem-sea-00 is the only active node designated exclusively as a
worker.

It has:

-   node-role.kubernetes.io/worker=

-   and no taints.

The active cluster currently has relatively few workload pods, while the
control-plane nodes host the Kubernetes control-plane and selected
system workloads.

### Decision

onprem-sea-00 is the cluster\'s dedicated general-purpose worker node.

Application workloads should be considered worker workloads by default.

Control-plane nodes are not considered general-purpose application
capacity unless a workload explicitly tolerates the relevant
control-plane taint.

### Consequences

-   Worker capacity is concentrated on onprem-sea-00.

-   Workload availability is inherently constrained by the number of
    > active worker nodes.

-   Pod placement must account for the fact that the worker and
    > control-plane pools are distinct.

### ADR-004 --- Node Taints, Labels and Scheduling Policy

**Status:** Accepted\
**Date:** 2026-08-26

### Context

The cluster uses node labels and taints to express scheduling intent.

**Current relevant configuration:**

-   **oci-sea-00:** node-role.kubernetes.io/control-plane:NoSchedule —
    > kubeadm default, present automatically on every control-plane
    > node; not an office-decided policy.

-   **gcp-na-00:** node-role.kubernetes.io/control-plane:NoSchedule
    > (kubeadm default), low-resource=true:NoSchedule

-   **onprem-sea-00:** no taints, node-role.kubernetes.io/worker=

Office workloads (e.g. WAHA) run on oci-sea-00 because their manifests
carry an explicit toleration for the control-plane taint.

### Decision

Node taints and labels are part of the cluster\'s scheduling contract.

Specifically:

-   node-role.kubernetes.io/control-plane:NoSchedule identifies
    > control-plane capacity as non-general-purpose capacity.

-   low-resource=true:NoSchedule identifies gcp-na-00 as unsuitable for
    > workloads that do not explicitly tolerate its resource constraint.

-   node-role.kubernetes.io/worker identifies onprem-sea-00 as worker
    > capacity.

-   Node readiness and lifecycle taints identify nodes that are
    > unavailable for normal scheduling.

Pod scheduling decisions must therefore be evaluated against the
complete combination of:

-   node labels,

-   node taints,

-   pod tolerations,

-   node selectors,

-   affinity/anti-affinity,

-   resource requests.

### Consequences

-   A pod\'s current node placement cannot be explained by node labels
    > alone. Its scheduling constraints must be inspected together with
    > node taints and available resources.

### ADR-005 --- etcd Topology and Failure Domains

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

### Context

The Kubernetes control plane is backed by an external etcd cluster
(cluster ID `99eb2c4e99d500e6`, all members v3.6.11) spanning three
providers and three regions over the Cloudflare WARP overlay (ADR-017).

Current voting members:

| Member           | Provider / Region     | Arch  | Peer URL                     |
|------------------|-----------------------|-------|------------------------------|
| etcd-sea         | OCI / SEA             | arm64 | https://100.96.0.34:2380     |
| etcd-na          | GCP / NA              | amd64 | https://100.96.0.28:2380     |
| vpsfree-eu-00    | VPSFree / EU (LXC)    | amd64 | https://100.96.0.17:2380     |

Quorum = 2 of 3 voters.

WAN timing, uniform on all members: heartbeat interval 750 ms, election
timeout 7500 ms, pre-vote enabled.

Known member constraint: vpsfree-eu-00 runs with a ~192 MiB memory
cgroup, an effective ~0.4 vCPU quota, and a ~2.9 GB root filesystem.
It is a functional voter with thin margins; its resource headroom is an
operational watch item.

### Decision

- The etcd topology is the three voting members above; provider and
  region diversity is preserved intentionally.
- The WAN timing parameters are part of the cluster contract and must
  not be changed on a single member only.
- Kubernetes Node objects are not evidence of etcd membership; the
  authoritative membership state is the etcd member list.

### Consequences

- The cluster tolerates the loss of any single voter; losing two voters
  loses quorum.
- Under a network partition, only the partition holding at least two
  mutually reachable voters retains quorum.
- vpsfree-eu-00's thin resource margins require monitoring; if the
  member degrades, it is upgraded or replaced, not given more load.

### ADR-006 --- Cluster Networking with Flannel

**Status:** Accepted\
**Date:** 2026-08-26

### Context

All active Kubernetes nodes run Flannel:

ghcr.io/flannel-io/flannel:v0.28.4

Each node has a dedicated PodCIDR:

-   **gcp-na-00:** 198.18.3.0/24

-   **oci-sea-00:** 198.18.4.0/24

-   **onprem-sea-00:** 198.18.1.0/24

The nodes report:

-   NetworkUnavailable: False

-   Reason: FlannelIsUp

### Decision

Flannel is the cluster\'s Kubernetes pod networking implementation.

The cluster uses per-node PodCIDR allocation with Flannel as the
networking layer.

### Consequences

-   Pod networking depends on Flannel being operational on each active
    > node.

-   Pod IPs are allocated from node-associated PodCIDRs.

-   Node networking and Pod networking are distinct from the nodes\'
    > 100.96.0.x internal addresses.

### ADR-007 --- Pod CIDR Allocation

**Status:** Accepted\
**Date:** 2026-08-26

### Context

The cluster currently assigns individual /24 PodCIDRs to nodes.

**Observed allocation:**

  -----------------------------------------------------------------------
  **Node**                            **PodCIDR**
  ----------------------------------- -----------------------------------
  onprem-sea-00                       198.18.1.0/24

  gcp-na-00                           198.18.3.0/24

  oci-sea-00                          198.18.4.0/24
  -----------------------------------------------------------------------

### Decision

The cluster uses node-specific /24 PodCIDRs within the 198.18.0.0/16 pod
network.

The existing PodCIDR assignments are part of the cluster\'s current
networking state.

### Consequences

-   Each node has an identifiable PodCIDR.

-   PodCIDRs of removed nodes return to the unassigned pool.

-   Pod IP addressing must not be confused with node InternalIP
    > addressing.

### ADR-008 --- FluxCD Controller Placement

**Status:** Accepted\
**Date:** 2026-08-26

### Context

Flux controllers currently run on oci-sea-00:

-   helm-controller

-   kustomize-controller

-   source-controller

Their common scheduling configuration is:

nodeSelector:

kubernetes.io/os: linux

tolerations:

\- key: node-role.kubernetes.io/control-plane

operator: Exists

effect: NoSchedule

There is no explicit nodeName, node affinity, or hostname selector in
their Deployment specifications.

### Decision

Flux controllers are permitted to run on Linux control-plane nodes by
virtue of tolerating the control-plane taint.

Their current placement on oci-sea-00 is therefore considered a valid
result of Kubernetes scheduling rather than an explicit hostname pinning
decision.

The Flux controllers are not considered statically bound to oci-sea-00.

### Consequences

-   Flux controller placement may change if scheduling conditions
    > change.

-   The Deployment configuration expresses eligibility rather than a
    > fixed node assignment.

-   Current pod placement should not be interpreted as hostname
    > affinity.

### ADR-009 --- System Workload Placement

**Status:** Accepted\
**Date:** 2026-08-26

### Context

Cluster-system workloads have different placement characteristics.

**Examples:**

-   kube-proxy runs on each active node through a DaemonSet.

-   Flannel runs on each active node through a DaemonSet.

-   CoreDNS currently runs on oci-sea-00.

-   Flux controllers tolerate control-plane taints.

-   CoreDNS additionally has preferred pod anti-affinity for other
    > kube-dns pods.

### Decision

System workloads are categorized according to their scheduling model:

**Node-local system services:**

DaemonSets such as kube-proxy and Flannel are expected to run on
applicable nodes.

**Cluster-level controllers:**

Components such as CoreDNS and Flux controllers are scheduled according
to their workload-specific selectors, tolerations, affinity and resource
requirements.

No assumption is made that every system component must run on every
node.

### Consequences

-   System workload placement is determined by the workload\'s
    > Kubernetes scheduling specification rather than by a blanket
    > \'system pods run on control-plane\' or \'system pods run on
    > workers\' rule.

### ADR-010 --- Resource-Constrained Node Policy

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

### Context

gcp-na-00 has significantly less allocatable memory than the other
active nodes:

-   **gcp-na-00:** \~873 MiB

-   **oci-sea-00:** \~11.55 GiB

-   **onprem-sea-00:** \~1.78 GiB

It also carries:

-   low-resource=true:NoSchedule

The node currently hosts only its control-plane/system components.

### Decision

gcp-na-00 is treated as a resource-constrained control-plane node.

The low-resource=true:NoSchedule taint is part of its scheduling policy.

**Special case — intentional swap:** gcp-na-00 keeps an enabled ~2 GiB
swapfile on purpose. Its kubelet therefore runs with
`failSwapOn: false` in `/var/lib/kubelet/config.yaml`. The swap must
not be disabled on this node; any kubelet flag change that re-enables
`failSwapOn` will knock the node out (kubelet exits on startup).

### Consequences

-   Workloads must explicitly tolerate the low-resource taint to be
    > eligible for this node.

-   The node\'s control-plane role should not be interpreted as implying
    > general workload capacity.

-   Resource capacity must be considered independently from CPU
    > architecture or node role.

### ADR-011 --- Multi-Architecture Cluster

**Status:** Accepted\
**Date:** 2026-08-26

### Context

The active cluster contains two CPU architectures:

amd64

└── gcp-na-00

arm64

├── oci-sea-00

└── onprem-sea-00

The Kubernetes version and container runtime are broadly aligned, but
architecture differs.

### Decision

The cluster is explicitly treated as a multi-architecture Kubernetes
cluster.

Workloads must be deployable on the architecture of nodes to which they
may be scheduled.

Where a workload is architecture-specific, its scheduling policy must
explicitly constrain it to compatible nodes.

### Consequences

-   Container image multi-architecture support is relevant to workload
    > portability.

-   Node architecture must be considered when interpreting scheduling
    > behavior.

-   A generic kubernetes.io/os=linux selector does not constrain CPU
    > architecture.

### ADR-012 --- Kubernetes Version Policy

**Status:** Accepted\
**Date:** 2026-08-26\
**Last reviewed:** 2026-12-09 (version facts refreshed; policy unchanged)

### Context

Kubernetes versions are tracked per node. Control-plane nodes are kept
on the same Kubernetes version, while the worker may run a different
(later patch) release.

### Decision

The cluster records Kubernetes version at node level and treats
control-plane version consistency as a distinct architectural concern
from worker versioning.

Versions as of 2026-12-09:

-   **gcp-na-00 (control plane):** v1.37.3
-   **oci-sea-00 (control plane):** v1.37.3
-   **onprem-sea-00 (worker):** v1.35.6

Control plane was upgraded 2026-12-08 (v1.35.1 -> v1.36.7 -> v1.37.3,
staged by kubeadm minor-version policy) to satisfy the Kubernetes >= 1.37
requirement of the agent-platform runtime (PodCertificateRequest and
ClusterTrustBundle GA). Kubelet/kubectl binaries remain at v1.35.1 on
control-plane nodes (supported skew N-2); a follow-up maintenance window
should align them with the control plane.

### Consequences

-   Version differences between nodes must be considered when evaluating
    > cluster behavior, upgrades, and compatibility.

### ADR-013 --- Container Runtime

**Status:** Accepted\
**Date:** 2026-08-26

### Context

The active nodes use CRI-O:

-   **gcp-na-00:** cri-o://1.35.1

-   **oci-sea-00:** cri-o://1.35.1

-   **onprem-sea-00:** cri-o://1.35.5

### Decision

CRI-O is the container runtime used by the active Kubernetes nodes.

Runtime version is tracked independently per node.

### Consequences

-   Container runtime behavior is based on CRI-O.

-   Runtime version differences between control-plane and worker nodes
    > are part of platform inventory.

-   Runtime version should be included in future compatibility analysis.

### ADR-014 --- Node Lifecycle and Decommissioning

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

### Context

Node lifecycle state is distinct from the existence of a Kubernetes
Node object.

### Decision

A node can be:

-   active and schedulable,

-   active but unschedulable (cordoned),

-   unreachable/unavailable,

-   decommissioned (removed from the inventory).

Decommissioning a node means, in order: removal from etcd membership
(if applicable), deletion of the Kubernetes Node object, and release of
its reserved addresses (overlay IP, PodCIDR).

Reference application: euserv-eu-00 is decommissioned (removed from
etcd membership and from the Kubernetes inventory); its former etcd
role is served by vpsfree-eu-00 (see ADR-005).

### Consequences

-   Cluster inventory must not equate 'Node object exists' with 'node
    > is operational.'

-   Address bookkeeping (WARP IP, PodCIDR) must follow the lifecycle
    > state of the node, not the other way around.

### ADR-015 --- High Availability and Failure Model

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

### Context

The cluster's redundancy properties differ per component:

**etcd:** three voting members across three providers/regions
(see ADR-005). Quorum = 2 of 3; tolerates the loss of any one voter.

**Kubernetes control plane:** two control-plane nodes (oci-sea-00,
gcp-na-00), of which one is cordoned/unavailable for scheduling.

**Worker capacity:** one worker node (onprem-sea-00), currently
cordoned.

### Decision

The cluster's HA model is defined per component:

- etcd quorum follows the three-voter topology in ADR-005; failure
  domains are provider/region boundaries.

- Control-plane redundancy and workload-capacity redundancy are not
  equivalent properties and must be tracked separately.

- Infrastructure location is treated as a meaningful failure domain.

### Consequences

- The cluster must not be described simply as 'HA' without specifying
  the component being discussed.

- Control-plane redundancy does not imply redundant application-worker
  capacity.

- A network partition retains etcd quorum only on the side holding at
  least two mutually reachable voters.

### ADR-016 --- GitOps Ownership Model

**Status:** Accepted\
**Date:** 2026-08-26

### Context

FluxCD is installed in flux-system with:

-   source-controller

-   kustomize-controller

-   helm-controller

The Deployments contain Flux ownership labels and Kustomize Toolkit
metadata:

kustomize.toolkit.fluxcd.io/name=flux-system

kustomize.toolkit.fluxcd.io/namespace=flux-system

### Decision

FluxCD is treated as the cluster\'s GitOps control mechanism for
resources under its management.

The Flux controllers are themselves part of the cluster\'s system
infrastructure and are scheduled according to their Kubernetes
Deployment policies.

### Consequences

-   GitOps-managed resources should be understood as declaratively
    > owned.

-   Manual changes to GitOps-managed resources may be reconciled by
    > Flux.

-   Flux controller placement is a scheduling concern separate from
    > GitOps ownership.

### ADR-017 --- Node Overlay: Cloudflare WARP

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-12-09

### Context

The four nodes of the management cluster live on four different
providers (OCI, GCP, VPSFree, on-prem Armbian) with no shared
private LAN. Inter-node traffic — kubelet/apiserver/etcd peering, and
administrative access from laptops — rides the **Cloudflare WARP**
overlay. Each node runs `warp-cli` (Team account) and exposes a
`CloudflareWARP` point-to-point interface (MTU 1280) whose address is
the node's Kubernetes `InternalIP`:

| Node            | WARP / Internal-IP | Role                 |
|-----------------|--------------------|----------------------|
| oci-sea-00      | 100.96.0.34        | control-plane (arm64)|
| gcp-na-00       | 100.96.0.28        | control-plane (cordoned)|
| vpsfree-eu-00   | 100.96.0.17        | external etcd voter (LXC)|
| onprem-sea-00   | 100.96.0.31        | worker (cordoned)    |

Administrator devices join the same WARP Team, which is how node
services are reached directly, e.g. the kagent UI port-forward at
`http://100.96.0.34:8780` and the reports server at
`https://100.96.0.34:8790/`.

This is **not** Tailscale; the interface and daemon are Cloudflare
WARP, account ID `c3073f69cd600edc3b7db4aa989c0dd7`.

### Decision

Cloudflare WARP (Team) is the node overlay and the administrative
access path for the management cluster. Node addresses above are the
canonical addresses for node-level services and debugging.

### Consequences

- Node-to-node latency and availability depend on the WARP fabric
  (external to all four providers). Cross-geo etcd raft traffic
  (EU voter) is sensitive to this — see ADR-015 failure model.
- MTU 1280 on the overlay: large payloads over node addresses may need
  TCP MSS clamping or smaller packet expectations.
- Access control to node services is WARP Team membership plus
  host-level firewalls; services bound to `0.0.0.0` on a node are
  reachable by every device on the Team unless firewalled.
- If WARP is replaced, every node's `InternalIP` and all documentation
  referencing the 100.96.0.0/16 addresses must be updated together.

## ADR Dependency Map

The resulting architecture can now be read in this order:

ADR-001 Cluster Topology

│

├── ADR-002 Control Plane Placement

│ └── ADR-004 Scheduling Policy

│

├── ADR-005 etcd Topology

│ └── ADR-015 HA / Failure Model

│ └── ADR-017 Node Overlay (WARP)

│

├── ADR-003 Worker Placement

│

├── ADR-010 Resource Policy

│

└── ADR-011 Multi-Architecture

ADR-006 Networking

└── ADR-007 Pod CIDRs

ADR-009 System Workloads

└── ADR-008 Flux Placement

ADR-012 Kubernetes Versions

ADR-013 Container Runtime

ADR-014 Node Lifecycle

ADR-016 GitOps Ownership

One important property of this set: none of these ADRs claim that
something needs to be fixed merely because the inventory revealed it.
They capture the architecture and the decisions implied by the current
state.
