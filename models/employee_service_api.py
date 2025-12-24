# -*- coding: utf-8 -*-

import requests
import logging
from odoo.exceptions import UserError
from odoo import _

_logger = logging.getLogger(__name__)


def _get_service_config(env):
    """
    Get employee service API configuration from system parameters
    """
    config = env['ir.config_parameter'].sudo()
    
    base_url = config.get_param('employee.srv.api.base_url', 'https://webui-srv.bnayax.com')
    franchisee_id = config.get_param('employee.srv.api.franchisee_id', '0')
    location_id = config.get_param('employee.srv.api.location_id', '0')
    language = config.get_param('employee.srv.api.language', 'en-us')
    api_email = config.get_param('employee.srv.api.email', 'youssef@aione.biz')
    api_password = config.get_param('employee.srv.api.password', 'Ai1@2025')
    
    if not base_url:
        raise UserError(_("Employee Service API base URL is not configured. Please set 'employee.srv.api.base_url' in System Parameters."))
    
    return {
        'base_url': base_url.rstrip('/'),  # Remove trailing slash
        'franchisee_id': int(franchisee_id) if franchisee_id.isdigit() else 0,
        'location_id': int(location_id) if location_id.isdigit() else 0,
        'language': language or 'en-us',
        'api_email': api_email,
        'api_password': api_password,
    }


def employee_service_api_call(env, method, endpoint, json_data=None, params=None, headers=None):
    """
    Make API call to employee service
    
    Args:
        env: Odoo environment
        method: HTTP method (GET, POST, PUT, DELETE)
        endpoint: API endpoint (e.g., '/api/employee')
        json_data: JSON data for request body
        params: Query parameters
        headers: Additional headers (optional)
    
    Returns:
        Response data as dict or list
    """
    try:
        # Get configuration
        config = _get_service_config(env)
        
        # Build URL
        url = f"{config['base_url']}{endpoint}"
        
        # Default headers
        default_headers = {
            'Content-Type': 'application/json',
            'Accept': 'application/json',  # Try standard JSON first, can be changed to 'application/vnd.employee-upitec.v1.0+json' if needed
        }
        
        # Add required headers from config
        if 'FranchiseeId' not in (headers or {}):
            default_headers['FranchiseeId'] = str(config.get('franchisee_id', 0))
        if 'Language' not in (headers or {}):
            default_headers['Language'] = config.get('language', 'en-us')
        
        # Merge with custom headers if provided
        if headers:
            default_headers.update(headers)
        
        # Add locationId to params if not provided
        if params is None:
            params = {}
        if 'locationId' not in params and config.get('location_id'):
            params['locationId'] = config.get('location_id')
        
        # Add authentication (Basic Auth)
        auth = None
        if config.get('api_email') and config.get('api_password'):
            from requests.auth import HTTPBasicAuth
            auth = HTTPBasicAuth(config['api_email'], config['api_password'])
        
        # Log request details
        _logger.info(f"🌐 Making API call: {method.upper()} {url}")
        _logger.info(f"📋 Headers: {default_headers}")
        _logger.info(f"📋 Params: {params}")
        _logger.info(f"🔐 Auth: {'Yes' if auth else 'No'}")
        if json_data:
            import json
            _logger.info(f"📤 Request data: {json.dumps(json_data, indent=2, ensure_ascii=False)}")
        
        # Make request
        response = requests.request(
            method=method.upper(),
            url=url,
            headers=default_headers,
            json=json_data,
            params=params,
            auth=auth,
            timeout=30,
            allow_redirects=False  # Don't follow redirects automatically
        )
        
        # Log response
        _logger.info(f"Response status: {response.status_code}")
        _logger.info(f"Response headers: {dict(response.headers)}")
        
        # Log full response for debugging
        try:
            response_text = response.text
            _logger.info(f"Response body (text): {response_text[:500]}")  # First 500 chars
            if response_text:
                try:
                    response_json = response.json()
                    _logger.info(f"Response body (JSON): {response_json}")
                except:
                    pass
        except:
            pass
        
        # Handle errors
        if response.status_code >= 400:
            error_msg = f"API Error {response.status_code}"
            try:
                error_data = response.json()
                error_msg = error_data.get('message', error_data.get('error', error_msg))
            except:
                error_msg = response.text or error_msg
            
            _logger.error(f"❌ API Error {response.status_code}: {error_msg}")
            _logger.error(f"❌ Request URL: {url}")
            _logger.error(f"❌ Request Method: {method.upper()}")
            _logger.error(f"❌ Response Headers: {dict(response.headers)}")
            
            # Special handling for 405 Method Not Allowed
            if response.status_code == 405:
                _logger.error("❌ 405 Method Not Allowed - Check if endpoint and method are correct")
                raise UserError(_("Method Not Allowed (405). Please check:\n1. API endpoint is correct\n2. HTTP method is correct\n3. Service is accessible\n\nURL: %s\nMethod: %s") % (url, method.upper()))
            
            raise UserError(_("Employee Service API Error (%s): %s") % (response.status_code, error_msg))
        
        # Parse response
        if response.status_code == 204 or not response.content:
            return True
        
        try:
            response_data = response.json()
            # Service returns data in format: {"data": {...}, "status": "OK", "errors": []}
            # Extract data if present, otherwise return full response
            if isinstance(response_data, dict) and 'data' in response_data:
                return response_data['data']  # Return the data object
            return response_data
        except ValueError:
            # Response is not JSON
            return response.text
            
    except requests.exceptions.Timeout:
        _logger.error("Request timeout")
        raise UserError(_("Request to Employee Service timed out. Please try again."))
    except requests.exceptions.ConnectionError:
        _logger.error("Connection error")
        raise UserError(_("Could not connect to Employee Service. Please check the URL and network connection."))
    except UserError:
        raise
    except Exception as e:
        _logger.error(f"Unexpected error in API call: {e}", exc_info=True)
        raise UserError(_("Unexpected error communicating with Employee Service: %s") % str(e))

