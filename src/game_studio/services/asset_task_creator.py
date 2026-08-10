"""Asset Task Creator service."""

from collections.abc import Callable
from typing import Any, Protocol

from pydantic import BaseModel, ValidationError

from game_studio.domain.llm import LlmModelSelection, ModelProfile
from game_studio.domain.visual_assets import (
    AssetManifest,
    AssetManifestStatus,
    AssetTask,
    AssetTaskStatus,
    AssetType,
    RawAssetManifest,
)
from game_studio.services.llm import get_model
from game_studio.services.production_planner import _strip_json_schema_defaults
from game_studio.services.prompts import load_prompt
from game_studio.validation.visual_assets import (
    AssetManifestValidationError,
    normalize_asset_output_path,
    validate_asset_manifest,
)


class StructuredModel(Protocol):
    """Minimal structured model protocol."""

    def invoke(self, input: str) -> Any:
        """Invoke the structured model."""


class AssetTaskCreatorModel(Protocol):
    """Minimal chat model protocol."""

    def with_structured_output(
        self,
        schema: dict[str, Any] | type[BaseModel],
        *,
        method: str,
    ) -> StructuredModel:
        """Return a structured model wrapper."""


class AssetTaskCreatorError(RuntimeError):
    """Raised when Asset Task Creator fails."""


ASSET_TASK_CREATOR_LLM_SCHEMA = _strip_json_schema_defaults(
    RawAssetManifest.model_json_schema()
)


def run_asset_task_creator(
    *,
    project_id: str,
    work_task_id: str,
    source_task_id: str,
    visual_design_markdown: str,
    game_design_markdown: str,
    visual_reference_metadata: str,
    project_brief_markdown: str,
    model_selection: LlmModelSelection | None = None,
    model_factory: Callable[[ModelProfile], AssetTaskCreatorModel] | None = None,
) -> AssetManifest:
    """Produce and validate an executable asset manifest."""
    try:
        model = (
            model_factory(ModelProfile.STANDARD)
            if model_factory
            else get_model(ModelProfile.STANDARD, model_selection)
        )
        structured_model = model.with_structured_output(
            ASSET_TASK_CREATOR_LLM_SCHEMA,
            method="json_schema",
        )
        response = structured_model.invoke(
            build_asset_task_creator_input(
                visual_design_markdown=visual_design_markdown,
                game_design_markdown=game_design_markdown,
                visual_reference_metadata=visual_reference_metadata,
                project_brief_markdown=project_brief_markdown,
            )
        )
    except Exception as error:
        raise AssetTaskCreatorError(_provider_error_text(error)) from error
    try:
        raw = RawAssetManifest.model_validate(response)
        manifest = _manifest_from_raw(
            raw=raw,
            project_id=project_id,
            work_task_id=work_task_id,
            source_task_id=source_task_id,
        )
        validate_asset_manifest(manifest)
        return manifest
    except (ValidationError, ValueError, AssetManifestValidationError) as error:
        raise AssetTaskCreatorError(
            f"Asset Task Creator returned invalid manifest: {_sanitize(error)}"
        ) from error


def build_asset_task_creator_input(
    *,
    visual_design_markdown: str,
    game_design_markdown: str,
    visual_reference_metadata: str,
    project_brief_markdown: str,
) -> str:
    """Build the bounded Asset Task Creator prompt."""
    return "\n\n".join(
        [
            load_prompt("asset_task_creator.md"),
            "PROJECT BRIEF",
            project_brief_markdown,
            "GAME DESIGN",
            game_design_markdown,
            "VISUAL DESIGN",
            visual_design_markdown,
            "APPROVED VISUAL REFERENCE METADATA",
            visual_reference_metadata,
        ]
    )


def _manifest_from_raw(
    *,
    raw: RawAssetManifest,
    project_id: str,
    work_task_id: str,
    source_task_id: str,
) -> AssetManifest:
    assets: list[AssetTask] = []
    for raw_asset in raw.assets:
        asset_type = AssetType(raw_asset.type)
        output_path = normalize_asset_output_path(
            asset_id=raw_asset.id,
            name=raw_asset.name,
            asset_type=asset_type,
            output_hint=raw_asset.output_name_hint or raw_asset.output_path,
        )
        assets.append(
            AssetTask(
                id=raw_asset.id,
                name=raw_asset.name,
                type=asset_type,
                description=raw_asset.description,
                purpose=raw_asset.purpose,
                output_path=output_path,
                requirements=raw_asset.requirements,
                reference_required=raw_asset.reference_required,
                status=AssetTaskStatus.PENDING,
            )
        )
    return AssetManifest(
        project_id=project_id,
        work_task_id=work_task_id,
        source_task_id=source_task_id,
        status=(
            AssetManifestStatus.COMPLETED
            if not assets
            else AssetManifestStatus.IN_PROGRESS
        ),
        assets=assets,
    )


def _provider_error_text(error: Exception) -> str:
    text = str(error)
    if "NOT_FOUND" in text or "not found" in text.lower():
        return "Asset Task Creator model is unavailable."
    if "GOOGLE_API_KEY" in text:
        return "GOOGLE_API_KEY is not configured."
    return f"Asset Task Creator provider call failed: {_sanitize(error)}"


def _sanitize(error: Exception) -> str:
    text = str(error).replace("\n", " ").strip()
    if not text:
        text = error.__class__.__name__
    if "api_key" in text.lower() or "google_api_key" in text.lower():
        return "Provider authentication failed or API key is invalid."
    return text[:800]
