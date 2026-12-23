# Cluster Customizations Inventory (DRAFT — menunggu palu, bagian dari ADR-018)

Tanggal: 2026-12-21. Semua yang non-standar dari kubeadm default — wajib direplikasi saat rebuild; kalau terlupa, gejalanya persis insiden yang sudah pernah terjadi.

## 1. Substrate & mesh (Cloudflare Mesh sebagai L3)
- Semua node pakai identitas overlay `100.96.0.0/10`; enrollment via **Cloudflare Mesh API** (connector token JIT — ADR-018 §9), menggantikan seeding file MDM. Tidak ada konektivitas cluster tanpa mesh.
- Identitas = konsep abstrak (ADR-018 §8): DNS flat `<id>.identity.platform.mip.my.id`; SSOT = `registry/identities.yaml`.
- gcp: nftables `input policy drop` + `iif CloudflareWARP accept` (WARP = satu-satunya pintu).
- `control-plane.warp` = nama palsu legacy untuk controlPlaneEndpoint (tanpa LB): `/etc/hosts` node — sea `127.0.0.1`, gcp `100.96.0.34`; + `hostAliases` di DS flannel (pod tidak membaca /etc/hosts node — insiden 21 Des). Penerus: `control-plane.identity.platform.mip.my.id`.

## 2. Jaringan pod (flannel — paling banyak kustomisasi)
- flannel v0.28.4 VXLAN **di atas iface CloudflareWARP** (bukan NIC fisik).
- podSubnet `198.18.0.0/16`, serviceSubnet `198.19.0.0/16` (RFC2544 range — anti-bentrok dengan vendor cloud mana pun).
- **MTU**: ConfigMap menyatakan 1230 tapi daemon flannel menulis 1180 (overhead WARP) → fix manual: `cni0 mtu 1230` + `FLANNEL_MTU=1230` di `/run/flannel/subnet.env`; **kambuh tiap flannel restart** (fix permanen = job 112).
- `dnsPolicy: ClusterFirst` + hostNetwork → fallback Default (resolver node, bukan CoreDNS) — alasan hostAliases wajib ada.
- CoreDNS: 1 replica di oci-sea-00.
- **gluetun VPN pod** (ns vpn-gitlab, NodePort 30188, expose 100.96.0.34): egress GitLab via profil Pritunl personal; `--mssfix 1050` (jangan `--fragment`), DNS korporat 10.0.0.11, `dnsPolicy: None`.

## 3. etcd (external, BUKAN stacked kubeadm)
- Cluster etcd v3.6.11 sendiri via systemd (`/etc/etcd/etcd.yaml`, data `/var/lib/etcd`), 3 voter 3 benua: asia-etcd (.34), america-etcd (.28), europe-etcd (.17). (Rename final 2026-12-23, ADR-018 §2.)
- WAN timing: heartbeat 750ms / election 7500ms / pre-vote (seragam semua voter).
- PKI khusus di `/etc/etcd/pki`: satu cert member bersama `CN=etcd-member` SAN IP (semua voter pakai cert yang sama).
- apiserver menunjuk **etcd lokal node-nya saja** (`--etcd-servers=https://<IP-sendiri>:2379`) — bukan daftar semua voter.
- gcp: systemd override `OOMScoreAdjust=-900`, `CPUWeight=1000`, `IOWeight=1000` (21 Des; roll ke semua voter).

## 4. Control plane
- **Version skew disengaja**: oci-sea-00 v1.37.3 vs gcp-na-00 v1.35.1 (ADR-012).
- Runtime **cri-o** v1.35.x (bukan containerd) — ADR-013.
- gcp apiserver: limit `memory: 512Mi`, request `250m/256Mi`, `--max-requests-inflight=200 --max-mutating-requests-inflight=100`; scheduler+CM request `50m/64Mi` (21 Des).
- Multi-arsitektur: arm64 (OCI, onprem) + amd64 (gcp, vpsfree) — ADR-011.
- Static manifests; pola "park manifests ke /root" = mekanisme perampingan darurat (terbukti 21 Des).

## 5. Node-level
- gcp: taint `low-resource=true:NoSchedule`, **swap ON + `failSwapOn: false`** (ADR-010), `systemReserved 100m/200Mi` + `evictionHard memory.available<100Mi` (21 Des).
- onprem-sea-00: Armbian di perangkat amlogic (TV-box class) — worker rumahan, saat ini offline.
- oci-sea-00: menjalankan beban kantor (WAHA gateway WhatsApp via NodePort arm64, reports server 8790, coredns) — host kantor sekaligus CP.

## 6. Self-provisioning (Crossplane di dalam cluster)
- Crossplane v2.5 + provider OCI family/compute/blockstorage v1.1.0; DeploymentRuntimeConfig toleration CP; ProviderConfig default+Cluster.
- XRD `Machine.compute.platform.mip.my.id` + Composition `machine-oci` (pipeline): field-case upjet (`memoryInGbs`, `sizeInGbs`, `vpusPerGb`, `sourceId`), tipe campuran (GB = string; shapeConfig = numerik) — jangan "diperbaiki" tanpa baca skema. **Keputusan 21 Des: kind di-rename `Machine`→`server`** (node identity derived dari primitives **compute+network+storage** — sibling groups setelah `platform`; ADR-018 §8; referensi ditulis lowercase); migrasi = bagian job 112 (adopsi instance existing).
- Claim `Machine/oci-sea-01` (worker lahir 21 Des: A1.Flex 2/12GB, sda 50 + sdb 50 paravirtualized).
- Crossplane v2: `writeConnectionSecretToRef` tidak menerbitkan Secret (perlu StoreConfig) — status claim = SSOT.

## 7. Prinsip payung (dari diskusi 21 Des)
- Semua node **disposable**; yang dipertahankan: data etcd + PKI + template/escrow (off-node).
- Golden path vendor-neutral: L0 distro comply mesh → L1 mesh identity (Mesh API + `<id>.identity.platform.mip.my.id`) → L2 etcd join member → L3 CP role jika lolos spec → (worker = track terpisah). Naming continent-first + registry SSOT = ADR-018 §1/§8.
- Target rekonsiliasi: semua kustomisasi di atas masuk repo (job 112 — GitOps); live patch = drift sementara.
