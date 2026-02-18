from app.retrieval import build_context, format_citations


def test_golden_citations_and_context():
    chunks = [
        {"source_name": "DocA", "chunk_index": 1, "text": "first chunk"},
        {"source_name": "DocB", "chunk_index": 3, "text": "third chunk"},
    ]
    context, used = build_context(chunks)
    citations = format_citations(used)

    expected_context = (
        "[S1] DocA (chunk 1)\n"
        "first chunk\n\n"
        "[S2] DocB (chunk 3)\n"
        "third chunk"
    )
    expected_citations = "S1=DocA#C1; S2=DocB#C3"

    assert context == expected_context
    assert citations == expected_citations
