"""Deterministic validation for generated visual asset manifests."""

import re
from pathlib import PurePosixPath

from game_studio.domain.visual_assets import AssetManifest, AssetTask, AssetType


class AssetManifestValidationError(ValueError):
    """Raised when a visual asset manifest cannot be executed safely."""


def validate_asset_manifest(manifest: AssetManifest) -> None:
    """Validate a persisted asset manifest deterministically."""
    ids = [asset.id for asset in manifest.assets]
    if len(ids) != len(set(ids)):
        raise AssetManifestValidationError("Asset IDs must be unique.")

    output_paths = [asset.output_path for asset in manifest.assets]
    if len(output_paths) != len(set(output_paths)):
        raise AssetManifestValidationError("Asset output paths must be unique.")

    identities: set[tuple[str, str, str]] = set()
    for asset in manifest.assets:
        validate_asset_task(asset)
        identity = (
            _normalize_identity(asset.name),
            asset.type.value,
            _normalize_identity(asset.purpose),
        )
        if identity in identities:
            raise AssetManifestValidationError(
                f"Duplicate asset definition: {asset.id} {asset.name}."
            )
        identities.add(identity)


def validate_asset_task(asset: AssetTask) -> None:
    """Validate one asset task deterministically."""
    if asset.type not in set(AssetType):
        raise AssetManifestValidationError(f"Unsupported asset type: {asset.type}.")
    validate_repository_asset_path(asset.output_path)
    if not asset.description.strip() or not asset.purpose.strip():
        raise AssetManifestValidationError(
            f"Asset {asset.id} must have a clear description and purpose."
        )


def validate_repository_asset_path(path: str) -> str:
    """Validate a project-relative repository asset path."""
    if path in {"", ".", ".."}:
        raise AssetManifestValidationError("Asset output path is invalid.")
    if "\\" in path:
        raise AssetManifestValidationError("Asset output path must use '/' separators.")
    if not path.startswith("repository/"):
        raise AssetManifestValidationError(
            "Asset output path must start with repository/."
        )
    pure_path = PurePosixPath(path)
    if pure_path.is_absolute() or any(
        part in {"", ".", ".."} for part in pure_path.parts
    ):
        raise AssetManifestValidationError(
            "Asset output path contains unsafe path segments."
        )
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", path):
        raise AssetManifestValidationError(
            "Asset output path contains unsupported characters."
        )
    suffix = pure_path.suffix.lower()
    if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise AssetManifestValidationError(
            "Asset output path must be a supported raster image file."
        )
    return path


def normalize_asset_output_path(
    *,
    asset_id: str,
    name: str,
    asset_type: AssetType,
    output_hint: str | None,
) -> str:
    """Return an application-controlled safe repository output path."""
    filename_source = output_hint or name or asset_id
    filename = re.sub(r"[^A-Za-z0-9_-]+", "-", filename_source.strip()).strip("-")
    if not filename:
        filename = asset_id.lower()
    if not filename.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        filename = f"{filename}.png"
    directory = {
        AssetType.ICON: "icons",
        AssetType.SPRITE: "sprites",
        AssetType.BACKGROUND: "backgrounds",
        AssetType.UI_IMAGE: "ui",
        AssetType.TEXTURE: "textures",
        AssetType.REFERENCE_DETAIL: "reference-details",
    }[asset_type]
    return validate_repository_asset_path(
        f"repository/public/assets/{directory}/{filename}"
    )


def _normalize_identity(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())
