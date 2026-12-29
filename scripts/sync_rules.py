#!/usr/bin/env python3
"""Daily sync of upstream Quantumult X filter rules into this repo, deduplicated.

Categories stay in separate files. Dedupe rules:
- exact duplicate rule lines keep only the first
- host/DOMAIN lines covered by a host-suffix/DOMAIN-SUFFIX are dropped
- Clash AND combination rules are converted to host-keyword using their
  DOMAIN-KEYWORD part (specific enough on its own); AND rules without a
  keyword are dropped and counted
- comment/header lines from upstream are preserved
"""
import pathlib
import re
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
    before = after = converted = dropped_and = 0
    for line in lines:
        s = line.strip()
        if not s or s.startswith(("#", ";", "//")):
            out.append(line)
            continue
        before += 1
        if s.upper().startswith("AND"):
            m = re.search(r"(?:DOMAIN|HOST)-KEYWORD\s*,\s*([^),]+)", s, re.IGNORECASE)
            if not m:
                dropped_and += 1
                continue
            line = s = f"host-keyword, {m.group(1).strip()}"
            converted += 1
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
    return "\n".join(out).rstrip() + "\n", before, after, converted, dropped_and


def main():
    root = pathlib.Path(__file__).resolve().parent.parent
    for rel, url in SOURCES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "qx-rules-sync"})
        text = urllib.request.urlopen(req, timeout=60).read().decode(errors="ignore")
        cleaned, before, after, converted, dropped_and = dedupe(text)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(cleaned, encoding="utf-8")
        print(f"{rel}: {before} -> {after} (removed {before - after}, AND converted {converted}, AND dropped {dropped_and})")


if __name__ == "__main__":
    main()
