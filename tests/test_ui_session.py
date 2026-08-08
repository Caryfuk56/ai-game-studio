from game_studio.ui import session


def test_project_redirect_and_open_state_round_trip() -> None:
    state = {}
    project_id = "prj_" + "a" * 32

    session.set_open_project_id(project_id, state)
    session.set_pending_project_redirect_id(project_id, state)

    assert session.get_open_project_id(state) == project_id
    assert session.get_pending_project_redirect_id(state) == project_id

    session.clear_pending_project_redirect_id(state)
    session.clear_last_project_result(state)

    assert session.get_pending_project_redirect_id(state) is None
    assert session.get_last_project_result(state) is None


def test_active_project_page_survives_after_pending_redirect_is_cleared() -> None:
    state = {}
    project_id = "prj_" + "a" * 32

    session.set_pending_project_redirect_id(project_id, state)
    session.set_open_project_id(project_id, state)

    assert session.get_active_project_page_id(state) == project_id

    session.clear_pending_project_redirect_id(state)

    assert session.get_active_project_page_id(state) == project_id
