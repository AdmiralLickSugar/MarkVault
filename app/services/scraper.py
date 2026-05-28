import hashlib
import os
import re
import httpx
from ..config import Config

PLATFORM_COLORS = {
    "Windows": "#0078D4",
    "macOS": "#000000",
    "Android": "#3DDC84",
    "iOS": "#000000",
    "Linux": "#F05030",
    "跨平台": "#7C3AED",
}

UA = "MarkVault/1.0 (self-hosted app manager)"


def generate_letter_icon(app_name: str, platform: str, size: int = 128) -> str:
    letter = app_name.strip()[0].upper() if app_name.strip() else "?"
    bg_color = PLATFORM_COLORS.get(platform, "#6366F1")
    name_hash = hashlib.md5(app_name.encode()).hexdigest()[:6]
    filename = f"{name_hash}.svg"
    icon_dir = os.path.join(Config.STATIC_DIR, "icons")
    os.makedirs(icon_dir, exist_ok=True)
    filepath = os.path.join(icon_dir, filename)
    if not os.path.exists(filepath):
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}">
  <rect width="{size}" height="{size}" rx="{size // 4}" fill="{bg_color}"/>
  <text x="{size // 2}" y="{size // 2}" text-anchor="middle" dy=".1em"
        font-family="Arial,sans-serif" font-size="{size // 2}" font-weight="bold"
        fill="#ffffff">{letter}</text>
