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
    "rules/panvod.list": "https://raw.githubusercontent.com/eulac-dev/Proxy/main/QuantumultX/Rules/PanVod.list",
    "rules/resourcesite.list": "https://raw.githubusercontent.com/eulac-dev/Proxy/main/QuantumultX/Rules/ResourceSite.list",
    "rules/wechat.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/WeChat/WeChat.list",
    "rules/microsoft.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Microsoft/Microsoft.list",
    "rules/qiufeng.list": "https://cdn.uura.cn/AWAvenue/AWAvenue-Ads-Rule-QuantumultX.list",
    "rules/block-apple-update.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/QuantumultX/filter/blockAppleUpdate.list",
    "rules/redbook.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/rule/RedBook.list",
    "rules/kuaishou.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/rule/KuaiShou.list",
    "rules/tiktok.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/TikTok/TikTok.list",
    "rules/telegram.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Telegram/Telegram.list",
    "rules/apple.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Apple/Apple.list",
    "rules/twitter.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/rule/Twitter.list",
    "rules/google.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Google/Google.list",
    "rules/spotify.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Spotify/Spotify.list",
    "rules/github.list": "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/GitHub/GitHub.list",
    "rules/talkatone.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/QuantumultX/filter/talkatone.list",
    "rules/geoip-cn.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/rule/GeoIP_CN.list",
    "rules/filter-fix.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/QuantumultX/filter/filterFix.list",
    "rules/ai-plus.list": "https://raw.githubusercontent.com/eulac-dev/Proxy/main/QuantumultX/Rules/Ai.list",
    "rules/muse.list": "https://raw.githubusercontent.com/eulac-dev/Proxy/main/QuantumultX/Rules/Muse.list",
}

# Upstream writes the built-in "proxy" policy; route these through the
# user's 人工智能 policy group instead. Only the policy field (3rd) is
# replaced, never domains or comments.
POLICY_OVERRIDES = {
    "rules/ai-plus.list": "人工智能",
    "rules/muse.list": "人工智能",
}


def apply_policy_override(text, policy):
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith(("#", ";", "//")):
            parts = line.split(",")
            if len(parts) >= 3 and parts[2].strip() == "proxy":
                parts[2] = f" {policy}"
                line = ",".join(parts)
        out.append(line)
    return "\n".join(out) + "\n"

# Rewrite snippets mirrored verbatim (no dedupe). Upstream requires a
# Quantumult X User-Agent, otherwise it returns 403.
REWRITES = {
    "rewrites/magicbox-rule-filter.snippet": "https://magicrule.pages.dev/modules/quantumultx-rule-filter/quantumultx-rule-filter.snippet",
    "rewrites/adblock-rewrite.snippet": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/QuantumultX/rewrite/rewrite.snippet",
}

# echo-response body files must live in the local Data directory; a URL
# reference never works. Lines pointing at a reject template file are
# equivalent to the built-in reject rewrite of the same name.
ECHO_REJECT = {"reject-dict", "reject-array", "reject-200", "reject-img"}
ECHO_RE = re.compile(
    r"^(?P<regex>\S+)(?P<header>\s+\S+)?\s+url(?P<andheader>-and-header)?\s+echo-response\s+.*?"
    r"echo-response\s+https?://\S+/(?P<name>[\w-]+)\.(?:json|txt|html)$"
)


def fix_echo_response(text):
    out, converted, unmapped = [], 0, 0
    for line in text.splitlines():
        m = ECHO_RE.match(line.strip())
        if m and m.group("name") in ECHO_REJECT:
            header = m.group("header") or ""
            kind = "url-and-header" if m.group("andheader") else "url"
            out.append(f"{m.group('regex')}{header} {kind} {m.group('name')}")
            converted += 1
            continue
        if "echo-response" in line and "script-" not in line and "http" in line:
            unmapped += 1
        out.append(line)
    return "\n".join(out).rstrip() + "\n", converted, unmapped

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
        if rel in POLICY_OVERRIDES:
            text = apply_policy_override(text, POLICY_OVERRIDES[rel])
        cleaned, before, after, converted, dropped_and = dedupe(text)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(cleaned, encoding="utf-8")
        print(f"{rel}: {before} -> {after} (removed {before - after}, AND converted {converted}, AND dropped {dropped_and})")
    for rel, url in REWRITES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "Quantumult%20X/1.10.0"})
        try:
            text = urllib.request.urlopen(req, timeout=60).read().decode(errors="ignore")
        except Exception as e:
            print(f"{rel}: fetch failed ({e}), keeping existing copy")
            continue
        text, converted, unmapped = fix_echo_response(text)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"{rel}: mirrored {len(text)} bytes, echo-response converted {converted}, unmapped {unmapped}")


if __name__ == "__main__":
    main()
