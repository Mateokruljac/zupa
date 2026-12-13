"""Čitanje datoteka za generički uvoz modela iz tehničkog admina."""
from __future__ import annotations

import csv
import io
import json
import xml.etree.ElementTree as ET

from django.core.exceptions import ValidationError
from import_export.formats import base_formats
from tablib import Dataset


SUPPORTED_FILE_TYPES = frozenset({'CSV', 'XLS', 'XLSX', 'JSON', 'XML'})
MAX_IMPORT_ROWS = 50_000
MAX_IMPORT_COLUMNS = 500
MAX_XML_DEPTH = 64
MAX_XML_ELEMENTS = 100_000


def _safe_xml_root(content):
    probe = content[:4096]
    if isinstance(probe, str):
        forbidden_markup = '<!doctype' in probe.lower() or '<!entity' in probe.lower()
    else:
        lowered = bytes(probe).lower()
        forbidden_markup = b'<!doctype' in lowered or b'<!entity' in lowered
    if forbidden_markup:
        raise ValidationError('XML DTD i entiteti nisu dopušteni.')
    try:
        root = ET.fromstring(content)
    except (ET.ParseError, ValueError) as exc:
        raise ValidationError('XML datoteka nije ispravna.') from exc

    element_count = 0
    stack = [(root, 1)]
    while stack:
        element, depth = stack.pop()
        element_count += 1
        if element_count > MAX_XML_ELEMENTS:
            raise ValidationError('XML datoteka sadrži previše elemenata.')
        if depth > MAX_XML_DEPTH:
            raise ValidationError('XML datoteka je preduboko ugniježđena.')
        stack.extend((child, depth + 1) for child in list(element))
    return root


def detect_import_file_type(filename: str) -> str:
    extension = filename.replace('\\', '/').rsplit('/', 1)[-1].rpartition('.')[2].lower()
    try:
        return {
            'csv': 'CSV',
            'xls': 'XLS',
            'xlsx': 'XLSX',
            'json': 'JSON',
            'xml': 'XML',
        }[extension]
    except KeyError as exc:
        raise ValidationError(
            'Nepodržana ekstenzija. Podržani su CSV, XLS, XLSX, JSON i XML.'
        ) from exc


def _dataset_from_rows(rows, header_row: int) -> Dataset:
    iterator = iter(rows)
    header = None
    for row_index, row in enumerate(iterator):
        if row_index == header_row:
            header = list(row)
            break
    if header is None:
        raise ValidationError('Zaglavlje nije pronađeno u datoteci.')
    if len(header) > MAX_IMPORT_COLUMNS:
        raise ValidationError('Datoteka ima previše stupaca.')
    headers = [str(value) if value is not None else '' for value in header]
    if not any(headers):
        raise ValidationError('Redak zaglavlja ne sadrži nazive stupaca.')
    if len(headers) != len(set(headers)):
        raise ValidationError('Nazivi stupaca u datoteci moraju biti jedinstveni.')
    dataset = Dataset(headers=headers)
    for row_count, row in enumerate(iterator, start=1):
        if row_count > MAX_IMPORT_ROWS:
            raise ValidationError('Datoteka ima previše redaka.')
        if len(row) > MAX_IMPORT_COLUMNS:
            raise ValidationError('Datoteka ima previše stupaca.')
        dataset.append(list(row))
    return dataset


def _json_value_at_path(data, path: str):
    value = data
    if path and path != '$':
        for key in path.removeprefix('$.').split('.'):
            if not isinstance(value, dict) or key not in value:
                raise ValidationError(f"JSON root '{path}' nije pronađen.")
            value = value[key]
    return value


def _json_root_options(data) -> list[str]:
    list_roots = []
    object_roots = []

    def visit(value, path):
        if isinstance(value, list):
            if value and all(isinstance(item, dict) for item in value):
                list_roots.append(path or '$')
            return
        if not isinstance(value, dict):
            return
        if value and all(not isinstance(child, (dict, list)) for child in value.values()):
            object_roots.append(path or '$')
        for key, child in value.items():
            visit(child, f'{path}.{key}' if path else f'$.{key}')

    visit(data, '$')
    return list_roots or object_roots


