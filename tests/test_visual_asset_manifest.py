import pytest

from game_studio.domain.visual_assets import (
    AssetManifest,
    AssetTask,
    AssetType,
)
from game_studio.validation.visual_assets import (
    AssetManifestValidationError,
    normalize_asset_output_path,
    validate_asset_manifest,
)


def make_manifest(*assets: AssetTask) -> AssetManifest:
    return AssetManifest(
        project_id="prj_test",
        work_task_id="WT-001",
        source_task_id="T01",
        assets=list(assets),
    )


def make_asset(
    asset_id: str = "ASSET-001",
    output_path: str = "repository/public/assets/icons/key.png",
    name: str = "Brass Key",
    asset_type: AssetType = AssetType.ICON,
) -> AssetTask:
    return AssetTask(
        id=asset_id,
        name=name,
        type=asset_type,
        description="Antique brass key icon.",
        purpose="Inventory item.",
        output_path=output_path,
        requirements=["Transparent background"],
    )


def test_valid_asset_manifest_passes() -> None:
    validate_asset_manifest(make_manifest(make_asset()))


def test_duplicate_asset_ids_are_rejected() -> None:
    manifest = make_manifest(
        make_asset(),
        make_asset(output_path="repository/public/assets/icons/key-2.png"),
    )

    with pytest.raises(AssetManifestValidationError):
        validate_asset_manifest(manifest)


def test_duplicate_output_paths_are_rejected() -> None:
    manifest = make_manifest(make_asset(), make_asset(asset_id="ASSET-002"))

    with pytest.raises(AssetManifestValidationError):
        validate_asset_manifest(manifest)


def test_unsafe_repository_path_is_rejected() -> None:
    manifest = make_manifest(make_asset(output_path="repository/../key.png"))

    with pytest.raises(AssetManifestValidationError):
        validate_asset_manifest(manifest)


def test_output_path_is_application_controlled() -> None:
    output_path = normalize_asset_output_path(
        asset_id="ASSET-001",
        name="Brass Key!",
        asset_type=AssetType.ICON,
        output_hint="../bad/name",
    )

    assert output_path == "repository/public/assets/icons/bad-name.png"
