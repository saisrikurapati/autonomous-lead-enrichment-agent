"""Read public pages and choose the next link from the evidence so far."""
import re
from urllib.parse import urljoin, urlsplit, parse_qs

from bs4 import BeautifulSoup
from playwright.sync_api import Error

EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
PROFILE = re.compile(r"https://(?:[\w-]+\.)?linkedin\.com/in/[\w%-]+/?", re.I)
PEOPLE = re.compile(r"\b(founders?|co-founders?|ceo|cto|leadership)\b", re.I)


def read(page, url):
    for attempt in range(2):
        try:
            response = page.goto(url, timeout=20000, wait_until="domcontentloaded")
            if response and response.status >= 400:
                if response.status < 500:
                    raise ValueError(f"HTTP {response.status}")
                raise Error(f"HTTP {response.status}")
            page.wait_for_timeout(1200)
            if re.search("just a moment|access denied|captcha|verify you are human",
                         page.title(), re.I):
                raise ValueError("Access challenge")
            return BeautifulSoup(page.content(), "html.parser")
        except Error:
            if attempt:
                raise
            page.wait_for_timeout(1500)


def parse(soup, base, domain):
    links, profiles = {}, {}
    emails = set()
    for a in soup.select("a[href]"):
        href = a["href"]
        if href.startswith("mailto:"):
            emails.update(EMAIL.findall(href))
        url = urljoin(base, href).split("#")[0].split("?")[0]
        if PROFILE.fullmatch(url):
            profiles[url] = a.parent.get_text(" ", strip=True)[:200]
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.hostname not in (domain, "www." + domain):
            continue
        path = parts.path.lower().strip("/")
        if re.fullmatch(r"(?:(?:company|about|legal)/)?(about(-[a-z0-9]+)?|company|team|leadership|founders|contact(-us|-sales)?|pricing|careers|support|press(-media)?|legal|security|privacy(-policy)?)", path):
            links[url] = path

    for tag in soup.select("script,style,svg,noscript,nav,header,form,button"):
        tag.decompose()
    emails.update(EMAIL.findall(soup.get_text(" ", strip=True)))
    for tag in soup.select("footer"):
        tag.decompose()
    lines = list(dict.fromkeys(soup.stripped_strings))
    for i, line in enumerate(lines):
        if line.lower() in ("our investors", "individual investors"):
            lines = lines[:i]
            break
    emails.update(EMAIL.findall(" ".join(lines)))
    important = [i for i, line in enumerate(lines) if PEOPLE.search(line)]
    context = " ".join(" ".join(lines[max(0, i-3):i+4]) for i in important[:6])
    if not re.search(r"/(about|company|team|leadership|founders|press|careers)", base):
        context = ""
    return links, profiles, emails, " ".join(lines)[:1300], context[:1100]


def crawl(page, domain):
    pending = {"https://" + domain + "/": ""}
    visited, pages, errors, profiles, emails = set(), [], [], {}, set()

    def priority(url):
        path = pending[url]
        if re.fullmatch(r"team|leadership|founders|about.*|company", path.split("/")[-1]):
            return 0
        if path.endswith(("contact-us", "contact")):
            return 1
        if not emails and re.search("contact|support|security|legal|privacy", path):
            return 2
        return 3 if path == "pricing" else 4

    while pending and len(visited) < 5:
        url = min(pending, key=priority)
        visited.add(pending.pop(url))
        print("  Reading", url, flush=True)
        try:
            soup = read(page, url)
            if urlsplit(page.url).hostname not in (domain, "www." + domain):
                raise ValueError("Off-site redirect")
            links, social, found, body, people = parse(soup, page.url, domain)
            if len(body) < 50:
                raise ValueError("Too little text")
            pages.append(dict(url=page.url, text=body, people=people))
            emails.update(e.lower() for e in found if e.lower().endswith("@"+domain))
            profiles.update(social)
            for link, path in links.items():
                if path not in visited and path not in pending.values():
                    pending[link] = path
            if people and emails and len(pages) >= 3:
                break
        except Exception as exc:
            errors.append(f"{url} | {str(exc).splitlines()[0]}")
    return dict(pages=pages, emails=sorted(emails), profiles=profiles, warnings=errors)


def search_profile(page, name, domain):
    from urllib.parse import urlencode
    query = urlencode({"q": f'site:linkedin.com/in/ "{name}" {domain.split(".")[0]}'})
    soup = read(page, "https://html.duckduckgo.com/html/?" + query)
    for link in soup.select(".result__a"):
        href = link["href"]
        url = parse_qs(urlsplit(href).query).get("uddg", [href])[0].split("?")[0]
        title = link.get_text(" ", strip=True).lower()
        if PROFILE.fullmatch(url) and name.lower() in title and domain.split(".")[0] in title:
            return url
    return None
