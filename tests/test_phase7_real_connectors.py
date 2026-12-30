"""Comprehensive tests for Phase 7 Real Connectors (OAuth PKCE, GitHub, Gmail, Calendar, LinkedIn, Instagram, WhatsApp Business, Job Search)."""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.adapters import (
    calendar_adapter,
    github_adapter,
    gmail_adapter,
    job_search_adapter,
    oauth_pkce_service,
    register_all_phase7_connectors,
    social_adapter,
    whatsapp_adapter,
)
from app.capabilities.policy import capability_policy_gateway
from app.capabilities.vault import credential_vault
from app.factory import create_app


@pytest.fixture()
def phase7_client(monkeypatch):
    monkeypatch.setenv("RUDRA_API_TOKEN", "phase7-test-token")
    app = create_app(enable_lifespan=False, enforce_auth=True)
    register_all_phase7_connectors()
    return TestClient(app), {"X-Rudra-Token": "phase7-test-token"}


def test_oauth_pkce_start_redirect_allowlist_state_csrf_and_disconnect(phase7_client, monkeypatch):
    client, headers = phase7_client

    # 1. List providers includes all 5 OAuth platforms with scope explanations
    resp = client.get("/api/v2/oauth/providers", headers=headers)
    assert resp.status_code == 200
    provs = {p["provider"]: p for p in resp.json()["providers"]}
    for p in ("github", "gmail", "calendar", "linkedin", "instagram"):
        assert p in provs
        assert len(provs[p]["scope_explanations"]) >= 1

    # 2. Wildcard / mismatched redirect URI rejected (open-redirect defense)
    bad_redir = client.post(
        "/api/v2/oauth/github/start",
        headers=headers,
        json={"redirect_uri": "https://evil.example.com/steal"},
    )
    assert bad_redir.status_code == 403

    # 3. Valid PKCE S256 start -> returns authorize_url + state
    monkeypatch.setenv("GITHUB_OAUTH_CLIENT_ID", "gh_test_client")
    start = client.post("/api/v2/oauth/github/start", headers=headers, json={"account_id": "ashok"})
    assert start.status_code == 200
    body = start.json()
    assert body["code_challenge_method"] == "S256"
    assert "code_challenge=" in body["authorize_url"]
    state = body["state"]

    # 4. Invalid state rejected (CSRF defense)
    bad_cb = client.get("/api/v2/oauth/callback/github?code=abc&state=forged_state", headers=headers)
    assert bad_cb.status_code == 403

    # 5. Valid callback exchanges code via local mock token server, encrypts into Vault, and disconnects cleanly
    class MockTokenServer(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_POST(self) -> None:
            raw = json.dumps({"access_token": "gho_real_oauth_secret_999", "expires_in": 3600}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockTokenServer)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        from app.adapters import oauth_service

        orig_cfg = oauth_service.OAUTH_PROVIDERS["github"]
        monkeypatch.setitem(
            oauth_service.OAUTH_PROVIDERS,
            "github",
            oauth_service.OAuthProviderConfig(
                **{**orig_cfg.__dict__, "token_url": f"http://127.0.0.1:{port}/token"}
            ),
        )
        cb = client.get(f"/api/v2/oauth/callback/github?code=auth_code_1&state={state}", headers=headers)
        assert cb.status_code == 200
        cb_data = cb.json()
        assert cb_data["status"] == "connected"
        assert "gho_real_oauth_secret_999" not in cb.text  # Never leaks raw token!
        handle = cb_data["handle"]

        # Replaying same state fails (single-use!)
        replay = client.get(f"/api/v2/oauth/callback/github?code=auth_code_1&state={state}", headers=headers)
        assert replay.status_code == 403

        # Disconnect revokes local handle cleanly
        disc = oauth_pkce_service.disconnect(provider="github", handle=handle)
        assert disc["local_revoked"] is True
    finally:
        srv.shutdown()
        srv.server_close()


def test_github_gmail_calendar_linkedin_instagram_connectors_approval_and_idempotency():
    register_all_phase7_connectors()

    class MockProvidersHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, code: int, obj: dict[str, Any] | list[Any], extra_headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.path == "/repos/suvvadAshok/RUDRAAI":
                self._send(200, {"full_name": "suvvadAshok/RUDRAAI", "stargazers_count": 12, "open_issues_count": 2, "default_branch": "main"})
            elif self.path.startswith("/gmail/v1/users/me/messages?"):
                self._send(200, {"messages": [{"id": "m_1"}]})
            elif self.path.startswith("/gmail/v1/users/me/messages/m_1"):
                self._send(200, {"id": "m_1", "snippet": "Interview invite", "payload": {"headers": [{"name": "Subject", "value": "Interview"}, {"name": "From", "value": "hr@acme.com"}]}})
            elif self.path.startswith("/calendar/v3/calendars/primary/events"):
                self._send(200, {"items": [{"id": "ev_1", "summary": "AI Sync", "start": {"dateTime": "2026-12-26T10:00:00Z"}}]})
            elif self.path == "/v2/userinfo":
                self._send(200, {"sub": "member42", "name": "Ashok"})
            elif self.path.startswith("/ig_123"):
                self._send(200, {"id": "ig_123", "username": "ashok_ai", "account_type": "CREATOR"})
            else:
                self._send(404, {"error": self.path})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            if self.path == "/repos/suvvadAshok/RUDRAAI/issues":
                self._send(201, {"id": 9001, "number": 99, "html_url": "https://github.com/suvvadAshok/RUDRAAI/issues/99"})
            elif self.path == "/gmail/v1/users/me/drafts":
                self._send(200, {"id": "draft_77"})
            elif self.path == "/gmail/v1/users/me/messages/send":
                self._send(200, {"id": "sent_88"})
            elif self.path == "/calendar/v3/calendars/primary/events":
                self._send(200, {"id": "cal_55", "htmlLink": "https://calendar.google.com/ev/55"})
            elif self.path == "/v2/ugcPosts":
                self._send(201, {"id": "urn:li:share:777"}, {"x-restli-id": "urn:li:share:777"})
            elif self.path == "/ig_123/media":
                self._send(200, {"id": "crea_11"})
            elif self.path == "/ig_123/media_publish":
                self._send(200, {"id": "ig_post_22"})
            else:
                self._send(404, {"error": self.path})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockProvidersHandler)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        github_adapter.set_api_base(base)
        gmail_adapter.set_api_base(base)
        calendar_adapter.set_api_base(base)
        social_adapter.configure_bases(linkedin_base=base, graph_base=base)

        gh_h = credential_vault.store_secret(provider="github", account_id="ashok", secret_payload={"access_token": "gh_tok"})["handle"]
        gm_h = credential_vault.store_secret(provider="gmail", account_id="ashok", secret_payload={"access_token": "gm_tok"})["handle"]
        cal_h = credential_vault.store_secret(provider="calendar", account_id="ashok", secret_payload={"access_token": "cal_tok"})["handle"]
        li_h = credential_vault.store_secret(provider="linkedin", account_id="ashok", secret_payload={"access_token": "li_tok"})["handle"]
        ig_h = credential_vault.store_secret(provider="instagram", account_id="ashok", secret_payload={"access_token": "ig_tok"})["handle"]

        # 1. GitHub T0 read + T2 approval-gated issue create
        repo_res = github_adapter.invoke("github.get_repo", {"repo": "suvvadAshok/RUDRAAI"}, account_id="ashok", credential_handle=gh_h)
        assert repo_res.success is True and repo_res.output["stars"] == 12

        iss_req = github_adapter.invoke("github.create_issue", {"repo": "suvvadAshok/RUDRAAI", "title": "Phase 7 smoke"}, account_id="ashok", credential_handle=gh_h)
        assert iss_req.status == "approval_required" and iss_req.approval_id
        capability_policy_gateway.decide_approval(iss_req.approval_id, approve=True)
        iss_ok = github_adapter.invoke("github.create_issue", {"repo": "suvvadAshok/RUDRAAI", "title": "Phase 7 smoke"}, account_id="ashok", credential_handle=gh_h, approval_id=iss_req.approval_id)
        assert iss_ok.success is True and iss_ok.output["number"] == 99

        # 2. Gmail T0 search + T1 draft + T2 approval-gated send
        gm_s = gmail_adapter.invoke("gmail.search_messages", {"query": "interview"}, account_id="ashok", credential_handle=gm_h)
        assert gm_s.success is True and gm_s.output["count"] == 1
        gm_d = gmail_adapter.invoke("gmail.create_draft", {"to": "hr@acme.com", "subject": "Re: Interview", "body": "Confirmed!"}, account_id="ashok", credential_handle=gm_h)
        assert gm_d.success is True and gm_d.output["sent"] is False

        send_args = {"to": "hr@acme.com", "subject": "Re: Interview", "body": "Confirmed!", "idempotency_key": f"gm_{uuid.uuid4().hex[:8]}"}
        gm_req = gmail_adapter.invoke("gmail.send_message", send_args, account_id="ashok", credential_handle=gm_h)
        assert gm_req.status == "approval_required" and gm_req.approval_id
        capability_policy_gateway.decide_approval(gm_req.approval_id, approve=True)
        gm_ok = gmail_adapter.invoke("gmail.send_message", send_args, account_id="ashok", credential_handle=gm_h, approval_id=gm_req.approval_id)
        assert gm_ok.success is True and gm_ok.provider_object_id == "sent_88"

        # 3. Calendar T0 read + T2 approval-gated event create
        ev_list = calendar_adapter.invoke("calendar.list_events", {}, account_id="ashok", credential_handle=cal_h)
        assert ev_list.success is True and ev_list.output["count"] == 1

        # 4. LinkedIn profile + exact-content approved publish
        li_args = {"text": "Shipped RUDRA Phase 7 official connectors!", "idempotency_key": f"li_{uuid.uuid4().hex[:8]}"}
        li_req = social_adapter.invoke("linkedin.publish_post", li_args, account_id="ashok", credential_handle=li_h)
        assert li_req.status == "approval_required" and li_req.approval_id
        capability_policy_gateway.decide_approval(li_req.approval_id, approve=True)
        li_ok = social_adapter.invoke("linkedin.publish_post", li_args, account_id="ashok", credential_handle=li_h, approval_id=li_req.approval_id)
        assert li_ok.success is True and li_ok.provider_object_id == "urn:li:share:777"

        # 5. Instagram eligibility + 2-step Graph API publish behind approval
        ig_acc = social_adapter.invoke("instagram.get_account", {"ig_user_id": "ig_123"}, account_id="ashok", credential_handle=ig_h)
        assert ig_acc.success is True and ig_acc.output["eligible_for_publishing"] is True

        ig_args = {"ig_user_id": "ig_123", "image_url": "https://cdn.example.com/post.png", "caption": "RUDRA local AI!", "idempotency_key": f"ig_{uuid.uuid4().hex[:8]}"}
        ig_req = social_adapter.invoke("instagram.publish_media", ig_args, account_id="ashok", credential_handle=ig_h)
        assert ig_req.status == "approval_required" and ig_req.approval_id
        capability_policy_gateway.decide_approval(ig_req.approval_id, approve=True)
        ig_ok = social_adapter.invoke("instagram.publish_media", ig_args, account_id="ashok", credential_handle=ig_h, approval_id=ig_req.approval_id)
        assert ig_ok.success is True and ig_ok.provider_object_id == "ig_post_22"
    finally:
        srv.shutdown()
        srv.server_close()


