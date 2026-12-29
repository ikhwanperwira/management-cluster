#!/usr/bin/env python3
"""identity-dns-sync.py — render registry/identities.yaml FROM DNS (SSOT).

ADR-018 §8 amendment 2026-12-30: DNS TXT (_meta.<id>.identity.platform.mip.my.id)
is the identity SSOT. This script queries the Cloudflare zone, renders the YAML
snapshot, and exits 0 when the file changed, 1 when unchanged (commit decision
belongs to the caller).

Required env: CLOUDFLARE_API_EMAIL, CLOUDFLARE_API_TOKEN (Global Key pair),
CF_ZONE_ID (defaults to mip.my.id zone id).
"""
import json, os, sys, urllib.request, datetime, re

ZONE = os.environ.get("CF_ZONE_ID", "9d31deeb303cef67bd7d77177fb8ae97")
DOMAIN = "identity.platform.mip.my.id"
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "registry", "identities.yaml")
COLLECTIVES = ("voters", "control-plane")

def cf_get(path):
    req = urllib.request.Request(
        f"https://api.cloudflare.com/client/v4/zones/{ZONE}/{path}",
        headers={
            "X-Auth-Email": os.environ["CLOUDFLARE_API_EMAIL"],
            "X-Auth-Key": os.environ["CLOUDFLARE_API_TOKEN"],
        })
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.load(r)
    if not d.get("success"):
        raise SystemExit(f"CF API error: {d.get('errors')}")
    return d["result"]

def parse_meta(content):
    kv = {}
    for part in content.strip('"').split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv

def main():
    records = cf_get("dns_records?per_page=500")
    a, meta = {}, {}
    for r in records:
        name, typ = r["name"], r["type"]
        if not name.endswith("." + DOMAIN) and not name.startswith("_meta."):
            continue
        if typ == "A":
            a.setdefault(name, []).append(r["content"])
        elif typ == "TXT" and name.startswith("_meta."):
            meta[name[len("_meta."):]] = parse_meta(r["content"])

    ip2id = {ip: name[: -len("." + DOMAIN)] for name, ips in a.items()
             if not any(name.startswith(c + ".") for c in COLLECTIVES)
             for ip in ips}

    lines = [
        "# GENERATED from DNS (SSOT) by scripts/identity-dns-sync.py — DO NOT HAND-EDIT.",
        f"# SSOT: DNS zone mip.my.id — _meta.<id>.{DOMAIN} TXT (+ A records).",
        "# ADR-018 §8 amendment 2026-12-30. Edit DNS, re-run sync; never edit this file.",
        "version: 2",
        f'updated: "{datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}"',
        f"identity_domain: {DOMAIN}",
        "",
        "collectives:",
    ]
    for coll in COLLECTIVES:
        fq = f"{coll}.{DOMAIN}"
        members = sorted(ip2id.get(ip, ip) for ip in a.get(fq, []))
        lines.append(f"  {fq}:")
        lines += [f"    - {m}" for m in members]
    lines.append("")
    lines.append("identities:")

    id_a = {k: v for k, v in a.items()
            if not any(k.startswith(c + ".") for c in COLLECTIVES)}
    for fq in sorted(set(id_a) | set(meta)):
        ident = fq[: -len("." + DOMAIN)] if fq.endswith("." + DOMAIN) else fq
        m = meta.get(fq, {})
        mesh = (id_a.get(fq) or [None])[0]
        g = lambda k, d="null": m.get(k, d)
        legacy = g("legacy", "")
        roles = g("roles", "")
        lines += [
            f"  - name: {ident}",
            f"    kind: {g('kind')}",
            f"    country: {g('cc')}",
            f"    vendor: {g('vendor')}",
            f"    asn: {g('asn')}",
            f"    roles: [{roles}]",
            f"    legacy_names: [{legacy}]",
            f"    mesh_ip: {mesh or g('mesh')}",
            f"    public_ip: {g('pub')}",
            f"    fqdn: {fq}",
            f"    status: {g('status')}",
            f"    frozen: {g('frozen')}",
        ]
        if "derived" in m:
            lines.append(f"    derived_from: {m['derived']}")
        lines.append("")
    rendered = "\n".join(lines).rstrip() + "\n"

    old = open(OUT).read() if os.path.exists(OUT) else ""
    # ignore the volatile updated: timestamp when diffing
    strip = lambda s: re.sub(r'^updated:.*$', "", s, flags=re.M)
    if strip(rendered) == strip(old):
        print("UNCHANGED"); return 1
    open(OUT, "w").write(rendered)
    print("CHANGED"); return 0

if __name__ == "__main__":
    sys.exit(main())
