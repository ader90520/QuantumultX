#!/usr/bin/env python3
"""Daily sync of upstream Quantumult X filter rules into this repo, deduplicated.

Categories stay in separate files. Dedupe rules:
- exact duplicate rule lines keep only the first
- host/DOMAIN lines covered by a host-suffix/DOMAIN-SUFFIX are dropped
- Clash AND combination rules are converted to host-keyword using their
  DOMAIN-KEYWORD part (specific enough on its own); AND rules without a
  keyword are dropped and counted
- comment lines from upstream are preserved, except upstream metadata
  headers (NAME/AUTHOR/REPO/UPDATED/TOTAL and equivalents), which are
  replaced by a uniform header in the official resource-parser format
  (#!name / #!desc / #!author / #!version / #!updated / #!homepage,
  Quantumult X build 993+), plus MAINTAINER / TOTAL comment lines.
  Each list also declares an "enable" switch argument (#!arg) and
  every rule line is prefixed with {{{enable}}}, so the whole list
  can be switched off in the resource parser panel (default on).
"""
import datetime
import pathlib
import re
import urllib.request
import zoneinfo

SOURCES = {
    "rules/adblock.list": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/QuantumultX/filter/filter.list",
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
}

POLICY_OVERRIDES = {}

# Several upstream lists merged into one file, deduplicated across the
# sources (exact duplicates, hosts/suffixes covered by a broader
# host-suffix, and hosts/suffixes covered by a host-keyword). The
# policy field of every kept rule is set to "policy". URL groups with
# "apply_drops" also get the generic-infrastructure exclusions below;
# the other sources keep their IP rules and specific subdomains.
MERGED_SOURCES = {
    "rules/ai.list": {
        "groups": [
            # 奶思 AI合集
            ["https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/rule/AI.list"],
            # eulac-dev Ai + Muse
            [
                "https://raw.githubusercontent.com/eulac-dev/Proxy/main/QuantumultX/Rules/Ai.list",
                "https://raw.githubusercontent.com/eulac-dev/Proxy/main/QuantumultX/Rules/Muse.list",
            ],
            # blackmatrix7 Copilot/Gemini/OpenAI supplement
            {
                "apply_drops": True,
                "urls": [
                    "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Copilot/Copilot.list",
                    "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/Gemini/Gemini.list",
                    "https://raw.githubusercontent.com/blackmatrix7/ios_rule_script/master/rule/QuantumultX/OpenAI/OpenAI.list",
                ],
            },
        ],
        "policy": "人工智能",
        # Generic infrastructure the upstream lists bundle in (payment,
        # monitoring, support chat, login, analytics, feature flags,
        # captcha, certificates). Routing these through 人工智能 would
        # affect unrelated services, so they are dropped on every sync.
        # Only domains clearly belonging to Copilot/Gemini/OpenAI stay.
        "drop_domains": [
            "in.appcenter.ms",            # Microsoft app analytics
            "odc.officeapps.live.com",    # generic Office apps
            "algolia.net",                # search SaaS
            "auth0.com",                  # login SaaS
            "challenges.cloudflare.com",  # captcha
            "client-api.arkoselabs.com",  # captcha
            "events.statsigapi.net",      # analytics / feature flags
            "api.statsig.com",            # analytics / feature flags
            "featuregates.org",           # feature flags
            "identrust.com",              # certificates
            "intercom.io",                # support chat
            "intercomcdn.com",            # support chat CDN
            "launchdarkly.com",           # feature flags
            "observeit.net",              # monitoring
            "segment.io",                 # analytics
            "sentry.io",                  # error monitoring
            "stripe.com",                 # payment
        ],
        "drop_keywords": ["developerprofiles"],
        # IP-ASN covers whole hosting ranges and bare IP-CIDRs here are
        # generic cloud hosts; neither belongs in a domain supplement.
        "drop_types": ["ip-asn", "ip-cidr", "ip6-cidr"],
    },
}

