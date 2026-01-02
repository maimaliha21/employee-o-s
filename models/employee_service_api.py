# -*- coding: utf-8 -*-
import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, Optional, Tuple

import requests

_logger = logging.getLogger(__name__)


class SiriusEmployeeAPIClient:
    """
    Gateway API client:
      - Login: POST /v1/login
      - Employee create: POST /v1/employee
      - Employee update: PUT /v1/employee/{id}
    """

    def __init__(
        self,
        gateway_url: str,
        login: str,
        password: str,
        customer_number: str,
        language: str = "en",
        token_validity_seconds: int = 0,
    ):
        # Clean up gateway URL - remove trailing slashes and invisible characters
        self.GATEWAY_URL = (gateway_url or "").strip().rstrip("/").strip()
        self.login = (login or "").strip()
        self.password = password or ""
        self.customer_number = str(customer_number or "").strip()
        self.language = language or "en"
        self.token_validity_seconds = int(token_validity_seconds or 0)

        self.session = requests.Session()
        self.access_token: Optional[str] = None
        self.refresh_token: Optional[str] = None
        self.token_expires_at: Optional[datetime] = None

        _logger.info("🔧 Initializing SiriusEmployeeAPIClient")
        _logger.info("   Gateway: [%s]", self.GATEWAY_URL)
        _logger.info("   Login: %s", self.login)
        _logger.info("   Customer-Number: %s", self.customer_number)

    # -------------------------
    # Headers
    # -------------------------
    def _login_headers(self) -> Dict[str, str]:
        # Get local datetime with timezone offset
        now_local = datetime.now()
        
        # Try to get timezone offset
        try:
            # This will give us something like "+02:00" or "-05:00"
            utc_offset = datetime.now().astimezone().strftime('%z')
            # Format: +0200 -> +02:00
            if len(utc_offset) == 5:
                utc_offset = utc_offset[:3] + ':' + utc_offset[3:]
        except:
            utc_offset = "+00:00"
        
        # Format the datetime with timezone
        datetime_with_tz = now_local.strftime("%Y-%m-%dT%H:%M:%S") + utc_offset
        
        return {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "*/*",
            "Language": self.language,
            "FranchiseeId": str(self.customer_number),
            "Client-Date-Time": datetime_with_tz,  # Some APIs need this in headers too
        }

    def _auth_headers(self) -> Dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "*/*",
            "Language": self.language,
            "FranchiseeId": str(self.customer_number),
        }
        if self.token_validity_seconds and self.token_validity_seconds > 0:
            headers["TOKEN_VALIDITY_SECONDS"] = str(self.token_validity_seconds)
        return headers

    # -------------------------
    # Auth helpers
    # -------------------------
    def _is_token_valid(self) -> bool:
        if not self.access_token:
            return False
        if not self.token_expires_at:
            return True
        return datetime.now(timezone.utc) < self.token_expires_at

    def authenticate(self) -> Tuple[bool, Optional[str]]:
        """
        POST /v1/login
        
        The API is expecting userOffsetDate with timezone information.
        Based on the error, it seems the API needs the full timezone offset.
        """
        try:
            base_url = self.GATEWAY_URL
            url = f"{base_url}/v1/login"

            # Get local datetime with timezone
            now_local = datetime.now()
            
            # Calculate UTC offset
            try:
                # Get timezone offset in format +02:00 or -05:00
                utc_offset = datetime.now().astimezone().strftime('%z')
                # Format: +0200 -> +02:00
                if len(utc_offset) == 5:
                    utc_offset = utc_offset[:3] + ':' + utc_offset[3:]
            except:
                utc_offset = "+00:00"
            
            # Format datetime with timezone: "2025-12-29T08:37:17+02:00"
            user_offset_date = now_local.strftime("%Y-%m-%dT%H:%M:%S") + utc_offset

            # Build payload
            payload = {
                "login": self.login,
                "password": self.password,
                "userOffsetDate": user_offset_date,
            }

            _logger.info("🔐 Authenticating (employee client)...")
            _logger.info("   POST %s", url)
            _logger.info("   Headers: %s", self._login_headers())
            _logger.info("   Payload: %s", json.dumps(payload, ensure_ascii=False, indent=2))

            r = self.session.post(url, json=payload, headers=self._login_headers(), timeout=20)

            _logger.info("   Status: %s", r.status_code)
            _logger.info("   Response: %s", (r.text or "")[:800])

            # Log response headers on error
            if r.status_code not in (200, 201):
                _logger.error("   Response Headers: %s", dict(r.headers))

            # Even if status is 200, check the response body for errors
            if r.text:
                data = r.json()
                
                # Check if response indicates failure
                if isinstance(data, dict) and data.get("status") == "Failed":
                    errors = data.get("errors", [])
                    if errors and isinstance(errors, list) and len(errors) > 0:
                        error_msg = errors[0].get("message", "Unknown error")
                        _logger.error("   API returned Failed status: %s", error_msg)
                        return False, f"Login failed: {error_msg}"
            
            if r.status_code not in (200, 201):
                return False, f"Login failed HTTP {r.status_code}: {(r.text or '')[:800]}"

            data = r.json() if r.text else {}
            
            # Parse response - handle nested data structure
            d = data.get("data") if isinstance(data, dict) else None
            container = d if isinstance(d, dict) else data

            self.access_token = container.get("accessToken") or container.get("access_token")
            self.refresh_token = container.get("refreshToken") or container.get("refresh_token")
            expires_in = container.get("expiresIn") or container.get("expires_in")

            if expires_in:
                try:
                    expires_in_int = int(expires_in)
                    self.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in_int)
                    _logger.info("   Token expires in %s seconds", expires_in_int)
                except Exception as e:
                    _logger.warning("   Could not parse expiresIn: %s", e)
                    self.token_expires_at = None
            else:
                self.token_expires_at = None

            ok = bool(self.access_token)
            _logger.info("   ✅ Auth token received: %s", "YES" if ok else "NO")
            
            if ok:
                _logger.info("   Token preview: %s...", self.access_token[:20] if self.access_token else "None")
            else:
                _logger.error("   Full response data: %s", json.dumps(data, indent=2))
            
            return ok, None if ok else f"No accessToken in response: {(r.text or '')[:800]}"

        except Exception as e:
            _logger.error("❌ Authenticate exception: %s", e, exc_info=True)
            return False, str(e)

    def refresh_access_token(self) -> bool:
        """
        If your gateway supports refresh endpoint (not always documented).
        If you don't have it, we fallback to authenticate().
        """
        return False

    def _ensure_token(self) -> Tuple[bool, Optional[str]]:
        if self._is_token_valid():
            return True, None
        if self.refresh_access_token():
            return True, None
        ok, err = self.authenticate()
        return ok, err

    # -------------------------
    # Response helpers
    # -------------------------
    def _is_ok(self, data: Any) -> Tuple[bool, Optional[str]]:
        """
        Many APIs return:
          { "success": true, "data": {...} }
          or { "status": "OK" }
          or { "error": "...", "message": "..." }
        We'll be flexible.
        """
        if not isinstance(data, dict):
            return True, None

        if data.get("success") is True:
            return True, None
        if str(data.get("status", "")).upper() in ("OK", "SUCCESS"):
            return True, None
        if "error" in data and data.get("error"):
            return False, str(data.get("error"))
        if "errors" in data and isinstance(data.get("errors"), list) and len(data.get("errors", [])) > 0:
            # Handle errors array format
            first_error = data["errors"][0]
            if isinstance(first_error, dict):
                return False, first_error.get("message", str(first_error))
        if "message" in data and isinstance(data.get("message"), str) and data.get("message"):
            if data.get("success") is False or data.get("status") == "Failed":
                return False, data.get("message")
        return True, None

    # -------------------------
    # Employee API
    # -------------------------
    def send_employee(
        self,
        employee_payload: Dict[str, Any],
        service_employee_id: Optional[str] = None,
    ) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
        """
        Create/Update employee
        POST /v1/employee
        PUT  /v1/employee/{id}
        """
        try:
            ok_token, token_err = self._ensure_token()
            if not ok_token:
                return False, None, token_err or "Failed to authenticate"

            base_url = self.GATEWAY_URL
            if service_employee_id:
                url = f"{base_url}/v1/employee/{service_employee_id}"
                method = "PUT"
            else:
                url = f"{base_url}/v1/employee"
                method = "POST"

            headers = self._auth_headers()

            _logger.info("📤 Employee export via gateway")
            _logger.info("   %s %s", method, url)
            _logger.debug("   Headers: %s", headers)
            _logger.info("   Payload: %s", json.dumps(employee_payload, indent=2, ensure_ascii=False))

            r = self.session.request(method, url, json=employee_payload, headers=headers, timeout=30)

            _logger.info("   Response status: %s", r.status_code)
            _logger.info("   Response text: %s", (r.text or "")[:2000])

            # If server error, show everything
            if r.status_code >= 500:
                _logger.error("❌ SERVER ERROR %s", r.status_code)
                _logger.error("   Full headers: %s", headers)
                _logger.error("   Full payload: %s", json.dumps(employee_payload, indent=2, ensure_ascii=False))
                _logger.error("   Full response: %s", r.text)
                return False, None, f"Server error {r.status_code}: {(r.text or '')[:400]}"

            # Handle Unauthorized -> retry once
            if r.status_code == 401:
                _logger.warning("⚠️ Unauthorized, retrying after re-auth...")
                ok_auth, auth_err = self.authenticate()
                if ok_auth:
                    headers = self._auth_headers()
                    r2 = self.session.request(method, url, json=employee_payload, headers=headers, timeout=30)
                    data2 = r2.json() if r2.text else {}
                    ok2, err2 = self._is_ok(data2)
                    if ok2 and r2.status_code in (200, 201):
                        return True, (data2.get("data") or data2), None
                    return False, None, err2 or f"HTTP {r2.status_code}: {(r2.text or '')[:400]}"
                return False, None, auth_err or "Unauthorized (401)"

            data = r.json() if r.text else {}
            ok, err = self._is_ok(data)

            if ok and r.status_code in (200, 201):
                return True, (data.get("data") or data), None

            return False, None, err or f"HTTP {r.status_code}: {(r.text or '')[:400]}"

        except Exception as e:
            _logger.error("❌ Exception in send_employee: %s", e, exc_info=True)
            return False, None, str(e)

    def send_card(
        self,
        card_payload: Dict[str, Any],
        service_card_id: Optional[int] = None,
        service_employee_id: Optional[int] = None,
    ) -> Tuple[bool, Optional[Dict[str, Any]], Optional[str]]:
        """
        Create/Update card for an employee
        POST /v1/employee/{employee_id}/card
        PUT  /v1/employee/{employee_id}/card/{card_id}
        """
        try:
            ok_token, token_err = self._ensure_token()
            if not ok_token:
                return False, None, token_err or "Failed to authenticate"

            if not service_employee_id:
                return False, None, "Employee ID is required to create/update card"

            base_url = self.GATEWAY_URL
            if service_card_id:
                url = f"{base_url}/v1/employee/{service_employee_id}/card/{service_card_id}"
                method = "PUT"
            else:
                url = f"{base_url}/v1/employee/{service_employee_id}/card"
                method = "POST"

            headers = self._auth_headers()

            _logger.info("📤 Card export via gateway")
            _logger.info("   %s %s", method, url)
            _logger.debug("   Headers: %s", headers)
            _logger.info("   Payload: %s", json.dumps(card_payload, indent=2, ensure_ascii=False))

            r = self.session.request(method, url, json=card_payload, headers=headers, timeout=30)

            _logger.info("   Response status: %s", r.status_code)
            _logger.info("   Response text: %s", (r.text or "")[:2000])

            if r.status_code >= 500:
                _logger.error("❌ SERVER ERROR %s", r.status_code)
                _logger.error("   Full headers: %s", headers)
                _logger.error("   Full payload: %s", json.dumps(card_payload, indent=2, ensure_ascii=False))
                _logger.error("   Full response: %s", r.text)
                return False, None, f"Server error {r.status_code}: {(r.text or '')[:400]}"

            if r.status_code == 401:
                _logger.warning("⚠️ Unauthorized, retrying after re-auth...")
                ok_auth, auth_err = self.authenticate()
                if ok_auth:
                    headers = self._auth_headers()
                    r2 = self.session.request(method, url, json=card_payload, headers=headers, timeout=30)
                    data2 = r2.json() if r2.text else {}
                    ok2, err2 = self._is_ok(data2)
                    if ok2 and r2.status_code in (200, 201):
                        return True, (data2.get("data") or data2), None
                    return False, None, err2 or f"HTTP {r2.status_code}: {(r2.text or '')[:400]}"
                return False, None, auth_err or "Unauthorized (401)"

            data = r.json() if r.text else {}
            ok, err = self._is_ok(data)

            if ok and r.status_code in (200, 201):
                return True, (data.get("data") or data), None

            return False, None, err or f"HTTP {r.status_code}: {(r.text or '')[:400]}"

        except Exception as e:
            _logger.error("❌ Exception in send_card: %s", e, exc_info=True)
            return False, None, str(e)