"""Persistent blocking preference for the independent management app."""
import json
import os
from pathlib import Path
import tempfile

from app_info import data_directory


PRODUCTS = {
    'alyac': '알약',
    'alzip': '알집',
    'alsee': '알씨',
    'alcapture': '알캡처',
    'alpdf': '알PDF',
    'alsong': '알송',
}


def _read_json(path):
    if path.is_symlink():
        raise ValueError('symbolic link refused')
    with path.open('rb') as stream:
        raw = stream.read(4097)
    if len(raw) > 4096:
        raise ValueError('state too large')
    return json.loads(raw.decode('utf8'))


def _write_json(path, value):
    if path.is_symlink():
        raise ValueError('symbolic link refused')
    payload = json.dumps(value).encode('utf8')
    if len(payload) > 4096:
        raise ValueError('state too large')
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.blocker-state-', suffix='.tmp', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(payload)
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)  # Only our unpublished temporary file.


class StateStore:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else (
            data_directory() / 'blocker-state.json')

        # Keep the legacy master file writable by the tray and older builds.
        self.products_path = self.path.with_name(self.path.stem + '-products.json')

    def read(self):
        enabled, error = self.read_master()
        products = {}
        try:
            saved = self.read_products()
            products = {key: saved.get(key, True) for key in PRODUCTS}
        except (OSError, ValueError) as exc:
            error = error or '제품별 차단 설정 읽기 실패: ' + str(exc)
        return dict(enabled=enabled, error=error, products=products)

    def read_master(self):
        try:
            value = _read_json(self.path)
            if (not isinstance(value, dict) or set(value) != {'version', 'enabled'}
                    or type(value['version']) is not int or value['version'] != 1
                    or type(value['enabled']) is not bool):
                raise ValueError('invalid state schema')
            return value['enabled'], None
        except FileNotFoundError:
            return True, None  # Existing first-install behavior.
        except (OSError, ValueError) as exc:
            return False, '차단 설정 읽기 실패: ' + str(exc)

    def read_products(self):
        try:
            products = _read_json(self.products_path)
        except FileNotFoundError:
            return {}
        if not isinstance(products, dict) or any(type(value) is not bool for value in products.values()):
            raise ValueError('invalid product state schema')
        return products

    def write(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('boolean required')
        _write_json(self.path, dict(version=1, enabled=enabled))

    def write_product(self, product, enabled):
        if product not in PRODUCTS or type(enabled) is not bool:
            raise ValueError('invalid product setting')
        products = self.read_products()
        products[product] = enabled
        _write_json(self.products_path, products)


class Client:
    def __init__(self, store=None, running=None):
        self.store = store if store is not None else StateStore()
        self.running = running

    def snapshot(self):
        state = self.store.read()
        return dict(desired=state['enabled'], applied=None, phase='configured',
                    running=self.running() if self.running is not None else False,
                    error=state['error'], products=state.get('products', {}))

    def set_enabled(self, enabled):
        self.store.write(enabled)
        return self.snapshot()


    def set_product(self, product, enabled):
        self.store.write_product(product, enabled)
        return self.snapshot()


def describe(value):
    if value['error']:
        return value['error'] + ' · 자동 닫기 중지'
    desired = '활성' if value['desired'] else '해제'
    return f'팝업 처리 {desired} 설정 저장 상태'