# Display names for the uniform header, matching the Quantumult X tags,
# and the upstream author of each list.
NAMES = {
    "rules/adblock.list": "广告拦截合集",
    "rules/ai.list": "AI分流",
    "rules/douyin.list": "抖音IP",
    "rules/panvod.list": "PanVod",
    "rules/resourcesite.list": "ResourceSite",
    "rules/wechat.list": "微信直连",
    "rules/microsoft.list": "微软",
    "rules/qiufeng.list": "秋风广告拦截",
    "rules/block-apple-update.list": "苹果屏蔽系统更新",
    "rules/redbook.list": "小红书IP",
    "rules/kuaishou.list": "快手IP",
    "rules/tiktok.list": "TikTok",
    "rules/telegram.list": "Telegram",
    "rules/apple.list": "苹果服务",
    "rules/twitter.list": "Twitter",
    "rules/google.list": "Google",
    "rules/spotify.list": "Spotify",
    "rules/github.list": "GitHub",
    "rules/talkatone.list": "Talkatone",
    "rules/geoip-cn.list": "GeoIP_CN",
    "rules/filter-fix.list": "分流修正",
}

AUTHORS = {
    "rules/adblock.list": "奶思",
    "rules/ai.list": "奶思, eulac-dev, blackmatrix7",
    "rules/douyin.list": "奶思",
    "rules/panvod.list": "eulac-dev",
    "rules/resourcesite.list": "eulac-dev",
    "rules/wechat.list": "blackmatrix7",
    "rules/microsoft.list": "blackmatrix7",
    "rules/qiufeng.list": "秋风",
    "rules/block-apple-update.list": "奶思",
    "rules/redbook.list": "奶思",
    "rules/kuaishou.list": "奶思",
    "rules/tiktok.list": "blackmatrix7",
    "rules/telegram.list": "blackmatrix7",
    "rules/apple.list": "blackmatrix7",
    "rules/twitter.list": "奶思",
    "rules/google.list": "blackmatrix7",
    "rules/spotify.list": "blackmatrix7",
    "rules/github.list": "blackmatrix7",
    "rules/talkatone.list": "奶思",
    "rules/geoip-cn.list": "奶思",
    "rules/filter-fix.list": "奶思",
}

# One-line descriptions for the #!desc header field.
DESCS = {
    "rules/adblock.list": "广告域名拦截，走广告拦截策略",
    "rules/ai.list": "海外 AI 分流（奶思 AI合集 + eulac-dev Ai/Muse + blackmatrix7 Copilot/Gemini/OpenAI 合并去重），走人工智能策略",
    "rules/douyin.list": "大陆抖音域名分流，走大陆抖音策略",
    "rules/panvod.list": "主流网盘与影视站点分流直连",
    "rules/resourcesite.list": "影视资源站点分流直连",
    "rules/wechat.list": "微信域名直连",
    "rules/microsoft.list": "微软服务分流直连",
    "rules/qiufeng.list": "秋风广告规则，走广告拦截策略",
    "rules/block-apple-update.list": "屏蔽苹果系统更新检测",
    "rules/redbook.list": "小红书域名直连",
    "rules/kuaishou.list": "快手域名直连",
    "rules/tiktok.list": "TikTok 分流，走海外抖音策略",
    "rules/telegram.list": "Telegram 分流，走电报消息策略",
    "rules/apple.list": "苹果服务分流，走苹果服务策略",
    "rules/twitter.list": "Twitter 分流，走美国节点策略",
    "rules/google.list": "Google 服务分流，走谷歌服务策略",
    "rules/spotify.list": "Spotify 分流，走 Spotify 策略",
    "rules/github.list": "GitHub 分流，走自动选择策略",
    "rules/talkatone.list": "Talkatone 分流，走美国节点策略",
    "rules/geoip-cn.list": "中国大陆 IP 直连",
    "rules/filter-fix.list": "分流修正，误判域名改回直连",
}

# Upstream metadata header lines, in the formats the sources use.
# Stripped only from the leading comment block, before the first rule,
# so section comments inside the file are kept.
UPSTREAM_HEADER_RE = re.compile(
    r"^#\s*(NAME|AUTHOR|REPO|UPDATED|TOTAL|HOST|HOST-SUFFIX|HOST-KEYWORD|"
    r"IP-CIDR|IP6-CIDR|USER-AGENT|URL-REGEX|GEOIP|FINAL|PROCESS-NAME|"
    r"Title|Total lines|Version|Update time|Update content)\s*:",
    re.IGNORECASE,
)
UPSTREAM_BANG_RE = re.compile(r"^#!(name|desc|author|version|updated|homepage|raw-url|icon|date|support|tg-channel|tg-group)[=:：]|^#!arg\s", re.IGNORECASE)
UPSTREAM_SEP_RE = re.compile(r"^#-{5,}$")


