# ADR-005 --- etcd Topology and Failure Domains

**Status:** Accepted\
**Date:** 2026-08-26

## Context

The cluster inventory identifies:

-   **gcp-na-00:** control-plane + etcd

-   **oci-sea-00:** control-plane + etcd

-   **euserv-eu-00:** external-etcd-only, NotReady

euserv-eu-00 carries a **Ready: Unknown / unschedulable** Kubernetes
Node object because its kubelet does not post status. That Node record
does not reflect the host's health: on 2026-12-13 (supervised recovery)
its SSH and etcd endpoints (`100.96.0.2:2379`, `2380`) were reachable,
and its etcd member was running and nearly caught up with the quorum
leader. The cluster must therefore not equate "Node ready: unknown /
unavailable" with "host dead".

The inventory therefore distinguishes an active control-plane/etcd
population from a host whose Kubernetes Node object is stale.

## Decision

The active Kubernetes control-plane/etcd topology is recorded as:

-   **gcp-na-00**

-   **oci-sea-00**

euserv-eu-00 is recorded as an unavailable external-etcd-only node, not
as an active Kubernetes compute node.

The existence of the Kubernetes Node object for euserv-eu-00 is not
treated as evidence that the node is operational.

## Consequences

-   The active control-plane/etcd topology is explicitly documented.

-   euserv-eu-00 remains relevant to historical cluster state and
    > lifecycle discussions.
-   Amendment 2026-12-13: the "unavailable since July 2026" claim was
    > retired as factually wrong; host liveness is verified against
    > network/service probes, not the k8s Node record.

-   Any future analysis of etcd quorum or failure tolerance must
    > distinguish active etcd membership from Kubernetes Node objects.
