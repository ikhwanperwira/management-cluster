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

-   Amendment 2026-12-14 (WAN raft tuning): because all etcd peering
    > rides the Cloudflare WARP overlay (ADR-017) with cross-continent
    > RTTs of ~250--300 ms and occasional packet loss, LAN-default raft
    > timings (heartbeat 100 ms / election timeout 1000 ms) are invalid
    > for this cluster. The required per-member configuration is
    > `heartbeat-interval: 750`, `election-timeout: 7500`,
    > `pre-vote: true`. oci-sea-00 and gcp-na-00 already carried it via
    > `/etc/etcd/etcd.yaml`; euserv-eu-00 was found on untuned CLI
    > defaults (cause of chronic follower pre-vote churn and cluster-wide
    > "unhealthy" verdicts) and was brought into compliance on
    > 2026-12-14 via its systemd unit flags. Any new or re-imaged etcd
    > member MUST be provisioned with these settings; verify with
    > `ps` flag inspection or config-file grep, not by assuming defaults.

-   Any future analysis of etcd quorum or failure tolerance must
    > distinguish active etcd membership from Kubernetes Node objects.