def _json_dataset(data, root_path: str) -> Dataset:
    records = _json_value_at_path(data, root_path)
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list) or not records or not all(
        isinstance(record, dict) for record in records
    ):
        raise ValidationError(
            f"JSON root '{root_path}' mora sadržavati objekt ili listu objekata."
        )
    if len(records) > MAX_IMPORT_ROWS:
        raise ValidationError('Datoteka ima previše redaka.')
    headers = list(dict.fromkeys(key for record in records for key in record))
    if len(headers) > MAX_IMPORT_COLUMNS:
        raise ValidationError('Datoteka ima previše stupaca.')
    dataset = Dataset(headers=headers)
    for record in records:
        dataset.append([record.get(header) for header in headers])
    return dataset


def _xml_tag(element) -> str:
    return element.tag.rsplit('}', 1)[-1]


def _xml_elements_with_paths(root):
    def visit(element, path):
        yield path, element
        counts = {}
        for child in list(element):
            tag = _xml_tag(child)
            counts[tag] = counts.get(tag, 0) + 1
            yield from visit(child, f'{path}/{tag}[{counts[tag]}]')

    return visit(root, f'/{_xml_tag(root)}[1]')


def _xml_root_options(xml_root) -> list[str]:
    elements = list(_xml_elements_with_paths(xml_root))
    roots = []
    for path, element in elements:
        for record in list(element):
            if any(not list(child) for child in list(record)):
                roots.append(path)
                break
    if not roots and list(xml_root):
        roots.append(elements[0][0])
    return roots


def _xml_element_at_path(xml_root, path: str):
    for element_path, element in _xml_elements_with_paths(xml_root):
        if element_path == path:
            return element
    raise ValidationError(f"XML root '{path}' nije pronađen.")


def _xml_dataset(xml_root, root_path: str) -> Dataset:
    root = _xml_element_at_path(xml_root, root_path)
    records = list(root)
    if not records or all(not list(record) for record in records):
        records = [root]
    if len(records) > MAX_IMPORT_ROWS:
        raise ValidationError('Datoteka ima previše redaka.')
    rows = [
        {_xml_tag(child): child.text for child in record if not list(child)}
        for record in records
    ]
    headers = list(dict.fromkeys(key for row in rows for key in row))
    if not headers:
        raise ValidationError('U XML rootu nisu pronađeni stupci.')
    if len(headers) > MAX_IMPORT_COLUMNS:
        raise ValidationError('Datoteka ima previše stupaca.')
    dataset = Dataset(headers=headers)
    for row in rows:
        dataset.append([row.get(header) for header in headers])
    return dataset


class ConfigurableCSVFormat(base_formats.CSV):
    file_encoding = 'cp1250'
    column_separator = ';'
    header_row = 0

    def __init__(self, encoding=None):
        super().__init__(encoding=self.file_encoding)

    def is_binary(self):
        return True

    def get_read_mode(self):
        return 'rb'

    def create_dataset(self, in_stream, **kwargs):
        try:
            if isinstance(in_stream, bytes):
                in_stream = in_stream.decode(self.file_encoding)
            rows = csv.reader(io.StringIO(in_stream), delimiter=self.column_separator)
            return _dataset_from_rows(rows, self.header_row)
        except (UnicodeDecodeError, csv.Error) as exc:
            raise ValidationError('CSV datoteka nije ispravna.') from exc


