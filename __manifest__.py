# -*- coding: utf-8 -*-
{
    'name': 'Employee Service Integration',
    'version': '18.0.1.0.1',
    'category': 'Human Resources',
    'summary': 'Integration with Employee Service API',
    'description': """
Employee Service Integration
============================

This module integrates Odoo employees with the external Employee Service API.

Features:
---------
* Export employees to external service
* Sync employee data with service
* Button in employee form to export to service
* API mapping from Odoo to service format

Configuration:
--------------
Set the following system parameters:
* employee.srv.api.base_url - Base URL for the service (default: https://webui-srv.bnayax.com)

Mapping:
--------
* firstName/lastName → Split from employee name
* phone → mobile_phone or work_phone
* password → pin (for Kiosk)
* code/number → barcode or pin
* accessLevel/roleId → job_id
* webUserId → user_id
* magneticCard → barcode
* isActive → active
    """,
    'author': 'Odoo',
    'website': 'https://www.odoo.com',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'hr',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/res_config_settings_views.xml',
        'views/hr_employee_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}

