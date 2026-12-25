"""Safe, owner-only Telegram commands for changing the job search profile."""

import copy
import html
import math
import shlex
from collections.abc import Callable

from .store import State

LIST_FIELDS = {
    "include": ("keywords", "include"),
    "exclude": ("keywords", "exclude"),
    "skill": ("keywords", "skills"),
    "boost": ("keywords", "boost"),
    "location": ("location", "allow"),
    "preferred": ("location", "preferred"),
    "company": ("companies", "prefer"),
    "blockedcompany": ("companies", "exclude"),
}
NUMBER_FIELDS = {
    "maxexp": ("max_experience_years", 0, 40, "years"),
    "salary": ("min_salary_lpa", 0, 1000, "LPA"),
    "maxage": ("max_age_days", 1, 365, "days"),
}
MAX_TERM_LENGTH = 80
MAX_LIST_ITEMS = 100

HELP = (
    "<b>Job alert preferences</b>\n"
    "/prefs — show current settings\n"
    "/include add|remove &lt;term&gt; — required job keywords\n"
    "/exclude add|remove &lt;term&gt; — title terms to reject\n"
    "/skill add|remove &lt;term&gt; — ranking skills\n"
    "/boost add|remove &lt;term&gt; — ranking terms\n"
    "/location add|remove &lt;place&gt; — allowed locations\n"
    "/preferred add|remove &lt;place&gt; — locations to rank higher\n"
    "/company add|remove &lt;name&gt; — companies to rank higher\n"
    "/blockedcompany add|remove &lt;name&gt; — companies to reject\n"
    "/maxexp &lt;years|off&gt; · /salary &lt;LPA|off&gt; · /maxage &lt;days&gt;\n"
    "/resetprefs — restore all preferences from config.yaml\n"
    "Use quotes for multiword terms, for example: /include add \"spring boot\"."
)


def _effective_list(config: dict, state: State, key: str) -> list[str]:
    section, name = LIST_FIELDS[key]
    value = state.preferences.get(f"{section}.{name}", config.get(section, {}).get(name, []))
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str) and item.strip()][:MAX_LIST_ITEMS]


def apply_preferences(config: dict, state: State) -> dict:
    """Apply persisted overrides without mutating the base YAML configuration."""
    effective = copy.deepcopy(config)
    for _key, (section, name) in LIST_FIELDS.items():
        override = state.preferences.get(f"{section}.{name}")
        if isinstance(override, list):
            effective.setdefault(section, {})[name] = [
                item.strip() for item in override if isinstance(item, str) and item.strip()
            ][:MAX_LIST_ITEMS]
    for key, (name, _low, _high, _unit) in NUMBER_FIELDS.items():
        if name in state.preferences:
            value = state.preferences[name]
            if value is None and key in {"maxexp", "salary"}:
                effective.setdefault("run", {})[name] = None
            elif isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                _field, low, high, _unit = NUMBER_FIELDS[key]
                if low <= value <= high:
                    effective.setdefault("run", {})[name] = value
    return effective


def _clean_term(value: str) -> str:
    value = " ".join(value.split())
    if not value or len(value) > MAX_TERM_LENGTH:
        raise ValueError(f"Terms must contain 1 to {MAX_TERM_LENGTH} characters.")
    if value.startswith("/") or any(ord(char) < 32 for char in value):
        raise ValueError("That term contains unsupported characters.")
    return value


def _show(config: dict, state: State) -> str:
    lines = ["<b>Your job preferences</b>"]
    labels = (
        ("include", "Required keywords"), ("exclude", "Rejected title terms"),
        ("skill", "Ranking skills"), ("boost", "Boost terms"), ("location", "Allowed locations"),
        ("preferred", "Preferred locations"), ("company", "Preferred companies"),
        ("blockedcompany", "Blocked companies"),
    )
    for key, label in labels:
        values = _effective_list(config, state, key)
        shown = ", ".join(html.escape(str(value)) for value in values) if values else "(none)"
        lines.append(f"<b>{label}:</b> {shown}")
    for key, (name, _low, _high, unit) in NUMBER_FIELDS.items():
        value = state.preferences.get(name, config.get("run", {}).get(name))
        label = {"maxexp": "Experience cap", "salary": "Minimum salary", "maxage": "Maximum job age"}[key]
        shown = "off" if value is None else f"{value:g} {unit}" if isinstance(value, float) else f"{value} {unit}"
        lines.append(f"<b>{label}:</b> {shown}")
    lines.append("Send /help for commands. Changes apply to the next job check.")
    return "\n".join(lines)


