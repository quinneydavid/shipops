"""Settings page edits: validation, replace-not-merge, history, and the save endpoint's same-origin + token checks."""
import pytest
from starlette.testclient import TestClient

from shipops import config, settings_edit

BODY = {"accounts": [{"name": "my-org", "kind": "org"}, {"name": "me", "kind": "user"}],
        "owners": [{"name": "personal", "label": "Personal", "tone": "blue", "private": ["my-org"], "public": ["me", "my-org"],
                    "public_default": "my-org"}],
        "default_owner": "personal"}


def test_valid_body_puts_the_default_first():
    f = settings_edit.github(BODY)
    assert f["git"]["owners"]["personal"]["public"] == ["my-org", "me"] and f["_replace"] == ["git.owners", "git.accounts"]


@pytest.mark.parametrize("change,msg", [
    ({"accounts": [{"name": "bad name", "kind": "org"}]}, "not a valid GitHub name"),
    ({"owners": [{"name": "personal", "private": ["ghost"]}]}, "unknown account ghost"),
    ({"owners": [{"name": "personal"}]}, "pick at least one account"),
    ({"owners": [{"name": "Bad", "private": ["my-org"]}]}, "lowercase"),
    ({"owners": [{"name": "personal", "private": ["my-org"], "tone": "pink"}]}, "colour"),
    ({"default_owner": "nobody"}, "is not an owner"),
    ({"owners": [{"name": "personal", "label": "github_pat_abc", "private": ["my-org"]}]}, "secret"),
])
def test_refusals(change, msg):
    with pytest.raises(settings_edit.EditError, match=msg):
        settings_edit.github({**BODY, **change})


def test_save_replaces_sections_keeps_tokens_and_history(tmp_path):
    main = tmp_path / "shipops.yaml"
    main.write_text("git:\n  org: my-org\n  owners:\n    old: {private: [my-org]}\n  accounts:\n    me: {kind: user}\n")
    (tmp_path / "shipops.d").mkdir()
    (tmp_path / "shipops.d" / "github.yaml").write_text("git:\n  accounts:\n    me: {token: 'file:/t', token_expires: '2027-01-01'}\n")
    s = config.load(str(main))
    settings_edit.save(s, settings_edit.github(BODY))
    s = config.load(str(main))
    assert list(s.get("git.owners")) == ["personal"]                                  # "old" is gone (replaced)
    assert s.get("git.accounts")["me"] == {"kind": "user", "token": "file:/t", "token_expires": "2027-01-01"}
    assert s.get("git.org") == "my-org" and main.read_text().count("old") == 1        # main file untouched
    settings_edit.save(s, settings_edit.github(BODY))
    assert len(list((tmp_path / "shipops.d" / ".history").glob("dashboard-*.yaml"))) == 1


def test_endpoint_needs_same_origin_and_token(tmp_path, monkeypatch):
    from shipops import dashboard
    main = tmp_path / "shipops.yaml"
    main.write_text("git:\n  org: my-org\n")
    monkeypatch.setenv("SHIPOPS_CONFIG", str(main))
    monkeypatch.setattr(config, "DEFAULT_PATHS", [str(main)])
    app = dashboard.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None)
    c = TestClient(app)
    tok = c.get("/api/settings").json()["csrf"]
    url, ok = "/api/settings/github", {"origin": "http://testserver", "x-shipops-token": tok}
    assert c.post(url, json=BODY, headers={"origin": "http://evil.example", "x-shipops-token": tok}).status_code == 403
    assert c.post(url, json=BODY, headers={"origin": "http://testserver", "x-shipops-token": "wrong"}).status_code == 403
    assert c.post(url, json=BODY, headers={"x-shipops-token": tok}).status_code == 403              # no Origin
    bad = c.post(url, json={**BODY, "default_owner": "x"}, headers=ok)
    assert bad.status_code == 400 and "is not an owner" in bad.json()["error"]
    r = c.post(url, json=BODY, headers=ok)
    assert r.status_code == 200 and r.json()["github"]["owners"][0]["name"] == "personal"
    assert config.load(str(main)).get("git.default_owner") == "personal"


