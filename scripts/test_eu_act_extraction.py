import hashlib
import json
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE = "https://ai-act-service-desk.ec.europa.eu/en/ai-act"
OUTPUT = Path("data/processed/eu_ai_act_sample.json")


def normalize_text(value):
    return " ".join(value.split())


def extract_provision(slug):
    url = f"{BASE}/{slug}"

    response = requests.get(
        url,
        timeout=30,
        headers={"User-Agent": "EnterpriseKnowledgeAI/0.1"},
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "lxml")
    article = soup.select_one("article")

    if article is None:
        raise ValueError(f"No article element: {url}")

    heading = article.select_one("h2")

    if heading is None:
        raise ValueError(f"No heading: {url}")

    content = article.select_one(".cnt-parag-content")

    if content is None:
        raise ValueError(f"No legal content: {url}")

    paragraphs = []

    for element in content.find_all("p"):
        text = normalize_text(
            element.get_text(" ", strip=True)
        )

        if not text:
            continue

        paragraphs.append(text)

    if not paragraphs:
        raise ValueError(f"No paragraphs extracted: {url}")

    full_text = "\n".join(paragraphs)

    if slug.startswith("article-"):
        unit_type = "article"
        unit_number = slug.removeprefix("article-")
    elif slug.startswith("recital-"):
        unit_type = "recital"
        unit_number = slug.removeprefix("recital-")
    else:
        raise ValueError(f"Unsupported provision: {slug}")

    chapter = article.select_one(
        ".field--name-sip-chapter"
    )

    return {
        "dataset_id": "eu_ai_act",
        "document_id": "EU-2024-1689",
        "unit_type": unit_type,
        "unit_id": slug,
        "unit_number": unit_number,
        "section_title": normalize_text(
            heading.get_text(" ", strip=True)
        ),
        "chapter_context": (
            normalize_text(chapter.get_text(" ", strip=True))
            if chapter else None
        ),
        "source_url": url,
        "paragraphs": paragraphs,
        "paragraph_count": len(paragraphs),
        "text": full_text,
        "text_sha256": hashlib.sha256(
            full_text.encode("utf-8")
        ).hexdigest(),
        "extraction_status": "extracted_unvalidated",
    }


def main():
    records = [
        extract_provision("article-9"),
        extract_provision("recital-180"),
    ]

    OUTPUT.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    OUTPUT.write_text(
        json.dumps(
            records,
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    for record in records:
        print("\n" + "=" * 60)
        print("Unit:", record["unit_id"])
        print("Heading:", record["section_title"])
        print("Paragraphs:", record["paragraph_count"])
        print("Characters:", len(record["text"]))
        print("SHA256:", record["text_sha256"])
        print("First 300 characters:")
        print(record["text"][:300])

    print("\nSaved:", OUTPUT)


if __name__ == "__main__":
    main()
