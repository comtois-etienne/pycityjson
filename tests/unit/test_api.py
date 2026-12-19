import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from pycityjson.api import create_server

RAILWAY = Path(__file__).parent.parent / 'test_files' / 'railway.city.json'


class Client:
    def __init__(self, port):
        self.base = f'http://127.0.0.1:{port}'

    def call(self, method, path, body=None, raw=False):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, method=method)
        try:
            with urllib.request.urlopen(request) as response:
                content = response.read()
                return response.status, content.decode() if raw else (json.loads(content) if content else None)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())


@pytest.fixture
def client():
    server = create_server(port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield Client(server.server_address[1])
    server.shutdown()
    server.server_close()


@pytest.fixture
def city(client):
    status, summary = client.call('POST', '/cities', {'cityjson': json.loads(RAILWAY.read_text())})
    assert status == 201
    return summary


def test_load_and_list(client, city):
    assert city['objectCount'] > 0
    assert client.call('GET', '/cities')[1] == [city]
    assert client.call('GET', f'/cities/{city["id"]}')[1] == city


def test_load_rejects_invalid_documents(client):
    assert client.call('POST', '/cities', {'cityjson': {'type': 'Nope'}})[0] == 400
    assert client.call('POST', '/cities', {})[0] == 400


def test_unknown_city_and_route(client):
    assert client.call('GET', '/cities/missing')[0] == 404
    assert client.call('GET', '/other')[0] == 404


def test_list_objects_by_type_and_get_object(client, city):
    objects = client.call('GET', f'/cities/{city["id"]}/objects')[1]
    assert len(objects) == city['objectCount']
    first = objects[0]
    same_type = client.call('GET', f'/cities/{city["id"]}/objects?type={first["type"]}')[1]
    assert first in same_type and all(o['type'] == first['type'] for o in same_type)
    assert client.call('GET', f'/cities/{city["id"]}/objects/{first["id"]}')[1] == first


def test_modify_attributes(client, city):
    object_id = client.call('GET', f'/cities/{city["id"]}/objects')[1][0]['id']
    path = f'/cities/{city["id"]}/objects/{object_id}'
    status, updated = client.call('PATCH', path, {'attributes': {'color': 'red', 'floors': 3}})
    assert status == 200 and updated['attributes']['color'] == 'red'
    updated = client.call('PATCH', path, {'remove': ['color']})[1]
    assert 'color' not in updated['attributes'] and updated['attributes']['floors'] == 3
    assert client.call('PATCH', path, {'remove': ['uuid']})[0] == 400
    exported = client.call('GET', f'/cities/{city["id"]}/cityjson')[1]
    assert exported['CityObjects'][object_id]['attributes']['floors'] == 3


def test_transform_translates_object(client, city):
    objects = client.call('GET', f'/cities/{city["id"]}/objects')[1]
    target = next(o for o in objects if o['geographicalExtent'])
    path = f'/cities/{city["id"]}/objects/{target["id"]}'
    moved = client.call('POST', path + '/transform', {'translate': [0, 0, 12]})[1]
    assert moved['geographicalExtent'][2] == pytest.approx(target['geographicalExtent'][2] + 12, abs=1e-3)
    assert client.call('POST', path + '/transform', {'translate': [1, 2]})[0] == 400


def test_delete_object_and_city(client, city):
    objects = client.call('GET', f'/cities/{city["id"]}/objects')[1]
    path = f'/cities/{city["id"]}/objects/{objects[0]["id"]}'
    assert client.call('DELETE', path)[0] == 204
    assert client.call('GET', path)[0] == 404
    assert client.call('GET', f'/cities/{city["id"]}')[1]['objectCount'] == city['objectCount'] - 1
    assert client.call('DELETE', f'/cities/{city["id"]}')[0] == 204
    assert client.call('GET', f'/cities/{city["id"]}')[0] == 404


def test_export_obj_and_cors(client, city):
    status, text = client.call('GET', f'/cities/{city["id"]}/obj', raw=True)
    assert status == 200 and text.startswith(('#', 'o ', 'v ', 'g ', 'm', 'u'))
    request = urllib.request.Request(client.base + '/cities', method='OPTIONS')
    with urllib.request.urlopen(request) as response:
        assert response.headers['Access-Control-Allow-Origin'] == '*'
