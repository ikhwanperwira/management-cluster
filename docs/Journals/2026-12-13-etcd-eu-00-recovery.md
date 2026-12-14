# 2026-12-13 — Recovery cluster: eu-00 follower + diagnosis berjenjang

## Ringkas
Gejala awal: Flux kustomize-controller gagal reconcile (etcd timeouts), kube-controller-manager/kube-scheduler oci-sea-00 CrashLoopBackOff (renewal lease `context deadline exceeded`), UI rollout baru terhalang. Ujung permasalahan bukan menanggalkan host eu-00 (pernyataan ADR-005 yang keliru), melainkan follower etcd **eu-00 **yang tersangkut `etcdserver: no leader` walaupun host hidup dan data hampir tangkap.

## Temuan berjenjang (urutan pembuktian)
1. `kube-controller-manager-oci-sea-00` lease renewal gagal vs `100.96.0.34:6443` per ~7 menit.
2. Tiga kube-* static pods (apiserver/CM/scheduler) di gcp-na-00 + oci-sea-00 jalan; eu-00 tidak ada CP stack (sesuai desain external-etcd-only).
3. etcd komunikasi **wajib mTLS**: `ETCDCTL_CACERT/CERT/KEY=/etc/etcd/pki/(ca|etcd-member).(crt|key)` (client certs). Tanpa cert → EOF prematur ("error reading server preface"), gejala false-down.
4. `.28` (gcp-na) **sehat** (leader .34); `.2` (eu) = service hidup, DB termotivasi, `errors: ["etcdserver: no leader"]` — follower yang menyangkal pemimpin. Pemutus: `systemctl restart etcd` di srv28558 (SSH via `id_ed25519` — kunci etcd-admin lokal DITOLAK dan audit/env beruningga ke ssh/config).
5. EU follower tertangkap idx/applied_sync tapi `endpoint health` masih mengalami "unhealthy cluster" berulang + apply lambat (2s) — butuh followup ke-konfigurasi (lihat di bawah).

## Koreksi ADR (dikunci)
- **ADR-005 (amended, PR #24)**: kalimat "unavailable since July 2026" diretire; Node k8s yang tak bersiaga TIDAK berarti host mati. Verifikasi host = probe SSH/port, bukan node recordnya.
- kredensial untuk host eu-00: `~/.ssh/id_ed25519` (host-level). `.ssh/oracle-etcd-admin-ed25519` (alias tailnet `.10`) = no route today/identity dilir.

## Follow-up yang tersisa (bukan blocked default)
- eu-00 endpoint: `endpoint health` gagal walau idx/applied sinkron tapi `no leader` → suspect leadership advisory atau interleaved election sync (observe ulang 22:1x).
- kcm-oci-sea-00 still CrashLoop (lease churn intermittent); scheduler recovered (95 restarts tapi steady).
- rollback est: tidak ada (data utuh; the follower restart tidak menyentuh membership).

## Pembelajaran proses
- `curl -sk` TLS dari host yang tidak spesifik bukan ukur kesehatan etcd; stop cepat = `endpoint status` per member.
- Setiap stetoskop cluster harus bedakan "artifak Kubernetes" (Node/lease/pod) dari "fakta host" (ss/systemctl).
- Anotasi annotasi flux dengan etcd sehat: periksa dulu `endpoint status` membertara, bukan annotasi yang gagal.
