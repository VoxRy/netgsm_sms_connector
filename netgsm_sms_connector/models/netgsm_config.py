# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

import logging
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Number of seconds to wait for a single HTTP attempt.
NETGSM_TIMEOUT = 10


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

    @api.model
    def _get_session(self):
        """ Returns a requests.Session that automatically retries on transient
        network failures (connection resets / ECONNRESET, read timeouts and
        5xx responses) with an exponential backoff.

        Netgsm's edge occasionally resets TLS connections under load, which
        surfaces as ``SSLError(... SysCallError(104, 'ECONNRESET'))``. A single
        request has no chance to recover; retrying almost always succeeds.
        """
        retry_kwargs = dict(
            total=3,                     # up to 3 retries (4 attempts total)
            connect=3,                   # retry on connection/handshake resets
            read=3,                      # retry on read timeouts
            backoff_factor=1,            # waits 0s, 2s, 4s between attempts
            status_forcelist=(429, 500, 502, 503, 504),
            raise_on_status=False,
        )
        # The kwarg that whitelists HTTP methods for retry was renamed in
        # urllib3 1.26 (method_whitelist -> allowed_methods). Support both so
        # POST requests are retried regardless of the installed urllib3.
        methods = frozenset(['GET', 'POST'])
        try:
            retry = Retry(allowed_methods=methods, **retry_kwargs)
        except TypeError:
            retry = Retry(method_whitelist=methods, **retry_kwargs)
        session = requests.Session()
        adapter = HTTPAdapter(max_retries=retry)
        session.mount('https://', adapter)
        return session

    @api.model
    def _normalize_number(self, number):
        """ Normalizes a phone number to Netgsm international format: country
        code prefixed, without a leading '+' or '00'.

        Bare local numbers (no country code) are assumed Turkish and prefixed
        with '90'. Numbers that already carry a country code are preserved as-is,
        so international destinations work too. The function is idempotent.

        Examples:
            '+49 151 23456789' -> '4915123456789'
            '0049 151 234'     -> '49151234'
            '90 5xx xxx xx xx'  -> '905xxxxxxxxx'
            '05xx xxx xx xx'    -> '905xxxxxxxxx'
            '5xx xxx xx xx'     -> '905xxxxxxxxx'
        """
        if not number:
            return number

        raw = str(number).strip()
        has_plus = raw.startswith('+')
        digits = "".join(filter(str.isdigit, raw))
        if not digits:
            return digits

        # Explicit international notation: '+' or '00' prefix carries the country code.
        if has_plus:
            return digits
        if digits.startswith('00'):
            return digits[2:]

        # Already country-coded for Turkey (90xxxxxxxxxx).
        if digits.startswith('90') and len(digits) >= 12:
            return digits

        # Turkish local forms.
        if digits.startswith('0'):
            return '90' + digits[1:]
        if len(digits) == 10:
            return '90' + digits

        # Anything else is assumed to already include its country code.
        return digits

    def send_otp(self, number, message):
        """
        Sends OTP SMS via Netgsm REST API v2.
        :param number: GSM number (5xxXXXxxxx)
        :param message: Message content (code: XXXX)
        """
        self.ensure_one()
        url = "https://api.netgsm.com.tr/sms/rest/v2/otp"

        # Normalize to international format (country code, no '+'/'00').
        clean_number = self._normalize_number(number)

        payload = {
            "msgheader": self.msgheader,
            "msg": message,
            "no": clean_number,
            "appname": self.appname
        }

        try:
            response = self._get_session().post(
                url,
                json=payload,
                auth=(self.usercode, self.password),
                timeout=NETGSM_TIMEOUT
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
            response = self._get_session().get(
                url,
                auth=(self.usercode, self.password),
                timeout=NETGSM_TIMEOUT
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

        # Normalize to international format (country code, no '+'/'00').
        clean_number = self._normalize_number(number)

        payload = {
            "msgheader": self.msgheader,
            "messages": [{"msg": message, "no": clean_number}],
            "encoding": "TR",
            "iysfilter": "0" # Informational
        }

        try:
            response = self._get_session().post(
                url,
                json=payload,
                auth=(self.usercode, self.password),
                timeout=NETGSM_TIMEOUT
            )
            data = response.json()
            if data.get('code') == '00' or (data.get('jobid') and not data.get('code')):
                return data.get('jobid')

            _logger.error("Netgsm SMS Error: %s - %s", data.get('code'), data.get('description'))
            raise UserError(_("Netgsm SMS Error: %s") % data.get('description'))
        except Exception as e:
            _logger.exception("Netgsm SMS Connection Error")
            raise UserError(_("Netgsm SMS Connection Error: %s") % str(e))
