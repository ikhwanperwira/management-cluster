# 2026-12-14 — etcd eu-00 WAN tuning gap + kagent controller crashloop

## Ringkas
Gejala: kagent UI "Could not load agents" HTTP 502; kagent-controller
CrashLoopBackOff (~12 restarts) karena leader-election lease renew
timeout (>5s) ke apiserver. Akar masalah berlapis:

1. Path WARP sea↔eu terdegradasi (25% packet loss, RTT ~250 ms) —
   fabric Cloudflare, di luar kendali kita.
2. euserv-eu-00 menjalankan etcd dengan **default LAN timing**
   (heartbeat 100 ms / election 1000 ms, tanpa pre-vote) via CLI flags —
   satu-satunya member yang belum tertuning; sea+na sudah
   750/7500/pre-vote via `/etc/etcd/etcd.yaml`.
3. Kombinasi loss + election-timeout pendek → eu chronic pre-vote churn
   (~300 log/2 menit) + endpoint health "unhealthy" → write quorum
   lambat/spiky → lease kagent gagal renew → crashloop → UI 502.

## Diagnosis (metode)
- `etcdctl endpoint health/status` per member (mTLS wajib, lihat jurnal
  13 Des): sea 300ms healthy, na 1.4–1.8s healthy, eu timeout >5s.
- `ping` sea↔eu: 25–50% loss; sea↔na: 0% loss RTT ~280ms (normal WAN).
- eu lokal (`endpoint status` via 127.0.0.1): raftIndex == applied,
  leader benar (sea), term stabil → member berfungsi, masalahnya path.
- `grep heartbeat|election` pada config/unit ketiga member → eu kosong
  (CLI defaults), sea+na tertuning. **Pelajaran:** cek tuning via file
  config DAN flags; grep CLI saja misleading (sea pakai --config-file).

## Perbaikan
1. Defrag ketiga member (DB 20MB → 5.2MB, fragmentasi ~0%).
2. eu: tambah `--heartbeat-interval=750 --election-timeout=7500
   --pre-vote=true` ke `/etc/systemd/system/etcd.service` (backup
   `etcd.service.bak-20261214`), daemon-reload, restart (follower —
   quorum sea+na tidak terganggu).
3. Hasil: 3/3 endpoint healthy (eu 1.15s, na 1.42s, sea 248ms);
   kagent-controller 1/1 Ready; UI/API 200.

## Catatan kepatuhan ADR
- ADR-005 diamendemen: WAN raft tuning menjadi standar wajib per member.
- ADR-017: WARP = satu-satunya jalur admin; restart `warp-svc` di eu
  sempat dilakukan (detached) — reconnect sukses, tapi loss fabric
  tetap ada (bukan masalah daemon). Risiko lockout saat menyentuh
  overlay di node tanpa out-of-band harus di-flag sebelum eksekusi.
- eu churn masih ~145/min selama loss fabric berlangsung; kalau loss
  berlanjut berhari-hari, pertimbangkan eskalasi ke Cloudflare / ganti
  ingress WARP eu.

## Rollback
`cp etcd.service.bak-20261214 etcd.service && systemctl daemon-reload &&
systemctl restart etcd` di eu (mengembalikan default LAN timing —
tidak direkomendasikan).