def strip_upstream_header(text):
    out = []
    in_header = True
    for line in text.splitlines():
        s = line.strip()
        if in_header:
            if s and not s.startswith(("#", ";", "//")):
                in_header = False
            elif UPSTREAM_HEADER_RE.match(s) or UPSTREAM_BANG_RE.match(s) or UPSTREAM_SEP_RE.match(s):
                continue
        out.append(line)
    # Drop blank lines left at the top by the removed header.
    while out and not out[0].strip():
        out.pop(0)
    return "\n".join(out) + "\n"


def add_header(rel, text, total):
    now = datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Shanghai"))
    name = NAMES.get(rel, rel)
    header = (
        f"#!name={name}\n"
        f"#!desc={DESCS.get(rel, '')}\n"
        f"#!author={AUTHORS.get(rel, 'unknown')}\n"
        "#!version=1.0\n"
        f"#!updated={now:%Y-%m-%d}\n"
        "#!homepage=https://github.com/ader90520/QuantumultX\n"
        "# MAINTAINER: ader90520\n"
        f"# TOTAL: {total}\n"
        "#!arg switch enable = true\n"
        f"#!arg title enable = 启用{name}\n"
        "#!arg info enable = 关闭后整份规则不生效\n"
        "\n"
    )
    # Prefix every rule line with the enable switch so the whole list
    # can be turned off from the resource parser panel; comment and
    # blank lines stay untouched.
    out = []
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith(("#", ";", "//")):
            line = "{{{enable}}}" + line.lstrip()
        out.append(line)
    return header + "\n".join(out) + "\n"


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
    # Loon plugin edition: carries [Argument] per-app switches that
    # the resource parser converts for Quantumult X. The Quantumult X
    # snippet edition has no switches, so it is no longer mirrored
    # (the old rewrites/adblock-rewrite.snippet stays in the repo as
    # a fallback copy and is not updated).
    "rewrites/adblock-rewrite.plugin": "https://raw.githubusercontent.com/fmz200/wool_scripts/main/Loon/plugin/blockAds.plugin",
}

# Mirrored rewrites that get an injected enable switch. The adblock
# plugin already declares its own per-app switches upstream in its
# [Argument] section, so it is mirrored untouched.
REWRITE_SWITCHES = {
    "rewrites/magicbox-rule-filter.snippet": "启用MagicRule规则筛选",
}


def add_rewrite_switch(text, title):
    if "#!arg switch enable" in text:
        return text
    lines = text.splitlines()
    # Insert the arg declaration after the leading #! header block.
    idx = 0
    while idx < len(lines) and lines[idx].startswith("#!"):
        idx += 1
    arg = [
        "#!arg switch enable = true",
        f"#!arg title enable = {title}",
        "#!arg info enable = 关闭后本重写不生效",
    ]
    lines = lines[:idx] + arg + lines[idx:]
    # Prefix rule lines inside [rewrite_local] only; the [mitm]
    # hostname line stays as is (a stray hostname is harmless when
    # the switch is off, and prefixing it risks parse problems).
    out, in_rewrite = [], False
    for line in lines:
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_rewrite = s.lower() == "[rewrite_local]"
        elif in_rewrite and s and not s.startswith(("#", ";", "//")):
            line = "{{{enable}}}" + line.lstrip()
        out.append(line)
    return "\n".join(out).rstrip() + "\n"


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


KEYWORD_TYPES = {"host-keyword", "domain-keyword"}


def rule_lines(text):
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", ";", "//")):
            continue
        kind, value = parse(s)
        if kind and value:
            out.append((kind, value, s))
    return out


def covered_by(kind, value, suffixes, keywords):
    if kind in HOST_TYPES | SUFFIX_TYPES:
        labels = value.split(".")
        # A host is covered by an equal suffix; a suffix only by a
        # strictly broader one (not by itself).
        start = 0 if kind in HOST_TYPES else 1
        if any(".".join(labels[i:]) in suffixes for i in range(start, len(labels))):
            return True
        if any(k in value for k in keywords):
            return True
    return False


