#!/usr/bin/env python3
"""Daily sync of upstream Quantumult X filter rules into this repo, deduplicated.

Categories stay in separate files. Dedupe rules:
- exact duplicate rule lines keep only the first
- host/DOMAIN lines covered by a host-suffix/DOMAIN-SUFFIX are dropped
- comment/header lines from upstream are preserved
"""
import pathlib
import urllib.request

SOURCES = {
    "rules/adblock.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/QuantumultX/filter/filter.list",
    "rules/ai.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/rule/AI.list",
    "rules/douyin.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/rule/Douyin.list",
}

SUFFIX_TYPES = {"host-suffix", "domain-suffix"}
HOST_TYPES = {"host", "domain"}


def parse(line):
    parts = [p.strip() for p in line.split(",")]
    if len(parts) < 2:
        return None, None
    return parts[0].lower(), parts[1].lower()


def dedupe(text):
    lines = text.splitlines()
    suffixes = set()
    for line in lines:
        s = line.strip()
        if not s or s.startswith(("#", ";", "//")):
            continue
        kind, value = parse(s)
        if kind in SUFFIX_TYPES and value:
            suffixes.add(value)

    seen = set()
    out = []
    before = after = 0
    for line in lines:
        s = line.strip()
        if not s or s.startswith(("#", ";", "//")):
            out.append(line)
            continue
        before += 1
        key = ",".join(p.strip().lower() for p in s.split(","))
        if key in seen:
            continue
        kind, value = parse(s)
        if kind in HOST_TYPES and value:
            labels = value.split(".")
            covered = any(".".join(labels[i:]) in suffixes for i in range(len(labels)))
            if covered:
                continue
        seen.add(key)
        out.append(line)
        after += 1
    return "\n".join(out).rstrip() + "\n", before, after


def main():
    root = pathlib.Path(__file__).resolve().parent.parent
    for rel, url in SOURCES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "qx-rules-sync"})
        text = urllib.request.urlopen(req, timeout=60).read().decode(errors="ignore")
        cleaned, before, after = dedupe(text)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(cleaned, encoding="utf-8")
        print(f"{rel}: {before} -> {after} (removed {before - after})")


if __name__ == "__main__":
    main()
