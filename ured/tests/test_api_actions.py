"""Regresijski testovi API mutacija župnog ureda."""
from unittest import TestCase
from unittest.mock import Mock, patch

from ured.api_actions import (
    PUBLIC_SUBMISSION_IMPORTERS,
    _first_communion_name,
    _import_wedding,
    import_public_submission,
)


class PublicSubmissionImportTests(TestCase):
    def test_unknown_type_is_rejected_without_changing_submission(self):
        data = {
            'publicSubmissions': [{'id': 'submission1', 'status': 'nova'}],
        }

        result = import_public_submission(data, {
            'submission': {
                'id': 'submission1',
                'type': 'unknown',
                'data': {},
            },
        })

        self.assertEqual(result, {'ok': False, 'error': 'unknown_type'})
        self.assertEqual(data['publicSubmissions'][0]['status'], 'nova')

    def test_alias_is_dispatched_and_submission_is_marked_imported(self):
        data = {
            'publicSubmissions': [{'id': 'submission1', 'status': 'nova'}],
        }
        importer = Mock()

        with patch.dict(
            PUBLIC_SUBMISSION_IMPORTERS,
            {'krstenje': importer},
        ):
            result = import_public_submission(data, {
                'year': 2026,
                'submission': {
                    'id': 'submission1',
                    'type': 'prijava-krsenje',
                    'data': {'ime': 'Ana'},
                },
            })

        self.assertEqual(result, {'ok': True})
        importer.assert_called_once_with(data, {'ime': 'Ana'}, 2026)
        self.assertEqual(data['publicSubmissions'][0]['status'], 'preuzeto')

    def test_first_communion_legacy_full_name_is_split_consistently(self):
        self.assertEqual(
            _first_communion_name({'ime_djeteta': 'Ana Marija Horvat'}),
            ('Ana Marija', 'Horvat'),
        )
        self.assertEqual(
            _first_communion_name({'ime': 'Ana', 'prezime': 'Horvat'}),
            ('Ana', 'Horvat'),
        )

    @patch('ured.api_actions.upsert_sacrament')
    def test_wedding_import_keeps_existing_payload_contract(self, upsert):
        _import_wedding({}, {
            'zarucnik_ime': 'Marko',
            'zarucnik_prezime': 'Horvat',
            'zarucnica_ime': 'Ana',
            'zarucnica_civilno_prezime': 'Marić',
            'dogovoreni_datum': '2026-06-01',
            'zupa_vjencanja': 'Župa A',
            'podnositelj': 'Marko Horvat',
            'telefon': '091 000 0000',
        }, 2026)

        payload = upsert.call_args.args[1]
        self.assertEqual(payload['array_key'], 'weddings')
        self.assertEqual(payload['fields']['couple'], 'Marko Horvat i Ana Marić')
        self.assertEqual(payload['fields']['contact'], 'Marko Horvat 091 000 0000')
        self.assertFalse(payload['fields']['documentsOk'])