def test_code_exchange_only_for_a_state_this_dashboard_issued(tmp_path, monkeypatch):
    from shipops import dashboard, githubsetup
    main = tmp_path / "shipops.yaml"
    main.write_text("git:\n  org: my-org\ndashboard:\n  public_url: https://s.example.org\n")
    monkeypatch.setattr(config, "DEFAULT_PATHS", [str(main)])
    used = []
    monkeypatch.setattr(githubsetup, "app", lambda s, code: used.append(code) or 0)
    c = TestClient(dashboard.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None))
    assert c.get("/setup/github-app/done?code=abc&state=forged").status_code == 400 and used == []
    import re as _re
    state = _re.search(r"state=([A-Za-z0-9_-]+)", c.get("/setup/github-app").text).group(1)
    assert c.get(f"/setup/github-app/done?code=abc&state={state}").status_code == 200 and used == ["abc"]
    assert c.get(f"/setup/github-app/done?code=abc&state={state}").status_code == 400            # a state works once


def test_token_endpoint_checks_and_never_echoes(tmp_path, monkeypatch):
    from shipops import dashboard, githubsetup
    main = tmp_path / "shipops.yaml"
    main.write_text("git:\n  org: my-org\n  accounts:\n    work-org: {kind: org, access: token}\n")
    monkeypatch.setattr(config, "DEFAULT_PATHS", [str(main)])
    seen = []
    monkeypatch.setattr(githubsetup, "store_token", lambda s, a, v: (seen.append((a, v)) or (True, "token for work-org stored")))
    c = TestClient(dashboard.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None))
    tok = c.get("/api/settings").json()["csrf"]
    url = "/api/settings/github/token"
    assert c.post(url, json={"account": "work-org", "token": "github_pat_s"}, headers={"origin": "http://evil", "x-shipops-token": tok}).status_code == 403
    r = c.post(url, json={"account": "work-org", "token": "github_pat_s"}, headers={"origin": "http://testserver", "x-shipops-token": tok})
    assert r.status_code == 200 and "github_pat_s" not in r.text and seen == [("work-org", "github_pat_s")]


def test_org_token_access_store_and_create(tmp_path, monkeypatch):
    from shipops import githubsetup, repos
    main = tmp_path / "shipops.yaml"
    main.write_text(f"git:\n  org: my-org\n  owners:\n    work: {{private: [me], public: [work-org]}}\n"
                    f"  accounts:\n    me: {{kind: user}}\n    work-org: {{kind: org, access: token}}\nsecrets:\n  store: file:{tmp_path}/sec\n")
    s = config.load(str(main))
    calls = []

    def call(tok, m, p, b=None):
        calls.append((m, p))
        return ({"login": "me"}, {"github-authentication-token-expiration": "2027-11-18 00:00:00 UTC"})
    ok, msg = githubsetup.store_token(s, "work-org", "github_pat_org", call=call)
    assert ok and ("GET", "/orgs/work-org/repos?per_page=1") in calls and not any(m == "POST" for m, _ in calls)
    s = config.load(str(main))
    assert repos.creation_method(s, "work-org") == "token"
    made = []
    monkeypatch.setattr(repos, "user_api", lambda tok, m, path, body=None: made.append((tok, m, path)) or
                        ((_ for _ in ()).throw(repos.ghmod.GitHubError("-> 404")) if m == "GET" else {}))
    monkeypatch.setattr(repos, "_seed", lambda gh, name, path, run, *a, **k: True)
    out = repos.create(s, "tool", owner="work", visibility="public")
    assert out["ok"] and ("github_pat_org", "POST", "/orgs/work-org/repos") in made


RAW = {"llm": {"models": ["a", "b"]}, "git": {"owners": {"home": {}, "work": {}}}}


def test_section_llm_and_cross_checks():
    f = settings_edit.section("llm", {"llm.models": ["a", "b", "c"], "llm.local_models": ["a"], "llm.default_model": "c",
                                      "llm.max_budget": "12.5", "llm.budget_duration": "30d", "llm.service_key": "vault:x/y#K"}, RAW)
    assert f["llm"]["models"] == ["a", "b", "c"] and f["llm"]["max_budget"] == 12.5 and f["llm"]["base_url"] is None
    assert "llm.models" in f["_replace"]
    for body, msg in [({"llm.default_model": "zzz"}, "one of"), ({"llm.local_models": ["q"]}, "first list"),
                      ({"llm.service_key": "sk-raw"}, "reference"), ({"llm.budget_duration": "a month"}, "30d"),
                      ({"llm.service_key": "github_pat_abc"}, "secret")]:
        with pytest.raises(settings_edit.EditError, match=msg):
            settings_edit.section("llm", body, RAW)


