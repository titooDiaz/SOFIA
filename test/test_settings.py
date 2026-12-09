import pytest

from sofia.settings import UserSettings


def test_user_settings_are_persisted_and_validated(tmp_path):
    settings = UserSettings(tmp_path)

    updated = settings.update({
        "activation_seconds": 1.5,
        "silence_seconds": 1.25,
        "retry_limit": 7,
    })

    assert updated["activation_seconds"] == 1.5
    assert updated["silence_seconds"] == 1.25
    assert UserSettings(tmp_path).get()["retry_limit"] == 7


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("activation_seconds", 0),
        ("activation_seconds", 11),
        ("silence_seconds", 0.1),
        ("silence_seconds", 6),
        ("retry_limit", -1),
        ("retry_limit", 11),
        ("retry_limit", 2.5),
        ("unexpected", True),
    ],
)
def test_user_settings_reject_invalid_values(tmp_path, key, value):
    with pytest.raises(ValueError):
        UserSettings(tmp_path).update({key: value})
