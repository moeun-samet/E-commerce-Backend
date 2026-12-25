import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base
from app.models.blocked_ip import BlockedIP
from app.models.deleted_backup import DeletedBackup
from app.models.security_setting import SecuritySetting
from app.models.user import User, UserRole
from app.routers.auth import create_user, require_driver, user_register
from app.routers.security import (
    BulkDeleteBackupsRequest,
    _require_security_admin,
    clear_all_deleted_backups_delete,
    clear_all_deleted_backups_post,
    delete_selected_backups,
    delete_single_backup,
    list_deleted_backups,
)
from app.schemas.auth import CreateUserRequest, RegisterRequest
from app.services import telegram_security_service as sec


def _fake_request(headers=None, host="10.0.0.5", path="/api/v1/security-settings"):
    return SimpleNamespace(
        headers={k.lower(): v for k, v in (headers or {}).items()},
        client=SimpleNamespace(host=host),
        url=SimpleNamespace(path=path),
    )


class SecurityHardeningTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(bind=self.engine)
        self.session = sessionmaker(bind=self.engine)()
        with sec._LOCK:
            sec._RATE_BUCKETS.clear()
            sec._BANNED_IPS.clear()
            sec._FAILED_ATTEMPTS.clear()
            sec._BLOCKED_UNTIL.clear()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_extract_client_ip_ignores_spoofed_headers_when_not_on_render(self):
        req = _fake_request(
            headers={
                "X-Real-IP": "9.9.9.9",
                "CF-Connecting-IP": "8.8.8.8",
                "True-Client-IP": "7.7.7.7",
                "X-Forwarded-For": "1.2.3.4, 138.199.22.104, 10.0.0.1",
            }
        )
        with patch.dict(os.environ, {"TRUST_CLOUDFLARE_HEADERS": "false"}, clear=False):
            self.assertEqual(sec.extract_trusted_client_ip(req), "138.199.22.104")

    def test_extract_client_ip_uses_cf_connecting_ip_automatically_on_render(self):
        req = _fake_request(
            headers={
                "X-Real-IP": "9.9.9.9",
                "CF-Connecting-IP": "110.74.200.15",
                "X-Forwarded-For": "110.74.200.15, 172.69.181.132, 10.0.0.1",
            }
        )
        env = dict(os.environ)
        env.pop("TRUST_CLOUDFLARE_HEADERS", None)
        env["RENDER"] = "true"
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(sec.extract_trusted_client_ip(req), "110.74.200.15")

    def test_extract_client_ip_skips_cloudflare_edge_ip_in_xff_fallback(self):
        req = _fake_request(
            headers={
                "X-Real-IP": "9.9.9.9",
                "X-Forwarded-For": "138.199.22.104, 172.70.143.235, 10.0.0.1",
            }
        )
        with patch.dict(os.environ, {"TRUST_CLOUDFLARE_HEADERS": "false"}):
            self.assertEqual(sec.extract_trusted_client_ip(req), "138.199.22.104")

    def test_extract_client_ip_respects_cf_header_only_when_enabled(self):
        req = _fake_request(
            headers={
                "CF-Connecting-IP": "203.0.113.55",
                "X-Forwarded-For": "1.2.3.4, 138.199.22.104",
            }
        )
        with patch.dict(os.environ, {"TRUST_CLOUDFLARE_HEADERS": "true"}):
            self.assertEqual(sec.extract_trusted_client_ip(req), "203.0.113.55")

    def test_extract_client_ip_ignores_malformed_ip_header(self):
        req = _fake_request(
            headers={
                "X-Forwarded-For": "not-an-ip, 198.51.100.77",
            }
        )
        self.assertEqual(sec.extract_trusted_client_ip(req), "198.51.100.77")

    @patch("app.services.location_service.enrich_blocked_ip_async")
    def test_render_never_bans_cloudflare_edge_but_still_bans_warp_vpn(self, _mock_enrich):
        env = dict(os.environ)
        env.pop("TRUST_CLOUDFLARE_HEADERS", None)
        env["RENDER"] = "true"
        with patch.dict(os.environ, env, clear=True):
            # Cloudflare edge proxy IP (like 172.70.143.235) must not be banned
            sec.ban_attacker_ip("172.70.143.235", reason="edge test", db=self.session)
            self.assertIsNone(sec.is_ip_banned("172.70.143.235", db=self.session))

            # Cloudflare WARP client IP (104.28.x.x) and regular VPNs MUST still be banned
            sec.ban_attacker_ip("104.28.1.50", reason="warp attacker", db=self.session)
            self.assertIsNotNone(sec.is_ip_banned("104.28.1.50", db=self.session))
            sec.ban_attacker_ip("138.199.22.104", reason="vpn attacker", db=self.session)
            self.assertIsNotNone(sec.is_ip_banned("138.199.22.104", db=self.session))

    @patch.object(sec, "send_security_alert")
    @patch("app.services.location_service.enrich_blocked_ip_async")
    def test_unauthorized_privileged_probes_revoke_ban_and_suspend_customer(
        self, _mock_enrich, _mock_alert
    ):
        customer = User(
            email="attacker@test-domain.com",
            full_name="Attacker",
            role=UserRole.CUSTOMER.value,
            is_active=True,
            token_version=1,
        )
        self.session.add(customer)
        self.session.commit()
        self.session.refresh(customer)

        req_ip1 = _fake_request(
            headers={
                "X-Forwarded-For": "138.199.22.104",
                "User-Agent": "curl/7.88.1",
            }
        )

        # Hit 1: customer probing Admin/Security IMMEDIATELY revokes JWT token and bans IP for 24h!
        r1 = sec.record_unauthorized_access(req_ip1, customer, "/api/v1/security-settings", "Alert", db=self.session)
        self.assertTrue(r1["banned"])
        self.assertTrue(r1["revoked"])
        self.assertFalse(r1["suspended"])
        self.session.refresh(customer)
        self.assertEqual(customer.token_version, 2)
        self.assertTrue(customer.is_active)
        self.assertIsNotNone(sec.is_ip_banned("138.199.22.104", db=self.session))
        self.assertEqual(self.session.query(BlockedIP).filter_by(ip_address="138.199.22.104").count(), 1)

        # Hit 2 from a rotated VPN IP: immediately auto-suspends the abusive customer account!
        req_ip2 = _fake_request(headers={"X-Forwarded-For": "198.51.100.12"})
        r2 = sec.record_unauthorized_access(req_ip2, customer, "/api/v1/security-settings", "Alert", db=self.session)
        self.assertTrue(r2["suspended"])
        self.session.refresh(customer)
        self.assertFalse(customer.is_active)

    @patch.object(sec, "send_security_alert")
    @patch("app.services.location_service.enrich_blocked_ip_async")
    def test_cashier_is_not_auto_suspended_on_admin_probe(self, _mock_enrich, _mock_alert):
        cashier = User(
            email="cashier@shop.com",
            full_name="Cashier",
            role=UserRole.CASHIER.value,
            is_active=True,
            token_version=1,
        )
        self.session.add(cashier)
        self.session.commit()
        self.session.refresh(cashier)

        for idx in range(5):
            req = _fake_request(headers={"X-Forwarded-For": f"198.51.100.{20 + idx}"})
            res = sec.record_unauthorized_access(req, cashier, "/api/v1/security-settings", "Alert", db=self.session)
            self.assertFalse(res["suspended"])

        self.session.refresh(cashier)
        self.assertTrue(cashier.is_active)

    @patch("app.routers.auth.send_security_alert")
    def test_create_user_succeeds_without_name_error(self, mock_alert):
        admin = User(
            email="admin@shop.com",
            full_name="Boss",
            role=UserRole.ADMIN.value,
            is_active=True,
        )
        self.session.add(admin)
        self.session.commit()
        self.session.refresh(admin)

        payload = CreateUserRequest(
            email="newcashier@shop.com",
            password="strongpassword123",
            full_name="New Cashier",
            role="cashier",
        )
        http_req = _fake_request(headers={"X-Forwarded-For": "203.0.113.10"})
        created = create_user(payload, http_req, current_user=admin, db=self.session)
        self.assertEqual(created.email, "newcashier@shop.com")
        self.assertEqual(created.role, "cashier")
        mock_alert.assert_called_once()

    def test_register_blocks_dummy_domains_in_production(self):
        payload = RegisterRequest(
            email="i55admin@example.com",
            password="password123",
            full_name="I55 Admin",
        )
        http_req = _fake_request(headers={"X-Forwarded-For": "203.0.113.20"})
        with patch.object(settings, "ENVIRONMENT", "production"):
            with self.assertRaises(HTTPException) as exc:
                user_register(payload, http_req, db=self.session)
            self.assertEqual(exc.exception.status_code, 400)

    def test_register_blocks_dummy_domains_on_render_even_in_dev(self):
        payload = RegisterRequest(
            email="i55probe@example.com",
            password="password123",
            full_name="I55 Probe",
        )
        http_req = _fake_request(headers={"X-Forwarded-For": "203.0.113.21"})
        with patch.object(settings, "ENVIRONMENT", "development"), patch.dict(os.environ, {"RENDER": "true"}):
            with self.assertRaises(HTTPException) as exc:
                user_register(payload, http_req, db=self.session)
            self.assertEqual(exc.exception.status_code, 400)

    def test_cli_script_ua_detection_allows_mobile_and_browsers(self):
        self.assertEqual(sec.is_cli_script_ua("curl/7.88.1"), "curl/")
        self.assertEqual(sec.is_cli_script_ua("python-requests/2.31.0"), "python-requests/")
        self.assertIsNone(sec.is_cli_script_ua("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"))
        self.assertIsNone(sec.is_cli_script_ua("Dart/3.4 (dart:io)"))
        self.assertIsNone(sec.is_cli_script_ua("okhttp/4.12.0"))

    @patch.object(sec, "send_security_alert")
    @patch("app.services.location_service.enrich_blocked_ip_async")
    def test_require_driver_alerts_and_auto_bans_on_first_customer_probe(self, _mock_enrich, mock_alert):
        customer = User(
            email="probe@realmail.com",
            full_name="Probe",
            role=UserRole.CUSTOMER.value,
            is_active=True,
            token_version=1,
        )
        self.session.add(customer)
        self.session.commit()
        self.session.refresh(customer)

        req = _fake_request(
            headers={"X-Forwarded-For": "104.22.66.118", "User-Agent": "curl/7.88.1"},
            path="/api/v1/orders/driver/assigned",
        )
        with self.assertRaises(HTTPException) as exc:
            require_driver(request=req, db=self.session, current_user=customer)
        self.assertEqual(exc.exception.status_code, 403)

        self.assertEqual(mock_alert.call_count, 1)
        self.session.refresh(customer)
        self.assertEqual(customer.token_version, 2)
        self.assertIsNotNone(sec.is_ip_banned("104.22.66.118", db=self.session))

    @patch("app.routers.auth.send_security_alert")
    @patch("app.routers.auth.check_vpn_or_hosting_ip", return_value=(True, "Datacamp Limited", "Tokyo, Japan"))
    def test_register_blocks_vpn_and_hosting_ips_in_production(self, _mock_vpn, mock_alert):
        payload = RegisterRequest(
            email="i283.tester@gmail.com",
            password="password123",
            full_name="I283 Tester",
        )
        http_req = _fake_request(
            headers={"X-Forwarded-For": "138.199.22.104", "User-Agent": "Mozilla/5.0"},
            path="/api/v1/auth/register",
        )
        with patch.object(settings, "ENVIRONMENT", "production"):
            with self.assertRaises(HTTPException) as exc:
                user_register(payload, http_req, db=self.session)
            self.assertEqual(exc.exception.status_code, 403)
        self.assertEqual(self.session.query(User).filter_by(email="i283.tester@gmail.com").count(), 0)
        mock_alert.assert_called_once()

    @patch("app.routers.auth._record_login_activity")
    @patch("app.routers.auth.check_vpn_or_hosting_ip", return_value=(False, "Viettel Cambodia", "Phnom Penh, Cambodia"))
    def test_register_allows_normal_residential_ip_in_production(self, _mock_vpn, _mock_log):
        payload = RegisterRequest(
            email="realcustomer@gmail.com",
            password="password123",
            full_name="Real Customer",
        )
        http_req = _fake_request(
            headers={"X-Forwarded-For": "110.74.200.15", "User-Agent": "Mozilla/5.0"},
            path="/api/v1/auth/register",
        )
        with patch.object(settings, "ENVIRONMENT", "production"):
            resp = user_register(payload, http_req, db=self.session)
        self.assertEqual(resp.user.email, "realcustomer@gmail.com")
        self.assertEqual(resp.user.role, UserRole.CUSTOMER.value)

    def _seed_admin_and_backups(self, count: int = 5):
        admin = User(
            email="admin@omnishop.com",
            hashed_password="x",
            full_name="Admin",
            role=UserRole.ADMIN.value,
            is_active=True,
        )
        self.session.add(admin)
        backups = []
        for idx in range(1, count + 1):
            b = DeletedBackup(
                entity_type="user",
                entity_id=100 + idx,
                entity_label=f"deleted-{idx}@example.com",
                payload_json="{}",
                deleted_by="admin@omnishop.com",
            )
            self.session.add(b)
            backups.append(b)
        self.session.commit()
        for b in backups:
            self.session.refresh(b)
        self.session.refresh(admin)
        return admin, backups

    def test_backups_list_supports_legacy_and_paginated_modes(self):
        admin, _backups = self._seed_admin_and_backups(5)

        legacy = list_deleted_backups(limit=100, page=None, page_size=10, db=self.session, current_user=admin)
        self.assertIsInstance(legacy, list)
        self.assertEqual(len(legacy), 5)

        page1 = list_deleted_backups(limit=100, page=1, page_size=2, db=self.session, current_user=admin)
        self.assertEqual(page1["total"], 5)
        self.assertEqual(page1["page"], 1)
        self.assertEqual(page1["page_size"], 2)
        self.assertEqual(page1["total_pages"], 3)
        self.assertEqual(len(page1["items"]), 2)

        page3 = list_deleted_backups(limit=100, page=3, page_size=2, db=self.session, current_user=admin)
        self.assertEqual(page3["page"], 3)
        self.assertEqual(len(page3["items"]), 1)

        clamped = list_deleted_backups(limit=100, page=99, page_size=2, db=self.session, current_user=admin)
        self.assertEqual(clamped["page"], 3)
        self.assertEqual(len(clamped["items"]), 1)

    @patch("app.routers.security.send_security_alert")
    def test_backups_single_selected_and_delete_all(self, mock_alert):
        admin, backups = self._seed_admin_and_backups(5)

        # Single delete
        single_resp = delete_single_backup(backups[0].id, db=self.session, current_user=admin)
        self.assertEqual(single_resp["deleted_count"], 1)
        self.assertEqual(single_resp["pending_backups"], 4)
        self.assertEqual(self.session.query(DeletedBackup).count(), 4)

        # Single delete missing -> 404
        with self.assertRaises(HTTPException) as exc:
            delete_single_backup(backups[0].id, db=self.session, current_user=admin)
        self.assertEqual(exc.exception.status_code, 404)

        # Bulk delete selected
        selected_resp = delete_selected_backups(
            BulkDeleteBackupsRequest(ids=[backups[1].id, backups[2].id, backups[2].id]),
            db=self.session,
            current_user=admin,
        )
        self.assertEqual(selected_resp["deleted_count"], 2)
        self.assertEqual(selected_resp["pending_backups"], 2)
        self.assertEqual(self.session.query(DeletedBackup).count(), 2)

        # Empty selection -> 400
        with self.assertRaises(HTTPException) as empty_exc:
            delete_selected_backups(
                BulkDeleteBackupsRequest(ids=[]),
                db=self.session,
                current_user=admin,
            )
        self.assertEqual(empty_exc.exception.status_code, 400)

        # Clear all via POST /backups/clear
        clear_resp = clear_all_deleted_backups_post(db=self.session, current_user=admin)
        self.assertEqual(clear_resp["deleted_count"], 2)
        self.assertEqual(clear_resp["pending_backups"], 0)
        self.assertEqual(self.session.query(DeletedBackup).count(), 0)

        # Clear all via DELETE /backups when empty
        empty_clear = clear_all_deleted_backups_delete(db=self.session, current_user=admin)
        self.assertEqual(empty_clear["deleted_count"], 0)
        self.assertEqual(mock_alert.call_count, 3)

    @patch("app.routers.security.record_unauthorized_access")
    def test_non_admin_cannot_access_backup_management(self, mock_unauth):
        customer = User(
            email="cust@example.com",
            hashed_password="x",
            full_name="Customer",
            role=UserRole.CUSTOMER.value,
            is_active=True,
        )
        self.session.add(customer)
        self.session.commit()
        req = _fake_request(path="/api/v1/security-settings/backups/clear")
        with self.assertRaises(HTTPException) as exc:
            _require_security_admin(req, db=self.session, current_user=customer)
        self.assertEqual(exc.exception.status_code, 403)
        mock_unauth.assert_called_once()

    @patch("app.routers.security.send_security_alert")
    def test_backups_cannot_be_deleted_while_auto_reload_is_on(self, mock_alert):
        admin, backups = self._seed_admin_and_backups(3)
        sec_setting = SecuritySetting(alerts_enabled=True, auto_reload_deleted_data=True)
        self.session.add(sec_setting)
        self.session.commit()

        # Single delete blocked with 403
        with self.assertRaises(HTTPException) as e1:
            delete_single_backup(backups[0].id, db=self.session, current_user=admin)
        self.assertEqual(e1.exception.status_code, 403)

        # Delete selected blocked with 403
        with self.assertRaises(HTTPException) as e2:
            delete_selected_backups(
                BulkDeleteBackupsRequest(ids=[backups[0].id, backups[1].id]),
                db=self.session,
                current_user=admin,
            )
        self.assertEqual(e2.exception.status_code, 403)

        # Clear all blocked with 403 (both POST and DELETE)
        with self.assertRaises(HTTPException) as e3:
            clear_all_deleted_backups_post(db=self.session, current_user=admin)
        self.assertEqual(e3.exception.status_code, 403)

        with self.assertRaises(HTTPException) as e4:
            clear_all_deleted_backups_delete(db=self.session, current_user=admin)
        self.assertEqual(e4.exception.status_code, 403)

        # All 3 backups remain untouched and alerts fired
        self.assertEqual(self.session.query(DeletedBackup).count(), 3)
        self.assertEqual(mock_alert.call_count, 4)

        # Turning Auto-Reload OFF allows deletion again
        sec_setting.auto_reload_deleted_data = False
        self.session.commit()
        resp = clear_all_deleted_backups_post(db=self.session, current_user=admin)
        self.assertEqual(resp["deleted_count"], 3)
        self.assertEqual(self.session.query(DeletedBackup).count(), 0)


if __name__ == "__main__":
    unittest.main()
