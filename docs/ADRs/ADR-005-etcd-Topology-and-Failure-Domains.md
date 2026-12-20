# ADR-005 --- etcd Topology and Failure Domains

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

## Context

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

## Decision

- The etcd topology is the three voting members above; provider and
  region diversity is preserved intentionally.
- The WAN timing parameters are part of the cluster contract and must
  not be changed on a single member only.
- Kubernetes Node objects are not evidence of etcd membership; the
  authoritative membership state is the etcd member list.

## Consequences

- The cluster tolerates the loss of any single voter; losing two voters
  loses quorum.
- Under a network partition, only the partition holding at least two
  mutually reachable voters retains quorum.
- vpsfree-eu-00's thin resource margins require monitoring; if the
  member degrades, it is upgraded or replaced, not given more load.
