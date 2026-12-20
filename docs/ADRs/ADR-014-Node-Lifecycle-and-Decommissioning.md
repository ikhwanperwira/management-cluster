# ADR-014 --- Node Lifecycle and Decommissioning

**Status:** Accepted (updated 2026-12-21)\
**Date:** 2026-08-26

## Context

Node lifecycle state is distinct from the existence of a Kubernetes
Node object.

## Decision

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

## Consequences

-   Cluster inventory must not equate 'Node object exists' with 'node
    > is operational.'

-   Address bookkeeping (WARP IP, PodCIDR) must follow the lifecycle
    > state of the node, not the other way around.
