import base64
from pathlib import Path

import pytest

from pycityjson import io
from pycityjson.model import City, CityObject

IMAGE = Path(__file__).parent.parent / 'test_files' / 'capsule' / 'capsule0.jpg'


@pytest.fixture
def city() -> City:
    """
    Create a city with one building.

    :return: City, city containing `building`.
    """
    city = City()
    city.cityobjects.add_cityobject(CityObject(city.cityobjects, 'Building', uuid='building'))
    return city


@pytest.mark.parametrize('image', ['https://example.com/a.jpg', 'HTTP://example.com/image?id=1', 'data:image/png;base64,AAAA'])
def test_image_url_is_kept(city: City, image: str) -> None:
    city.cityobjects['building'].set_image_attribute('photo', image)

    assert city.cityobjects['building'].get_attribute('photo') == image


@pytest.mark.parametrize('image', [IMAGE, str(IMAGE)])
def test_image_file_is_saved_as_base64(city: City, tmp_path: Path, image: str | Path) -> None:
    city.cityobjects['building'].set_image_attribute('photo', image)
    io.write_as_cityjson(city, tmp_path / 'image.city.json')

    value = io.read_cityjson(tmp_path / 'image.city.json').cityobjects['building'].get_attribute('photo')
    header, content = value.split(',')
    assert header == 'data:image/jpeg;base64'
    assert base64.b64decode(content, validate=True) == IMAGE.read_bytes()


def test_invalid_image_is_rejected(city: City, tmp_path: Path) -> None:
    text = tmp_path / 'notes.txt'
    text.write_text('text')
    building = city.cityobjects['building']

    with pytest.raises(ValueError, match='Not a supported image file'):
        building.set_image_attribute('photo', text)
    with pytest.raises(FileNotFoundError):
        building.set_image_attribute('photo', tmp_path / 'missing.png')
    assert building.get_attribute('photo') is None
