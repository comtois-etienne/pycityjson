import base64
from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from pycityjson import io
from pycityjson.model import City, CityObject

IMAGE = Path(__file__).parent.parent / 'test_files' / 'capsule' / 'capsule0.jpg'


class _QuietHandler(SimpleHTTPRequestHandler):
    """File server without console output."""

    def log_message(self, format: str, *args: object) -> None:
        """
        Ignore the request logs.

        :param format: string, not used.
        :param args: object, not used.
        """


@pytest.fixture
def city() -> City:
    """
    Create a city with two buildings.

    :return: City, city containing `first` and `second`.
    """
    city = City()
    for uuid in ('first', 'second'):
        city.cityobjects.add_cityobject(CityObject(city.cityobjects, 'Building', uuid=uuid))
    return city


@pytest.fixture
def image_url(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """
    Serve the image folder locally.

    :param monkeypatch: MonkeyPatch, used to bypass any proxy.
    :return: Iterator[str], URL of the image.
    """
    monkeypatch.setenv('no_proxy', '127.0.0.1')
    server = ThreadingHTTPServer(('127.0.0.1', 0), partial(_QuietHandler, directory=str(IMAGE.parent)))
    Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}/{IMAGE.name}?size=1'
    server.shutdown()
    server.server_close()


def _decode(value: dict[str, str]) -> bytes:
    """
    Decode the data of a loaded image.

    :param value: dict[str, str], attribute value.
    :return: bytes, content of the image.
    """
    header, content = value['data'].split(',')
    assert header == 'data:image/jpeg;base64'
    return base64.b64decode(content, validate=True)


@pytest.mark.parametrize('value', [str(IMAGE), 'missing.png', 'https://example.com/a.jpg', 'text', 12, None])
def test_value_is_literal_by_default(city: City, value: object) -> None:
    city.cityobjects['first'].set_attribute('photo', value)

    assert city.cityobjects['first'].get_attribute('photo') == value


def test_path_object_is_stored_as_string(city: City) -> None:
    city.set_attribute('photo', IMAGE)

    assert city.cityobjects['first'].get_attribute('photo') == str(IMAGE)


@pytest.mark.parametrize('path', [IMAGE, str(IMAGE)])
def test_file_name_and_data_are_saved(city: City, tmp_path: Path, path: str | Path) -> None:
    city.cityobjects['first'].set_attribute('photo', path, load_content=True)
    io.write_as_cityjson(city, tmp_path / 'image.city.json')

    value = io.read_cityjson(tmp_path / 'image.city.json').cityobjects['first'].get_attribute('photo')
    assert value['name'] == 'capsule0.jpg'
    assert _decode(value) == IMAGE.read_bytes()


def test_url_name_and_data_are_saved(city: City, image_url: str) -> None:
    city.cityobjects['first'].set_attribute('photo', image_url, load_content=True)

    value = city.cityobjects['first'].get_attribute('photo')
    assert value['name'] == 'capsule0.jpg'
    assert _decode(value) == IMAGE.read_bytes()


def test_content_is_loaded_for_every_object(city: City) -> None:
    city.set_attribute('photo', IMAGE, load_content=True)
    first, second = (item.get_attribute('photo') for item in city.cityobjects)

    assert first == second
    assert first is not second


def test_unknown_file_type_is_binary(city: City, tmp_path: Path) -> None:
    path = tmp_path / 'scan.unknowntype'
    path.write_bytes(b'\x00\x01')
    city.cityobjects['first'].set_attribute('scan', path, load_content=True)

    expected = {'name': 'scan.unknowntype', 'data': 'data:application/octet-stream;base64,AAE='}
    assert city.cityobjects['first'].get_attribute('scan') == expected


def test_invalid_content_is_rejected(city: City, tmp_path: Path) -> None:
    building = city.cityobjects['first']

    with pytest.raises(FileNotFoundError):
        building.set_attribute('photo', tmp_path / 'missing.png', load_content=True)
    with pytest.raises(TypeError, match='file path or URL is required'):
        building.set_attribute('photo', 12, load_content=True)
    assert building.get_attribute('photo') is None
