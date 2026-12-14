"""Build dashboard/emoji_catalog.json from Unicode's emoji-test.txt: [[group, [[emoji, name, shortcode], ...]], ...]"""
import json, re, sys
import emoji

src, dst = sys.argv[1], sys.argv[2]
MAX_VERSION = 15.1   # newer emojis may not render on everyone's phone yet
TONES = set(range(0x1F3FB, 0x1F400))
groups, cur = [], None
for line in open(src, encoding="utf-8"):
    if line.startswith("# group:"):
        name = line.split(":", 1)[1].strip()
        cur = None if name == "Component" else []
        if cur is not None:
            groups.append([name, cur])
        continue
    m = re.match(r"^([0-9A-F ]+?)\s*; fully-qualified\s*# (\S+) E(\d+\.\d+) (.+)$", line.strip())
    if not m or cur is None:
        continue
    cps = [int(c, 16) for c in m.group(1).split()]
    if TONES & set(cps) or float(m.group(3)) > MAX_VERSION:
        continue
    e = "".join(map(chr, cps))
    data = emoji.EMOJI_DATA.get(e) or {}
    code = (data.get("alias") or [data.get("en", "")])[0] if data.get("alias") else data.get("en", "")
    cur.append([e, m.group(4), code])
json.dump(groups, open(dst, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(sum(len(g[1]) for g in groups), "emojis", [(g[0], len(g[1])) for g in groups])
