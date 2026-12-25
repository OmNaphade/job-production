import json

from jobalert.preferences import apply_preferences, handle_command, process_updates
from jobalert.store import State

CONFIG = {
    "keywords": {"include": ["Java"], "exclude": ["senior"], "skills": ["SQL"], "boost": []},
    "location": {"allow": ["India"], "preferred": ["Pune"]},
    "companies": {"prefer": [], "exclude": []},
    "run": {"max_experience_years": 1, "min_salary_lpa": 4, "max_age_days": 3},
}


def test_preference_changes_are_case_insensitive_validated_and_persisted(tmp_path):
    state_path = tmp_path / "state.json"
    state = State(state_path)
    assert "Added" in handle_command('/include add "Spring Boot"', CONFIG, state)
    assert "Already present" in handle_command('/include add java', CONFIG, state)
    assert "Set maxexp to 2.5 years" in handle_command("/maxexp 2.5", CONFIG, state)
    state.save()

    reloaded = State(state_path)
    effective = apply_preferences(CONFIG, reloaded)
    assert effective["keywords"]["include"] == ["Java", "Spring Boot"]
    assert effective["run"]["max_experience_years"] == 2.5
    assert CONFIG["keywords"]["include"] == ["Java"]  # base config isn't mutated


def test_remove_last_allowed_location_and_disable_numeric_filter():
    state = State.__new__(State)
    state.preferences = {}
    assert "Removed" in handle_command("/location remove India", CONFIG, state)
    assert "off" in handle_command("/salary off", CONFIG, state)
    effective = apply_preferences(CONFIG, state)
    assert effective["location"]["allow"] == []
    assert effective["run"]["min_salary_lpa"] is None


def test_bad_commands_do_not_change_preferences():
    state = State.__new__(State)
    state.preferences = {}
    for command in ("/maxexp NaN", "/maxage 0", "/salary 1001", "/include add", "/skill add " + "x" * 81):
        response = handle_command(command, CONFIG, state)
        assert response
    assert state.preferences == {}


def test_reset_restores_the_yaml_defaults():
    state = State.__new__(State)
    state.preferences = {"keywords.include": ["Go"], "max_experience_years": 3}
    assert "Restored" in handle_command("/resetprefs", CONFIG, state)
    assert state.preferences == {}


def test_command_feedback_escapes_html_and_supports_bot_suffix():
    state = State.__new__(State)
    state.preferences = {}
    response = handle_command('/include@mybot add "C++ <Dev>"', CONFIG, state)
    assert "&lt;Dev&gt;" in response and "<Dev>" not in response
    assert handle_command("/help@mybot", CONFIG, state).startswith("<b>Job alert")


def test_updates_only_apply_to_authorized_chat_and_advance_offset():
    state = State.__new__(State)
    state.preferences = {}
    state.telegram_update_offset = None
    replies = []
    updates = [
        {"update_id": 11, "message": {"chat": {"id": 999}, "text": "/include add Rust"}},
        {"update_id": 12, "message": {"chat": {"id": 123}, "text": "/include add Rust"}},
        {"update_id": 13, "message": {"chat": {"id": 123}, "text": "hello"}},
    ]
    assert process_updates(CONFIG, state, updates, "123", lambda text: replies.append(text) or False) == 3
    assert state.preferences["keywords.include"] == ["Java", "Rust"]
    assert state.telegram_update_offset == 14
    assert len(replies) == 1  # a failed reply doesn't undo the saved command


def test_state_loads_legacy_and_malformed_preference_fields(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"seen": [], "preferences": [], "telegram_update_offset": -4}), encoding="utf-8")
    state = State(path)
    assert state.preferences == {} and state.seen == {} and state.telegram_update_offset is None

    path.write_text(json.dumps({"initialized": True, "seen": {"job": "2026-01-01"}}), encoding="utf-8")
    state = State(path)
    assert state.initialized and state.preferences == {} and state.telegram_update_offset is None
