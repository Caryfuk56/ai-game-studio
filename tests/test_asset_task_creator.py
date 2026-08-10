import pytest

from game_studio.domain.llm import ModelProfile
from game_studio.services.asset_task_creator import run_asset_task_creator


class FakeStructuredModel:
    def __init__(self, response) -> None:  # noqa: ANN001
        self.response = response

    def invoke(self, input):  # noqa: ANN001
        self.input = input
        return self.response


class FakeModel:
    def __init__(self, response) -> None:  # noqa: ANN001
        self.response = response

    def with_structured_output(self, schema, *, method):  # noqa: ANN001
        assert method == "json_schema"
        return FakeStructuredModel(self.response)


def test_asset_task_creator_builds_valid_manifest() -> None:
    response = {
        "assets": [
            {
                "id": "ASSET-001",
                "name": "Brass Key",
                "type": "icon",
                "description": "Antique brass key icon.",
                "purpose": "Inventory item.",
                "output_name_hint": "brass-key",
                "requirements": ["Transparent background"],
                "reference_required": True,
            }
        ],
        "warnings": [],
    }

    manifest = run_asset_task_creator(
        project_id="prj_test",
        work_task_id="WT-001",
        source_task_id="T01",
        visual_design_markdown="# Visual",
        game_design_markdown="# Game",
        visual_reference_metadata="{}",
        project_brief_markdown="# Brief",
        model_factory=lambda profile: FakeModel(response),
    )

    assert manifest.assets[0].output_path == (
        "repository/public/assets/icons/brass-key.png"
    )


def test_asset_task_creator_uses_standard_profile() -> None:
    profiles = []

    run_asset_task_creator(
        project_id="prj_test",
        work_task_id="WT-001",
        source_task_id="T01",
        visual_design_markdown="# Visual",
        game_design_markdown="# Game",
        visual_reference_metadata="{}",
        project_brief_markdown="# Brief",
        model_factory=lambda profile: (
            profiles.append(profile) or FakeModel({"assets": [], "warnings": []})
        ),
    )

    assert profiles == [ModelProfile.STANDARD]


def test_asset_task_creator_rejects_duplicate_paths() -> None:
    response = {
        "assets": [
            {
                "id": "ASSET-001",
                "name": "Key",
                "type": "icon",
                "description": "A key.",
                "purpose": "Inventory.",
                "output_name_hint": "key",
            },
            {
                "id": "ASSET-002",
                "name": "Key Copy",
                "type": "icon",
                "description": "A copied key.",
                "purpose": "Inventory.",
                "output_name_hint": "key",
            },
        ],
    }

    with pytest.raises(Exception, match="invalid manifest"):
        run_asset_task_creator(
            project_id="prj_test",
            work_task_id="WT-001",
            source_task_id="T01",
            visual_design_markdown="# Visual",
            game_design_markdown="# Game",
            visual_reference_metadata="{}",
            project_brief_markdown="# Brief",
            model_factory=lambda profile: FakeModel(response),
        )