</svg>"""
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(svg)
    return f"/static/icons/{filename}"


# ── Wikipedia ──────────────────────────────────────────────

async def _wikipedia_search(query: str, lang: str) -> str:
    """Search Wikipedia (zh or en) and return the intro extract."""
    api_url = f"https://{lang}.wikipedia.org/w/api.php"
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.get(
                api_url,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "format": "json",
                    "srlimit": 1,
                },
                headers={"User-Agent": UA},
            )
            if r.status_code != 200:
                return ""
            results = r.json().get("query", {}).get("search", [])
            if not results:
                return ""
            # Reject if page title is unrelated to query (e.g. 'CC-Switch' → 'Nintendo Switch')
            title = results[0].get("title", "")
            if title and not _names_overlap(query, title):
                return ""
            page_id = results[0]["pageid"]

            r2 = await client.get(
                api_url,
                params={
                    "action": "query",
                    "prop": "extracts",
                    "exintro": 1,
                    "explaintext": 1,
                    "pageids": page_id,
                    "format": "json",
                    "exlimit": 1,
                },
                headers={"User-Agent": UA},
            )
            if r2.status_code != 200:
                return ""
            pages = r2.json().get("query", {}).get("pages", {})
            page = pages.get(str(page_id), {})
            extract = page.get("extract", "")
            if not extract:
                return ""
            if len(extract) > 500:
                # Try sentence endings first, then paragraph break
                for needle in ("。", ". ", ".\n", "\n\n"):
                    cutoff = extract.rfind(needle, 0, 500)
                    if cutoff > 100:
                        extract = extract[: cutoff + 1]
                        return extract
                extract = extract[:497] + "..."
            return extract
    except Exception:
        return ""


# ── Baidu Baike ────────────────────────────────────────────

async def _baidu_baike_abstract(query: str) -> str:
    """Search Baidu Baike and return the intro abstract."""
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            r = await client.get(
                "https://baike.baidu.com/api/search",
                params={"word": query, "pn": 0, "rn": 1},
                headers={"User-Agent": UA, "Referer": "https://baike.baidu.com/"},
            )
            if r.status_code != 200:
                return ""
            data = r.json()
            results = data.get("searchResult", [])
            if not results:
                return ""
            # Reject if display name is unrelated to query
            display_name = results[0].get("display", "")
            if display_name and not _names_overlap(query, display_name):
                return ""
            lemma_url = results[0].get("link", "")
            if not lemma_url:
                return ""

            r2 = await client.get(lemma_url, headers={"User-Agent": UA})
            if r2.status_code != 200:
                return ""
            html = r2.text

            # Extract meta description first (cleanest summary)
            m = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', html)
            if m:
                desc = m.group(1)
            else:
                # Fallback: extract lemma-summary div
                m = re.search(
                    r'<div[^>]*class="[^"]*lemma-summary[^"]*"[^>]*>(.*?)</div>',
                    html, re.DOTALL,
                )
                if m:
                    desc = re.sub(r"<[^>]+>", "", m.group(1)).strip()
                else:
                    return ""

            if not desc:
                return ""
            # Decode common HTML entities
            desc = desc.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            desc = desc.replace("&quot;", '"').replace("&nbsp;", " ").replace("&#034;", '"')

            if len(desc) > 500:
                for needle in ("。", "；", "\n"):
                    cutoff = desc.rfind(needle, 0, 500)
                    if cutoff > 100:
                        desc = desc[: cutoff + 1]
                        return desc
                desc = desc[:497] + "..."
            return desc
    except Exception:
        return ""


# ── GitHub ─────────────────────────────────────────────────

async def _github_search_repo(query: str) -> dict | None:
    """Search GitHub for a repository. Returns repo info or None."""
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.get(
                "https://api.github.com/search/repositories",
                params={"q": query, "sort": "stars", "per_page": 1, "order": "desc"},
                headers={"User-Agent": UA, "Accept": "application/vnd.github.v3+json"},
            )
            if r.status_code != 200:
                return None
            data = r.json()
            items = data.get("items", [])
            if not items:
                return None
            repo = items[0]
            return {
                "full_name": repo.get("full_name", ""),
                "description": repo.get("description") or "",
                "homepage": repo.get("homepage") or "",
                "topics": repo.get("topics", []),
                "stars": repo.get("stargazers_count", 0),
                "owner_avatar_url": repo.get("owner", {}).get("avatar_url", ""),
            }
    except Exception:
        return None


async def _github_readme_domain(app_name: str, full_name: str) -> str | None:
    """Extract a domain matching the app name from the GitHub repo's README.
    E.g. for 'CC-Switch', looks for ccswitch.io / ccswitch.com in README links."""
    import base64
    from urllib.parse import urlparse

    clean_name = re.sub(r"[^a-zA-Z0-9]", "", app_name.lower())
    if not clean_name or len(clean_name) < 2:
        return None

    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.get(
                f"https://api.github.com/repos/{full_name}/readme",
                headers={"User-Agent": UA, "Accept": "application/vnd.github.v3+json"},
            )
            if r.status_code != 200:
                return None
            content = base64.b64decode(r.json().get("content", "")).decode("utf-8", errors="ignore")

            urls = re.findall(r"https?://[^\s<>\"')\]]+", content)
            for url in urls:
                try:
                    domain = urlparse(url).netloc.lower()
                    if domain.startswith("www."):
                        domain = domain[4:]
                    domain_clean = re.sub(r"[^a-zA-Z0-9]", "", domain.split(".")[0] if "." in domain else domain)
                    if clean_name in domain_clean or domain_clean in clean_name:
                        return urlparse(url).netloc
                except Exception:
                    continue

            # Fallback: find bare domains (no http prefix) matching the app name
            bare = re.findall(
                r"(?:^|[\s(\[\]\"])((?:www\.)?" + re.escape(clean_name) + r"\.[a-z]{2,}(?:\.[a-z]{2,})?)(?:[/\s)\]\"]|$)",
                content, re.IGNORECASE,
            )
            if bare:
                return bare[0].lower()
    except Exception:
        pass
    return None


async def _github_readme_zh_abstract(app_name: str, full_name: str) -> str | None:
    """Extract the first paragraph that mentions the app name from a Chinese README variant."""
    import base64

    zh_names = [
        "README_zh.md", "README.zh.md", "README.zh-CN.md",
        "README.zh_CN.md", "README.cn.md", "readme_zh.md",
        "README_ZH.md", "readme.zh.md", "README_zh-CN.md",
        "README_CN.md", "readme.cn.md",
    ]
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            for name in zh_names:
                r = await client.get(
                    f"https://api.github.com/repos/{full_name}/contents/{name}",
                    headers={"User-Agent": UA, "Accept": "application/vnd.github.v3+json"},
                )
                if r.status_code != 200:
                    continue
                content = base64.b64decode(r.json().get("content", "")).decode("utf-8", errors="ignore")

                # Strip YAML frontmatter
                content = re.sub(r"^---\n.*?\n---\n", "", content, flags=re.DOTALL)
                # Strip markdown headers (keep text after # on same line)
                content = re.sub(r"^#{1,6}\s+", "", content, flags=re.MULTILINE)
                # Strip images / badges / links
                content = re.sub(r"!\[.*?\]\(.*?\)", "", content)
                content = re.sub(r"\[([^\]]*)\]\([^\)]*\)", r"\1", content)
                # Strip HTML comments and tags
                content = re.sub(r"<!--.*?-->", "", content, flags=re.DOTALL)
                content = re.sub(r"<[^>]+>", "", content)
                # Normalize whitespace
                content = re.sub(r"\n{3,}", "\n\n", content)

                # Build search patterns from app name
                app_lower = app_name.lower().strip()
                clean_name = re.sub(r"[^a-zA-Z0-9]", "", app_lower)
                words = [w for w in re.findall(r"[a-zA-Z0-9一-鿿]{2,}", app_lower) if w]

                # Find first paragraph that mentions the app AND has Chinese sentence(s)
                for para in content.split("\n\n"):
                    para = para.strip()
                    if len(para) < 80:
                        continue
                    # Skip pipe-delimited navigation/language lines
                    if para.count("|") >= 2 and len(para) < 200:
                        continue
                    # Must contain Chinese + sentence-ending punctuation
                    if not re.search(r"[一-鿿]", para):
                        continue
                    if not re.search(r"[。！？]", para):
                        continue
                    # Skip sponsor/advertisement paragraphs
                    if "赞助" in para and ("本项目" in para or "优惠" in para or "注册" in para):
                        continue
                    # Must mention the app name in some recognizable form
                    para_lower = para.lower()
                    para_clean = re.sub(r"[^a-zA-Z0-9]", "", para_lower)
                    if app_lower not in para_lower and clean_name not in para_clean:
                        # Check word-level: at least 2/3 of name words appear
                        if len(words) >= 2:
                            found = sum(1 for w in words if w in para_lower)
                            if found < len(words) * 2 / 3:
                                continue
                        elif words:
                            if words[0] not in para_lower:
                                continue
                    # Found the right paragraph
                    if len(para) > 2000:
                        cutoff = para.rfind("。", 0, 2000)
                        if cutoff > 500:
                            para = para[: cutoff + 1]
                        else:
                            para = para[:1997] + "..."
                    return para
                return None
    except Exception:
        pass
    return None


# ── DuckDuckGo (English fallback) ──────────────────────────

async def _ddg_abstract(query: str) -> str:
    """Query DuckDuckGo Instant Answer API for an English abstract."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_html": 1, "skip_disambig": 1},
                headers={"User-Agent": UA},
            )
            if r.status_code != 200:
                return ""
            data = r.json()
            abstract = (data.get("Abstract") or "").strip()
            if abstract and len(abstract) > 500:
                for needle in (". ", ".\n", "\n\n"):
                    cutoff = abstract.rfind(needle, 0, 500)
                    if cutoff > 100:
                        abstract = abstract[: cutoff + 1]
                        return abstract
                abstract = abstract[:497] + "..."
            return abstract
    except Exception:
        return ""


