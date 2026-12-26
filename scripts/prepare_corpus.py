"""Offline MVP corpus preparation. Run from the project root."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import pymupdf

NIST_HASH = '6e73620ab6b64e90ef2c04bf0e0d6246185a2f4b1b13cab0df494496cff89b6a'


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def load_eu(path):
    records = read_jsonl(path)
    require(Counter(r['unit_type'] for r in records) == {'article':119,'recital':180,'annex':14}, 'EU inventory counts differ')
    require(len({r['unit_id'] for r in records}) == 313, 'Duplicate EU identifiers')
    for r in records:
        text = r['text']
        key = r['unit_id']
        require(r['dataset_id']=='eu_ai_act' and r['document_id']=='EU-2024-1689', f'{key}: identity')
        require(text.strip() and digest(text)==r['text_sha256'], f'{key}: text checksum')
        blocks = r['blocks']
        require(len(blocks)==r['block_count'], f'{key}: block count')
        require([b['index'] for b in blocks]==list(range(len(blocks))), f'{key}: block order')
        source = [b['text'] for b in blocks if b['is_source_text'] is True]
        require(len(source)==r['source_text_block_count'] and len(blocks)-len(source)==r['editorial_block_count'], f'{key}: source block count')
        require('\n'.join(source)==text, f'{key}: block/text mismatch')
        url = urlparse(r['source_url'])
        require(url.scheme=='https' and url.hostname=='ai-act-service-desk.ec.europa.eu' and r['http_status']==200, f'{key}: provenance')
        warnings = list(r['warnings'])
        if 'thene bis in idemprinciple' in text:
            warnings.append('Possible missing spaces around Latin expression; retained unchanged.')
        yield dict(document_id=f"eu_ai_act:{key}", dataset_id='eu_ai_act', source_document_id=r['document_id'], unit_type=r['unit_type'], unit_id=key, title=r['section_title'], chapter_context=r['chapter_context'], source_url=r['source_url'], source_version=r['source_version'], source_version_status=r['source_version_status'], verification_status='legal_fidelity_not_verified', extraction_status=r['extraction_status'], text=text, text_sha256=digest(text), source_sha256=r['html_sha256'], source_sha256_status='recorded_not_recomputed', warnings=warnings)


def load_nist(path, pdf):
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    require(sha==NIST_HASH, 'NIST PDF checksum mismatch')
    records = read_jsonl(path)
    require(len(records)==64 and {r['pdf_page_index'] for r in records}==set(range(64)), 'NIST page coverage')
    with pymupdf.open(pdf) as doc:
        require(len(doc)==64, 'NIST PDF page count')
        for r in records:
            i=r['pdf_page_index']; text=r['text']
            require(r['dataset_id']=='nist_ai_600_1' and r['document_id']=='NIST.AI.600-1' and r['source_version']=='2024-07', f'NIST page {i}: identity')
            require(r['source_checksum']==sha and r['pdf_page_number']==i+1, f'NIST page {i}: provenance')
            require(r['source_url']=='https://doi.org/10.6028/NIST.AI.600-1', f'NIST page {i}: URL')
            require(text==doc[i].get_text('text',sort=True), f'NIST page {i}: text differs from current PyMuPDF extraction')
            yield dict(document_id=f'nist_ai_600_1:page-{i+1}', dataset_id='nist_ai_600_1', source_document_id=r['document_id'], unit_type='pdf_page', unit_id=f'page-{i+1}', title=f'NIST AI 600-1 — PDF page {i+1}', pdf_page_number=i+1, printed_page_number=r['printed_page_number'], source_url=r['source_url'], source_version=r['source_version'], source_version_status='recorded_publication_date', verification_status='pdf_hash_and_page_text_matched', text=text, text_sha256=digest(text), source_sha256=sha, source_sha256_status='recomputed', warnings=[])


def chunk_document(doc, maximum=1800, overlap=200):
    """Character-based windows, preferring line then word boundaries. Exact offsets."""
    require(0<=overlap<maximum and maximum>=100, 'Invalid chunk settings')
    text=doc['text']; start=0; index=0
    while start<len(text):
        end=min(start+maximum,len(text))
        if end<len(text):
            floor=start+max(maximum//2,overlap+1)
            for sep in ('\n',' '):
                pos=text.rfind(sep,floor,end)
                if pos>=floor:
                    end=pos+1; break
        piece=text[start:end]
        if piece.strip():
            meta={k:v for k,v in doc.items() if k!='text'}
            yield dict(meta, chunk_id=digest(f"{doc['document_id']}:{start}:{end}:{digest(piece)}"), chunk_index=index, char_start=start,char_end=end,text=piece,chunk_sha256=digest(piece),char_count=len(piece))
            index+=1
        if end==len(text): break
        start=max(start+1,end-overlap)


def write_jsonl(path, records):
    with path.open('x',encoding='utf-8') as f:
        for r in records: f.write(json.dumps(r,ensure_ascii=False,sort_keys=True)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--output-dir',type=Path,default=Path('data/derived/mvp_v1'))
    p.add_argument('--max-chars',type=int,default=1800)
    p.add_argument('--overlap-chars',type=int,default=200)
    args=p.parse_args()
    docs=sorted([*load_eu(Path('data/processed/eu_ai_act/provisions.jsonl')),*load_nist(Path('data/processed/nist_pages.jsonl'),Path('data/raw/nist/NIST.AI.600-1.pdf'))],key=lambda d:d['document_id'])
    chunks=[c for d in docs for c in chunk_document(d,args.max_chars,args.overlap_chars)]
    require(len({c['chunk_id'] for c in chunks})==len(chunks),'Duplicate chunk IDs')
    report=dict(documents=len(docs),chunks=len(chunks),documents_by_source=dict(Counter(d['dataset_id'] for d in docs)),chunks_by_source=dict(Counter(c['dataset_id'] for c in chunks)),blank_documents=[d['document_id'] for d in docs if not d['text'].strip()],duplicate_chunk_texts=len(chunks)-len({c['chunk_sha256'] for c in chunks}),max_chunk_chars=max(c['char_count'] for c in chunks),max_chars=args.max_chars,overlap_chars=args.overlap_chars,legal_fidelity='not_verified',limitations=['EU text hashes checked against stored records, not independent legal text','NIST text equality is extraction consistency, not visual layout validation','Character limits are not model token limits','No semantic table reconstruction or header removal'])
    print(json.dumps(report,indent=2))
    if args.execute:
        args.output_dir.mkdir(parents=True,exist_ok=False)
        write_jsonl(args.output_dir/'documents.jsonl',docs)
        write_jsonl(args.output_dir/'chunks.jsonl',chunks)
        with (args.output_dir/'report.json').open('x',encoding='utf-8') as f: json.dump(report,f,indent=2)
        print('Output:',args.output_dir)
    else: print('Dry run: no output written.')


if __name__=='__main__':
    main()
