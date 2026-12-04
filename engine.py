"""Ingest licensed SEO evidence and query the Supabase RAG API."""
import argparse
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from urllib.robotparser import RobotFileParser

from preprocessing import clean_text

BASE = "https://developers.google.com"
ROOT = Path(__file__).resolve().parent
SOURCES = json.loads((ROOT / "data/sources.json").read_text())
API = os.environ.get("SEO_ENGINE_URL", "https://nviglxcxpcimjuroiwoj.supabase.co/functions/v1/seo-engine").rstrip("/")
AGENT = "SEOIntelligenceEngine/1.0"


class PolicyExcluded(Exception):
    """The source must be withdrawn from retrieval."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GoogleArticle(HTMLParser):
    """Collect article text, while skipping assets, code examples and UI."""
    void = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    skip = {"script", "style", "nav", "figure", "pre", "devsite-code", "devsite-toc", "button", "svg", "iframe", "noscript", "template"}
    blocks = {"h1", "h2", "h3", "h4", "p", "li", "dt", "dd", "br", "tr", "td", "th"}

    def __init__(self):
        super().__init__()
        self.frames = []
        self.article = []
        self.footer = []
        self.heading = []
        self.canonical = None
        self.restricted = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonical = attrs.get("href")
        if tag == "meta" and (attrs.get("name") or "").lower() in {"robots", "google-extended"}:
            self.restricted |= bool(re.search(r"\b(noai|noindex|nosnippet|none)\b|\bmax-snippet\s*:\s*(?:0|[1-9]\d*)\b", (attrs.get("content") or "").lower()))
        role = self.frames[-1][1] if self.frames else ""
        if tag == "div" and "devsite-article-body" in (attrs.get("class") or "").split():
            role = "article"
        elif tag == "devsite-content-footer":
            role = "footer"
        elif role in {"article", "title"} and (tag in self.skip or "data-nosnippet" in attrs
              or "hidden" in attrs or "nocontent" in (attrs.get("class") or "").split()):
            role = "skip"
        elif role == "article" and tag == "h1":
            role = "title"
        if role in {"article", "title"} and tag in self.blocks:
            self.article.append(" ")
        if tag not in self.void:
            self.frames.append((tag, role))

    def handle_endtag(self, tag):
        if self.frames and self.frames[-1][1] in {"article", "title"} and tag in self.blocks:
            self.article.append(" ")
        for i in range(len(self.frames)-1,-1,-1):
            if self.frames[i][0] == tag:
                del self.frames[i:]
                break

    def handle_data(self, data):
        role = self.frames[-1][1] if self.frames else ""
        if role in {"article", "title"}:
            self.article.append(data)
        if role == "title":
            self.heading.append(data)
        if role == "footer":
            self.footer.append(data)


def get(url, timeout=22):
    for attempt in range(3):
        try:
            with build_opener(NoRedirect()).open(Request(url, headers={"User-Agent": AGENT}), timeout=timeout) as response:
                data = response.read(6_000_001)
                if len(data) > 6_000_000:
                    raise ValueError("Source is too large")
                return data.decode("utf-8"), response.headers
        except (TimeoutError, URLError) as error:
            if isinstance(error, HTTPError) and error.code not in {429, 500, 502, 503, 504}:
                raise
            if attempt == 2:
                raise
            retry = error.headers.get("Retry-After", "") if isinstance(error, HTTPError) else ""
            if retry and (not retry.isdigit() or int(retry) > 30):
                raise
            time.sleep(max(2 ** attempt, int(retry or 0)))


def chunk(text, max_chars=960, overlap_words=22):
    words = text.split()
    start = 0
    while start < len(words):
        end, size = start, 0
        while end < len(words) and (size + len(words[end]) + 1 <= max_chars or end == start):
            size += len(words[end]) + 1
            end += 1
        yield " ".join(words[start:end])
        if end == len(words):
            break
        start = max(start + 1, end - min(overlap_words, (end - start) // 4))


def article(url, html, headers):
    page = GoogleArticle()
    page.feed(html)
    footer = clean_text(" ".join(page.footer))
    if not re.search(r"content of this page is licensed under the Creative Commons Attribution 4\.0 License", footer, re.I):
        raise PolicyExcluded("No explicit CC BY 4.0 notice")
    if page.restricted or re.search(r"\b(noai|noindex|nosnippet|none)\b|\bmax-snippet\s*:\s*(?:0|[1-9]\d*)\b", headers.get("X-Robots-Tag", "").lower()):
        raise PolicyExcluded("Publisher reuse or preview directive present")
    if not page.canonical:
        raise ValueError("Canonical URL missing from article")
    canonical = urlsplit(page.canonical)
    if canonical.scheme != "https" or canonical.netloc != "developers.google.com" or BASE + canonical.path != url:
        raise PolicyExcluded("Canonical refers to a different page")
    title = clean_text("".join(page.heading))
    content = clean_text("".join(page.article))
    if not title or len(content) < 200:
        raise ValueError("Article extraction failed")
    if len(content) > 29500:
        # Store a bounded excerpt after removing page layout and code.
        content = content[:29500].rsplit(" ", 1)[0]
    parts = list(chunk(content))
    if len(parts) > 44:
        raise ValueError("Article exceeds chunk budget")
    if any(len(part) > 1200 for part in parts):
        raise ValueError("Source contains an oversized token")
    modified = re.search(r"Last updated (\d{4}-\d{2}-\d{2}) UTC", footer)
    return {"url":url,"title":title,"content":content,"license":"CC BY 4.0",
            "updated_at":modified.group(1) if modified else None,"chunks":parts}


def oidc_token():
    bootstrap = os.getenv("SEO_INGEST_TOKEN")
    if bootstrap:
        return bootstrap
    url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    sep = "&" if "?" in url else "?"
    req = Request(url + sep + urlencode({"audience":"seo-engine:nviglxcxpcimjuroiwoj"}),
                  headers={"Authorization":"Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]})
    with urlopen(req, timeout=15) as response:
        return json.load(response)["value"]


def api(route, payload, token=None):
    req = Request(API + "/" + route, json.dumps(payload).encode(), {"Content-Type":"application/json"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    opener = build_opener(NoRedirect())
    for attempt in range(3):
        try:
            with opener.open(req, timeout=65) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code in {502, 503, 504, 546} and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"{route} returned HTTP {error.code}") from None


def publish(doc):
    token = oidc_token()
    outcome = api("ingest",doc,token)
    if outcome["status"] != "retry_with_chunks":
        return outcome
    def embed_part(part):
        return api("embed", {"text":doc["title"] + ". " + part},token)["embedding"]

    with ThreadPoolExecutor(max_workers=3) as pool:
        vectors = list(pool.map(embed_part,doc["chunks"]))
    return api("ingest",{**doc,"vectors":vectors},oidc_token())


def ingest(dry_run=False):
    robots = RobotFileParser()
    robots.parse(get(BASE + "/robots.txt")[0].splitlines())
    delay = max(1, robots.crawl_delay(AGENT) or 0)
    failed = 0
    stored = 0
    for path in SOURCES["licensed_paths"]:
        url = BASE + "/search/" + path
        time.sleep(delay)
        try:
            try:
                if not robots.can_fetch(AGENT, url) or not robots.can_fetch("Google-Extended", url):
                    raise PolicyExcluded("robots.txt restriction")
                html, headers = get(url + "?hl=en")
                doc = article(url,html,headers)
            except HTTPError as error:
                if error.code not in {301, 302, 303, 307, 308, 401, 403, 404, 410, 451}:
                    raise
                if error.code in {301, 302, 303, 307, 308}:
                    target = urlsplit(error.headers.get("Location",""))
                    if target.scheme == "https" and target.netloc == "developers.google.com" and target.path == urlsplit(url).path:
                        html, headers = get(url)
                        doc = article(url,html,headers)
                    else:
                        doc = {"url":url,"state":"withdraw"}
                else:
                    doc = {"url":url,"state":"withdraw"}
            except PolicyExcluded as error:
                print(f"{path}: {error}", flush=True)
                doc = {"url":url,"state":"withdraw"}
            if "chunks" in doc:
                stored += 1
            result = publish(doc) if not dry_run else {"status":"eligible" if "chunks" in doc else "withdrawn"}
            print(f"{path}: {result['status']} ({len(doc.get('chunks', []))} chunks)", flush=True)
        except (RuntimeError, ValueError, URLError, TimeoutError) as error:
            print(f"{path}: {type(error).__name__}: {error}", file=sys.stderr,flush=True)
            failed += 1
    return int(bool(failed) or stored == 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command",required=True)
    commands.add_parser("ingest").add_argument("--dry-run",action="store_true")
    for name in ("search","answer"):
        commands.add_parser(name).add_argument("question")
    commands.add_parser("catalog")
    args = parser.parse_args()
    if args.command == "ingest":
        return ingest(args.dry_run)
    if args.command == "catalog":
        print(json.dumps(SOURCES["reference_only"],indent=2))
    else:
        print(json.dumps(api(args.command,{"query":args.question}),indent=2,ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