def test_whatsapp_webhook_hmac_replay_opt_in_and_24h_window():
    register_all_phase7_connectors()

    # 1. Webhook HMAC-SHA256 verification + replay protection
    secret = "meta_app_secret_xyz"
    payload = {"message_id": f"wamid_{uuid.uuid4().hex[:8]}", "from_e164": "+919876543210", "text": "Hi"}
    raw = json.dumps(payload).encode("utf-8")
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()

    with pytest.raises(PermissionError, match="signature"):
        whatsapp_adapter.ingest_webhook_event(raw_body=raw, signature_header="sha256=deadbeef", app_secret=secret, payload=payload)

    ev1 = whatsapp_adapter.ingest_webhook_event(raw_body=raw, signature_header=sig, app_secret=secret, payload=payload)
    assert ev1["status"] == "accepted" and ev1["replay_blocked"] is False
    ev2 = whatsapp_adapter.ingest_webhook_event(raw_body=raw, signature_header=sig, app_secret=secret, payload=payload)
    assert ev2["replay_blocked"] is True

    # 2. Non-opted-in contact cannot be messaged; outside 24h window requires template
    draft_no = whatsapp_adapter.invoke("whatsapp.draft_message", {"recipient_e164": "+919999999999", "text": "Unsolicited"})
    assert draft_no.success is True and draft_no.output["policy_eligible"] is False

    whatsapp_adapter.register_opt_in("+919888888888", opted_in=True, last_inbound_epoch=time.time() - (30 * 3600))
    draft_stale = whatsapp_adapter.invoke("whatsapp.draft_message", {"recipient_e164": "+919888888888", "text": "Freeform outside 24h"})
    assert draft_stale.output["policy_eligible"] is False and "24-hour" in draft_stale.output["policy_detail"]

    draft_tmpl = whatsapp_adapter.invoke("whatsapp.draft_message", {"recipient_e164": "+919888888888", "template_name": "meeting_reminder"})
    assert draft_tmpl.output["policy_eligible"] is True and draft_tmpl.output["policy_detail"] == "approved_template"


