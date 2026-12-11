"""Constants for the voiptooling integration."""

from datetime import timedelta

DOMAIN = "voiptooling"

CONF_TOKEN = "token"

SCAN_INTERVAL = timedelta(seconds=60)

# Fired once per new call record (voip.ms adds a call to the CDR only after it ends).
EVENT_CALL = f"{DOMAIN}_call"

# Phone adapter calling-feature toggles exposed as switches, in the server's order.
SETTING_ANONYMOUS_CALL = "AnonymousCallEnable"
SETTING_ANONYMOUS_CALL_BLOCK = "AnonymousCallBlockEnable"
SETTING_DO_NOT_DISTURB = "DoNotDisturbEnable"

# Actions (services).
SERVICE_ADD_CONTACT = "add_contact"
ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_NAME = "name"
ATTR_NUMBER = "number"
ATTR_NOTE = "note"
ATTR_ALLOWED = "allowed"
