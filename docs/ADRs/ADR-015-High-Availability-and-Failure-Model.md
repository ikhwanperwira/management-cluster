# ADR-015 --- High Availability and Failure Model

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

## Context

The cluster's redundancy properties differ per component:

**etcd:** three voting members across three providers/regions
(see ADR-005). Quorum = 2 of 3; tolerates the loss of any one voter.

**Kubernetes control plane:** two control-plane nodes (oci-sea-00,
gcp-na-00), of which one is cordoned/unavailable for scheduling.

**Worker capacity:** one worker node (onprem-sea-00), currently
cordoned.

## Decision

The cluster's HA model is defined per component:

- etcd quorum follows the three-voter topology in ADR-005; failure
  domains are provider/region boundaries.

- Control-plane redundancy and workload-capacity redundancy are not
  equivalent properties and must be tracked separately.

- Infrastructure location is treated as a meaningful failure domain.

## Consequences

- The cluster must not be described simply as 'HA' without specifying
  the component being discussed.

- Control-plane redundancy does not imply redundant application-worker
  capacity.

- A network partition retains etcd quorum only on the side holding at
  least two mutually reachable voters.
