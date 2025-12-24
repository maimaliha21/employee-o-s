# -*- coding: utf-8 -*-

from odoo import models, fields, api
from odoo.exceptions import UserError
from odoo import _
import logging

from .employee_service_api import employee_service_api_call

_logger = logging.getLogger(__name__)


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    service_employee_id = fields.Char(
        string='Service Employee ID',
        help='Employee ID in the external service',
        readonly=True
    )
    service_synced = fields.Boolean(
        string='Synced with Service',
        default=False,
        readonly=True,
        help='Indicates if this employee has been synced with the external service'
    )
    service_sync_date = fields.Datetime(
        string='Last Sync Date',
        readonly=True,
        help='Date and time of last successful sync with service'
    )

    def _map_employee_to_service_format(self):
        """
        Map Odoo employee data to Sirius Service API format
        Mapping based on: Sirius DAddEmployeeRequest format
        """
        self.ensure_one()
        
        # Split name into firstName and lastName
        name_parts = (self.name or '').strip().split(' ', 1)
        firstName = name_parts[0] if name_parts else ''
        lastName = name_parts[1] if len(name_parts) > 1 else ''
        
        # Get employee code/number (from barcode or pin)
        employee_code = None
        if hasattr(self, 'barcode') and self.barcode:
            employee_code = self.barcode
        elif hasattr(self, 'pin') and self.pin:
            employee_code = self.pin
        
        # Get password (from pin for Kiosk) - must be integer
        password = None
        if hasattr(self, 'pin') and self.pin:
            try:
                password = int(self.pin)
            except (ValueError, TypeError):
                # If pin is not numeric, try to convert or use default
                password = 0
        
        # Get phone (from mobile_phone)
        phone = self.mobile_phone or self.work_phone or ''
        
        # Get job_id for accessLevel/roleId
        job_id = None
        job_name = None
        if self.job_id:
            job_id = self.job_id.id
            job_name = self.job_id.name
        
        # Get user_id for webUserId
        web_user_id = None
        if self.user_id:
            web_user_id = self.user_id.id
        
        # Get language (from user's lang preference)
        language_id = None
        if self.user_id and hasattr(self.user_id, 'lang'):
            lang_code = self.user_id.lang or 'en_US'
            # Map common language codes to IDs if needed
            # This might need adjustment based on your service's language mapping
            language_id = lang_code
        
        # Convert employee_code to number if it's numeric
        employee_number = None
        if employee_code:
            try:
                employee_number = int(employee_code)
            except (ValueError, TypeError):
                # If not numeric, keep as string in code field
                pass
        
        # Build cards array from barcode
        cards = []
        if hasattr(self, 'barcode') and self.barcode:
            cards = [self.barcode]
        
        # Build employee data according to Sirius API format
        employee_data = {
            'firstName': firstName,
            'lastName': lastName,
            'printName': self.name or '',  # Full name for print
            'phone': phone or '',
            'password': password if password is not None else 0,  # Must be integer
            'number': employee_number if employee_number is not None else 0,  # Must be integer, 0 if not provided
            'isContractor': False,
            'isFrozen': False,
            'dutyFreeZone': False,
            'isValidateNumber': True,
            'officeWorker': False,
            'cards': cards,  # Array of card strings
            'udf': [],  # User defined fields
            # Access level location DTO (correct structure according to API)
            'accessLevelLocationDto': {
                'baskets': [
                    {
                        'name': 'Basket 1',
                        'positive': True,
                        'content': [
                            {
                                'accessLevel': job_id if job_id else 0,
                                'dateFrom': None,
                                'dateTo': None,
                                'locationCriteriaTypeId': 0,
                                'subTypeId': 0,
                                'valueId': 0
                            }
                        ]
                    }
                ]
            },
            # Seller location DTO (correct structure according to API)
            'sellerLocationDto': {
                'baskets': [
                    {
                        'name': 'Basket 1',
                        'positive': True,
                        'content': [
                            {
                                'dateFrom': None,
                                'dateTo': None,
                                'locationCriteriaTypeId': 0,
                                'subTypeId': 0,
                                'valueId': 0
                            }
                        ]
                    }
                ]
            }
        }
        
        # Add optional fields
        if web_user_id:
            employee_data['webUserId'] = web_user_id
        
        # Optional fields that can be None
        employee_data['remark'] = None
        employee_data['passport'] = None
        employee_data['additionalNumber'] = None
        employee_data['beginningDate'] = None
        employee_data['endDate'] = None
        employee_data['numberingId'] = None
        employee_data['managerId'] = None
        employee_data['franchiseeId'] = None
        
        return employee_data

    def export_to_service(self):
        """
        Export employee to external service
        """
        self.ensure_one()
        
        try:
            # Map employee data
            employee_data = self._map_employee_to_service_format()
            _logger.info(f"📤 Exporting employee {self.id} ({self.name}) to service")
            _logger.info(f"📤 Employee data to send: {employee_data}")
            import json
            _logger.info(f"📤 Employee data (JSON): {json.dumps(employee_data, indent=2, ensure_ascii=False)}")
            
            # Check if employee already exists in service
            if self.service_employee_id:
                # Update existing employee
                _logger.info(f"Updating employee {self.id} ({self.name}) in service with ID {self.service_employee_id}")
                # Set the id in the data for update
                employee_data['id'] = int(self.service_employee_id) if self.service_employee_id.isdigit() else None
                response = employee_service_api_call(
                    self.env,
                    method='PUT',
                    endpoint=f'/v1/employee/{self.service_employee_id}',  # Using /v1/employee endpoint
                    json_data=employee_data
                )
                _logger.info(f"Update response: {response}")
            else:
                # Create new employee
                _logger.info(f"Creating new employee {self.id} ({self.name}) in service")
                response = employee_service_api_call(
                    self.env,
                    method='POST',
                    endpoint='/v1/employee',  # Using /v1/employee endpoint
                    json_data=employee_data
                )
                _logger.info(f"Create response type: {type(response)}")
                _logger.info(f"Create response: {response}")
                
                # Store the service employee ID if returned
                # Service returns: {"data": {"id": 123, ...}, "status": "OK"}
                if response:
                    if isinstance(response, dict):
                        # Response is already the data object (extracted in api_call)
                        service_id = response.get('id')
                        if service_id:
                            self.service_employee_id = str(service_id)
                            _logger.info(f"✅ Stored service employee ID: {self.service_employee_id}")
                        else:
                            _logger.warning(f"⚠️ Response received but no ID found. Response keys: {list(response.keys()) if isinstance(response, dict) else 'N/A'}")
                    elif isinstance(response, bool) and response:
                        _logger.info("✅ Service returned True (success) but no ID")
                    else:
                        _logger.warning(f"⚠️ Unexpected response type: {type(response)}, value: {response}")
            
            # Update sync status
            self.write({
                'service_synced': True,
                'service_sync_date': fields.Datetime.now(),
            })
            
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'message': _('Employee successfully exported to service'),
                    'type': 'success',
                    'sticky': False,
                }
            }
            
        except UserError as e:
            _logger.error(f"UserError exporting employee {self.id} to service: {e}")
            raise e
        except Exception as e:
            _logger.error(f"Error exporting employee {self.id} to service: {e}", exc_info=True)
            raise UserError(_('Error exporting employee to service: %s') % str(e))

    def action_export_to_sirius(self):
        """
        Alias for export_to_service - for compatibility with existing buttons
        """
        return self.export_to_service()

    def sync_attendance_to_service(self, attendance_record):
        """
        Sync attendance record to service
        """
        try:
            attendance_data = {
                'employee_id': self.service_employee_id or self.id,
                'check_in': attendance_record.check_in.isoformat() if attendance_record.check_in else None,
                'check_out': attendance_record.check_out.isoformat() if attendance_record.check_out else None,
            }
            
            response = employee_service_api_call(
                self.env,
                method='POST',
                endpoint='/api/employee/attendance/details',
                json_data=attendance_data
            )
            
            return response
        except Exception as e:
            _logger.error(f"Error syncing attendance for employee {self.id}: {e}", exc_info=True)
            raise

