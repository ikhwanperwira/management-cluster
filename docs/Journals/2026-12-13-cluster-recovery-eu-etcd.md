# 2026-12-13 — Cluster recovery: eu-00 (etcd-eu) "no leader" + ADR-005 correction

## Gejala sore→malam (WIB)
- Flux kustomization gagal reconcile ("etcdserver: request timed out" ~2 jam).
- kube-controller-manager-oci-sea-00 CrashLoopBackOff 100+ (lease renew timeouts), kube-scheduler-oci-sea-00 match-loop juga (satu k3s/another yang sebelumnya Running di gcp meng-cover).
- Deployment kagent-ui:cot-5 (fold thinking) antri "Waiting for spec update".

## Diagnostik
- apiserver healthz 200, logs berisi **`etcdserver: request timed out, possibly due to connection lost`** (retry ke etcd-endpoints).
- `kubectl/annotate` bertelur separuh gagal "request timed out".
- **etcd sendiri SEHAT lokal** (endpoint status via cert: .34 leader, term 1139, idx/applied konsisten) — probe awal gagal EOF hanya karena client tanpa cert (client-cert-auth hidup).
- **Peer health:** `.34` healthy 300ms; `.28` healthy 1.5s (RTT antar-benua WARP); **`.2` ports OPEN tapi status errors:["etcdserver: no leader"]** — member hidup, kubelet-down sehingga k8s Node "NotReady" (bukan bukti host mati!).
- Hipotesis final: follower eu-00 ketinggalan/stuck (partial-sync), lalin apiserver memilih rute dengan salah penempatan → stalls latihan.

## Tindakan (comply ADR)
- **ADR-005 amended (PR #24)**: klaim "unavailable since July 2026" DIPENSIUNKAN — eu-00 **hidup**; Node k8s record stale tidak sama dengan host mati. Ganti dengan narasi: jangan equalisir Ready:Unknown dengan host mati.
- **Intervensi run-time**: `systemctl restart etcd` di eu-00 (SSH root@100.96.0.2 via `/root/.ssh/id_ed25519`, host resolv `srv28558`).
- Hasil sementara: follower term 1139, appliedIdx mengejar, error "no leader" sementara lesap; **endpoint health masih unhealthy cluster** (write-path belum aman) → pemulihan berlanjut. Catatan: snap etcd di ambil sebelum restart? — **skipped** (db sama semua anggota; kebenaran ada di .34/.28 dua-quota hidup; jurnal ini diganti sebab snapshot backup di-skip).

## Diskusi serussnya/pending
- Jika eu-00 tak pulih: opsi (a) member remove & re-add (seri stag: high care), atau (b) wipe data-dir + rejoin (paling bersih untuk follower stale — verify reasons permanant), atau (c) biarkan — quorum tetap .34+.28.
- Manager oci-sea: bergantung interval renew; perlu lanjutan observasi; CM-oci regenerating lease normal, scheduler kembali Running di iterasi terakhir.

## Pelajaran (untuk playbook)
- Probe etcd TLS: pakai `ETCDCTL_*CERT/KEY/CACERT` (`/etc/etcd/pki/*.crt`) — tanpa cert, hasilnya EOF palsu menyesatkan.
- Node k8s bukan ground truth untuk liveness host; bukti netws (TCP/TLS handshake) lebih andal.
- Konvensi dokumentasi topologi (ADR) punya masalahan tinggal-diri; audit berkala melawan realitas perlu dijadwalkan.
