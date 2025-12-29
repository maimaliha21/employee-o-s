# -*- coding: utf-8 -*-
import logging
from typing import Any, Dict, Optional

from odoo import fields, models, _
from odoo.exceptions import UserError

from .employee_service_api import SiriusEmployeeAPIClient

_logger = logging.getLogger(__name__)


class HREmployee(models.Model):
    _inherit = "hr.employee"

    service_synced = fields.Boolean(string="Service Synced", default=False, readonly=True, copy=False)
    service_sync_date = fields.Datetime(string="Service Sync Date", readonly=True, copy=False)
    service_employee_id = fields.Char(string="Service Employee ID", readonly=True, copy=False)

    # optional flags
    is_contractor = fields.Boolean(string="Contractor", default=False)
    is_frozen = fields.Boolean(string="Frozen", default=False)

    access_level = fields.Selection(
        selection=[
            ('level_1', 'Level 1'),
            ('level_2', 'Level 2'),
            ('level_3', 'Level 3'),
            ('level_4', 'Level 4'),
            ('level_5', 'Level 5'),
            ('level_6', 'Level 6'),
            ('level_7', 'Level 7'),
            ('level_8', 'Level 8'),
            ('level_9', 'Level 9'),
        ],
        string="Access Level",
        default='level_1',
    )

    def _get_sirius_employee_client(self) -> SiriusEmployeeAPIClient:
        ICP = self.env["ir.config_parameter"].sudo()

        gateway_url = ICP.get_param(
            "employee_srv_integration.sirius_gateway_url",
            "https://webui-srv.bnayax.com",
        )
        login = ICP.get_param("employee_srv_integration.sirius_login", "")
        password = ICP.get_param("employee_srv_integration.sirius_password", "")
        customer_number = ICP.get_param("employee_srv_integration.sirius_customer_number", "")
        language = ICP.get_param("employee_srv_integration.sirius_language", "en")
        token_validity_seconds = int(ICP.get_param("employee_srv_integration.sirius_token_validity_seconds", "0") or 0)

        if not login or not password or not customer_number:
            raise UserError(_("Missing Sirius/Gateway configuration. Please fill settings first."))

        return SiriusEmployeeAPIClient(
            gateway_url=gateway_url,
            login=login,
            password=password,
            customer_number=str(customer_number),
            language=language,
            token_validity_seconds=token_validity_seconds,
        )

    def _get_numbering_id(self) -> Optional[int]:
        """Get the numbering series ID from settings, or None if not configured."""
        ICP = self.env["ir.config_parameter"].sudo()
        numbering_id = ICP.get_param("employee_srv_integration.sirius_numbering_id", "1")
        try:
            numbering_id_int = int(numbering_id or "0")
            return numbering_id_int if numbering_id_int > 0 else None
        except (ValueError, TypeError):
            return None

    def _map_employee_to_sirius_format(self, minimal: bool = False) -> Dict[str, Any]:
        self.ensure_one()

        # Parse name into firstName and lastName
        name_parts = (self.name or "").strip().split(" ", 1)
        first_name = name_parts[0] if name_parts and name_parts[0] else "Employee"
        last_name = name_parts[1] if len(name_parts) > 1 and name_parts[1] else "Name"
        print_name = first_name  # printName defaults to firstName

        # Code - primary identifier (barcode or pin)
        employee_code = None
        if self.barcode:
            employee_code = str(self.barcode).strip()
        elif hasattr(self, "pin") and self.pin:
            employee_code = str(self.pin).strip()

        # Determine if this is a new employee (create) or update
        is_new_employee = not bool(self.service_employee_id)

        # Number - only include for updates, let Sirius generate for new employees
        # For new employees, we don't send number field so Sirius can auto-generate it
        employee_number = None
        if not is_new_employee:
            # For updates, try to get number from barcode or use ID as fallback
            if self.barcode:
                try:
                    candidate = int(str(self.barcode).strip())
                    if candidate > 0:
                        employee_number = candidate
                except Exception:
                    pass
            if not employee_number:
                employee_number = int(self.id)

        # Password - use pin if available, otherwise generate from employee ID
        password = str(int(self.id))
        if hasattr(self, "pin") and self.pin:
            password = str(self.pin).strip()

        # Phone
        phone = ""
        if self.mobile_phone:
            phone = str(self.mobile_phone).strip()
        elif self.work_phone:
            phone = str(self.work_phone).strip()

        # Access level - map from access_level field (1-9), not job_id
        access_level = None
        if self.access_level:
            # Extract number from 'level_X' format
            try:
                access_level = int(self.access_level.split('_')[1])
            except:
                access_level = None

        # ID for updates (if already synced)
        sirius_id = None
        if self.service_employee_id:
            try:
                sirius_id = int(self.service_employee_id)
            except:
                pass

        # Get numbering ID from settings
        numbering_id = self._get_numbering_id()

        # Build payload matching exact structure from correct payload
        payload: Dict[str, Any] = {
            "id": sirius_id,
            "code": employee_code,
            "firstName": first_name,
            "lastName": last_name,
            "printName": print_name,
            "password": password,
            "phone": phone,
            "accessLevel": access_level,
            "additionalNumber": None,
            "beginningDate": None,
            "creationDate": None,
            "dutyFreeZone": False,
            "endDate": None,
            "guid": "",
            "isContractor": bool(self.is_contractor) if hasattr(self, "is_contractor") else False,
            "isDeleted": False,
            "isFrozen": bool(self.is_frozen) if hasattr(self, "is_frozen") else False,
            "isValidateNumber": True,
            "officeWorker": False,
            "passport": None,
            "remark": None,
            "updateDate": None,
            "webUserId": None,
            "udf": [],
            # Required basket structures with action
            "accessLevelLocationDto": {
                "action": "Update",
                "baskets": [
                    {
                        "name": "Basket 1",
                        "positive": True,
                        "content": [
                            {
                                "accessLevel": access_level if access_level else 3,
                                "dateFrom": None,
                                "dateTo": None,
                                "locationCriteriaTypeId": 5,
                                "subTypeId": None,
                                "valueId": 2259  # Default value from example payload
                            }
                        ]
                    }
                ]
            },
            "sellerLocationDto": {
                "action": "Update",
                "baskets": [
                    {
                        "name": "Basket 1",
                        "positive": True,
                        "content": [
                            {
                                "dateFrom": None,
                                "dateTo": None,
                                "locationCriteriaTypeId": 4,
                                "subTypeId": None,
                                "valueId": 2134  # Default value from example payload
                            }
                        ]
                    }
                ]
            }
        }

        # Handle number and numberingId based on create vs update
        # API requires: one of `number` or `numberingId` should be not null
        if is_new_employee:
            # For new employees: use numberingId to auto-generate number, omit number field
            if numbering_id:
                payload["numberingId"] = numbering_id
            # If numberingId is not configured, we still need to provide something
            # The API will complain if both are null, so we'll set a default
            else:
                payload["numberingId"] = 1  # Fallback default
            # Don't include number field - let Sirius generate it
        else:
            # For updates: include number if available
            if employee_number:
                payload["number"] = employee_number
            # For updates, numberingId is typically not needed, but include it if configured
            if numbering_id:
                payload["numberingId"] = numbering_id

        return payload

    def export_to_service(self):
        for employee in self:
            client = employee._get_sirius_employee_client()
            payload = employee._map_employee_to_sirius_format(minimal=False)

            is_new = not bool(employee.service_employee_id)
            _logger.info("🚀 Sending employee '%s' to Sirius via API Gateway...", employee.name)
            if is_new:
                _logger.info("   📝 New employee - number will be auto-generated by Sirius")
            else:
                _logger.info("   🔄 Updating existing employee (ID: %s)", employee.service_employee_id)

            ok, data, err = client.send_employee(payload, service_employee_id=employee.service_employee_id or None)

            if not ok:
                raise UserError(_("Export failed for %s:\n%s") % (employee.name, err or "Unknown error"))

            # try to detect service id
            service_id: Optional[str] = None
            if isinstance(data, dict):
                service_id = data.get("id") or data.get("employeeId") or data.get("serviceEmployeeId")

            employee.sudo().write({
                "service_synced": True,
                "service_sync_date": fields.Datetime.now(),
                "service_employee_id": str(service_id) if service_id else employee.service_employee_id,
            })

        return True

    def action_test_minimal_export(self):
        """
        Test with payload matching exact Sirius UI structure
        """
        for employee in self:
            client = employee._get_sirius_employee_client()
            
            # Use the standard mapping which now matches Sirius UI
            payload = employee._map_employee_to_sirius_format(minimal=False)

            _logger.warning("🧪 EXPORT TEST (Sirius UI format) for '%s'", employee.name)
            _logger.info("   Payload: %s", payload)
            
            ok, data, err = client.send_employee(payload, service_employee_id=employee.service_employee_id or None)

            if not ok:
                raise UserError(_("Export failed for %s:\n%s") % (employee.name, err or "Unknown error"))
            
            _logger.info("   ✅ SUCCESS! Response: %s", data)
            
        return True