import base64
import hashlib
import json
import re
from urllib.parse import parse_qs, urlparse

from django.test import Client, TestCase, override_settings

from apps.accounts.models import User
from apps.core.models import Currency


def _pkce_pair():
    verifier = "v" * 48
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    )
    return verifier, challenge


@override_settings(MCP_STATIC_TOKEN="test-static-mcp-token-123456")
class RemoteMCPAndOAuthTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.ceo = User.objects.create_user(
            username="mcp_ceo",
            email="ceo@example.com",
            password="StrongPassword@2027",
            role=User.Role.CEO,
            is_staff=True,
            is_superuser=True,
        )
        self.sales = User.objects.create_user(
            username="mcp_sales",
            email="sales@example.com",
            password="StrongPassword@2027",
            role=User.Role.SALES,
            is_staff=False,
            is_superuser=False,
        )
        Currency.objects.create(code="INR", name="Indian Rupee", symbol="₹", is_base=True, fallback_rate_to_inr="1.00")

    def test_unauthenticated_401_and_resource_metadata_no_301(self):
        for path in ("/api/mcp", "/api/mcp/", "/mcp", "/mcp/"):
            resp = self.client.post(
                path,
                data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}),
                content_type="application/json",
            )
            self.assertEqual(resp.status_code, 401, f"Expected 401 on {path}, got {resp.status_code}")
            self.assertEqual(resp.get("Access-Control-Allow-Origin"), "*")
            www_auth = resp.get("WWW-Authenticate", "")
            self.assertIn("Bearer", www_auth)
            match = re.search(r'resource_metadata="([^"]+)"', www_auth)
            self.assertIsNotNone(match, f"Missing resource_metadata in WWW-Authenticate: {www_auth}")

            meta_url = match.group(1)
            meta_path = urlparse(meta_url).path
            meta_resp = self.client.get(meta_path)
            self.assertEqual(meta_resp.status_code, 200)
            self.assertEqual(meta_resp.get("Access-Control-Allow-Origin"), "*")
            meta = meta_resp.json()
            self.assertEqual(meta["resource"], f"http://testserver{path}")
            self.assertEqual(meta["bearer_methods_supported"], ["header"])
            self.assertEqual(meta["authorization_servers"], ["http://testserver"])

        # AS & OpenID discovery endpoints respond 200 with CORS
        for disc_path in (
            "/.well-known/oauth-authorization-server",
            "/.well-known/oauth-authorization-server/api/mcp",
            "/.well-known/openid-configuration",
        ):
            r = self.client.get(disc_path)
            self.assertEqual(r.status_code, 200, disc_path)
            self.assertEqual(r.get("Access-Control-Allow-Origin"), "*")
            self.assertIn("S256", r.json()["code_challenge_methods_supported"])

    def test_methods_cors_headers_and_notifications(self):
        opt = self.client.options("/api/mcp")
        self.assertEqual(opt.status_code, 204)
        self.assertEqual(opt.get("Access-Control-Allow-Origin"), "*")
        self.assertIn("Mcp-Session-Id", opt.get("Access-Control-Expose-Headers", ""))
        self.assertIn("MCP-Protocol-Version", opt.get("Access-Control-Allow-Headers", ""))

        headers = {"HTTP_AUTHORIZATION": "Bearer test-static-mcp-token-123456"}
        get_resp = self.client.get("/api/mcp", **headers)
        self.assertEqual(get_resp.status_code, 405)
        self.assertIn("POST", get_resp.get("Allow", ""))

        del_resp = self.client.delete("/api/mcp", **headers)
        self.assertEqual(del_resp.status_code, 200)

        notif = self.client.post(
            "/api/mcp",
            data=json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(notif.status_code, 202)
        self.assertEqual(notif.content, b"")
        self.assertEqual(notif.get("MCP-Protocol-Version"), "2025-03-26")
        self.assertTrue(bool(notif.get("Mcp-Session-Id")))

    def test_static_token_rpc_and_batch(self):
        headers = {
            "HTTP_AUTHORIZATION": "Bearer test-static-mcp-token-123456",
            "HTTP_MCP_SESSION_ID": "sess-custom-1",
        }
        init_resp = self.client.post(
            "/api/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(init_resp.status_code, 200)
        self.assertEqual(init_resp.get("Mcp-Session-Id"), "sess-custom-1")
        self.assertEqual(init_resp.json()["result"]["protocolVersion"], "2025-03-26")

        tools_resp = self.client.post(
            "/api/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(tools_resp.status_code, 200)
        names = {t["name"] for t in tools_resp.json()["result"]["tools"]}
        self.assertIn("list_currencies", names)
        self.assertIn("archive_client", names)
        self.assertIn("list_payments_received", names)

        call_resp = self.client.post(
            "/api/mcp",
            data=json.dumps(
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_currencies"}}
            ),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(call_resp.status_code, 200)
        self.assertFalse(call_resp.json()["result"]["isError"])

        # Domain error returns isError=True with HTTP 200
        err_resp = self.client.post(
            "/api/mcp",
            data=json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "get_invoice", "arguments": {"invoice_id": "nonexistent"}},
                }
            ),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(err_resp.status_code, 200)
        self.assertTrue(err_resp.json()["result"]["isError"])

        # Batch JSON-RPC request
        batch_resp = self.client.post(
            "/api/mcp/",
            data=json.dumps(
                [
                    {"jsonrpc": "2.0", "id": 10, "method": "ping"},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 11, "method": "tools/list"},
                ]
            ),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(batch_resp.status_code, 200)
        batch_body = batch_resp.json()
        self.assertIsInstance(batch_body, list)
        self.assertEqual(len(batch_body), 2)
        self.assertEqual(batch_body[0]["id"], 10)
        self.assertEqual(batch_body[1]["id"], 11)

    def test_full_oauth_pkce_s256_flow(self):
        # 1. Dynamic client registration (disallowed domain rejected)
        bad_reg = self.client.post(
            "/api/oauth/register",
            data=json.dumps({"client_name": "Evil", "redirect_uris": ["https://evil.example/cb"]}),
            content_type="application/json",
        )
        self.assertEqual(bad_reg.status_code, 400)

        reg = self.client.post(
            "/api/oauth/register",
            data=json.dumps(
                {
                    "client_name": "Claude Connector Test",
                    "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
                    "token_endpoint_auth_method": "none",
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(reg.status_code, 201)
        client_id = reg.json()["client_id"]
        redirect_uri = "https://claude.ai/api/mcp/auth_callback"
        verifier, challenge = _pkce_pair()

        # 2. Authorize requires login & staff/superuser
        auth_params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "scope": "mcp",
            "state": "xyz123",
        }
        anon_auth = self.client.get("/api/oauth/authorize", auth_params)
        self.assertEqual(anon_auth.status_code, 302)
        self.assertIn("/accounts/login/", anon_auth["Location"])

        self.client.force_login(self.sales)
        self.assertEqual(self.client.get("/api/oauth/authorize", auth_params).status_code, 403)

        self.client.force_login(self.ceo)
        consent = self.client.get("/api/oauth/authorize", auth_params)
        self.assertEqual(consent.status_code, 200)
        self.assertContains(consent, "Claude Connector Test")

        allow_resp = self.client.post("/api/oauth/authorize", {**auth_params, "decision": "allow"})
        self.assertEqual(allow_resp.status_code, 302)
        parsed = urlparse(allow_resp["Location"])
        qs = parse_qs(parsed.query)
        self.assertEqual(qs["state"][0], "xyz123")
        code = qs["code"][0]

        # 3. Wrong PKCE verifier rejected
        bad_tok = self.client.post(
            "/api/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "code_verifier": "wrong-verifier-value-1234567890",
            },
        )
        self.assertEqual(bad_tok.status_code, 400)

        # 4. Valid exchange (form-urlencoded)
        tok_resp = self.client.post(
            "/api/oauth/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
        )
        self.assertEqual(tok_resp.status_code, 200)
        tokens = tok_resp.json()
        access_token = tokens["access_token"]
        refresh_token = tokens["refresh_token"]
        self.assertEqual(tokens["token_type"], "Bearer")

        # 5. Auth code replay rejected (400)
        replay = self.client.post(
            "/api/oauth/token",
            data=json.dumps(
                {
                    "grant_type": "authorization_code",
                    "code": code,
                    "client_id": client_id,
                    "redirect_uri": redirect_uri,
                    "code_verifier": verifier,
                }
            ),
            content_type="application/json",
        )
        self.assertEqual(replay.status_code, 400)

        # 6. Refresh token grant works
        ref_resp = self.client.post(
            "/api/oauth/token/",
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": client_id,
            },
        )
        self.assertEqual(ref_resp.status_code, 200)
        new_access_token = ref_resp.json()["access_token"]

        # 7. Authenticated tools/list succeeds with OAuth access token
        for tok in (access_token, new_access_token):
            tools_resp = self.client.post(
                "/api/mcp",
                data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {tok}",
            )
            self.assertEqual(tools_resp.status_code, 200)
            self.assertGreater(len(tools_resp.json()["result"]["tools"]), 30)
