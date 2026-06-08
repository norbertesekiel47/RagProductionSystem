from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.api.schemas import RetrieveRequest, RetrieveResponse, RetrieveResultItem
from app.retrieval.hybrid import hybrid_retrieve

router = APIRouter()


def _default_access_levels(requested: list[str] | None) -> list[str]:
    if requested is None:
        return ["all_employees"]
    return requested


@router.post("/retrieve", response_model=RetrieveResponse)
async def retrieve(request: RetrieveRequest) -> RetrieveResponse:
    if not request.query or not request.query.strip():
        raise HTTPException(status_code=422, detail="query must be a non-empty string")

    filters = request.filters or RetrieveRequest.model_fields["filters"].default
    if filters is None:
        from app.api.schemas import RetrieveFilter

        filters = RetrieveFilter()

    access_levels = _default_access_levels(filters.access_levels)
    # Empty access_levels list should return 422 per VAL-INGEST-050
    if access_levels == []:
        raise HTTPException(status_code=422, detail="access_levels must not be empty")

    filter_dict: dict[str, object] = {
        "access_levels": access_levels,
        "include_superseded": filters.include_superseded,
    }
    if filters.departments is not None:
        filter_dict["departments"] = filters.departments
    if filters.updated_after is not None:
        filter_dict["updated_after"] = filters.updated_after

    result = await hybrid_retrieve(
        request.query,
        top_k=request.top_k,
        filters=filter_dict,
        rerank=request.rerank,
    )

    raw_results = result.get("results", [])
    if not isinstance(raw_results, list):
        raise HTTPException(status_code=500, detail="Unexpected retrieval result format")

    results: list[RetrieveResultItem] = []
    for item in raw_results:
        if not isinstance(item, dict):
            continue
        results.append(
            RetrieveResultItem(
                chunk_id=str(item.get("chunk_id", "")),
                document_id=str(item.get("document_id", "")),
                document_filename=str(item.get("document_filename", "")),
                section_heading=str(item.get("section_heading", "")),
                page_number=item.get("page_number") if item.get("page_number") is not None else None,
                version=int(item.get("version", 1)),
                text=str(item.get("text", "")),
                score=float(item.get("score", 0.0)),
                match_sources=[str(s) for s in item.get("match_sources", [])],
                access_level=str(item.get("access_level", "all_employees")),
                superseded_by=str(item.get("superseded_by")) if item.get("superseded_by") is not None else None,
            )
        )

    took_ms = result.get("took_ms", 0)
    if not isinstance(took_ms, int):
        took_ms = int(took_ms) if isinstance(took_ms, (int, float)) else 0

    return RetrieveResponse(
        query=request.query,
        took_ms=took_ms,
        results=results,
    )
