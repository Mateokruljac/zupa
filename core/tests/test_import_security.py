from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from core.admin_import_formats import _safe_xml_root


class XmlImportSecurityTests(SimpleTestCase):
    def test_dtd_and_entities_are_rejected(self):
        payload = b'<!DOCTYPE root [<!ENTITY x "secret">]><root><row>&x;</row></root>'

        with self.assertRaises(ValidationError):
            _safe_xml_root(payload)

    def test_excessive_xml_depth_is_rejected(self):
        payload = ('<n>' * 65 + 'value' + '</n>' * 65).encode()

        with self.assertRaises(ValidationError):
            _safe_xml_root(payload)
