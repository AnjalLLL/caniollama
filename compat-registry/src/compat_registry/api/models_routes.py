from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from compat_registry.aggregation import build_model_list, build_model_summary
from compat_registry.api.deps import get_storage
from compat_registry.config import settings
from compat_registry.schemas.aggregate import ModelCompatSummary, ModelListEntry
from compat_registry.storage.base import StorageBackend

router = APIRouter(tags=["models"])


@router.get("/models", response_model=list[ModelListEntry])
async def list_models(storage: StorageBackend = Depends(get_storage)) -> list[ModelListEntry]:
    return build_model_list(await storage.report_groups(), settings.current_suite_version)


@router.get("/models/{model_name:path}", response_model=ModelCompatSummary)
async def get_model(
    model_name: str,
    suite_version: str | None = None,
    storage: StorageBackend = Depends(get_storage),
) -> ModelCompatSummary:
    records = await storage.for_model(model_name)
    if not records:
        raise HTTPException(status_code=404, detail=f"No reports found for '{model_name}'.")
    summary = build_model_summary(
        model_name, records, settings.current_suite_version, suite_version
    )
    if not summary.total_reports:
        raise HTTPException(
            status_code=404,
            detail=f"No reports found for '{model_name}' under suite version '{suite_version}'.",
        )
    return summary
