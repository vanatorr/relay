"""Keep the v0 tests off the live Relay: its log file, its port and the owner's config.json.

relay.py reads these when it is imported, so they are set before any test module imports it.
"""
import os
import tempfile

os.environ.setdefault("RELAY_LOG", os.path.join(tempfile.gettempdir(), "relay-tests.log"))
os.environ.setdefault("RELAY_PORT", "47899")
os.environ.setdefault("RELAY_CONFIG", os.path.join(os.path.dirname(__file__), "fixtures", "relay_test_config.json"))
os.environ.setdefault("RELAY_QUIET_FLAG", os.path.join(tempfile.gettempdir(), "relay-tests-no-such-quiet-flag"))