# ── iTunes App Store ────────────────────────────────────────

def _name_match_score(query: str, result_name: str) -> int:
    """Return 0-100 indicating how well the iTunes result matches the search query.
    Rejects clearly unrelated results (e.g. searching 'WeGame' returns '掌上英雄联盟').
    """
    q = query.lower().strip()
    r = result_name.lower().strip()
    if not q or not r:
        return 0

    # Exact match
    if q == r:
        return 100

    # Query is contained in result (e.g. 'QQ音乐' → 'QQ音乐 HD') — safe
    if q in r:
        return 85
    # Result is subset of query ('Visual Code' → 'Visual Studio Code') — treat as suspicious,
    # fall through to word-overlap check which penalizes missing words

    # Word-level overlap for multi-word / CJK names
    q_words = set(re.findall(r"[\w一-鿿]+", q))
    r_words = set(re.findall(r"[\w一-鿿]+", r))
    if q_words and r_words:
        overlap = q_words & r_words
        if overlap:
            score = len(overlap) / max(len(q_words), len(r_words))
            return int(score * 70) + 15  # 15-85 range

    return 0


def _names_overlap(a: str, b: str) -> bool:
    """Quick relevance check: do two names likely refer to the same thing?
    Used to reject unrelated Wikipedia/Baidu Baike search results."""
    a, b = a.lower().strip(), b.lower().strip()
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    a_words = set(re.findall(r"[\w一-鿿]+", a))
    b_words = set(re.findall(r"[\w一-鿿]+", b))
    if not a_words:
        return False
    overlap = a_words & b_words
    return len(overlap) / len(a_words) > 0.5