def handle_command(text: str, config: dict, state: State) -> str | None:
    """Validate and apply one command; return safe HTML feedback, ignoring ordinary messages."""
    if not text.startswith("/"):
        return None
    try:
        parts = shlex.split(text)
    except ValueError:
        return "I couldn't parse that command. Use /help for examples."
    if not parts:
        return None
    command = parts[0].split("@", 1)[0].lower().lstrip("/")
    if command in {"start", "help"}:
        return HELP
    if command in {"prefs", "preferences"}:
        return _show(config, state)
    if command == "resetprefs":
        if len(parts) != 1:
            return "Usage: /resetprefs. This restores the preferences from config.yaml."
        state.preferences.clear()
        return "Restored all preferences from config.yaml. Changes apply to the next job check."

    if command in LIST_FIELDS:
        if len(parts) < 3 or parts[1].lower() not in {"add", "remove"}:
            return f"Usage: /{command} add|remove &lt;term&gt;. See /help."
        try:
            term = _clean_term(" ".join(parts[2:]))
        except ValueError as exc:
            return str(exc)
        values = _effective_list(config, state, command)
        match = next((value for value in values if value.casefold() == term.casefold()), None)
        if parts[1].lower() == "add":
            if match:
                return f"Already present in /{command}: {html.escape(term)}."
            if len(values) >= MAX_LIST_ITEMS:
                return f"/{command} is limited to {MAX_LIST_ITEMS} entries. Remove one first."
            values.append(term)
            action = "Added"
        else:
            if not match:
                return f"Not found in /{command}: {html.escape(term)}."
            values.remove(match)
            action = "Removed"
        section, name = LIST_FIELDS[command]
        state.preferences[f"{section}.{name}"] = values
        return f"{action} <b>{html.escape(term)}</b> in /{command}. Changes apply to the next job check."

    if command in NUMBER_FIELDS:
        if len(parts) != 2:
            return f"Usage: /{command} &lt;number|off&gt;. See /help."
        name, low, high, unit = NUMBER_FIELDS[command]
        raw = parts[1].lower()
        if raw == "off" and command in {"maxexp", "salary"}:
            state.preferences[name] = None
            return f"{command} filter is off. Changes apply to the next job check."
        try:
            value = float(raw)
            if not math.isfinite(value) or not low <= value <= high:
                raise ValueError
        except ValueError:
            return f"Enter a number from {low} to {high} {unit}; use /{command} off to disable it where supported."
        # Keep user-facing integral values tidy while preserving fractional experience/salary values.
        stored: int | float = int(value) if value.is_integer() else value
        state.preferences[name] = stored
        return f"Set {command} to {stored:g} {unit}. Changes apply to the next job check."

    return "Unknown command. Use /help to see available preferences."


def process_updates(config: dict, state: State, updates: list[dict], chat_id: str,
                    reply: Callable[[str], bool]) -> int:
    """Handle a batch in order; advance the offset for every examined update, including unauthorized chats."""
    processed = 0
    valid_updates = [update for update in updates if isinstance(update, dict)]
    for update in sorted(valid_updates, key=lambda item: item.get("update_id", -1)):
        update_id = update.get("update_id")
        if type(update_id) is not int or update_id < 0:
            continue
        message = update.get("message")
        if isinstance(message, dict):
            chat = message.get("chat") or {}
            text = message.get("text")
            # String comparison avoids numeric formatting differences and never trusts the command text.
            if isinstance(chat, dict) and str(chat.get("id", "")) == str(chat_id) and isinstance(text, str):
                response = handle_command(text, config, state)
                if response is not None:
                    reply(response)  # State changes are saved even if Telegram temporarily rejects the reply.
        state.telegram_update_offset = max(state.telegram_update_offset or 0, update_id + 1)
        processed += 1
    return processed
