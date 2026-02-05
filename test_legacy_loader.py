import json
from pathlib import Path

from cisco.legacy_loader import loadUsers


def test_load_users_filters_active(tmp_path: Path):
    # Prepare a temporary JSON file with mixed active statuses
    users = [
        {"id": 1, "name": "Alice", "active": True},
        {"id": 2, "name": "Bob", "active": False},
        {"id": 3, "name": "Carol", "active": True},
    ]
    json_path = tmp_path / "users.json"
    json_path.write_text(json.dumps(users))

    result = loadUsers(str(json_path))
    assert isinstance(result, list)
    # Only active users should be returned
    assert [u["id"] for u in result] == [1, 3]


def test_load_users_file_not_found(tmp_path: Path):
    missing = tmp_path / "missing.json"
    result = loadUsers(str(missing))
    assert result == []
