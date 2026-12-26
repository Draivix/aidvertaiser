"""The sign-in cache is shared by every process on the machine: two of them start at the same time all day."""

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
import yaml
from google.oauth2.credentials import Credentials

from unified_ads_mcp.auth import oauth_server
from unified_ads_mcp.auth.google_analytics_auth import GoogleAnalyticsAuth
from unified_ads_mcp.auth.google_auth import GoogleAdsAuth
from unified_ads_mcp.auth.google_searchconsole_auth import GoogleSearchConsoleAuth
from unified_ads_mcp.auth.google_tagmanager_auth import GoogleTagManagerAuth


@pytest.fixture(autouse=True)
def cache_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(oauth_server, "TOKEN_CACHE_DIR", tmp_path / "cache")
    return tmp_path / "cache"


def test_a_reader_never_finds_the_file_empty_while_another_process_writes_it(cache_dir):
    token = {"access_token": "a" * 220, "refresh_token": "r" * 100, "created_at": 1}
    oauth_server.save_token("google_searchconsole", token)
    done = threading.Event()

    def write():
        for _ in range(3000):
            oauth_server.save_token("google_searchconsole", token)
        done.set()

    writer = threading.Thread(target=write)
    writer.start()
    unreadable = 0
    while not done.is_set():
        unreadable += oauth_server.load_token("google_searchconsole") != token
    writer.join()

    assert unreadable == 0
    assert [f.name for f in cache_dir.iterdir()] == ["google_searchconsole_token.json"]
    assert (cache_dir / "google_searchconsole_token.json").stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("zone", ["Europe/Prague", "America/New_York", "UTC"])
@pytest.mark.parametrize("auth_class", [GoogleAdsAuth, GoogleAnalyticsAuth, GoogleSearchConsoleAuth, GoogleTagManagerAuth])
def test_a_saved_sign_in_keeps_its_expiry_in_every_time_zone(auth_class, zone, tmp_path, monkeypatch):
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    config = tmp_path / "client.yaml"
    config.write_text(yaml.safe_dump({"client_id": "id", "client_secret": "secret", "developer_token": "dev"}))
    expiry = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(minutes=55)

    first = auth_class(str(config))
    first._credentials = Credentials(token="current", refresh_token="refresh", expiry=expiry)
    first._save_credentials()
    loaded = auth_class(str(config)).get_credentials()

    assert loaded.expiry == expiry
    assert loaded.token == "current"
    monkeypatch.undo()
    time.tzset()