def _tokenize_name(name: str) -> set:
    """Split a name into tokens, respecting case boundaries and ASCII-CJK boundaries.
    'QQMusic' → {'qq', 'music'}, 'QQ音乐' → {'qq', '音乐'}"""
    s = name.strip()
    # camelCase: "myApp" → "my App"
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    # Acronyms: "QQMusic" → "QQ Music"
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    # ASCII-CJK boundary both ways
    s = re.sub(r"(?<=[a-zA-Z])(?=[一-鿿])", " ", s)
    s = re.sub(r"(?<=[一-鿿])(?=[a-zA-Z])", " ", s)
    return {t.lower() for t in s.split() if len(t) >= 2}


async def find_canonical_name(app_name: str) -> str | None:
    """Search iTunes for a canonical (usually Chinese) name with relaxed matching.
    Used to merge apps that have different names across platforms (e.g. QQMusic vs QQ音乐).
    Returns the iTunes track name if it shares tokens with the query, or None."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                "https://itunes.apple.com/search",
                params={
                    "term": app_name,
                    "country": "cn",
                    "entity": "software",
                    "limit": 3,
                },
                headers={"User-Agent": UA},
            )
            if r.status_code != 200:
                return None
            results = r.json().get("results", [])
            if not results:
                return None

            q_lower = app_name.lower().strip()
            q_tokens = _tokenize_name(app_name)

            for item in results:
                track_name = item.get("trackName", "").strip()
                if not track_name or track_name.lower() == q_lower:
                    continue

                r_lower = track_name.lower()
                # Direct substring containment: catches CJK abbreviations
                # e.g. "易云音乐" ⊂ "网易云音乐"
                if q_lower in r_lower or r_lower in q_lower:
                    return track_name

                if not q_tokens:
                    continue
                r_tokens = _tokenize_name(track_name)
                if not r_tokens:
                    continue
                overlap = q_tokens & r_tokens
                # At least 25% token overlap to consider it the same app
                if overlap and len(overlap) / max(len(q_tokens), len(r_tokens)) >= 0.25:
                    return track_name

                # Token-level containment: handles lowercase ASCII vs CJK names
                # e.g. "qqmusic" token contains "qq" token from "QQ音乐"
                matched = 0
                for qt in q_tokens:
                    for rt in r_tokens:
                        if len(qt) >= 3 and len(rt) >= 2 and (qt in rt or rt in qt):
                            matched += 1
                            break
                if matched and matched > len(q_tokens) * 0.5:
                    return track_name

            return None
    except Exception:
        return None


async def search_itunes(app_name: str, country: str = "cn") -> dict | None:
    """Search iTunes Store for app info. Returns dict with icon/description, or None if no good match."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                "https://itunes.apple.com/search",
                params={
                    "term": app_name,
                    "country": country,
                    "entity": "software",
                    "limit": 5,
                },
                headers={"User-Agent": UA},
            )
            if r.status_code != 200:
                return None
            data = r.json()
            results = data.get("results", [])
            if not results:
                return None

            # Pick best match by score
            best = None
            best_score = 0
            for item in results:
                name = item.get("trackName", "")
                score = _name_match_score(app_name, name)
                if score > best_score:
                    best_score = score
                    best = item

            # Require meaningful overlap to accept iTunes result
            if not best or best_score < 70:
                return None

            return {
                "name": best.get("trackName", ""),
                "icon_url": best.get("artworkUrl512", ""),
                "description": best.get("description", ""),
                "seller": best.get("sellerName", ""),
                "track_url": best.get("trackViewUrl", ""),
            }
    except Exception:
        return None


# ── Main scrape API ────────────────────────────────────────

