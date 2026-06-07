from __future__ import annotations

import uuid

RRF_K = 60


def reciprocal_rank_fusion(
    *candidate_lists: list[tuple[uuid.UUID, float]]
    | tuple[list[tuple[uuid.UUID, float]], float],
    k: int = RRF_K,
) -> list[tuple[uuid.UUID, float]]:
    """Fuse multiple ranked lists using Reciprocal Rank Fusion.

    Each argument may be either a raw candidate list or a weighted tuple of
    (candidate_list, weight).  Candidate lists are sequences of
    (chunk_id, score) ordered by relevance (most relevant first).
    Returns a unified list of (chunk_id, fused_score) ordered by
    fused_score descending.  Duplicates across lists are collapsed and
    their (weighted) scores summed.
    """
    fused_scores: dict[uuid.UUID, float] = {}

    for item in candidate_lists:
        if isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], (int, float)):
            candidate_list, weight = item
        else:
            candidate_list = item
            weight = 1.0
        if not candidate_list:
            continue
        for rank, (chunk_id, _score) in enumerate(candidate_list):
            fused_scores[chunk_id] = fused_scores.get(chunk_id, 0.0) + weight * (1.0 / (k + rank))

    # Sort by fused score descending
    ranked = sorted(fused_scores.items(), key=lambda x: x[1], reverse=True)
    return [(chunk_id, score) for chunk_id, score in ranked]