class ConfigurableXLSFormat(base_formats.Format):
    """XLS reader independent of Tablib's optional XLS export backend."""

    title = 'xls'
    CONTENT_TYPE = 'application/vnd.ms-excel'
    header_row = 0

    def __init__(self, encoding=None):
        self.encoding = encoding

    def get_extension(self):
        return 'xls'

    def get_title(self):
        return self.title

    def is_binary(self):
        return True

    def get_read_mode(self):
        return 'rb'

    def can_import(self):
        return True

    def create_dataset(self, in_stream, **kwargs):
        import xlrd

        workbook = xlrd.open_workbook(file_contents=in_stream)
        sheet = workbook.sheet_by_index(0)
        if sheet.nrows > MAX_IMPORT_ROWS + self.header_row + 1:
            raise ValidationError('Datoteka ima previše redaka.')
        if sheet.ncols > MAX_IMPORT_COLUMNS:
            raise ValidationError('Datoteka ima previše stupaca.')
        rows = [sheet.row_values(index) for index in range(sheet.nrows)]
        return _dataset_from_rows(rows, self.header_row)


class ConfigurableXLSXFormat(base_formats.XLSX):
    header_row = 0

    def create_dataset(self, in_stream, **kwargs):
        from openpyxl import load_workbook

        workbook = load_workbook(io.BytesIO(in_stream), read_only=True, data_only=True)
        try:
            return _dataset_from_rows(
                workbook.worksheets[0].iter_rows(values_only=True),
                self.header_row,
            )
        finally:
            workbook.close()


class ConfigurableJSONFormat(base_formats.JSON):
    file_encoding = 'utf-8-sig'
    root_path = '$'

    def is_binary(self):
        return True

    def get_read_mode(self):
        return 'rb'

    def create_dataset(self, in_stream, **kwargs):
        if isinstance(in_stream, bytes):
            in_stream = in_stream.decode(self.file_encoding)
        try:
            data = json.loads(in_stream)
        except json.JSONDecodeError as exc:
            raise ValidationError('JSON datoteka nije ispravna.') from exc
        return _json_dataset(data, self.root_path)


class ConfigurableXMLFormat(base_formats.Format):
    title = 'xml'
    CONTENT_TYPE = 'application/xml'
    root_path = None

    def __init__(self, encoding=None):
        self.encoding = encoding

    def get_extension(self):
        return 'xml'

    def get_title(self):
        return self.title

    def is_binary(self):
        return True

    def can_import(self):
        return True

    def create_dataset(self, in_stream, **kwargs):
        root = _safe_xml_root(in_stream)
        root_path = self.root_path
        if root_path is None:
            roots = _xml_root_options(root)
            if not roots:
                raise ValidationError('U XML datoteci nije pronađen root s retcima.')
            root_path = roots[0]
        return _xml_dataset(root, root_path)


def configured_import_format(file_type: str, settings: dict):
    settings = settings or {}
    format_type = str(file_type).upper()
    classes = {
        'CSV': type('ConfiguredCSV', (ConfigurableCSVFormat,), {
            'file_encoding': settings.get('encoding', 'cp1250'),
            'column_separator': settings.get('column_separator', ';'),
            'header_row': int(settings.get('header', 0)),
        }),
        'XLS': type('ConfiguredXLS', (ConfigurableXLSFormat,), {
            'header_row': int(settings.get('header', 0)),
        }),
        'XLSX': type('ConfiguredXLSX', (ConfigurableXLSXFormat,), {
            'header_row': int(settings.get('header', 0)),
        }),
        'JSON': type('ConfiguredJSON', (ConfigurableJSONFormat,), {
            'file_encoding': settings.get('encoding', 'utf-8-sig'),
            'root_path': settings.get('root', '$'),
        }),
        'XML': type('ConfiguredXML', (ConfigurableXMLFormat,), {
            'root_path': settings.get('root'),
        }),
    }
    try:
        return classes[format_type]
    except KeyError as exc:
        raise ValidationError(f'Nepodržan tip datoteke: {format_type}.') from exc


def import_file_root_options(file_type: str, content: bytes, encoding='utf-8-sig') -> list[str]:
    try:
        if str(file_type).upper() == 'JSON':
            return _json_root_options(json.loads(content.decode(encoding)))
        if str(file_type).upper() == 'XML':
            return _xml_root_options(_safe_xml_root(content))
    except (UnicodeDecodeError, json.JSONDecodeError, ET.ParseError) as exc:
        raise ValidationError(f'{str(file_type).upper()} datoteka nije ispravna.') from exc
    return []
