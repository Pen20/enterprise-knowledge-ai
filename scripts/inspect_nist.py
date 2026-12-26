import hashlib
import json
import re
from pathlib import Path

import fitz

SOURCE = Path("data/raw/nist/NIST.AI.600-1.pdf")
OUTPUT = Path("data/processed/nist_pages.jsonl")

def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def printed_page_number(page):
    height = page.rect.height
    footer = page.get_text(
        "text",
        clip=fitz.Rect(
            0, height * 0.93,
            page.rect.width, height
        )
    )
    lines = [line.strip() for line in footer.splitlines()]
    candidates = [
        int(line) for line in lines
        if re.fullmatch(r"\d{1,3}", line)
    ]
    return candidates[-1] if len(candidates) == 1 else None

def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document = fitz.open(SOURCE)
    sha = checksum(SOURCE)

    with OUTPUT.open("w", encoding="utf-8") as out:
        for index, page in enumerate(document):
            record = {
                "dataset_id": "nist_ai_600_1",
                "document_id": "NIST.AI.600-1",
                "source_url": (
                    "https://doi.org/10.6028/NIST.AI.600-1"
                ),
                "source_version": "2024-07",
                "source_checksum": sha,
                "pdf_page_index": index,
                "pdf_page_number": index + 1,
                "printed_page_number": printed_page_number(page),
                "text": page.get_text("text", sort=True),
                "blocks": [
                    {
                        "bbox": list(block[:4]),
                        "text": block[4]
                    }
                    for block in page.get_text("blocks")
                    if len(block) > 6 and block[6] == 0
                ],
            }
            out.write(
                json.dumps(record, ensure_ascii=False) + "\n"
            )

    print(f"Pages: {len(document)}")
    print(f"SHA-256: {sha}")
    print(f"Output: {OUTPUT}")

if __name__ == "__main__":
    main()
