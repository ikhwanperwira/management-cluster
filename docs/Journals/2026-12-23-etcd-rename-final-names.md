# Journal — 2026-12-23 — etcd rolling rename ke final names (ADR-018 §2)

## Apa yang dikerjakan
Eksekusi rolling rename etcd member dari nama transisi (`etcd-asia`,
`etcd-america`, `etcd-europe`) ke nama final continent-first
(`asia-etcd`, `america-etcd`, `europe-etcd`) — antrean ADR-018 §2.

## Prosedur (per voter, urutan europe → america → asia)
1. Snapshot leader (`pre-rename-20261223-leader.db`, 48MB, 1874 keys)
   disebar ke ketiga host sebagai asuransi T2.
2. `member remove <id>` → `member add <final-name> --peer-urls=<same>`
   (nama member immutable — hanya ID yang berubah; peer URL tetap →
   klien/apiserver tidak terdampak).
3. Di host: stop etcd → wipe data-dir → `etcd.yaml` name + initial-cluster
   final → start → gate konvergensi (3/3 started, applied index konvergen,
   endpoint health true) → lanjut voter berikutnya.
4. asia-etcd (leader saat itu) dikerjakan terakhir: `move-leader` ke
   america-etcd dulu; apiserver lokal .34 ikut down sebentar karena
   `--etcd-servers` menunjuk etcd lokal (by design, CUSTOMIZATIONS §3).

## Insiden saat eksekusi + pelajaran (heterogenitas cluster)
- **america-etcd (.28) crash-loop saat rejoin**: unitnya `Type=notify`
  (beda dengan .17 `Type=simple`) — default `TimeoutStartSec` membunuh
  proses di tengah apply snapshot 48MB pada disk yang lambat/loaded →
  tiap restart mengulang fetch dari nol. Fix: drop-in
  `TimeoutStartSec=900` → join sukses. **Pelajaran: voter `Type=notify`
  di host lambat WAJIB TimeoutStartSec besar.**
- Drift §3a ditemukan & diperbaiki: OOMScoreAdjust=-900 + CPU/IOWeight
  kini terpasang di ketiga voter (.17 dan .34 sebelumnya tidak punya).
- Drift penamaan 3 generasi ditemukan di `etcd.yaml` runtime
  (`etcd-sea`, `vpsfree-eu-00` sisa gen-1) — dibersihkan; ketiga
  `etcd.yaml` kini membawa initial-cluster final (sesuai klaim §2).

## State akhir (verified 2026-12-23 ~14:2x WIB)
- member list: asia-etcd (.34), america-etcd (.28), europe-etcd (.17) — semua started.
- leader: america-etcd; applied index konvergen identik di 3 voter; endpoint health 3/3 true.
- kubectl: ketiga node k8s Ready (gcp-na-00, oci-sea-00, onprem-sea-00 kembali online 13:52 WIB).
- Rollback yang tersedia: snapshot `pre-rename-20261223-leader.db` di ketiga host (+ re-add nama lama bila perlu).

## Sisa antrean naming (tidak dikerjakan sesuai ADR)
- Rename fisik k8s Node objects: tetap deferred ke natural rebuild T1/T3 (§1).
- DNS alias kanonik `*.identity.platform.mip.my.id` (§8): blocked token CF.
- onprem-sea-00: dikecualikan total (Rule 52 kantor — jangan pernah disentuh).
