import uuid as uuidlib

from pycityjson.io import CityParser, CitySerializer, WavefrontSerializer
from pycityjson.model import City, CityObject, TransformationMatrix


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


class CityService:
    """In-memory store of loaded cities and the operations available on them. Transport independent."""

    def __init__(self):
        self.__cities: dict[str, City] = {}

    def load(self, cityjson: dict, add_uuid: bool = False) -> str:
        if not isinstance(cityjson, dict) or cityjson.get('type') != 'CityJSON':
            raise ApiError(400, "Body must contain a CityJSON document under 'cityjson'")
        try:
            city = CityParser(cityjson).parse(add_uuid=add_uuid)
        except Exception as e:
            raise ApiError(422, f'Invalid CityJSON: {e}') from e
        city_id = uuidlib.uuid4().hex
        self.__cities[city_id] = city
        return city_id

    def list_cities(self) -> list[dict]:
        return [self.summary(city_id) for city_id in self.__cities]

    def get_city(self, city_id: str) -> City:
        city = self.__cities.get(city_id)
        if city is None:
            raise ApiError(404, f'City not found: {city_id}')
        return city

    def delete(self, city_id: str) -> None:
        self.get_city(city_id)
        del self.__cities[city_id]

    def summary(self, city_id: str) -> dict:
        city = self.get_city(city_id)
        return {
            'id': city_id,
            'version': city.version,
            'epsg': city.epsg(),
            'objectCount': len(city.cityobjects),
            'metadata': city.metadata,
        }

    def export_cityjson(self, city_id: str, purge_vertices: bool = True) -> dict:
        return CitySerializer(self.get_city(city_id)).serialize(purge_vertices)

    def export_wavefront(self, city_id: str, as_one_geometry: bool = False, swap_yz: bool = False) -> str:
        lines = WavefrontSerializer(self.get_city(city_id)).serialize(as_one_geometry=as_one_geometry, swap_yz=swap_yz)
        return '\n'.join(lines) + '\n'

    def get_object(self, city_id: str, object_id: str) -> CityObject:
        cityobject = self.get_city(city_id).cityobjects.get_by_uuid(object_id)
        if cityobject is None:
            raise ApiError(404, f'CityObject not found: {object_id}')
        return cityobject

    @staticmethod
    def describe_object(cityobject: CityObject) -> dict:
        extent = cityobject.set_geographical_extent(overwrite=False)
        return {
            'id': cityobject.uuid(),
            'type': cityobject.type,
            'attributes': cityobject.attributes,
            'parents': [str(parent) for parent in cityobject.parents],
            'children': [str(child) for child in cityobject.children],
            'geometryCount': len(cityobject.geometries),
            'geographicalExtent': list(extent) if extent is not None else None,
        }

    def list_objects(self, city_id: str, type: str | None = None, attribute: str | None = None, value: str | None = None) -> list[dict]:
        objects = self.get_city(city_id).cityobjects.tolist()
        if type is not None:
            objects = [o for o in objects if o.type == type]
        if attribute is not None:
            objects = [o for o in objects if str(o.get_attribute(attribute)) == value]
        return [self.describe_object(o) for o in objects]

    def set_attributes(self, city_id: str, object_id: str, attributes: dict, remove: list | None = None) -> dict:
        if not isinstance(attributes, dict) or not isinstance(remove or [], list):
            raise ApiError(400, "'attributes' must be an object and 'remove' a list")
        cityobject = self.get_object(city_id, object_id)
        for key, value in attributes.items():
            cityobject.set_attribute(key, value)
        for key in remove or []:
            if key == 'uuid':
                raise ApiError(400, "The 'uuid' attribute cannot be removed")
            cityobject.attributes.pop(str(key), None)
        return self.describe_object(cityobject)

    def transform_object(self, city_id: str, object_id: str, translate=None, scale=None, rotate=None) -> dict:
        cityobject = self.get_object(city_id, object_id)
        matrix = TransformationMatrix()
        try:
            if scale is not None:
                matrix = matrix.scale(_vector(scale))
            if rotate is not None:
                if not isinstance(rotate, dict) or not set(rotate) <= {'x', 'y', 'z'}:
                    raise ValueError("'rotate' must be an object with x, y, z angles in degrees")
                for axis in 'xyz':
                    if axis in rotate:
                        matrix = getattr(matrix, f'rotate_{axis}')(float(rotate[axis]))
            if translate is not None:
                matrix = matrix.translate(_vector(translate))
        except (TypeError, ValueError) as e:
            raise ApiError(400, str(e)) from e
        cityobject.transform(matrix)
        return self.describe_object(cityobject)

    def delete_object(self, city_id: str, object_id: str) -> None:
        cityobject = self.get_object(city_id, object_id)
        for parent in list(cityobject.parents):
            parent.children.remove(cityobject)
        for child in list(cityobject.children):
            child.parents.remove(cityobject)
        self.get_city(city_id).cityobjects.remove_cityobject(object_id)


def _vector(value) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError('Vectors must be lists of 3 numbers')
    return [float(v) for v in value]
