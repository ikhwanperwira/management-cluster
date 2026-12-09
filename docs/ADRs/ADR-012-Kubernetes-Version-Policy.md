# ADR-012 --- Kubernetes Version Policy

**Status:** Accepted\
**Date:** 2026-08-26\
**Last reviewed:** 2026-12-09 (version facts refreshed; policy unchanged)

## Context

Kubernetes versions are tracked per node. Control-plane nodes are kept
on the same Kubernetes version, while the worker may run a different
(later patch) release.

## Decision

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

## Consequences

-   Version differences between nodes must be considered when evaluating
    > cluster behavior, upgrades, and compatibility.
