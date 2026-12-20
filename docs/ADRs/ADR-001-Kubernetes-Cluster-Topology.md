# ADR-001 --- Kubernetes Cluster Topology

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

## Context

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

## Decision

The Kubernetes cluster is operated as a distributed, multi-location
Kubernetes cluster with the node inventory and role assignments above
as the authoritative description of the current topology.

## Consequences

- Cluster architecture spans infrastructure providers and locations.
- Control-plane and workload placement cannot be assumed to be
  homogeneous.
- CPU architecture must be considered when scheduling workloads.
- Effective compute capacity is currently a single schedulable node
  (oci-sea-00); cordoned nodes provide etcd/control-plane redundancy
  roles but not workload capacity.
