# -*- coding: utf-8 -*-
from odoo import models, fields


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    sirius_gateway_url = fields.Char(
        string="Sirius Gateway URL",
        config_parameter="employee_srv_integration.sirius_gateway_url",
        default="https://webui-srv.bnayax.com",
    )
    sirius_login = fields.Char(
        string="Gateway Login",
        config_parameter="employee_srv_integration.sirius_login",
    )
    sirius_password = fields.Char(
        string="Gateway Password",
        config_parameter="employee_srv_integration.sirius_password",
    )
    sirius_customer_number = fields.Char(
        string="Customer Number (FranchiseeId)",
        config_parameter="employee_srv_integration.sirius_customer_number",
        help="Sent as FranchiseeId header (string). Example: 7471",
    )
    sirius_language = fields.Selection(
        [("en", "English"), ("he", "Hebrew")],
        string="Language",
        config_parameter="employee_srv_integration.sirius_language",
        default="en",
    )
    sirius_token_validity_seconds = fields.Integer(
        string="Token Validity Seconds",
        config_parameter="employee_srv_integration.sirius_token_validity_seconds",
        default=0,
        help="Optional. If required by gateway, sent as TOKEN_VALIDITY_SECONDS header.",
    )
    sirius_numbering_id = fields.Integer(
        string="Employee Numbering Series ID",
        config_parameter="employee_srv_integration.sirius_numbering_id",
        default=1,
        help="Numbering series ID for auto-generating employee numbers. Leave empty or set to 0 to omit numberingId.",
    )
