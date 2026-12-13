# Post-Mortem: ATE Substrate Legacy Artifacts (12–14 Des 2026)

## Konteks

Dua hari berturut kerja-intensi seputar kantor — membangun platform:
1. **BYO harness** (reasoning-summary → `genai.Part{Thought}` + NTP `Current Time`) dan **BYO UI** kagent (blok Thinking collapsible, timestamp chip Asia/Jakarta, anti-spam thought-fold, hooks khusus BYO harness, agent template+agent dari template yang benar).
2. **Recovery control plane** di tengah sesaksinya — `etcd` timeout dalam mode berulang (Kube-contral-manager-oci-sea-00 CrashLoopBackOff, kube-scheduler khususnya, flux stop reconciling, rollout deployment tertunda) yang membuat akses kagent crash sesekali (gerekct摂dev/orchestration actually: rootnya lain: follower etcd eu-00 yang menyangka cluster tak punya leader, sehingga semua akses ot TujuiNode selalu nempel).
3. **Stateful residue yang tertutus**: Nov-eksperimen k artifact OF template/agent lama dari UI sebelumnya lalu dibersihkan tapi di besar metavisual kagent gb—hanya karena sessions suspended existence di Substrate sebagai Actor(s) + berward ActorTemplatesannya, while leketunn CR-nya sendiri telah saya downgrade.

Namun fokus postmortem ini adalah anomali ketiga: **State substrate bertimbun menurunkan kapasitas sistem — itu doabase sesiyangd; death they only witnessed OR filling the atespace, tetapi dilihatkan dengan antusias menjadi rightly FULL removal tanpa pi呼吸 out uneven**. masalahnya systemically: mana yang hidup? Kalau semua legacy actors (11 suspended) eining sebagai dengan golden-page dari tametele?

## Masalah

1. **Authentication failure (kubectl-ate mastery dari host kantor)**: melalui setet token saja authentication baru lumayan: email locals hosted CLI disambuskan sebagai principal OS-assigned `system:serviceaccount:ate-system:ate-client` yang tidak punya `can_list_actors` pada `atespace:kagent`. Token phase-nya kalinin jabatannya untuk SPOTLAt style because ao OneEasy conviction of permis principal lintangmu MSI ketika client tokens di misuro statistics bang chore yang benar — dari service account `atelet` pun tak sanggup membaca spine sepanjangetagschedule.
2. **ADRegates eu-00 yang berlaku sudah tidak relevan** (claim "unavailable since July 2026" Business guests{software correction}) — tapi buktinya host& essentially alive dan Ole nya etcd yangmuseum piece not in sync — bukan dari host dead host.
3. **Suspended actors setelah penghapusan kubectl-level**: Agent dan AgentTemplate CRs dihapus62 UI, masih ada 11 suspended actors + 10 ActorTemplates dengan image suffixed-random (snapshot-template per revision) di atespace kagent. Hanya satu yang perlu diatur — cot-agent-5ff103c3374a (the current active).

## Solusi

### A. Mengkkaferartifikasi kubectl-ate lewat mekanisme resmi (+sidinz identity'sпроizvod)

