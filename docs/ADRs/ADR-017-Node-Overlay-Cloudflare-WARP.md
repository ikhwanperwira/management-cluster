# ADR-017 --- Node Overlay: Cloudflare WARP

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-12-09

## Context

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

## Decision

Cloudflare WARP (Team) is the node overlay and the administrative
access path for the management cluster. Node addresses above are the
canonical addresses for node-level services and debugging.

## Consequences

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