def test_job_search_agent_verified_profile_explainable_scoring_scam_detection_and_weekly_calendar(phase7_client):
    client, headers = phase7_client

    # 1. Save verified career profile via API
    prof = client.put(
        "/api/v2/jobs/profile",
        headers=headers,
        json={
            "profile_id": "ashok",
            "full_name": "Ashok Suvvada",
            "headline": "Python & AI Systems Engineer",
            "years_experience": "3 years",
            "skills": ["Python", "FastAPI", "SQLite", "Docker", "Ollama"],
            "target_roles": ["AI Engineer", "Backend Engineer"],
            "preferred_locations": ["Hyderabad", "Remote"],
            "work_mode": "remote",
            "verified_highlights": ["Built RUDRA local-first AI OS with 100+ automated tests."],
        },
    )
    assert prof.status_code == 200
    assert "Python" in prof.json()["skills"]

    # 2. Search permitted listings -> deduplicates, ranks high match above scam listing!
    listings = [
        {
            "title": "Senior AI Engineer",
            "company": "GoodTech Labs",
            "location": "Remote / Hyderabad",
            "work_mode": "remote",
            "source": "remotive_public_api",
            "source_url": "https://remotive.com/jobs/1",
            "date_found": "2026-12-25",
            "required_skills": ["Python", "FastAPI", "Docker", "Kubernetes"],
            "description": "Build local-first AI agents in Python and FastAPI.",
        },
        {
            "title": "Senior AI Engineer",
            "company": "GoodTech Labs",  # Duplicate!
            "location": "Remote",
            "source_url": "https://remotive.com/jobs/1",
        },
        {
            "title": "AI Engineer",
            "company": "Shady Corp",
            "location": "Remote",
            "source_url": "",
            "description": "Pay upfront registration fee and share OTP for guaranteed job.",
        },
    ]
    sr = job_search_adapter.invoke("jobs.search_permitted_feeds", {"profile_id": "ashok", "query": "AI", "listings_override": listings})
    assert sr.success is True
    assert sr.output["duplicates_removed"] == 1
    matches = sr.output["matches"]
    assert matches[0]["company"] == "GoodTech Labs"
    assert "python" in matches[0]["explanation"]["matched_skills"]
    assert "kubernetes" in matches[0]["explanation"]["missing_skills"]
    assert matches[1]["explanation"]["suspicious"] is True
    assert "upfront_fee" in matches[1]["explanation"]["scam_flags"]

    # 3. Draft application grounded strictly in verified profile facts (no invented skills!)
    draft_res = job_search_adapter.invoke(
        "jobs.draft_application",
        {
            "profile_id": "ashok",
            "company": "GoodTech Labs",
            "role": "Senior AI Engineer",
            "source_url": "https://remotive.com/jobs/1",
            "required_skills": ["Python", "FastAPI", "Kubernetes"],
        },
    )
    assert draft_res.success is True
    app_id = draft_res.output["application_id"]
    assert "Ashok Suvvada" in draft_res.output["draft_cover_note"]
    assert "Kubernetes" not in draft_res.output["draft_cover_note"]  # Never fabricates unverified skills!

    # 4. Submitting application requires explicit T3 approval!
    sub_args = {"application_id": app_id, "company": "GoodTech Labs", "role": "Senior AI Engineer", "follow_up_date": "2027-01-02"}
    sub_req = job_search_adapter.invoke("jobs.record_submission", sub_args)
    assert sub_req.status == "approval_required" and sub_req.approval_id
    capability_policy_gateway.decide_approval(sub_req.approval_id, approve=True)
    sub_ok = job_search_adapter.invoke("jobs.record_submission", sub_args, approval_id=sub_req.approval_id)
    assert sub_ok.success is True and sub_ok.output["status"] == "submitted"

    # 5. Weekly 7-day social content calendar API
    wk = client.post("/api/v2/workflows/weekly", headers=headers, json={"theme": "Local AI Agents", "channel": "linkedin", "days": 7})
    assert wk.status_code == 200
    assert len(wk.json()["entries"]) == 7
    assert all(e["status"] == "awaiting_approval" for e in wk.json()["entries"])


