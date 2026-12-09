# Node Storage — oci-sea-00

**Device:** `/dev/sda` (100 GB, OCI boot-volume independent block volume)\
**Filesystem:** ext4, label `localpath`\
**Mount:** `/opt/local-path-provisioner` (UUID `2d14fcbf-3b5e-4d24-8d6f-1ce3067de6e7`, fstab `defaults,noatime`)\
**Provisioned:** 2026-12-09; previously the path lived on the root disk (`/dev/sdb1`, 48 GB)

## Purpose

Backing store for `rancher/local-path-provisioner` (default StorageClass
`local-path`), which serves PVCs for cluster add-ons — currently sized
for the agent platform stack (PostgreSQL, snapshot store). Root disk was
deliberately avoided: it holds the OS and office tooling, and 100 GB
headroom keeps PV growth off the system volume.

## Operational notes

- Volume growth is visible via `df -h /opt/local-path-provisioner`.
- Reclaim policy of the StorageClass is `Delete`; PVC deletion removes
  the backing directory on this volume.
- Host-level mount (fstab), not Kubernetes-managed; record any change to
  this file and the fstab entry together.