def test_section_publish_tv_sizes():
    with pytest.raises(settings_edit.EditError, match="not a valid pattern"):
        settings_edit.section("publish", {"publish.forbidden": ["(unclosed"]}, RAW)
    assert settings_edit.section("tv", {"tv.discreet_owners": ["work"]}, RAW)["tv"]["discreet_owners"] == ["work"]
    with pytest.raises(settings_edit.EditError, match="only home, work"):
        settings_edit.section("tv", {"tv.discreet_owners": ["nobody"]}, RAW)
    f = settings_edit.section("sizes", {"hypervisor.sizes": {"s": {"vcpu": "2", "memory_gib": "4", "disk_gib": "40"}}}, RAW)
    assert f["hypervisor"]["sizes"]["s"] == {"vcpu": 2, "memory_gib": 4, "disk_gib": 40}
    with pytest.raises(settings_edit.EditError, match="1-64 vCPU"):
        settings_edit.section("sizes", {"hypervisor.sizes": {"m": {"vcpu": 0, "memory_gib": 4, "disk_gib": 40}}}, RAW)
    with pytest.raises(settings_edit.EditError, match="unknown section"):
        settings_edit.section("vault", {}, RAW)                         # connection settings stay file-only


def test_section_saved_and_cleared(tmp_path):
    main = tmp_path / "shipops.yaml"
    main.write_text("vm:\n  timezone: UTC\n  apt_mirror: http://old.example/ubuntu\n")
    s = config.load(str(main))
    settings_edit.save(s, settings_edit.section("vm", {"vm.timezone": "Europe/Amsterdam", "vm.apt_mirror": ""}, s.raw))
    s = config.load(str(main))
    assert s.get("vm.timezone") == "Europe/Amsterdam" and s.get("vm.apt_mirror") is None and s.get("vm.apt_mirror", "d") == "d"


def test_pasted_secret_goes_to_the_store_and_becomes_a_reference(tmp_path):
    main = tmp_path / "shipops.yaml"
    main.write_text(f"secrets:\n  store: file:{tmp_path}/sec\nbackup:\n  provider: hycu\n")
    s = config.load(str(main))
    body = settings_edit.store_pasted("backup", {"backup.provider": "hycu", "__new_secrets__": {"backup.hycu.api_key": "abc123secret"}}, s)
    assert body["backup.hycu.api_key"] == f"file:{tmp_path}/sec/HYCU_API_KEY" and "__new_secrets__" not in body
    assert (tmp_path / "sec" / "HYCU_API_KEY").read_text() == "abc123secret"
    frag = settings_edit.section("backup", body, s.raw)
    assert frag["backup"]["hycu"]["api_key"].startswith("file:")
    with pytest.raises(settings_edit.EditError, match="does not take a secret"):
        settings_edit.store_pasted("backup", {"__new_secrets__": {"backup.hycu.url": "x"}}, s)


def test_approve_needs_the_page_token(tmp_path, monkeypatch):
    from shipops import dashboard
    main = tmp_path / "shipops.yaml"
    main.write_text("git:\n  org: my-org\n")
    monkeypatch.setattr(config, "DEFAULT_PATHS", [str(main)])
    c = TestClient(dashboard.build_app(str(tmp_path / "r.db"), pipeline_collect=lambda row, prev: None))
    assert c.post("/api/projects/x/approve", headers={"origin": "http://testserver", "x-shipops-token": "nope"}).status_code == 403
    tok = c.get("/api/projects").json()["csrf"]
    assert c.post("/api/projects/x/approve", headers={"origin": "http://testserver", "x-shipops-token": tok}).status_code == 404


def test_yaml_fields_for_observe_and_facts():
    f = settings_edit.section("observe", {"observe.clusters": "core: {server: https://k, vault_role: k8s-core/creds/x}",
                                          "observe.log_tail_max": "200"}, RAW)
    assert f["observe"]["clusters"]["core"]["vault_role"] == "k8s-core/creds/x" and f["observe"]["log_tail_max"] == 200
    with pytest.raises(settings_edit.EditError, match="mapping"):
        settings_edit.section("observe", {"observe.clusters": "- a\n- b"}, RAW)
    with pytest.raises(settings_edit.EditError, match="YAML"):
        settings_edit.section("facts", {"facts.services": "a: [unclosed"}, RAW)
    with pytest.raises(settings_edit.EditError, match="secret"):
        settings_edit.section("facts", {"facts.services": "- {name: x, note: ghp_abcdefghijklmnopqrstuvwxyz0123}"}, RAW)
    assert settings_edit.section("facts", {"facts.services": "- {name: S3, url: http://s3:9000}"}, RAW)["facts"]["services"][0]["name"] == "S3"