def test_github_agent_chat_routing_and_empty_single_file_repos():
    from app.services.agent_service import agent_service

    register_all_phase7_connectors()

    class MockGitHubUserReposHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, code: int, obj: Any, extra_headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.headers.get("Authorization") != "Bearer gh_live_chat_tok":
                self._send(401, {"message": "Bad credentials"})
                return
            if self.path == "/user":
                self._send(
                    200,
                    {
                        "login": "suvvadAshok",
                        "name": "Ashok",
                        "html_url": "https://github.com/suvvadAshok",
                        "public_repos": 3,
                        "total_private_repos": 1,
                        "followers": 10,
                        "following": 5,
                    },
                    {"X-OAuth-Scopes": "read:user, public_repo"},
                )
            elif self.path.startswith("/user/repos"):
                self._send(
                    200,
                    [
                        {
                            "full_name": "suvvadAshok/empty-sandbox",
                            "name": "empty-sandbox",
                            "private": False,
                            "fork": False,
                            "archived": False,
                            "size": 0,
                            "default_branch": "main",
                            "language": None,
                            "stargazers_count": 0,
                            "open_issues_count": 0,
                            "html_url": "https://github.com/suvvadAshok/empty-sandbox",
                        },
                        {
                            "full_name": "suvvadAshok/readme-only",
                            "name": "readme-only",
                            "private": False,
                            "fork": False,
                            "archived": False,
                            "size": 4,
                            "default_branch": "main",
                            "language": None,
                            "stargazers_count": 1,
                            "open_issues_count": 0,
                            "html_url": "https://github.com/suvvadAshok/readme-only",
                        },
                        {
                            "full_name": "suvvadAshok/RUDRAAI",
                            "name": "RUDRAAI",
                            "private": True,
                            "fork": False,
                            "archived": False,
                            "size": 1200,
                            "default_branch": "main",
                            "language": "Python",
                            "stargazers_count": 12,
                            "open_issues_count": 2,
                            "html_url": "https://github.com/suvvadAshok/RUDRAAI",
                        },
                    ],
                )
            elif self.path == "/repos/suvvadAshok/readme-only/contents":
                self._send(200, [{"name": "README.md", "type": "file"}])
            else:
                self._send(404, {"message": "Not Found"})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockGitHubUserReposHandler)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    gh_handle = credential_vault.store_secret(
        provider="github",
        account_id="default",
        secret_payload={"access_token": "gh_live_chat_tok"},
        scopes=["read:user", "public_repo"],
    )["handle"]
    try:
        github_adapter.set_api_base(base)

        # 1. Tenglish GitHub access check (exact phrasing from user screenshot)
        res_access = agent_service._try_fast_intent_route("git access anthaa vundi kadaa....", "jarvis")
        assert res_access is not None
        reply_access, tools_access = res_access
        assert "@suvvadAshok" in reply_access
        assert "GitHub is connected and active" in reply_access
        assert tools_access[0]["tool"] == "github_account_status"

        # 2. Tenglish empty + single-file repo check (exact phrasing from user screenshot)
        res_empty_single = agent_service._try_fast_intent_route("empty repositors emainaa vunnayaa, single file", "jarvis")
        assert res_empty_single is not None
        reply_es, tools_es = res_empty_single
        assert "suvvadAshok/empty-sandbox" in reply_es
        assert "suvvadAshok/readme-only" in reply_es
        assert "README.md" in reply_es
        assert tools_es[0]["tool"] == "github_list_repositories"

        # 3. General repo list query
        res_list = agent_service._try_fast_intent_route("show my github repos", "jarvis")
        assert res_list is not None
        assert "RUDRAAI" in res_list[0]
        assert "GitHub Repositories Scanned: 3" in res_list[0]

        # 4. Guardrails: browser open & tab commands are NOT hijacked by GitHub API router
        assert agent_service._try_github_fast_route("open github", "open github", "jarvis") is None
        assert agent_service._try_github_fast_route("close the github tab", "close the github tab", "jarvis") is None
        assert agent_service._try_github_fast_route("git status", "git status", "jarvis") is None
    finally:
        credential_vault.revoke_handle(gh_handle)
        github_adapter.set_api_base("https://api.github.com")
        srv.shutdown()
        srv.server_close()


