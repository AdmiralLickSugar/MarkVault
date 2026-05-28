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
            if len(extract) > 300:
                cutoff = extract.rfind("。", 0, 300)
                if cutoff < 80:
                    cutoff = extract.rfind(".", 0, 300)
                if cutoff > 80:
                    extract = extract[: cutoff + 1]
                else:
                    extract = extract[:297] + "..."
            return extract
    except Exception:
        return ""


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
            if abstract and len(abstract) > 300:
                cutoff = abstract.rfind(".", 0, 300)
                if cutoff > 80:
                    abstract = abstract[: cutoff + 1]
                else:
                    abstract = abstract[:297] + "..."
            return abstract
    except Exception:
        return ""


# ── Main scrape API ────────────────────────────────────────

async def scrape_app_info(app_name: str, platform: str = "") -> str:
    """
    Scrape app description. Priority:
    1. Chinese Wikipedia  (best zh content)
    2. English Wikipedia  (structured, often better than DDG)
    3. DuckDuckGo         (English fallback, draws from Wikipedia)
    """
    has_cjk = bool(re.search(r"[一-鿿぀-ゟ가-힯]", app_name))

    # ── Chinese Wikipedia ──
    zh_queries = [app_name]
    if has_cjk:
        zh_queries.append(f"{app_name} 软件")
    else:
        zh_queries.append(f"{app_name} 软件")
    for q in zh_queries:
        desc = await _wikipedia_search(q, "zh")
        if desc:
            return desc

    # ── English Wikipedia ──
    for q in [app_name, f"{app_name} software"]:
        desc = await _wikipedia_search(q, "en")
        if desc:
            return desc

    # ── DuckDuckGo (English) ──
    return await _ddg_abstract(app_name)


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
                    return f"https://{domain}{path}"
            except Exception:
                continue

        # favicon.ico as fallback
        try:
            r = await client.head(
                f"https://{domain}/favicon.ico", headers={"User-Agent": UA}
            )
            if r.status_code == 200:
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
    1. Wikidata official website → domain favicon (most reliable: same as app icon)
    2. Wikipedia page image (article's main image, usually logo)
    3. Best-guess domain favicons (last resort)
    """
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

    # 3) Best-guess domain favicons (last resort)
    clean = re.sub(r"[^a-zA-Z0-9]", "", app_name.lower())
    if clean and len(clean) >= 2:
        for domain in [f"{clean}.com", f"{clean}.cn", f"{clean}.io", f"{clean}.net"]:
            fav = await _domain_favicon(domain)
            if fav:
                return fav

    return None
