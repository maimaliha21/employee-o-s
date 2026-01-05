# -*- coding: utf-8 -*-
import logging
from typing import Any, Dict, Optional

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .employee_service_api import SiriusEmployeeAPIClient

_logger = logging.getLogger(__name__)


class HREmployee(models.Model):
    _inherit = "hr.employee"

    service_synced = fields.Boolean(string="Service Synced", default=False, readonly=True, copy=False)
    service_sync_date = fields.Datetime(string="Service Sync Date", readonly=True, copy=False)
    service_employee_id = fields.Char(string="Service Employee ID", readonly=True, copy=False)
    service_employee_guid = fields.Char(string="Service Employee GUID", readonly=True, copy=False)
    allow_manual_employee_number = fields.Boolean(string="Allow Manual Employee Number", default=False, help="Check this to manually set the employee number that will be sent to Sirius")
    service_employee_number = fields.Integer(string="Service Employee Number", readonly=False, copy=False, help="The employee number assigned by Sirius (auto-generated) or manually set in Odoo. Check 'Allow Manual Employee Number' to edit this field.")
    service_access_level_location_id = fields.Integer(string="Service Access Level Location ID", readonly=True, copy=False)
    service_access_level_location_guid = fields.Char(string="Service Access Level Location GUID", readonly=True, copy=False)
    service_seller_location_id = fields.Integer(string="Service Seller Location ID", readonly=True, copy=False)
    service_seller_location_guid = fields.Char(string="Service Seller Location GUID", readonly=True, copy=False)
    odoo_employee_id = fields.Integer(string="Odoo Employee ID", readonly=True, copy=False, help="The Odoo employee ID stored for reference when updating")
    
    # Card fields
    service_card_id = fields.Integer(string="Service Card ID", readonly=True, copy=False)
    service_card_guid = fields.Char(string="Service Card GUID", readonly=True, copy=False)
    service_card_number = fields.Char(string="Service Card Number", readonly=True, copy=False, help="The card number from Sirius")

    # optional flags
    is_contractor = fields.Boolean(string="Contractor", default=False)
    is_frozen = fields.Boolean(string="Frozen", default=False)

    # PIN Code field
    pin = fields.Char(string="PIN Code", help="Employee PIN Code for authentication")

    access_level = fields.Selection(
        selection=[
            ('', 'Not selected'),
            ('manager', 'Manager'),
            ('reg_manager', 'Reg Manager'),
            ('net_manager', 'Net Manager'),
            ('admin', 'Admin'),
            ('seller_level_1', 'Seller Level 1'),
            ('seller_level_2', 'Seller Level 2'),
            ('cashier', 'Cashier'),
            ('supervisor', 'Supervisor'),
            ('dep_manager', 'Dep Manager'),
        ],
        string="Access Level",
        default='',
    )

    @api.constrains('pin')
    def _check_pin_required(self):
        """Validate that PIN Code is filled before saving"""
        for employee in self:
            if not employee.pin or not employee.pin.strip():
                raise UserError(_("PIN Code should be filled. Please enter a PIN Code for the employee."))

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

        # Number - for updates, use the stored service_employee_number from Sirius (auto-generated)
        # For new employees, use manually set service_employee_number if available, otherwise let Sirius auto-generate
        employee_number = None
        
        # Check if user wants to manually set the number (checkbox is checked) and has set a value
        allow_manual = hasattr(self, "allow_manual_employee_number") and self.allow_manual_employee_number
        manual_number_value = getattr(self, "service_employee_number", None)
        has_manual_number = manual_number_value is not None
        
        _logger.info("🔢 Number mapping - allow_manual: %s, manual_number_value: %s, is_new: %s", 
                    allow_manual, manual_number_value, is_new_employee)
        
        if allow_manual and has_manual_number:
            # User checked the box and set a number - use it (even if 0)
            employee_number = manual_number_value
            if is_new_employee:
                _logger.info("📝 Using manually set service_employee_number: %s for new employee %s", employee_number, self.name)
            else:
                _logger.info("📝 Using manually set service_employee_number: %s for update of employee %s", employee_number, self.name)
        elif not is_new_employee:
            # For updates without manually set number, use stored value from Sirius
            if has_manual_number:
                # Use stored value from previous sync
                employee_number = manual_number_value
                _logger.info("📝 Using stored service_employee_number: %s for update of employee %s", employee_number, self.name)
            else:
                # Fallback: try to get from barcode or use ID (but this shouldn't happen if we stored it correctly)
                if self.barcode:
                    try:
                        candidate = int(str(self.barcode).strip())
                        if candidate > 0:
                            employee_number = candidate
                    except Exception:
                        pass
                if not employee_number:
                    _logger.warning("⚠️ No stored service_employee_number found for employee %s. Using fallback.", self.name)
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

        # Access level - map from access_level field to numeric value
        access_level = None
        if self.access_level:
            # Map access level selection to numeric values
            access_level_mapping = {
                'seller_level_1': 1,
                'seller_level_2': 2,
                
                'cashier': 3,
               
                'supervisor': 4,
                'dep_manager': 5,
                'manager': 6,
                'reg_manager': 7,
                'net_manager': 8,
                'admin': 9,
            }
            access_level = access_level_mapping.get(self.access_level)

        # ID for updates (if already synced)
        sirius_id = None
        if self.service_employee_id:
            try:
                sirius_id = int(self.service_employee_id)
            except:
                pass

        # Get GUID for updates (if already synced)
        sirius_guid = ""
        if hasattr(self, "service_employee_guid") and self.service_employee_guid:
            sirius_guid = str(self.service_employee_guid).strip()

        # Get numbering ID from settings
        numbering_id = self._get_numbering_id()

        # Build location DTOs with proper structure
        # For updates, include guid and id if available (from previous response)
        access_level_location_dto: Dict[str, Any] = {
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
        }
        
        seller_location_dto: Dict[str, Any] = {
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
        
        # For updates, add guid and id to location DTOs if we have them
        # Also set action based on whether we have IDs
        if not is_new_employee:
            has_access_level_id = hasattr(self, "service_access_level_location_id") and self.service_access_level_location_id
            has_seller_id = hasattr(self, "service_seller_location_id") and self.service_seller_location_id
            
            # Use stored location DTO IDs/GUIDs from previous response
            if has_access_level_id:
                access_level_location_dto["id"] = self.service_access_level_location_id
                access_level_location_dto["action"] = "Update"
            if hasattr(self, "service_access_level_location_guid") and self.service_access_level_location_guid:
                access_level_location_dto["guid"] = str(self.service_access_level_location_guid).strip()
            
            if has_seller_id:
                seller_location_dto["id"] = self.service_seller_location_id
                seller_location_dto["action"] = "Update"
            if hasattr(self, "service_seller_location_guid") and self.service_seller_location_guid:
                seller_location_dto["guid"] = str(self.service_seller_location_guid).strip()
            
            # If we don't have IDs, use "Default" action (for employees created before location ID tracking)
            if not has_access_level_id:
                access_level_location_dto["action"] = "Default"
            if not has_seller_id:
                seller_location_dto["action"] = "Default"
        else:
            # For new employees, use "Default" action
            access_level_location_dto["action"] = "Default"
            seller_location_dto["action"] = "Default"

        # Build base payload
        payload: Dict[str, Any] = {
            "firstName": first_name,
            "lastName": last_name,
            "printName": print_name,
            "phone": phone,
            "additionalNumber": None,
            "beginningDate": None,
            "dutyFreeZone": False,
            "endDate": None,
            "guid": sirius_guid,  # Use stored GUID for updates, empty for new employees
            "isContractor": bool(self.is_contractor) if hasattr(self, "is_contractor") else False,
            "isFrozen": not bool(self.active) if hasattr(self, "active") else False,
            "officeWorker": False,
            "passport": None,
            "remark": None,
            "webUserId": None,
            "udf": [],
            "accessLevelLocationDto": access_level_location_dto,
            "sellerLocationDto": seller_location_dto,
        }

        # Handle create vs update specific fields
        if is_new_employee:
            # For new employees: include fields needed for creation
            payload["code"] = employee_code
            payload["accessLevel"] = access_level
            payload["creationDate"] = None
            payload["isDeleted"] = False
            payload["isValidateNumber"] = True
            payload["password"] = password
            
            # Use numberingId to auto-generate number (Sirius will generate it automatically)
            if numbering_id:
                payload["numberingId"] = numbering_id
            else:
                payload["numberingId"] = 1  # Fallback default
            
            # Include number field if manually set in Odoo
            if employee_number is not None:
                payload["number"] = employee_number
                _logger.info("   📝 Sending manually set employee number %s to Sirius", employee_number)
            # If not set, let Sirius auto-generate it (don't include number field)
        else:
            # For updates: follow update API schema (exclude fields not in update schema)
            # Only include ID if we have a valid one
            if sirius_id is not None:
                payload["id"] = sirius_id
            else:
                # This should not happen if service_employee_id is set, but log a warning
                _logger.warning("⚠️ Update requested but service_employee_id could not be converted to integer: %s", self.service_employee_id)
            
            # Password: API expects integer, but we'll send as-is if it's not numeric
            # (API documentation shows integer, but string might also work)
            try:
                payload["password"] = int(password) if password else None
            except (ValueError, TypeError):
                payload["password"] = password  # Send as string if not numeric
            
            # Include number for updates - Sirius requires it
            # Always include if manually set (checkbox checked), or use stored value
            if employee_number is not None:
                payload["number"] = employee_number
                _logger.info("   ✅ Including number %s in update payload", employee_number)
            else:
                _logger.error("❌ CRITICAL: Update requires number field but employee_number is None for employee %s", self.name)
                _logger.error("   Debug: allow_manual_employee_number=%s, service_employee_number=%s", 
                            getattr(self, "allow_manual_employee_number", "NOT_SET"),
                            getattr(self, "service_employee_number", "NOT_SET"))
            
            # Explicitly set isDeleted to False for updates to prevent deletion when archiving
            payload["isDeleted"] = False

        return payload

    def _map_barcode_to_card_payload(self) -> Optional[Dict[str, Any]]:
        """Map Odoo barcode to Sirius card payload"""
        self.ensure_one()
        
        if not self.barcode:
            return None
        
        # Determine if this is a new card or update
        is_new_card = not bool(self.service_card_id)
        
        card_payload: Dict[str, Any] = {
            "cardNumber": str(self.barcode).strip(),
            "isDeleted": False,
        }
        
        # For updates, include id and guid if available
        if not is_new_card:
            if self.service_card_id:
                card_payload["id"] = self.service_card_id
            if self.service_card_guid:
                card_payload["guid"] = str(self.service_card_guid).strip()
        
        return card_payload

    @api.model_create_multi
    def create(self, vals_list):
        """
        Override create to store the Odoo employee ID after creation.
        This ID is extracted from the response and stored for reference.
        Export will happen on first save (write) instead of create.
        """
        employees = super().create(vals_list)
        
        # Store the Odoo employee ID for each created employee
        for employee in employees:
            if employee.id:
                employee.sudo().with_context(skip_auto_export=True).write({
                    'odoo_employee_id': employee.id
                })
                _logger.info("💾 Stored Odoo Employee ID: %s for employee '%s'", employee.id, employee.name)
        
        return employees

    def write(self, vals):
        """
        Override write to automatically export/re-sync to service when saving.
        - First time save: export (if not synced yet)
        - Subsequent saves: re-sync (if already synced)
        """
        # Store the manually set service_employee_number from vals before write (if present)
        # This allows us to preserve it even after the write operation
        manually_set_in_vals = None
        if 'service_employee_number' in vals:
            manually_set_in_vals = vals.get('service_employee_number')
            _logger.info("📝 User is setting service_employee_number to: %s", manually_set_in_vals)
        
        result = super().write(vals)
        
        # Auto-export/re-sync on save (skip if called from export_to_service to prevent loops)
        if not self.env.context.get('skip_auto_export'):
            for employee in self:
                try:
                    # Pass the manually set value through context so export_to_service can use it
                    employee.with_context(manually_set_employee_number=manually_set_in_vals).export_to_service()
                except Exception as e:
                    _logger.error("❌ Auto-export/re-sync failed for employee '%s': %s", employee.name, e, exc_info=True)
                    # Don't raise - allow the record to be saved even if export/re-sync fails
        
        return result

    def export_to_service(self):
        for employee in self:
            client = employee._get_sirius_employee_client()
            
            # Check if this is a new employee or update
            is_new = not bool(employee.service_employee_id)
            
            if not is_new and not employee.service_employee_id:
                raise UserError(_("Cannot update employee '%s': Service Employee ID is missing. Please create the employee first.") % employee.name)
            
            payload = employee._map_employee_to_sirius_format(minimal=False)
            
            # Log the payload number field for debugging
            payload_number = payload.get("number")
            _logger.info("🚀 Sending employee '%s' to Sirius via API Gateway...", employee.name)
            _logger.info("   🔢 Payload includes number field: %s", payload_number)
            if is_new:
                if payload_number:
                    _logger.info("   📝 New employee - sending manually set number: %s", payload_number)
                else:
                    _logger.info("   📝 New employee - number will be auto-generated by Sirius")
            else:
                _logger.info("   🔄 Updating existing employee (Service ID: %s)", employee.service_employee_id)
                if payload_number:
                    _logger.info("   📝 Update includes number: %s", payload_number)
                else:
                    _logger.warning("   ⚠️ Update payload does NOT include number field!")

            ok, data, err = client.send_employee(payload, service_employee_id=employee.service_employee_id or None)

            if not ok:
                raise UserError(_("Export failed for %s:\n%s") % (employee.name, err or "Unknown error"))

            # try to detect service id and guid from response
            service_id: Optional[str] = None
            service_guid: Optional[str] = None
            service_number: Optional[int] = None
            access_level_location_id: Optional[int] = None
            access_level_location_guid: Optional[str] = None
            seller_location_id: Optional[int] = None
            seller_location_guid: Optional[str] = None
            
            # Handle nested data structure: response may be {status: "OK", data: {id: 1380, ...}}
            # or directly {id: 1380, ...}
            response_data = data
            if isinstance(data, dict) and "data" in data and isinstance(data.get("data"), dict):
                response_data = data.get("data")
            
            if isinstance(response_data, dict):
                # Try multiple possible field names for ID
                service_id = (
                    response_data.get("id") or 
                    response_data.get("employeeId") or 
                    response_data.get("serviceEmployeeId") or
                    response_data.get("employee_id") or
                    response_data.get("service_employee_id")
                )
                # Try multiple possible field names for GUID
                service_guid = (
                    response_data.get("guid") or 
                    response_data.get("GUID") or
                    response_data.get("Guid")
                )
                
                # Extract employee number from response
                service_number = response_data.get("number")
                if service_number is not None:
                    try:
                        service_number = int(service_number)
                    except (ValueError, TypeError):
                        service_number = None
                
                # Extract location DTO IDs and GUIDs
                access_level_location = response_data.get("accessLevelLocationDto")
                if isinstance(access_level_location, dict):
                    access_level_location_id = access_level_location.get("id")
                    access_level_location_guid = access_level_location.get("guid")
                
                seller_location = response_data.get("sellerLocationDto")
                if isinstance(seller_location, dict):
                    seller_location_id = seller_location.get("id")
                    seller_location_guid = seller_location.get("guid")
                
                # If ID is numeric, convert to string
                if service_id is not None:
                    try:
                        service_id = str(int(service_id))
                    except (ValueError, TypeError):
                        service_id = str(service_id) if service_id else None
                
                # Log what we found
                if is_new:
                    if service_id:
                        _logger.info("   ✅ New employee created with Service ID: %s", service_id)
                    else:
                        _logger.warning("   ⚠️ No Service ID found in response for new employee. Response keys: %s", list(response_data.keys()) if response_data else "No data")
                else:
                    if service_id:
                        _logger.info("   ✅ Employee updated. Service ID: %s", service_id)
                    else:
                        _logger.info("   ℹ️ Update successful (using existing Service ID: %s)", employee.service_employee_id)

            # Always save the service_employee_id if we got one, or keep existing one for updates
            update_vals = {
                "service_synced": True,
                "service_sync_date": fields.Datetime.now(),
            }
            
            # Save Odoo Employee ID to Code field (barcode) when syncing
            if employee.odoo_employee_id:
                update_vals["barcode"] = str(employee.odoo_employee_id)
                _logger.info("   💾 Saving Odoo Employee ID %s to Code field", employee.odoo_employee_id)
            elif employee.id:
                # If odoo_employee_id is not set, use the current employee ID
                update_vals["barcode"] = str(employee.id)
                update_vals["odoo_employee_id"] = employee.id
                _logger.info("   💾 Saving Employee ID %s to Code field and odoo_employee_id", employee.id)
            
            # For new employees, we MUST have an ID from the response
            if is_new:
                if service_id:
                    update_vals["service_employee_id"] = service_id
                else:
                    _logger.error("   ❌ CRITICAL: New employee created but no Service ID in response!")
                    _logger.error("   Response data: %s", data)
                    # Still mark as synced, but log the issue
            else:
                # For updates, use new ID if provided, otherwise keep existing
                if service_id:
                    update_vals["service_employee_id"] = service_id
                # If no ID in response but we have existing one, keep it
                elif employee.service_employee_id:
                    update_vals["service_employee_id"] = employee.service_employee_id
            
            # Save GUID if we got one
            if service_guid:
                update_vals["service_employee_guid"] = str(service_guid)
            elif employee.service_employee_guid:
                # Keep existing GUID if no new one provided
                update_vals["service_employee_guid"] = employee.service_employee_guid
            
            # Get manually set number from context (passed from write method) or from employee
            manually_set_number = self.env.context.get('manually_set_employee_number')
            if manually_set_number is None:
                manually_set_number = employee.service_employee_number if hasattr(employee, "service_employee_number") and employee.service_employee_number else None
            
            # Check if checkbox is checked (user wants to manually control the number)
            allow_manual = hasattr(employee, "allow_manual_employee_number") and employee.allow_manual_employee_number
            
            # Save employee number: preserve manually set value if checkbox is checked, otherwise use Sirius response
            _logger.info("   🔢 Employee number logic - allow_manual: %s, manually_set: %s, response: %s", 
                        allow_manual, manually_set_number, service_number)
            
            # If checkbox is checked and user manually set a number, always preserve it and ignore what Sirius returns
            if allow_manual and manually_set_number is not None:
                # User checked box and set a number - always keep it, don't update with Sirius response
                _logger.info("   ✅ Preserving manually set employee number %s from Odoo (checkbox checked, ignoring Sirius response: %s)", 
                            manually_set_number, service_number)
                # Don't add to update_vals - this preserves the user's manually set value
            elif service_number is not None:
                # Checkbox not checked or no manual number - use Sirius's value (auto-generated or from response)
                update_vals["service_employee_number"] = service_number
                _logger.info("   📝 Using Sirius employee number: %s (checkbox=%s, manual=%s)", 
                           service_number, allow_manual, manually_set_number)
            elif hasattr(employee, "service_employee_number") and employee.service_employee_number:
                # Keep existing number if no new one provided and no response
                update_vals["service_employee_number"] = employee.service_employee_number
            
            # Save location DTO IDs and GUIDs
            if access_level_location_id:
                update_vals["service_access_level_location_id"] = access_level_location_id
            if access_level_location_guid:
                update_vals["service_access_level_location_guid"] = str(access_level_location_guid)
            if seller_location_id:
                update_vals["service_seller_location_id"] = seller_location_id
            if seller_location_guid:
                update_vals["service_seller_location_guid"] = str(seller_location_guid)

            employee.sudo().with_context(skip_auto_export=True).write(update_vals)
            
            # Now sync the card if barcode exists
            if employee.barcode and employee.service_employee_id:
                try:
                    card_payload = employee._map_barcode_to_card_payload()
                    if card_payload:
                        _logger.info("🃏 Syncing card for employee '%s' with cardNumber: %s", employee.name, card_payload.get("cardNumber"))
                        
                        # Get service_employee_id as integer for card API
                        try:
                            service_employee_id_int = int(employee.service_employee_id)
                        except (ValueError, TypeError):
                            _logger.error("   ❌ Cannot sync card: Invalid service_employee_id: %s", employee.service_employee_id)
                            continue
                        
                        ok_card, data_card, err_card = client.send_card(
                            card_payload,
                            service_card_id=employee.service_card_id or None,
                            service_employee_id=service_employee_id_int
                        )
                        
                        if ok_card:
                            # Extract card information from response
                            card_response_data = data_card
                            if isinstance(data_card, dict) and "data" in data_card and isinstance(data_card.get("data"), dict):
                                card_response_data = data_card.get("data")
                            
                            card_update_vals = {}
                            
                            if isinstance(card_response_data, dict):
                                card_id = card_response_data.get("id")
                                card_guid = card_response_data.get("guid")
                                card_number = card_response_data.get("cardNumber")
                                
                                if card_id:
                                    card_update_vals["service_card_id"] = int(card_id) if isinstance(card_id, (int, str)) else None
                                if card_guid:
                                    card_update_vals["service_card_guid"] = str(card_guid)
                                if card_number:
                                    card_update_vals["service_card_number"] = str(card_number)
                                
                                _logger.info("   ✅ Card synced successfully. Card ID: %s, Card Number: %s", card_id, card_number)
                            
                            if card_update_vals:
                                employee.sudo().with_context(skip_auto_export=True).write(card_update_vals)
                        else:
                            _logger.warning("   ⚠️ Card sync failed for employee '%s': %s", employee.name, err_card or "Unknown error")
                except Exception as e:
                    _logger.error("   ❌ Exception while syncing card for employee '%s': %s", employee.name, e, exc_info=True)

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