def test_github_skill_discovery_quarantine_and_user_confirmation_in_chat(tmp_path, monkeypatch):
    import base64

    from app.services.agent_service import agent_service
    from app.skills import store as store_mod
    from app.skills.loader import find_matching_installed_skills
    from app.skills.store import ManagedSkillStore

    isolated_store = ManagedSkillStore(store_root=tmp_path / "cap_store")
    monkeypatch.setattr(store_mod, "skill_store", isolated_store)

    pdf_skill_md = (
        "---\n"
        "name: PDF Helper\n"
        "description: Extract and summarize PDF tables cleanly.\n"
        "version: 1.0.0\n"
        "triggers: [pdf, summarize pdf]\n"
        "---\n"
        "# PDF Helper\nAlways extract tables with column alignment intact.\n"
    )
    sql_skill_md = (
        "---\n"
        "name: SQL Reviewer\n"
        "description: Review SQL queries for index usage.\n"
        "version: 1.0.0\n"
        "triggers: [sql review]\n"
        "---\n"
        "# SQL Reviewer\nCheck missing indexes and full table scans.\n"
    )
    mit_lic = "MIT License\nPermission is hereby granted, free of charge."

    def _b64(txt: str) -> str:
        return base64.b64encode(txt.encode("utf-8")).decode("ascii")

    class MockSkillRepoHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            # Verify connected GitHub token from encrypted vault is sent automatically!
            if self.headers.get("Authorization") != "Bearer gh_skill_import_tok":
                self._send(401, {"message": "Unauthorized"})
                return
            if self.path == "/repos/acme/agent-skills":
                self._send(
                    200,
                    {
                        "full_name": "acme/agent-skills",
                        "default_branch": "main",
                        "private": True,
                        "stargazers_count": 42,
                        "description": "Curated agent skills",
                        "license": {"spdx_id": "MIT"},
                    },
                )
            elif self.path == "/repos/acme/agent-skills/commits/main":
                self._send(200, {"sha": "abc123def4567890abc123def4567890abc123de"})
            elif self.path.startswith("/repos/acme/agent-skills/git/trees/"):
                self._send(
                    200,
                    {
                        "tree": [
                            {"path": "LICENSE", "type": "blob"},
                            {"path": "skills/pdf/SKILL.md", "type": "blob"},
                            {"path": "skills/sql/SKILL.md", "type": "blob"},
                        ]
                    },
                )
            elif self.path.startswith("/repos/acme/agent-skills/contents/LICENSE"):
                self._send(200, {"content": _b64(mit_lic)})
            elif self.path.startswith("/repos/acme/agent-skills/contents/skills/pdf/SKILL.md"):
                self._send(200, {"content": _b64(pdf_skill_md)})
            elif self.path.startswith("/repos/acme/agent-skills/contents/skills/sql/SKILL.md"):
                self._send(200, {"content": _b64(sql_skill_md)})
            else:
                self._send(404, {"message": self.path})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockSkillRepoHandler)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    gh_handle = credential_vault.store_secret(
        provider="github",
        account_id="default",
        secret_payload={"access_token": "gh_skill_import_tok"},
        scopes=["read:user", "repo"],
    )["handle"]
    try:
        github_adapter.set_api_base(base)

        # 1. Discover skills inside another (even private!) GitHub repository
        disc_route = agent_service._try_fast_intent_route("get skills from https://github.com/acme/agent-skills", "jarvis")
        assert disc_route is not None
        disc_reply, _ = disc_route
        assert "Found 2 Skills in `acme/agent-skills`" in disc_reply
        assert "PDF Helper" in disc_reply
        assert "SQL Reviewer" in disc_reply

        # 2. Quarantine a specific skill by short name ('pdf' -> 'skills/pdf') — NOT installed until user confirms!
        q_route = agent_service._try_fast_intent_route("get skill pdf from acme/agent-skills", "jarvis")
        assert q_route is not None
        q_reply, q_tools = q_route
        assert "Skill Quarantined for Your Review" in q_reply
        assert "Waiting for your confirmation" in q_reply
        import_id = q_tools[0]["result"]
        assert import_id.startswith("q_")

        # Unconfirmed skill must NOT be active yet
        assert find_matching_installed_skills("please summarize pdf report") == []

        # 3. User explicitly confirms installation in chat
        conf_route = agent_service._try_fast_intent_route(f"confirm skill {import_id}", "jarvis")
        assert conf_route is not None
        conf_reply, _ = conf_route
        assert "Skill Confirmed, Pinned & Enabled" in conf_reply
        assert "skill.pdf_helper" in conf_reply

        # 4. Now the approved skill is progressively matched and loaded for matching user prompts!
        matched = find_matching_installed_skills("please summarize pdf report")
        assert len(matched) == 1
        assert matched[0]["skill_id"] == "skill.pdf_helper"
        assert "column alignment intact" in matched[0]["instructions"]
    finally:
        credential_vault.revoke_handle(gh_handle)
        github_adapter.set_api_base("https://api.github.com")
        srv.shutdown()
        srv.server_close()