async def scrape_app_info(app_name: str, platform: str = "") -> str:
    """
    Scrape app description. Priority:
    1. iTunes App Store (most accurate, no ambiguity)
    2. GitHub (best for open-source tools)
    3. Baidu Baike + Chinese Wikipedia (works in China)
    """
    # 1) iTunes App Store — keep full description, Apple formats it well
    itunes = await search_itunes(app_name)
    if itunes and itunes.get("description"):
        desc = itunes["description"]
        if len(desc) > 2000:
            cutoff = desc.rfind("\n\n", 0, 2000)
            if cutoff > 500:
                desc = desc[:cutoff]
            else:
                desc = desc[:1997] + "..."
        return desc

    # 2) Baidu Baike + Chinese Wikipedia (richer Chinese content for mainstream apps)
    for q in [app_name, f"{app_name} 软件"]:
        desc = await _baidu_baike_abstract(q)
        if desc:
            return desc
        desc = await _wikipedia_search(q, "zh")
        if desc:
            return desc

    # 3) GitHub (last resort for niche/hardcore tools not covered above)
    gh = await _github_search_repo(app_name)
    if gh:
        # Try Chinese README variant first
        zh = await _github_readme_zh_abstract(app_name, gh["full_name"])
        if zh:
            return zh
        # Fall back to repo description
        if gh.get("description"):
            desc = gh["description"]
            if len(desc) > 500:
                desc = desc[:497] + "..."
            return desc

    return ""


# ── Icon scraping (Wikidata favicon → Wikipedia image → domain guess) ──

async def _wikipedia_wikidata_id(query: str, lang: str) -> str | None:
    """Search Wikipedia and return the Wikidata item ID (e.g. Q508253)."""
    api_url = f"https://{lang}.wikipedia.org/w/api.php"
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.get(
                api_url,
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": query,
                    "gsrlimit": 1,
                    "prop": "pageprops",
                    "ppprop": "wikibase_item",
                    "format": "json",
                },
                headers={"User-Agent": UA},
            )
            if r.status_code != 200:
                return None
            pages = r.json().get("query", {}).get("pages", {})
            for page in pages.values():
                title = page.get("title", "")
                if title and not _names_overlap(query, title):
                    continue
                wb_id = page.get("pageprops", {}).get("wikibase_item")
                if wb_id:
                    return wb_id
    except Exception:
        pass
    return None


async def _wikidata_official_website(wikidata_id: str) -> str | None:
    """Get the official website URL (P856) from a Wikidata entity."""
    try:
        url = f"https://www.wikidata.org/wiki/Special:EntityData/{wikidata_id}.json"
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(url, headers={"User-Agent": UA})
            if r.status_code != 200:
                return None
            data = r.json()
            claims = data.get("entities", {}).get(wikidata_id, {}).get("claims", {})
            for p856 in claims.get("P856", []):
                site = p856.get("mainsnak", {}).get("datavalue", {}).get("value", "")
                if site and site.startswith("http"):
                    return site
    except Exception:
        pass
    return None


