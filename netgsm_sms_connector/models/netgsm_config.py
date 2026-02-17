# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class NetgsmConfig(models.Model):
    """ Centralizes Netgsm API credentials and sending logic. """
    _name = 'netgsm.config'
    _description = 'Netgsm Configuration'
    _rec_name = 'msgheader'

    # Fields declaration
    usercode = fields.Char(
        string='User Code (Abone No)',
        required=True,
        help="Netgsm abone numarasi (850xxxxxxx, 312XXXXXXX etc.)")

    password = fields.Char(
        string='API Password',
        required=True,
        help="Alt kullanici sifresi")

    msgheader = fields.Char(
        string='Message Header',
        required=True,
        help="Mesaj basligi (Sistemde tanimli olan)")

    appname = fields.Char(
        string='App Name',
        default='Odoo_Netgsm_Connector')

    active = fields.Boolean(default=True)

    @api.model
    def _get_active_config(self):
        """ Returns the currently active Netgsm configuration. """
        config = self.search([('active', '=', True)], limit=1)
        if config:
            return config
            
        raise UserError(_("Active Netgsm configuration not found! Please go to Technical > Netgsm SMS > Netgsm Settings and create an active configuration."))

    def send_otp(self, number, message):
        """
        Sends OTP SMS via Netgsm REST API v2.
        :param number: GSM number (5xxXXXxxxx)
        :param message: Message content (code: XXXX)
        """
        self.ensure_one()
        url = "https://api.netgsm.com.tr/sms/rest/v2/otp"
        
        # Normalize number to 10 digits
        clean_number = "".join(filter(str.isdigit, number))
        if len(clean_number) > 10:
            clean_number = clean_number[-10:]
        
        payload = {
            "msgheader": self.msgheader,
            "msg": message,
            "no": clean_number,
            "appname": self.appname
        }

        try:
            response = requests.post(
                url,
                json=payload,
                auth=(self.usercode, self.password),
                timeout=10
            )
            data = response.json()
            
            if data.get('code') == '00':
                return data.get('jobid')

            _logger.error("Netgsm OTP Error: %s - %s", data.get('code'), data.get('description'))
            raise UserError(_("Netgsm Error: %s") % data.get('description', 'Unknown error'))
        
        except Exception as e:
            _logger.exception("Netgsm Connection Error")
            raise UserError(_("Could not connect to Netgsm API: %s") % str(e))

    def action_test_connection(self):
        """ Tests the connection to Netgsm API by querying the allowed msgheaders. """
        self.ensure_one()
        # Use REST v2 msgheader endpoint for testing credentials
        url = "https://api.netgsm.com.tr/sms/rest/v2/msgheader"
        
        try:
            # REST v2 uses Basic Auth. No payload needed for msgheader GET request.
            response = requests.get(
                url,
                auth=(self.usercode, self.password),
                timeout=10
            )
            
            # If status 200, authentication is likely successful
            if response.status_code == 200:
                data = response.json()
                code = str(data.get('code'))
                
                if code == '00':
                    return {
                        'type': 'ir.actions.client',
                        'tag': 'display_notification',
                        'params': {
                            'title': _('Success'),
                            'message': _('Successfully connected to Netgsm API! Found headers: %s') % ", ".join(data.get('msgheaders', [])),
                            'sticky': False,
                        }
                    }
                elif code == '30':
                    raise UserError(_("Invalid credentials (Error 30). Please check your User Code and Password."))
                else:
                    _logger.error("Netgsm Test Connection API Error: %s - %s", code, data.get('error'))
                    raise UserError(_("API Error %s: %s") % (code, data.get('error', 'Unknown error')))
            else:
                _logger.error("Netgsm Test Connection HTTP Error: Status %s - %s", response.status_code, response.text)
                raise UserError(_("Connection failed with status %s. Please verify your credentials and API access.") % response.status_code)

        except Exception as e:
            if isinstance(e, UserError):
                raise e
            _logger.exception("Netgsm Test Connection Exception")
            raise UserError(_("Could not connect to Netgsm API: %s") % str(e))

    def send_sms(self, number, message):
        """ Sends standard SMS via Netgsm REST API v2. """
        self.ensure_one()
        url = "https://api.netgsm.com.tr/sms/rest/v2/send"
        
        payload = {
            "msgheader": self.msgheader,
            "messages": [{"msg": message, "no": number}],
            "encoding": "TR",
            "iysfilter": "0" # Informational
        }

        try:
            response = requests.post(
                url,
                json=payload,
                auth=(self.usercode, self.password),
                timeout=10
            )
            data = response.json()
            if data.get('code') == '00' or (data.get('jobid') and not data.get('code')):
                return data.get('jobid')

            _logger.error("Netgsm SMS Error: %s - %s", data.get('code'), data.get('description'))
            raise UserError(_("Netgsm SMS Error: %s") % data.get('description'))
        except Exception as e:
            _logger.exception("Netgsm SMS Connection Error")
            raise UserError(_("Netgsm SMS Connection Error: %s") % str(e))