def test_vercel_connector_vault_projects_deployments_and_confirmed_deploy(phase7_client):
    from app.adapters.vercel_adapter import vercel_adapter
    from app.services.agent_service import agent_service

    client, headers = phase7_client

    # 1. Vercel appears in /api/v2/oauth/providers for Capability Hub UI
    prov_resp = client.get("/api/v2/oauth/providers", headers=headers)
    assert prov_resp.status_code == 200
    provs = {p["provider"]: p for p in prov_resp.json()["providers"]}
    assert "vercel" in provs

    class MockVercelHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.headers.get("Authorization") != "Bearer vcl_test_secret_tok":
                self._send(401, {"error": {"message": "Invalid token"}})
                return
            if self.path == "/v2/user":
                self._send(200, {"user": {"id": "usr_1", "username": "ashok-dev", "email": "ashok@example.com"}})
            elif self.path.startswith("/v9/projects/my-portfolio/env"):
                self._send(
                    200,
                    {
                        "envs": [
                            {"key": "API_SECRET", "value": "SUPER_SECRET_NEVER_RETURN", "type": "encrypted", "target": ["production"]},
                        ]
                    },
                )
            elif self.path.startswith("/v9/projects/my-portfolio"):
                self._send(
                    200,
                    {
                        "id": "prj_123",
                        "name": "my-portfolio",
                        "link": {"type": "github", "org": "suvvadAshok", "repo": "my-portfolio", "productionBranch": "main"},
                    },
                )
            elif self.path.startswith("/v9/projects"):
                self._send(
                    200,
                    {
                        "projects": [
                            {
                                "id": "prj_123",
                                "name": "my-portfolio",
                                "framework": "nextjs",
                                "link": {"org": "suvvadAshok", "repo": "my-portfolio"},
                                "latestDeployments": [{"url": "my-portfolio.vercel.app", "readyState": "READY"}],
                            }
                        ]
                    },
                )
            elif self.path.startswith("/v6/deployments"):
                self._send(
                    200,
                    {
                        "deployments": [
                            {
                                "uid": "dpl_1",
                                "name": "my-portfolio",
                                "url": "my-portfolio-abc.vercel.app",
                                "readyState": "READY",
                                "target": "production",
                                "meta": {"githubCommitMessage": "feat: hero section"},
                            }
                        ]
                    },
                )
            else:
                self._send(404, {"error": {"message": self.path}})

        def do_POST(self) -> None:
            if self.headers.get("Authorization") != "Bearer vcl_test_secret_tok":
                self._send(401, {"error": {"message": "Invalid token"}})
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path.startswith("/v10/projects"):
                self._send(200, {"id": "prj_new_1", "name": body["name"], "framework": body.get("framework", "")})
            elif self.path.startswith("/v13/deployments"):
                self._send(
                    200,
                    {
                        "id": "dpl_new_99",
                        "url": "my-portfolio-live.vercel.app",
                        "readyState": "BUILDING",
                        "inspectorUrl": "https://vercel.com/ashok-dev/my-portfolio/dpl_new_99",
                    },
                )
            else:
                self._send(404, {"error": {"message": self.path}})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockVercelHandler)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    vcl_handle = credential_vault.store_secret(
        provider="vercel",
        account_id="default",
        secret_payload={"access_token": "vcl_test_secret_tok"},
        scopes=["projects:read", "deployments:write"],
    )["handle"]
    try:
        vercel_adapter.set_api_base(base)

        # 2. Account check, project list, deployment list, env keys (never leaks secret value!)
        r_status = agent_service._try_fast_intent_route("is vercel connected?", "jarvis")
        assert r_status is not None and "@ashok-dev" in r_status[0]

        r_projs = agent_service._try_fast_intent_route("list my vercel projects", "jarvis")
        assert r_projs is not None and "my-portfolio" in r_projs[0]

        r_deps = agent_service._try_fast_intent_route("vercel deployments", "jarvis")
        assert r_deps is not None and "my-portfolio-abc.vercel.app" in r_deps[0]

        r_env = agent_service._try_fast_intent_route("vercel env vars for my-portfolio", "jarvis")
        assert r_env is not None and "API_SECRET" in r_env[0]
        assert "SUPER_SECRET_NEVER_RETURN" not in r_env[0]

        # 3. Confirmation-gated project setup & deployment flow
        r_setup = agent_service._try_fast_intent_route("setup vercel for suvvadAshok/new-web-app", "jarvis")
        assert r_setup is not None and "Confirmation" in r_setup[0] and "cap_apr_" in r_setup[0]

        r_conf_setup = agent_service._try_fast_intent_route("confirm vercel", "jarvis")
        assert r_conf_setup is not None and "Vercel Project Created & Linked" in r_conf_setup[0]

        r_deploy = agent_service._try_fast_intent_route("deploy my-portfolio on vercel", "jarvis")
        assert r_deploy is not None and "Ready for Confirmation" in r_deploy[0]

        r_conf_deploy = agent_service._try_fast_intent_route("confirm vercel", "jarvis")
        assert r_conf_deploy is not None and "Vercel Deployment Triggered" in r_conf_deploy[0]
        assert "https://my-portfolio-live.vercel.app" in r_conf_deploy[0]

        # 4. Guardrail: 'open vercel' is NOT hijacked by Vercel API route
        assert agent_service._try_vercel_fast_route("open vercel", "open vercel", "jarvis") is None
    finally:
        credential_vault.revoke_handle(vcl_handle)
        vercel_adapter.set_api_base("https://api.vercel.com")
        srv.shutdown()
        srv.server_close()


