import json
import re
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

URL = (
    "https://ai-act-service-desk.ec.europa.eu"
    "/en/ai-act-explorer"
)
OUTPUT = Path("data/manifests/eu_act_links.json")

def classify(text):
    value = " ".join(text.split())

    if re.match(r"^Article\s+\d+[a-z]?\b", value, re.I):
        return "article"
    if re.match(r"^ANNEX\s+[IVXLCDM]+\b", value, re.I):
        return "annex"
    if re.fullmatch(r"\d{1,3}", value):
        return "recital"

    return None

def main():
    response = requests.get(
        URL,
        timeout=30,
        headers={"User-Agent": "EnterpriseKnowledgeAI/0.1"}
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "lxml")
    results = []
    seen = set()

    for link in soup.select("a[href]"):
        title = link.get_text(" ", strip=True)
        kind = classify(title)

        if kind is None:
            continue

        href = urljoin(URL, link["href"])
        key = (kind, title, href)

        if key in seen:
            continue

        seen.add(key)
        results.append({
            "unit_type": kind,
            "title": title,
            "source_url": href
        })

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(results, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    for kind in ("article", "recital", "annex"):
        print(
            kind,
            sum(x["unit_type"] == kind for x in results)
        )

    print("Inventory:", OUTPUT)

if __name__ == "__main__":
    main()
