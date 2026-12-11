"""Prune the index: only ~strong pages stay indexable, everything else is noindex, follow.

Dec 11 2026 pruning (Search Console 90d: 5.8K impressions, 14 clicks over ~2,500 mostly templated
translations). KEEP = root-level pages (EN guides/calculators/pofu-vs-*, TR twins), tr/*.html, every
language's home + pofu page, the 4 root-language food/Q&A hubs, and the paths in gsc_keep_paths.txt
(>=10 impressions or any click in 90 days). Everything else stays online and linked but:
  1. its <meta name="robots"> becomes "noindex, follow";
  2. every kept page drops its <link rel="alternate" hreflang> pointing at a hidden page;
  3. sitemap.xml drops hidden <url> entries and the <xhtml:link> alternates pointing at them.
Idempotent. Run after build_food_pages.py / apply_nav.py (apply_nav.py calls it at the end).
To keep one more page, add its path to gsc_keep_paths.txt (site-relative, "dir/" = dir/index.html).
"""
import functools
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://getpofu.com/"
ROBOTS = '<meta name="robots" content="noindex, follow">'
SKIP = {"google669366ab232d014b.html", "googleebb85b79f2b7d799.html"}  # verification files, not pages
HUBS = {"calories/index.html", "questions/index.html", "kalori/index.html", "sorular/index.html"}
GSC = {(l.strip().lstrip("/") + ("index.html" if l.strip().endswith("/") or l.strip() == "/" else ""))
       for l in (Path(__file__).with_name("gsc_keep_paths.txt")).read_text().splitlines() if l.strip()}


def kept(p):
    """True when the site-relative file path ("de/pofu.html") stays indexable."""
    parts = p.split("/")
    if len(parts) == 1 or (len(parts) == 2 and parts[0] == "tr"):  # root + tr/ pages
        return True
    return (len(parts) == 2 and parts[1] in ("index.html", "pofu.html")) or p in HUBS or p in GSC


def hidden(url_path):
    """True for a site-relative path ("ar/saarat/x.html", "nl/questions/") that is noindexed."""
    p = url_path + "index.html" if url_path.endswith("/") or not url_path else url_path
    return p.endswith(".html") and p not in SKIP and not kept(p)


def noindexed_file(url_path):
    """True when the page file itself carries a noindex robots meta (any page, not just the folders above)."""
    f = ROOT / (url_path + "index.html" if url_path.endswith("/") or not url_path else url_path)
    return f.is_file() and re.search(r'<meta name="robots" content="[^"]*noindex', f.read_text(encoding="utf-8")) is not None


@functools.lru_cache(maxsize=None)
def gone(url_path):
    """Hidden by the rules above or already carrying a noindex meta (stubs, older noindexed languages)."""
    return hidden(url_path) or noindexed_file(url_path)


def alt_re(tag):
    # one alternate tag (html <link> or sitemap <xhtml:link>) with its leading whitespace; group 1 = target path
    return re.compile(r'\n?[ \t]*<' + tag + r' rel="alternate" hreflang="[^"]+" href="' + re.escape(SITE) + r'([^"]*)"\s*/?>')


def main():
    link_re, xlink_re = alt_re("link"), alt_re("xhtml:link")
    drop = lambda m: "" if gone(m.group(1)) else m.group(0)
    robots_re = re.compile(r'<meta name="robots" content="[^"]*">')
    marked = cleaned = 0
    files = [f for f in ROOT.rglob("*.html") if f.relative_to(ROOT).as_posix() not in SKIP and not f.relative_to(ROOT).parts[0].startswith(".")]
    for f in files:  # pass 1: mark hidden pages
        rel = f.relative_to(ROOT).as_posix()
        if hidden(rel):
            t = f.read_text(encoding="utf-8")
            t2 = robots_re.sub(ROBOTS, t, count=1) if robots_re.search(t) else t.replace("</head>", ROBOTS + "\n</head>", 1)
            marked += t2 != t
            if t2 != t:
                f.write_text(t2, encoding="utf-8")
    gone.cache_clear()
    for f in files:  # pass 2: kept pages drop hreflang to noindexed pages
        if not hidden(f.relative_to(ROOT).as_posix()):
            t = f.read_text(encoding="utf-8")
            t2 = link_re.sub(drop, t)
            cleaned += t2 != t
            if t2 != t:
                f.write_text(t2, encoding="utf-8")

    sm = ROOT / "sitemap.xml"
    s = sm.read_text(encoding="utf-8")
    urls = re.findall(r"[ \t]*<url>.*?</url>\n", s, flags=re.S)
    keep = [u for u in urls if not (lambda q: hidden(q) or noindexed_file(q))(re.search(r"<loc>" + re.escape(SITE) + r"([^<]*)</loc>", u).group(1))]
    s2 = s.replace("".join(urls), "".join(xlink_re.sub(drop, u) for u in keep)) if "".join(urls) in s else None
    assert s2 is not None, "sitemap <url> blocks are not contiguous; refusing to rewrite"
    if s2 != s:
        sm.write_text(s2, encoding="utf-8")
    print(f"noindex: pages marked={marked}, pages with hreflang cleaned={cleaned}, "
          f"sitemap urls {len(urls)} -> {len(keep)}")


if __name__ == "__main__":
    assert hidden("ar/saarat/x.html") and hidden("zh-Hans/questions/x.html") and hidden("de/guides.html")
    assert not hidden("questions/how-much-weight-do-you-gain-on-your-period.html") and not hidden("ar/pofu.html") and not hidden("ar/") and not hidden("tr/pofu.html")
    assert not hidden("nl/questions/") and not hidden("calories/peanut-butter.html") and hidden("calories/avocado.html")
    main()