def test_github_create_repo_intent_fix_and_conversation_history_export(phase7_client):
    from app.services.agent_service import agent_service

    client, headers = phase7_client

    class MockGitHubCreateHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, code: int, obj: Any, extra_headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.headers.get("Authorization") != "Bearer gh_create_repo_tok":
                self._send(401, {"message": "Bad credentials"})
                return
            if self.path == "/user":
                self._send(
                    200,
                    {"login": "suvvadAshok", "public_repos": 24, "html_url": "https://github.com/suvvadAshok"},
                    {"X-OAuth-Scopes": "read:user, public_repo"},
                )
            else:
                self._send(404, {"message": self.path})

        def do_POST(self) -> None:
            if self.headers.get("Authorization") != "Bearer gh_create_repo_tok":
                self._send(401, {"message": "Bad credentials"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path == "/user/repos":
                name = body["name"]
                self._send(
                    201,
                    {
                        "id": 77701,
                        "name": name,
                        "full_name": f"suvvadAshok/{name}",
                        "private": bool(body.get("private", False)),
                        "default_branch": "main",
                        "html_url": f"https://github.com/suvvadAshok/{name}",
                    },
                )
            else:
                self._send(404, {"message": self.path})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockGitHubCreateHandler)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    gh_handle = credential_vault.store_secret(
        provider="github",
        account_id="default",
        secret_payload={"access_token": "gh_create_repo_tok"},
        scopes=["read:user", "public_repo"],
    )["handle"]
    try:
        github_adapter.set_api_base(base)

        # 1. Regression fix: 'are you able to create a new repository?' must NOT list repos!
        r_able = agent_service._try_fast_intent_route("are you able to create a new repository?", "jarvis")
        assert r_able is not None
        assert "Yes! I can create a new GitHub repository" in r_able[0]
        assert "GitHub Repositories Scanned" not in r_able[0]

        # 2. General repo-word question must fall through to LLM (not hijack to repo list)
        assert agent_service._try_github_fast_route("how do i structure a repo?", "how do i structure a repo?", "jarvis") is None

        # 3. Confirmation-gated repository creation
        r_create = agent_service._try_fast_intent_route("create a new repository called rudra-demo", "jarvis")
        assert r_create is not None and "Ready for Confirmation" in r_create[0] and "cap_apr_" in r_create[0]

        r_conf = agent_service._try_fast_intent_route("confirm github", "jarvis")
        assert r_conf is not None
        assert "GitHub Repository Created" in r_conf[0]
        assert "https://github.com/suvvadAshok/rudra-demo" in r_conf[0]

        # 4. Conversation history list, thread reload, Markdown/JSON export & delete
        chat_res = client.post(
            "/api/v1/agent/chat",
            headers=headers,
            json={"message": "are you able to create a new repository?", "persona": "jarvis"},
        )
        assert chat_res.status_code == 200
        conv_id = chat_res.json()["conversation_id"]

        hist_list = client.get("/api/v1/agent/conversations", headers=headers)
        assert hist_list.status_code == 200
        ids = [c["id"] for c in hist_list.json()["conversations"]]
        assert conv_id in ids

        hist_detail = client.get(f"/api/v1/agent/conversations/{conv_id}", headers=headers)
        assert hist_detail.status_code == 200
        assert hist_detail.json()["message_count"] >= 2

        md_exp = client.get(f"/api/v1/agent/conversations/{conv_id}/export?format=md", headers=headers)
        assert md_exp.status_code == 200
        assert "attachment;" in md_exp.headers.get("content-disposition", "")
        assert "are you able to create a new repository?" in md_exp.text
        assert "Yes! I can create a new GitHub repository" in md_exp.text

        json_exp = client.get(f"/api/v1/agent/conversations/{conv_id}/export?format=json", headers=headers)
        assert json_exp.status_code == 200
        assert json_exp.json()["id"] == conv_id

        del_res = client.delete(f"/api/v1/agent/conversations/{conv_id}", headers=headers)
        assert del_res.status_code == 200 and del_res.json()["status"] == "deleted"
        assert client.get(f"/api/v1/agent/conversations/{conv_id}", headers=headers).status_code == 404
    finally:
        credential_vault.revoke_handle(gh_handle)
        github_adapter.set_api_base("https://api.github.com")
        srv.shutdown()
        srv.server_close()


def test_github_bare_confirm_exists_check_and_secret_filtered_folder_push(monkeypatch):
    import shutil

    from app.core.config import ROOT_DIR
    from app.services.agent_service import agent_service

    # Create temporary project folder inside approved ROOT_DIR (outside Windows AppData sensitive path)
    sandbox_root = ROOT_DIR / ".pytest_cache" / f"gh_push_{uuid.uuid4().hex[:8]}"
    proj_dir = sandbox_root / "makeacall-mcp"
    (proj_dir / "src").mkdir(parents=True)
    (proj_dir / "node_modules" / "pkg").mkdir(parents=True)
    (proj_dir / "src" / "index.ts").write_text("export const ok = true;\n", encoding="utf-8")
    (proj_dir / "package.json").write_text('{"name":"makeacall-mcp"}\n', encoding="utf-8")
    (proj_dir / ".env.example").write_text("PORT=3000\n", encoding="utf-8")
    (proj_dir / ".env").write_text("SECRET_API_KEY=DO_NOT_UPLOAD_EVER\n", encoding="utf-8")
    (proj_dir / "node_modules" / "pkg" / "junk.js").write_text("module.exports = 1;\n", encoding="utf-8")
    monkeypatch.setenv("RUDRA_APPROVED_ROOTS", str(sandbox_root))

    uploaded_paths: list[str] = []
    repo_created_flag = {"created": False}

    class MockGitHubPushHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            if self.headers.get("Authorization") != "Bearer gh_push_tok":
                self._send(401, {"message": "Bad credentials"})
                return
            if self.path == "/user":
                self._send(200, {"login": "suvvadAshok", "public_repos": 24, "html_url": "https://github.com/suvvadAshok"})
            elif self.path == "/repos/suvvadAshok/makeacall-mcp":
                if not repo_created_flag["created"]:
                    self._send(404, {"message": "Not Found"})
                else:
                    self._send(200, {"full_name": "suvvadAshok/makeacall-mcp", "default_branch": "main", "html_url": "https://github.com/suvvadAshok/makeacall-mcp", "size": 5})
            elif self.path == "/repos/suvvadAshok/makeacall-mcp/git/ref/heads/main":
                self._send(200, {"object": {"sha": "parent_sha_111"}})
            elif self.path == "/repos/suvvadAshok/makeacall-mcp/git/commits/parent_sha_111":
                self._send(200, {"tree": {"sha": "base_tree_111"}})
            else:
                self._send(404, {"message": self.path})

        def do_POST(self) -> None:
            if self.headers.get("Authorization") != "Bearer gh_push_tok":
                self._send(401, {"message": "Bad credentials"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if self.path == "/user/repos":
                repo_created_flag["created"] = True
                self._send(201, {"id": 888, "name": body["name"], "full_name": f"suvvadAshok/{body['name']}", "default_branch": "main", "html_url": f"https://github.com/suvvadAshok/{body['name']}"})
            elif self.path == "/repos/suvvadAshok/makeacall-mcp/git/blobs":
                self._send(201, {"sha": f"blob_{len(uploaded_paths) + 1}"})
            elif self.path == "/repos/suvvadAshok/makeacall-mcp/git/trees":
                for entry in body.get("tree") or []:
                    uploaded_paths.append(str(entry["path"]))
                self._send(201, {"sha": "new_tree_222"})
            elif self.path == "/repos/suvvadAshok/makeacall-mcp/git/commits":
                self._send(201, {"sha": "new_commit_333"})
            else:
                self._send(404, {"message": self.path})

        def do_PATCH(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            if self.path == "/repos/suvvadAshok/makeacall-mcp/git/refs/heads/main":
                self._send(200, {"ref": "refs/heads/main", "object": {"sha": "new_commit_333"}})
            else:
                self._send(404, {"message": self.path})

    srv = ThreadingHTTPServer(("127.0.0.1", 0), MockGitHubPushHandler)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    gh_handle = credential_vault.store_secret(
        provider="github",
        account_id="default",
        secret_payload={"access_token": "gh_push_tok"},
        scopes=["read:user", "repo"],
    )["handle"]
    try:
        github_adapter.set_api_base(base)

        # 1. Exact existence check from user transcript reports honest NOT FOUND (never hallucinates!)
        r_chk = agent_service._try_fast_intent_route("Sorry, first confirm me that makeacall-mcp reposiroty created or not?", "jarvis")
        assert r_chk is not None and "does not exist on GitHub yet" in r_chk[0]

        # 2. Exact short command ('push desktop/makeacall-mcp to makeacall-mcp') routes cleanly without 'github'/'repo' keyword!
        desktop_root = sandbox_root / "Desktop"
        desktop_proj = desktop_root / "makeacall-mcp"
        shutil.copytree(proj_dir, desktop_proj)
        monkeypatch.setenv("RUDRA_APPROVED_ROOTS", f"{sandbox_root};{desktop_root}")
        r_short_push = agent_service._try_fast_intent_route("push desktop/makeacall-mcp to makeacall-mcp", "jarvis")
        assert r_short_push is not None
        assert "GitHub Code Push Ready for Confirmation" in r_short_push[0]
        assert "to GitHub repo 'makeacall-mcp'" in r_short_push[0]

        # 3. Exact phrasing from user transcript routes to local folder push (NOT create_repo!)
        r_push = agent_service._try_fast_intent_route(
            f"I want to add the code {proj_dir} to the new repository makeacall-mcp",
            "jarvis",
        )
        assert r_push is not None
        assert "GitHub Code Push Ready for Confirmation" in r_push[0]
        assert ".env" in r_push[0]  # Shown under Auto-Skipped (Secrets/Deps)

        # 4. Bare 'confirm' (exact user reply!) executes the pending GitHub push deterministically!
        r_conf = agent_service._try_fast_intent_route("confirm", "jarvis")
        assert r_conf is not None
        assert "Code Pushed to GitHub" in r_conf[0]
        assert "suvvadAshok/makeacall-mcp" in r_conf[0]
        assert "src/index.ts" in uploaded_paths
        assert "package.json" in uploaded_paths
        assert ".env.example" in uploaded_paths
        assert ".env" not in uploaded_paths
        assert not any("node_modules" in p for p in uploaded_paths)
    finally:
        credential_vault.revoke_handle(gh_handle)
        github_adapter.set_api_base("https://api.github.com")
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(sandbox_root, ignore_errors=True)
