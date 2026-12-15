import platform

from pytest_flakiness.reporter import get_system_data


def test_linux_distribution(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(
        platform,
        "freedesktop_os_release",
        lambda: {"NAME": "Ubuntu", "VERSION_ID": "24.04"},
    )
    assert get_system_data() == {
        "osName": "Ubuntu",
        "osVersion": "24.04",
        "osArch": "x86_64",
    }


def test_linux_distribution_without_version(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(
        platform, "freedesktop_os_release", lambda: {"NAME": "Arch Linux"}
    )
    data = get_system_data()
    assert data.get("osName") == "Arch Linux"
    assert "osVersion" not in data


def test_linux_without_os_release(monkeypatch):
    def missing_os_release():
        raise FileNotFoundError

    monkeypatch.setattr(platform, "system", lambda: "Linux")
    monkeypatch.setattr(platform, "release", lambda: "6.18.67")
    monkeypatch.setattr(platform, "freedesktop_os_release", missing_os_release)
    data = get_system_data()
    assert data.get("osName") == "Linux"
    assert data.get("osVersion") == "6.18.67"


def test_non_linux(monkeypatch):
    monkeypatch.setattr(platform, "system", lambda: "Windows")
    monkeypatch.setattr(platform, "release", lambda: "11")
    monkeypatch.setattr(platform, "machine", lambda: "AMD64")
    assert get_system_data() == {
        "osName": "Windows",
        "osVersion": "11",
        "osArch": "AMD64",
    }
