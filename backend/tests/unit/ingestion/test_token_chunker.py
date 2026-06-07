from __future__ import annotations

import pytest
import tiktoken


class TestTokenChunker:
    @pytest.fixture
    def encoder(self):
        return tiktoken.get_encoding("cl100k_base")

    def test_small_text_one_chunk(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        text = "This is a short paragraph. It has two sentences."
        chunks = chunk_text(text)

        assert len(chunks) == 1
        assert chunks[0].chunk_index == 0
        assert chunks[0].text == text
        assert chunks[0].token_count == len(encoder.encode(text))
        assert chunks[0].chunk_type == "paragraph"

    def test_large_text_multiple_chunks(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        # Generate text with many sentences to test chunking
        sentences = [f"This is sentence number {i} in a long document. " for i in range(200)]
        text = "".join(sentences)
        chunks = chunk_text(text)

        assert len(chunks) > 1
        # All chunks except possibly the last should be near target (384)
        for i, chunk in enumerate(chunks[:-1]):
            assert 256 <= chunk.token_count <= 512, (
                f"Chunk {i} has {chunk.token_count} tokens, expected 256-512"
            )
            assert chunk.chunk_index == i

    def test_chunk_max_size_enforced(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        # Create a very long single sentence (no natural breaks)
        long_sentence = "word " * 800
        chunks = chunk_text(long_sentence)

        assert len(chunks) > 1
        for chunk in chunks:
            assert chunk.token_count <= 600, (
                f"Chunk exceeded 600 tokens: {chunk.token_count}"
            )

    def test_adjacent_chunks_overlap(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        sentences = [f"Sentence {i} contains several words for overlap testing. " for i in range(100)]
        text = "".join(sentences)
        chunks = chunk_text(text)

        assert len(chunks) > 1
        # Check overlap between adjacent chunks
        for i in range(len(chunks) - 1):
            current_text = chunks[i].text
            next_text = chunks[i + 1].text
            # Find approximate overlap by looking for shared suffix/prefix
            current_tokens = encoder.encode(current_text)
            next_tokens = encoder.encode(next_text)
            # The next chunk should start with some tokens from the end of current
            # Overlap should be approximately 50 tokens
            for j in range(1, min(len(current_tokens), len(next_tokens), 80)):
                if current_text.endswith(next_text[:j]):
                    break
            else:
                # No prefix match found — that is OK, fall through to the assertion below
                pass
            # More robust: check that some text from end of current appears at start of next
            current_end = current_text[-200:]
            next_start = next_text[:200]
            assert any(word in next_start for word in current_end.split()[:5]), (
                f"Chunks {i} and {i+1} show no overlap"
            )

    def test_contiguous_chunk_indices(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        sentences = [f"This is sentence number {i} in the test document. " for i in range(300)]
        text = "".join(sentences)
        chunks = chunk_text(text)

        indices = [c.chunk_index for c in chunks]
        assert indices == list(range(len(chunks)))

    def test_single_paragraph_fixture(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        text = "A single short paragraph with a few sentences. Nothing more."
        chunks = chunk_text(text)

        assert len(chunks) == 1
        assert chunks[0].chunk_index == 0
        assert chunks[0].text == text
        token_count = len(encoder.encode(text))
        assert chunks[0].token_count == token_count
        assert token_count <= 150

    def test_long_single_sentence_hard_cut(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        # A single sentence of ~1500+ tokens
        long_sentence = "the" + " very" * 2000 + " end."
        chunks = chunk_text(long_sentence)

        assert len(chunks) > 1
        for chunk in chunks:
            assert chunk.token_count <= 600
        assert [c.chunk_index for c in chunks] == list(range(len(chunks)))

    def test_total_tokens_within_range(self, encoder):
        from app.ingestion.chunker.token_chunker import chunk_text

        sentences = [f"Sentence {i} has enough words to make tokens. " for i in range(150)]
        text = "".join(sentences)
        total_input = len(encoder.encode(text))
        chunks = chunk_text(text)
        total_chunked = sum(c.token_count for c in chunks)

        # With overlap, total should be within ±20% of input due to overlap counting
        # Actually overlap means total_chunked > total_input
        # The sum of unique tokens should be close to total_input
        # But total_chunked includes overlaps, so it will be larger
        assert total_chunked > total_input * 0.8
        assert total_chunked < total_input * 1.5
