# 2026-12-13 — Recovery: etcd eu-00 "no leader" + Koreksi ADR-005

## latar
Tengah kerja build kagent-ui cot-5, flux gagal reconciliasi + kube-controller-manager/scheduler oci-sea-00 crashloop ~2 jam. Gejala ("etcdserver: request timed out") awalnya menunjuk etcd koma — setelah penyelidikan: **etcd-kuat baik cepat; masalahnya = follower eu-00 masuk ke stuck "no leader"** (raft term sama dengan cluster tapi 2 index tertinggal; leader lokal .34).

## Penyebab akar
piu Node k8s eu-00 "Ready: Unknown/unschedulable" sejak opsi Juli (kubelet tidak post status) dinyatakan "host mati" di ADR-005 — **salah**: host eu-00 aktiv; etcd service-nya berjalan, cuma penggemarnya terserangnya dalam pandangan follower.

## perbaikan
1. **ADR-005 correction (PR #24)**: kalimat "unavailable since July 2026" replaced dengan fakta — eu-00 aktiv di lapisan infra, Node k8s stale tidak sama dengan host mati.
2. **Runtime**: restart etcd@eu-00 (`systemctl restart etcd`).
3. **Dokumentasi troubleshooting** di jurnal ini.

## Penilaian yang dipublikasikan
- Probe etcd TLS WAJIB memakai *ETCDCTL_CERT/KEY/CACERT* dari `/etc/etcd/pki/` (client-cert-auth aktif; tanpa itu = EOF yg disalahian baca sebagai etcd mati).
- Ground truth liveness = TCP/TLS handshake, bukan kesiapan Node k8s.
- ADR perlu audit berkala vs realita.

## State pada jam tutup
- eu-00 restarted tapi rejoin lambat (apply ~2 detik/instance — write-path terus unhealthy) → highlatency; partial recovery. Keputusan esok: resync paksa / wipe-data + rejoin / biarkan-quorum .34+.28.
- Flux masih menunggu reconcile stabil (control plane pulihkan berkala), CM-oci crashloop sementara naik,turuna  (CM-gcp stabil coleadership), scheduler kembali Running.
- Deployment kagent-ui:cot-5 tetap ter-queue — akan rollout begitu control plane sehat lagi.