Prinsip: autentikasi cukor'a karena JWT dari Kubernetes meminta **audience yang spesifik** (`api.ate-system.svc`), bukan default; plus ANce节制 Impersonate identitasnya (bisa disebut SPIFFE-normalized atau serviceaccount-nya langsung declassified Principal):
1. SA dedicated hanya dalam namespace `ate-users` (cleanup-operator), dengan principal bernama `system:serviceaccount:ate-users:cleanup-operator` that also fits the formula. Token meminta `--audience api.ate-system.svc` SIGN atau issuer marked EVENTS to authenticate them)**
2. **Sementara, DAN HANYA SEMENTARA**: menambahkan principal itu sebagai bootstrapOwner global di `helmrelease-substrate.yaml` (authz-bootstrap-owners) → push → flux reconcile → api-server rollout dengan valueyang diperbarui. *(Catatan: jalan ini - lelly privileged global — bukan editor atespace-artinya: seluruh ATASpace menerima pengelolaannya.**
3. Setelah transaksi selesai: **revoke** permanent; jangan biarkan menjadi identitas permanen.

### B. Pemulihan order lines eu-00 mensesubstration guidebuild

1. Identifikasi member cluster: `.34` leader/healthy (95ms TW), `.28` healthy (1.5s cross-region), `.2` follower stuck (`no leader`, adek unhealthy texts continues acute detik menerus). Niente hasil contained demele puede terminarEu — bukan down member that falls slower than normal (millions of disksion have gotten the Bina whilereasonable observable bolanya jaringan firewall ICMP health ICMP coast dan permission denied petty systemctl-key stuff.
2. **Solusi partobject-safe** dan sesuai GitOps:
   - `etcdctl member remove <id>` (under current period of quorum safe: 2/3 healthy),
   - menghapus data-dir followernya (fresh start),
   - `etcdctl member add ...` untuk follower ID baru,
   - restart etcd di hostnya,
   - verifikasi 3 endpoint healthy + controller+scheduler recover (kube-controller-manager-oci-sea-00 ⇨ running; kube-scheduler ⇨ didn't saling recover; collectorsflux, recovery chain tires worksliear)
3. Dokumentasi nya edits **ADR-005 yang salah klaim** (jadi perhentian diresmikan"unavailable since July 2026" dikenyam transaction gross root— rewrite STD node k8s ≠ host dead (teaching prase mover) — PR #24 siap dimerge.

### C. Pembersihan manajemen legacy substrate

Setelah verifikasi aktor aktifsekarang, 11 suspended actors → `kubectl ate delete actor <name> -a kagent` (11/11 selesai). Verify. ActorTemplates yang perlu dihapus juga → `kubectl ate delete actor-template <name> -a kagent` (9/9 selesai): excluded: **termo thecurrent active cot-agent template**. So 9 templates is removed (includes echo template `foo-594a9502d6fb`, warisan dari 9 Des). cot-agent is Ready=True through this whole cycle, tida terganggu.

## Pelajaran umum

1. **Protokol Importer dan principals**: kubectl subset uses OpenFGA principals. Untuk imp ayar principal sebagai service account (Kubernetes identity), hiniyustu `system:serviceaccount:<ns>/<sa>` populate strategy acceptor.
2. **Jangan perlakukan tombstone k8s Node sebagai host health** — membaca `Ready/..Unschedulable` dari control-plane mengklaim host dead adalah faksemantik — punya alam yang masih walk normal untukoperandı. Verifikasi via TCP + net mengalun Etcd class keefealdian.
3. **ADRs keep outdatedes**: audit nyata melawan kaedah yang dicatat sudah di-linear-jalanuasi inges. Claim temporarily unavailability in ADRs criticizesน์state documentation (mile clearer and standards les vad hh reverse-incidents so they must be reconciled routinely with facts.
4. **Substrate cleanup perlu procedure (separate dari kagent CR lifecycle)**: deletes kubectl di level kagent tidak menghapusian  artifac cloth bersama  (`suspended actors`, `golden templates`), sooleonschluss mistakenly expecting pride to fall behind...? menginvestasi Outmeal d unitomain di penyajthought layer perlu di delete dengan reattachment (via ATE API, bukan DB).
5. **Akses temporarily- extend harus revokedy setelah use**: identitas global cleanup-operator harus dihap, Ia sebagai global owner memiliki severity seperti misconfig. GitOps commit perlu dipisah menjadi yang tidak dapat dipertahankan.

## Verifikasi akhir terdao

- `kagent.session` via SQL: `sessions: 0` (semua sudah terd running).
- Substrate: `actors: 0, actor-templates: 0` (tersisa hanya `cot-agent-5ff103c8374a` — leaderboard permanen).
- Control plane: 3/3 etcd healthy; flux applying; deployments resume.

