"""Run python main.py for the three assignment domains."""
import argparse
import json
import os
import re
from contextlib import suppress
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import Error, sync_playwright
from pydantic import ValidationError

from browser import crawl, search_profile
from extract import Lead, Person, extract

TARGETS = ["postman.com", "supabase.com", "vapi.ai"]


def save(path: Path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def leaders(pages, team):
    """Recover explicit titles like 'Jane Doe, Example's CEO and co-founder'."""
    evidence = " ".join(p["people"] for p in pages)
    pattern = r"\b([A-Z][a-z]+ [A-Z][a-z]+), (?:[\w.-]+['’]s )?(CEO(?: and co-founder)?|CTO)\b"
    people = {p.name.lower(): p for p in team}
    for name, role in re.findall(pattern, evidence):
        people[name.lower()] = Person(name=name, role=role)
    return list(people.values())[:5]


def enrich(page, domain: str, data: dict, search: bool) -> dict:
    pages = data["pages"]
    row = dict(domain=domain, status="partial", overview=None, audience=None,
               emails=data["emails"], team=[], confidence=0.0,
               sources=[p["url"] for p in pages], warnings=data["warnings"], usage=None)
    if not pages:
        row["status"] = "failed"
        return row
    try:
        raw, row["usage"] = extract(domain, pages)
        lead = Lead.model_validate_json(raw)
    except ValidationError:
        row["warnings"].append("Model output failed schema validation")
        return row
    except Exception as exc:
        row["warnings"].append(f"Extraction: {str(exc).splitlines()[0]}")
        return row

    row.update(overview=lead.overview, audience=lead.audience, status="ok")
    text = " ".join(p["text"] + " " + p["people"] for p in pages).lower()
    for person in leaders(pages, lead.team):
        if person.name.lower() not in text or person.role.lower() not in text:
            row["warnings"].append("Skipped an unsupported name or role")
            continue
        url = next((u for u, label in data["profiles"].items()
                    if person.name.lower() in label.lower()), None)
        source = "website" if url else None
        if not url and search:
            try:
                url = search_profile(page, person.name, domain)
                source = "search candidate" if url else None
            except Exception as exc:
                row["warnings"].append(f"Search: {str(exc).splitlines()[0]}")
        row["team"].append(dict(**person.model_dump(), linkedin=url, profile_source=source))

    score = 0.4 + 0.1 * (len(pages) > 1) + 0.2 * bool(row["emails"])
    score += 0.2 * bool(row["team"]) + 0.1 * any(p["linkedin"] for p in row["team"])
    row["confidence"] = round(score, 1)
    return row


def run(browser, args):
    rows = []
    cache = Path(".cache")
    cache.mkdir(exist_ok=True)
    for domain in args.domains or TARGETS:
        domain = domain.lower()
        print(domain, flush=True)
        page = None
        try:
            if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,}", domain):
                raise ValueError("Expected a bare public domain")
            if browser:
                page = browser.new_page()
            file = cache / (domain + ".json")
            if args.cached:
                data = json.loads(file.read_text(encoding="utf-8"))
            else:
                data = crawl(page, domain)
                save(file, data)
            row = enrich(page, domain, data, not args.no_search)
        except Exception as exc:
            row = dict(domain=domain, status="failed", overview=None, audience=None,
                       emails=[], team=[], confidence=0.0, sources=[], usage=None,
                       warnings=[str(exc) or type(exc).__name__])
        finally:
            with suppress(Error):
                if page and not page.is_closed():
                    page.close()
        rows.append(row)
        save(args.output, rows)
        print(row["status"], row.get("usage"), row["warnings"], flush=True)
    print(f"Saved {len(rows)} record(s) to {args.output}")
    return 0 if all(row["status"] == "ok" for row in rows) else 1


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("domains", nargs="*")
    parser.add_argument("--cached", action="store_true", help="Reuse previous page text")
    parser.add_argument("--no-search", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("output.json"))
    args = parser.parse_args()
    if not (os.getenv("LOCAL_MODEL") or os.getenv("GROQ_API_KEY")):
        parser.error("Run Run-Windows.cmd or set LOCAL_MODEL or GROQ_API_KEY in .env. See README.md.")
    if args.cached and args.no_search:
        raise SystemExit(run(None, args))
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL") or None)
        except Error as exc:
            parser.error(f"Browser unavailable. Run python -m playwright install chromium "
                         f"or check BROWSER_CHANNEL. {str(exc).splitlines()[0]}")
        code = run(browser, args)
        browser.close()
        raise SystemExit(code)