def sync_merged(root, rel, spec):
    drop_domains = spec.get("drop_domains", [])
    drop_keywords = set(spec.get("drop_keywords", []))
    drop_types = set(spec.get("drop_types", []))

    def dropped(kind, value):
        if kind in drop_types:
            return True
        if kind in KEYWORD_TYPES and value in drop_keywords:
            return True
        if kind in HOST_TYPES | SUFFIX_TYPES:
            return any(value == d or value.endswith("." + d) for d in drop_domains)
        return False

    candidates, total, generic, converted, dropped_and = [], 0, 0, 0, 0
    for group in spec["groups"]:
        if isinstance(group, dict):
            urls, apply_drops = group["urls"], group.get("apply_drops", False)
        else:
            urls, apply_drops = group, False
        for url in urls:
            req = urllib.request.Request(url, headers={"User-Agent": "qx-rules-sync"})
            text = urllib.request.urlopen(req, timeout=60).read().decode(errors="ignore")
            for kind, value, line in rule_lines(strip_upstream_header(text)):
                total += 1
                if line.upper().startswith("AND"):
                    m = re.search(r"(?:DOMAIN|HOST)-KEYWORD\s*,\s*([^),]+)", line, re.IGNORECASE)
                    if not m:
                        dropped_and += 1
                        continue
                    value = m.group(1).strip().lower()
                    kind, line = "host-keyword", f"host-keyword, {value}"
                    converted += 1
                if apply_drops and dropped(kind, value):
                    generic += 1
                    continue
                parts = [q.strip() for q in line.split(",")]
                # Normalize synonymous type names so cross-source
                # duplicates (domain-suffix vs host-suffix) dedupe.
                kind = {"domain": "host", "domain-suffix": "host-suffix",
                        "domain-keyword": "host-keyword"}.get(kind, kind)
                parts[0] = kind
                if len(parts) >= 3 and parts[2].lower() != "no-resolve":
                    parts[2] = spec["policy"]
                elif len(parts) >= 3:  # keep the no-resolve option
                    parts.insert(2, spec["policy"])
                else:
                    parts.append(spec["policy"])
                candidates.append((kind, value, ", ".join(parts)))

    suffixes = {v for k, v, _ in candidates if k in SUFFIX_TYPES}
    keywords = {v for k, v, _ in candidates if k in KEYWORD_TYPES}
    seen, kept, covered = set(), [], 0
    for kind, value, line in candidates:
        if (kind, value) in seen or covered_by(kind, value, suffixes, keywords):
            covered += 1
            continue
        seen.add((kind, value))
        kept.append(line)
    cleaned = add_header(rel, "\n".join(kept) + "\n", len(kept))
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(cleaned, encoding="utf-8")
    print(f"{rel}: sources {total}, generic dropped {generic}, "
          f"AND converted {converted}, AND dropped {dropped_and}, "
          f"duplicate/covered {covered} -> {len(kept)} merged rules")

def main():
    root = pathlib.Path(__file__).resolve().parent.parent
    for rel, url in SOURCES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "qx-rules-sync"})
        text = urllib.request.urlopen(req, timeout=60).read().decode(errors="ignore")
        if rel in POLICY_OVERRIDES:
            text = apply_policy_override(text, POLICY_OVERRIDES[rel])
        cleaned, before, after, converted, dropped_and = dedupe(strip_upstream_header(text))
        cleaned = add_header(rel, cleaned, after)
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(cleaned, encoding="utf-8")
        print(f"{rel}: {before} -> {after} (removed {before - after}, AND converted {converted}, AND dropped {dropped_and})")
    # Merged files exclude rules already in other files, so they run
    # after those files have been refreshed above.
    for rel, spec in MERGED_SOURCES.items():
        sync_merged(root, rel, spec)
    for rel, url in REWRITES.items():
        req = urllib.request.Request(url, headers={"User-Agent": "Quantumult%20X/1.10.0"})
        try:
            text = urllib.request.urlopen(req, timeout=60).read().decode(errors="ignore")
        except Exception as e:
            print(f"{rel}: fetch failed ({e}), keeping existing copy")
            continue
        # The echo-response fix is for Quantumult X snippets only;
        # Loon plugins are mirrored verbatim.
        if rel.endswith(".snippet"):
            text, converted, unmapped = fix_echo_response(text)
        else:
            converted = unmapped = 0
        if rel in REWRITE_SWITCHES:
            text = add_rewrite_switch(text, REWRITE_SWITCHES[rel])
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        print(f"{rel}: mirrored {len(text)} bytes, echo-response converted {converted}, unmapped {unmapped}")


if __name__ == "__main__":
    main()
