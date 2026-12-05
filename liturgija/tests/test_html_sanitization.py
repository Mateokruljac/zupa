from datetime import date

from django.test import SimpleTestCase

from liturgija.models import BulletinIssue
from liturgija.services.html_sanitization import (
    sanitize_listic_document_html,
    sanitize_listic_fragment_html,
    sanitize_listic_layout,
)
from liturgija.services.mass_records import bulletin_issue_as_legacy_record
from liturgija.services.zupni_listic import render_layout_to_html


class BulletinHtmlSanitizationTests(SimpleTestCase):
    def test_fragment_keeps_editor_formatting_and_removes_xss(self):
        dirty = (
            '<p style="color:red" onclick="alert(1)">Tekst '
            '<strong>važno</strong><script>alert(2)</script>'
            '<img src=x onerror="alert(3)">'
            '<a href="javascript:alert(4)">loše</a>'
            '<a href="https://example.com" target="_blank">dobro</a></p>'
        )

        clean = sanitize_listic_fragment_html(dirty)

        self.assertIn('<p>Tekst <strong>važno</strong>', clean)
        self.assertIn('href="https://example.com"', clean)
        self.assertIn('rel="noopener noreferrer"', clean)
        self.assertNotIn('script', clean)
        self.assertNotIn('alert(', clean)
        self.assertNotIn('<img', clean)
        self.assertNotIn('onclick', clean)
        self.assertNotIn('style=', clean)
        self.assertNotIn('javascript:', clean)
        self.assertNotIn('target=', clean)

    def test_document_keeps_generated_structure_but_not_unsafe_attributes(self):
        clean = sanitize_listic_document_html(
            '<section class="listic-print-block" onclick="bad()">'
            '<table class="listic-table"><tbody><tr><td>Red</td></tr></tbody></table>'
            '<iframe src="https://example.com"></iframe></section>'
        )

        self.assertIn('<section class="listic-print-block">', clean)
        self.assertIn('<table class="listic-table">', clean)
        self.assertIn('<td>Red</td>', clean)
        self.assertNotIn('onclick', clean)
        self.assertNotIn('iframe', clean)

    def test_layout_is_copied_and_every_block_body_is_sanitized(self):
        layout = {
            'blocks': [{
                'id': 'custom',
                'type': 'custom_text',
                'body': '<p onmouseover="bad()">Obavijest</p>',
            }],
        }

        clean = sanitize_listic_layout(layout)

        self.assertNotEqual(clean['blocks'][0]['body'], layout['blocks'][0]['body'])
        self.assertEqual(clean['blocks'][0]['body'], '<p>Obavijest</p>')

    def test_preview_sanitizes_user_block_before_safe_template_rendering(self):
        html = render_layout_to_html(
            {
                'blocks': [{
                    'id': 'custom',
                    'type': 'custom_text',
                    'title': 'Obavijest',
                    'body': '<p>Tekst<script>alert(1)</script><strong>OK</strong></p>',
                    'enabled': True,
                }],
            },
            data={},
            settings={},
            week_start='2026-11-30',
        )

        self.assertIn('<strong>OK</strong>', html)
        self.assertNotIn('script', html)
        self.assertNotIn('alert(', html)

    def test_legacy_stored_html_is_sanitized_when_sent_to_browser(self):
        issue = BulletinIssue(
            week_start=date(2026, 11, 30),
            week_end=date(2026, 12, 6),
            title='Listić',
            layout={'blocks': []},
            rendered_html='<div class="listic-print-doc"><script>bad()</script>Sigurno</div>',
        )

        record = bulletin_issue_as_legacy_record(issue)

        self.assertIn('Sigurno', record['renderedHtml'])
        self.assertNotIn('script', record['renderedHtml'])
        self.assertNotIn('bad()', record['renderedHtml'])