async def _domain_favicon(domain: str) -> str | None:
    """Try to get the best available favicon/icon from a domain."""
    async with httpx.AsyncClient(timeout=8) as client:
        # apple-touch-icon is usually the highest quality app icon
        for path in ["/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"]:
            try:
                r = await client.head(
                    f"https://{domain}{path}", headers={"User-Agent": UA}
                )
                if r.status_code == 200:
                    ct = r.headers.get("content-type", "").lower()
                    if "text/html" not in ct:
                        return f"https://{domain}{path}"
            except Exception:
                continue

        # favicon.ico as fallback
        try:
            r = await client.head(
                f"https://{domain}/favicon.ico", headers={"User-Agent": UA}
            )
            if r.status_code == 200:
                ct = r.headers.get("content-type", "").lower()
                if "text/html" not in ct:
                    return f"https://{domain}/favicon.ico"
        except Exception:
            pass

    # Google Favicons as reliable last-resort for this domain
    try:
        favicon = f"https://www.google.com/s2/favicons?domain={domain}&sz=128"
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(favicon, headers={"User-Agent": UA})
            if r.status_code == 200 and len(r.content) > 1000:
                return favicon
    except Exception:
        pass

    # Last resort: fetch homepage HTML and parse <link rel="icon"> tags
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            r = await client.get(f"https://{domain}/", headers={"User-Agent": UA})
            if r.status_code == 200:
                html = r.text
                # Match <link rel="icon" href="..."> or <link rel="apple-touch-icon" href="...">
                for m in re.finditer(
                    r'<link\s+[^>]*rel=["\'](?:icon|shortcut icon|apple-touch-icon(?:-precomposed)?)["\'][^>]*href=["\']([^"\']+)["\']',
                    html, re.IGNORECASE,
                ):
                    href = m.group(1)
                    if href.startswith("//"):
                        href = "https:" + href
                    elif href.startswith("/"):
                        href = f"https://{domain}{href}"
                    elif not href.startswith("http"):
                        href = f"https://{domain}/{href}"
                    return href
                # Also try reversed order: href before rel
                for m in re.finditer(
                    r'<link\s+[^>]*href=["\']([^"\']+)["\'][^>]*rel=["\'](?:icon|shortcut icon|apple-touch-icon(?:-precomposed)?)["\']',
                    html, re.IGNORECASE,
                ):
                    href = m.group(1)
                    if href.startswith("//"):
                        href = "https:" + href
                    elif href.startswith("/"):
                        href = f"https://{domain}{href}"
                    elif not href.startswith("http"):
                        href = f"https://{domain}/{href}"
                    return href
    except Exception:
        pass

    return None


async def _wikipedia_image(query: str, lang: str) -> str | None:
    """Search Wikipedia and return the main page image thumbnail."""
    api_url = f"https://{lang}.wikipedia.org/w/api.php"
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            r = await client.get(
                api_url,
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": query,
                    "gsrlimit": 1,
                    "prop": "pageimages",
                    "pithumbsize": 128,
                    "format": "json",
                },
                headers={"User-Agent": UA},
            )
            if r.status_code != 200:
                return None
            pages = r.json().get("query", {}).get("pages", {})
            for page in pages.values():
                title = page.get("title", "")
                if title and not _names_overlap(query, title):
                    continue
                thumb = page.get("thumbnail", {})
                src = thumb.get("source")
                if src and int(thumb.get("width", 0)) > 20:
                    return src
    except Exception:
        pass
    return None


async def scrape_icon_url(app_name: str) -> str | None:
    """
    Try to get an icon URL. Priority:
    1. iTunes App Store → 512x512 artwork (highest quality, no ambiguity)
    2. Wikidata official website → domain favicon
    3. Wikipedia page image (article's main image, usually logo)
    4. Best-guess domain favicons (last resort)
    """
    # 1) iTunes App Store
    itunes = await search_itunes(app_name)
    if itunes and itunes.get("icon_url"):
        return itunes["icon_url"]
    has_cjk = bool(re.search(r"[一-鿿぀-ゟ가-힯]", app_name))
    from urllib.parse import urlparse

    # 1) Wikidata → official website → favicon
    lang_order = [("zh", [app_name, f"{app_name} 软件"]), ("en", [app_name, f"{app_name} software"])]
    if not has_cjk:
        lang_order = [("en", [app_name, f"{app_name} software"]), ("zh", [app_name])]

    for lang, queries in lang_order:
        for q in queries:
            wb_id = await _wikipedia_wikidata_id(q, lang)
            if not wb_id:
                continue
            site = await _wikidata_official_website(wb_id)
            if not site:
                continue
            domain = urlparse(site).netloc
            if domain:
                fav = await _domain_favicon(domain)
                if fav:
                    return fav

    # 2) Wikipedia page image (fallback)
    for lang, queries in lang_order:
        for q in queries:
            img = await _wikipedia_image(q, lang)
            if img:
                return img

    # 3) GitHub → homepage → favicon, or README domain match
    gh = await _github_search_repo(app_name)
    if gh:
        # Try repo homepage first
        if gh.get("homepage"):
            domain = urlparse(gh["homepage"]).netloc
            if domain:
                fav = await _domain_favicon(domain)
                if fav:
                    return fav
        # No homepage — extract domain matching app name from README
        domain = await _github_readme_domain(app_name, gh["full_name"])
        if domain:
            fav = await _domain_favicon(domain)
            if fav:
                return fav

    return None
