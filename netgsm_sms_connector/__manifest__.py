# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

{
    "name": "Netgsm SMS Connector",
    "version": "15.0.1.0.0",
    "category": "Tools",
    "summary": "Technical connector for Netgsm SMS & OTP API",
    "author": "Kais Akram",
    "website": "https://kaisakram.com",
    "license": "LGPL-3",
    "depends": ["base", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "views/netgsm_config_views.xml",
    ],
    "installable": True,
    "application": True,
}
