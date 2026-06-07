from __future__ import annotations

import pytest


class TestEmbed:
    @pytest.mark.asyncio
    async def test_embed_texts_returns_correct_dimensions(self):
        from app.ingestion.embed import embed_texts

        texts = ["hello world", "another sentence"]
        embeddings = await embed_texts(texts)

        assert len(embeddings) == len(texts)
        for emb in embeddings:
            assert len(emb) == 1536

    @pytest.mark.asyncio
    async def test_embed_empty_list_returns_empty(self):
        from app.ingestion.embed import embed_texts

        embeddings = await embed_texts([])
        assert embeddings == []

    @pytest.mark.asyncio
    async def test_embed_single_text(self):
        from app.ingestion.embed import embed_texts

        embeddings = await embed_texts(["test"])
        assert len(embeddings) == 1
        assert len(embeddings[0]) == 1536
