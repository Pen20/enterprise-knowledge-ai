import importlib.util
from pathlib import Path

import pytest

path=Path(__file__).resolve().parents[2]/'scripts'/'prepare_corpus.py'
if not path.exists():
    path=Path(__file__).with_name('prepare_corpus.py')
spec=importlib.util.spec_from_file_location('prepare_corpus',path)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def test_chunks():
    text=('Paragraph one.\nParagraph two with accents é.\n'*100)
    doc={'document_id':'test:1','text':text}
    chunks=list(m.chunk_document(doc,180,30))
    assert chunks==list(m.chunk_document(doc,180,30))
    assert len({c['chunk_id'] for c in chunks})==len(chunks)
    assert chunks[0]['char_start']==0 and chunks[-1]['char_end']==len(text)
    for c in chunks:
        assert c['text']==text[c['char_start']:c['char_end']]
        assert len(c['text'])<=180
    for a,b in zip(chunks,chunks[1:]):
        assert a['char_end']-b['char_start']==30


def test_blank():
    assert list(m.chunk_document({'document_id':'blank','text':'   '}))==[]


def test_invalid_settings():
    with pytest.raises(ValueError):
        list(m.chunk_document({'document_id':'x','text':'abc'},100,100))


def test_no_overwrite(tmp_path):
    p=tmp_path/'data.jsonl'
    m.write_jsonl(p,[{'a':1}])
    with pytest.raises(FileExistsError): m.write_jsonl(p,[{'a':2}])
    assert m.read_jsonl(p)==[{'a':1}]
