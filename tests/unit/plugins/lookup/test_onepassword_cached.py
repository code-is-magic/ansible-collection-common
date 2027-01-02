# Copyright: (c) 2026, Richard Lynch
# GNU General Public License v3.0+ (see https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for plugins/lookup/onepassword_cached.py — where the cache file lives.

The cache path is NOT fixed: a relative ``cache_file`` resolves against the directory of the active
ansible.cfg when there is one, and against the WORKING DIRECTORY when there is not. That second
case is the one that surprises: the same play started from two directories reads two different
caches, so a warm cache looks cold and every read becomes a real `op` call. These tests pin the
documented behaviour, including through ``run()`` itself, so the docs and the code cannot drift.
"""

from __future__ import annotations

import json
import os
import stat

import pytest

from ansible_collections.richard_lynch.common.plugins.lookup import onepassword_cached as opc

TERM, VAULT, FIELD = "service/example-app/db-password", "Example-Vault", "password"
KEY = f"{VAULT}:{TERM}:{FIELD}:"


def test_relative_path_resolves_against_the_ansible_cfg_directory(tmp_path):
    cfg = tmp_path / "project" / "ansible.cfg"
    got = opc.resolve_cache_path(".credentials_cache.json", {"ansible_config_file": str(cfg)})
    assert got == str(tmp_path / "project" / ".credentials_cache.json")


def test_without_a_config_file_it_resolves_against_the_working_directory(tmp_path):
    got = opc.resolve_cache_path(".credentials_cache.json", {}, cwd=str(tmp_path))
    assert got == str(tmp_path / ".credentials_cache.json")


def test_without_variables_at_all_it_uses_the_real_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert opc.resolve_cache_path(".credentials_cache.json") == os.path.join(
        os.getcwd(), ".credentials_cache.json"
    )


def test_an_empty_config_file_variable_falls_back_to_the_working_directory(tmp_path):
    # ansible_config_file is None/'' when Ansible runs with no config file; that must not resolve
    # to a path relative to '' (i.e. silently the cwd of whatever imported the plugin).
    for empty in (None, ""):
        got = opc.resolve_cache_path("c.json", {"ansible_config_file": empty}, cwd=str(tmp_path))
        assert got == str(tmp_path / "c.json")


def test_an_absolute_path_is_used_as_given(tmp_path):
    absolute = str(tmp_path / "elsewhere" / "cache.json")
    cfg = str(tmp_path / "project" / "ansible.cfg")
    assert opc.resolve_cache_path(absolute, {"ansible_config_file": cfg}) == absolute
    assert opc.resolve_cache_path(absolute, {}, cwd="/nonexistent") == absolute


def test_no_name_means_the_documented_default():
    got = opc.resolve_cache_path(None, {}, cwd="/x")
    assert got == os.path.join("/x", opc.DEFAULT_CACHE_FILE)


def test_documented_default_matches_the_code():
    import yaml

    doc = yaml.safe_load(opc.DOCUMENTATION)
    assert doc["options"]["cache_file"]["default"] == opc.DEFAULT_CACHE_FILE


@pytest.fixture
def lookup(monkeypatch):
    """A LookupModule whose module-level cache starts empty for each test."""
    monkeypatch.setattr(opc, "CACHE", {})
    module = opc.LookupModule()
    # Instantiated directly rather than through the plugin loader, so it has no option
    # definitions; stand in the documented defaults for the options run() reads.
    defaults = {"cache_file": opc.DEFAULT_CACHE_FILE, "missing": "fail", "refresh": False}
    monkeypatch.setattr(module, "set_options", lambda **_k: None)
    monkeypatch.setattr(module, "get_option", defaults.get)
    return module


def test_run_reads_a_cache_hit_from_the_cwd_when_no_config_file_is_set(
    tmp_path, monkeypatch, lookup
):
    # End to end through run(): a value cached in the cwd is returned WITHOUT any 1Password
    # call. The upstream loader is replaced with one that fails the test if it is ever reached.
    (tmp_path / ".credentials_cache.json").write_text(json.dumps({KEY: "from-cwd-cache"}))
    monkeypatch.chdir(tmp_path)

    def no_op_calls(*_a, **_k):
        raise AssertionError("cache hit must not reach community.general.onepassword")

    monkeypatch.setattr("ansible.plugins.loader.lookup_loader.get", no_op_calls)
    assert lookup.run([TERM], variables={}, vault=VAULT, field=FIELD) == ["from-cwd-cache"]


def test_run_prefers_the_config_directory_over_the_cwd(tmp_path, monkeypatch, lookup):
    project, elsewhere = tmp_path / "project", tmp_path / "elsewhere"
    project.mkdir()
    elsewhere.mkdir()
    (project / ".credentials_cache.json").write_text(json.dumps({KEY: "from-project"}))
    (elsewhere / ".credentials_cache.json").write_text(json.dumps({KEY: "from-cwd"}))
    monkeypatch.chdir(elsewhere)
    variables = {"ansible_config_file": str(project / "ansible.cfg")}
    assert lookup.run([TERM], variables=variables, vault=VAULT, field=FIELD) == ["from-project"]


ENV_VAR = "OP_CREDENTIALS_CACHE_FILE"


@pytest.fixture
def loaded(tmp_path, monkeypatch):
    """The lookup with Ansible's real option handling, fed from the plugin's own documentation.

    Registered by hand instead of through the plugin loader, which finds a collection only under
    ``ansible-test`` and not under plain ``pytest``. The upstream 1Password lookup is replaced with
    one that returns a fixed value.
    """
    import yaml
    from ansible import constants
    from ansible.plugins.loader import lookup_loader

    monkeypatch.setattr(opc, "CACHE", {})
    monkeypatch.delenv(ENV_VAR, raising=False)
    monkeypatch.delenv("OP_CONNECT_HOST", raising=False)
    monkeypatch.delenv("OP_CONNECT_TOKEN", raising=False)
    name = "richard_lynch.common.onepassword_cached"
    options = yaml.safe_load(opc.DOCUMENTATION)["options"]
    constants.config.initialize_plugin_configuration_definitions("lookup", name, options)
    module = opc.LookupModule()
    module._load_name = name
    calls = []
    failures = []
    values = ["fetched"]

    class Upstream:
        def run(self, _terms, **_kwargs):
            calls.append(_kwargs)
            if failures:
                raise failures[0]
            return [values[0]]

    monkeypatch.setattr(lookup_loader, "get", lambda *_a, **_k: Upstream())
    project = tmp_path / "project"
    project.mkdir()
    variables = {"ansible_config_file": str(project / "ansible.cfg")}

    def read(**kwargs):
        call_variables = kwargs.pop("variables", variables)
        kwargs.setdefault("vault", VAULT)
        kwargs.setdefault("field", FIELD)
        return module.run([TERM], variables=call_variables, **kwargs)

    read.calls = calls
    read.failures = failures
    read.values = values
    read.variables = variables
    return read


def written(root):
    """Every cache file under ``root``, after checking that each holds the fetched value."""
    files = sorted(p for p in root.rglob("*") if p.is_file())
    assert all(json.loads(p.read_text()) == {KEY: "fetched"} for p in files)
    return files


def test_without_argument_or_environment_the_default_path_is_used(tmp_path, loaded):
    assert loaded() == ["fetched"]
    assert written(tmp_path) == [tmp_path / "project" / opc.DEFAULT_CACHE_FILE]


def test_the_environment_variable_moves_the_cache(tmp_path, monkeypatch, loaded):
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "from-env.json"))
    assert loaded() == ["fetched"]
    assert written(tmp_path) == [tmp_path / "from-env.json"]


def test_an_explicit_argument_wins_over_the_environment(tmp_path, monkeypatch, loaded):
    monkeypatch.setenv(ENV_VAR, str(tmp_path / "from-env.json"))
    assert loaded(cache_file=str(tmp_path / "from-argument.json")) == ["fetched"]
    assert written(tmp_path) == [tmp_path / "from-argument.json"]


@pytest.mark.parametrize("already_there", [False, True])
def test_the_cache_is_only_readable_by_its_owner(tmp_path, monkeypatch, loaded, already_there):
    path = tmp_path / "from-env.json"
    if already_there:
        path.write_text("{}")
        path.chmod(0o644)
    monkeypatch.setenv(ENV_VAR, str(path))
    old = os.umask(0)
    try:
        loaded()
    finally:
        os.umask(old)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_connect_options_and_variables_choose_route_and_fail_closed(tmp_path, loaded, monkeypatch):
    from ansible.errors import AnsibleError

    host, token = "https://connect.example.com", "fake-connect-token-value"
    token_file = tmp_path / "token"
    token_file.write_text(f"  {token}\n")
    # The lookup itself never reads the exported settings: with none of its own set, the
    # upstream call is what it always was.
    monkeypatch.setenv("OP_CONNECT_HOST", host)
    monkeypatch.setenv("OP_CONNECT_TOKEN", token)
    assert loaded() == ["fetched"]
    assert loaded.calls == [{"variables": loaded.variables, "field": FIELD, "vault": VAULT}]
    for options in (
        {"connect_host": host, "connect_token": token},
        {"connect_host": host, "connect_token_file": str(token_file)},
        {"variables": {**loaded.variables, "onepassword_connect_host": host,
                       "onepassword_connect_token": token}},
        {"variables": {**loaded.variables, "onepassword_connect_host": host,
                       "onepassword_connect_token_file": str(token_file)}},
    ):
        assert loaded(refresh=True, **options) == ["fetched"]
        assert loaded.calls[-1]["connect_host"] == host
        assert loaded.calls[-1]["connect_token"] == token
    empty = tmp_path / "empty"
    empty.write_text("  \n")
    for options in (
        {"connect_host": host},
        {"connect_token": token},
        {"connect_host": "", "connect_token": ""},
        {"connect_host": host, "connect_token": " "},
        {"connect_host": host, "connect_token": token, "connect_token_file": str(token_file)},
        {"connect_host": host, "connect_token_file": str(empty)},
        {"connect_host": host, "connect_token_file": str(tmp_path / "absent")},
    ):
        count = len(loaded.calls)
        with pytest.raises(AnsibleError, match="Connect"):
            loaded(**options)
        assert len(loaded.calls) == count


def test_connect_failure_and_missing_empty_never_fall_back(loaded, monkeypatch):
    from ansible.errors import AnsibleError

    warnings = []
    monkeypatch.setattr(opc.display, "warning", warnings.append)
    loaded.failures.append(RuntimeError("refused"))
    options = {"connect_host": "https://connect.example.com", "connect_token": "fake-token"}
    with pytest.raises(AnsibleError, match="Connect.*refused"):
        loaded(**options)
    assert len(loaded.calls) == 1
    # A refused read fails under missing=empty too, and is not cached as a miss.
    with pytest.raises(AnsibleError, match="Connect.*refused"):
        loaded(missing="empty", **options)
    assert len(loaded.calls) == 2 and not warnings
    # Only a read that returns no value is a miss.
    loaded.failures.clear()
    loaded.values[0] = None
    with pytest.raises(AnsibleError, match="Connect.*No value"):
        loaded(**options)
    assert loaded(missing="empty", **options) == [""]
    assert "Connect" in warnings[-1]
    assert loaded(missing="empty", **options) == [""]
    assert len(loaded.calls) == 4


def test_connect_disabled_switches_to_service_account(loaded, monkeypatch):
    from ansible.errors import AnsibleError

    warnings = []
    monkeypatch.setattr(opc.display, "warning", warnings.append)
    monkeypatch.delenv("OP_CONNECT_HOST", raising=False)
    monkeypatch.delenv("OP_CONNECT_TOKEN", raising=False)
    variables = {**loaded.variables, "onepassword_connect_host": "https://connect.example.com",
                 "onepassword_connect_token": "fake-token", "onepassword_connect_disabled": True}
    assert loaded(variables=variables) == ["fetched"]
    assert "connect_host" not in loaded.calls[-1]
    assert "connect_token" not in loaded.calls[-1]
    assert "Connect" in warnings[-1] and "service account" in warnings[-1]
    assert "fake-token" not in warnings[-1] and "example.com" not in warnings[-1]
    # Upstream and the op CLI would still read through Connect from these, so the switch fails.
    monkeypatch.setenv("OP_CONNECT_HOST", "https://connect.example.com")
    with pytest.raises(AnsibleError, match="switched off.*OP_CONNECT_HOST"):
        loaded(variables=variables, refresh=True)
    assert len(loaded.calls) == 1


def test_connect_and_service_account_cache_are_separate(tmp_path, loaded):
    options = {"connect_host": "https://connect.example.com", "connect_token": "fake-token"}
    assert loaded() == ["fetched"]
    loaded.values[0] = "from-connect"
    assert loaded(**options) == ["from-connect"]
    assert len(loaded.calls) == 2
    cache = tmp_path / "project" / opc.DEFAULT_CACHE_FILE
    assert json.loads(cache.read_text()) == {KEY: "fetched", "connect": {KEY: "from-connect"}}
    opc.CACHE = {}
    assert loaded() == ["fetched"]
    assert loaded(**options) == ["from-connect"]
    assert len(loaded.calls) == 2
    loaded.values[0] = "refreshed"
    assert loaded(refresh=True, **options) == ["refreshed"]
    assert loaded() == ["fetched"]
    assert len(loaded.calls) == 3


def test_connect_requires_vault_before_upstream(loaded):
    from ansible.errors import AnsibleError

    with pytest.raises(AnsibleError, match="Connect.*vault"):
        loaded(vault=None, connect_host="https://connect.example.com", connect_token="fake-token")
    assert not loaded.calls


def test_connect_token_is_redacted_from_output_errors_and_cache(tmp_path, loaded, monkeypatch):
    from ansible.errors import AnsibleError

    token = "fake-connect-token-value"
    output = []
    monkeypatch.setattr(opc.display, "vvv", output.append)
    monkeypatch.setattr(opc.display, "warning", output.append)
    options = {"connect_host": "https://connect.example.com", "connect_token": token}
    loaded.failures.append(RuntimeError(f"refused {token}"))
    with pytest.raises(AnsibleError) as exc:
        loaded(**options)
    assert token not in str(exc.value)
    assert exc.value.__cause__ is None and exc.value.__context__ is None
    loaded.failures.clear()
    loaded.values[0] = None
    assert loaded(missing="empty", **options) == [""]
    loaded.values[0] = f"echo {token}"
    with pytest.raises(AnsibleError) as exc:
        loaded(refresh=True, **options)
    assert token not in str(exc.value)
    loaded.values[0] = "fetched"
    assert loaded(refresh=True, **options) == ["fetched"]
    assert all(token not in line for line in output)
    # A token file that cannot be decoded: nothing chained to the error holds its bytes.
    undecodable = tmp_path / "undecodable"
    undecodable.write_bytes(b"\xff \n")
    assert loaded(refresh=True, connect_host="https://connect.example.com",
                  connect_token_file=str(undecodable)) == ["fetched"]
    assert token.encode() not in (tmp_path / "project" / opc.DEFAULT_CACHE_FILE).read_bytes()
