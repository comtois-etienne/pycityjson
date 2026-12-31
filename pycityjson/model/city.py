from copy import deepcopy
from decimal import Decimal
from typing import Any

from ._alias import OBJECT_TYPE_ALIAS_EXTENSION, OBJECT_TYPE_ALIAS_KEY, _is_object_type, _validate_alias, _validate_aliases
from .appearance import Materials, Texture
from .cityobject import CityObject, CityObjects
from .primitive import _bounding_box_from_vertices, _coordinate_in_bounding_box
from .template import GeometryTemplates
from .vertices import Vertex, Vertices

# Folder of the extension schemas published with this library.
EXTENSIONS_URL = 'https://raw.githubusercontent.com/comtois-etienne/pycityjson/main/extensions'


class City:
    def __init__(self, type: str = 'CityJSON', version: str = '2.0'):
        self.type: str = type
        self.version: str = version
        self.metadata: dict = {}
        self.extensions: dict = {}
        self.extra_root_properties: dict = {}
        self.scale: Vertex = [0.001, 0.001, 0.001]
        self.origin: Vertex = [0, 0, 0]

        precision = self.precision()
        self.vertices: Vertices = Vertices(precision=precision)  # Must be initialized after the scale
        self.geometry_templates: GeometryTemplates = GeometryTemplates([], Vertices(precision=precision))
        self.cityobjects: CityObjects = CityObjects()
        self.materials: Materials = Materials()
        self.textures: list[Texture] = []
        self.texture_vertices: list[list[float]] = []
        self.default_theme_texture: str | None = None
        self.default_theme_material: str | None = None

    def __getitem__(self, key: str | int):
        """
        Used to access the city model as if it was a CityJSON
        :param key: int are used to access the vertices, str are used to access the city attributes
        """
        if isinstance(key, int):
            return self.vertices[key]

        key_lower = str(key).lower()
        if key_lower == 'vertices':
            return self.vertices
        if key_lower == 'cityobjects' or key_lower == 'objects':
            return self.cityobjects
        if key_lower == 'geometrytemplate' or key_lower == 'geometry-template':
            return self.geometry_templates
        if key_lower == 'epsg':
            return self.epsg()
        if key_lower == 'version':
            return self.version
        if key_lower == 'metadata':
            return self.metadata
        if key_lower == 'type':
            return self.type
        if key_lower == 'transform':
            return self.scale, self.origin
        if key_lower == 'scale':
            return self.scale
        if key_lower == 'origin':
            return self.origin
        return self.cityobjects[key]

    def __setitem__(self, key: str, value: str | int | list):
        """
        add metadata to the city model
        :param key: the key of the metadata
        :param value: the value of the metadata
        """
        self.metadata[key] = value

    def set_uuid(self, uuid: str | None = None) -> None:
        """
        Set the UUID of every CityObject.

        :param uuid: UUID to use, or generated UUIDs when omitted.
        """
        self.cityobjects.set_uuid(uuid)

    def add_uuid_as_attribute(self) -> None:
        """
        Add UUID attributes to all CityObjects.
        """
        self.cityobjects.add_uuid_as_attribute()

    def remove_uuid_as_attribute(self) -> None:
        """
        Remove UUID attributes from all CityObjects.
        """
        self.cityobjects.remove_uuid_as_attribute()

    def set_attribute(self, name: str, value: Any = '', load_content: bool = False) -> None:
        """
        Set an attribute on all CityObjects.

        :param name: name of the attribute.
        :param value: value to assign, stored literally by default.
        :param load_content: bool, if True, `value` is a file path or an HTTP(S) URL and the name and data of the file are stored.
        """
        self.cityobjects.set_attribute(name, value, load_content)

    def set_lod(self, lod: str | int) -> None:
        """
        Set the LoD of every geometry in the city.

        :param lod: level of detail to assign.
        """
        self.cityobjects.set_lod(lod)

    def at_lod(self, lod: str | int) -> 'City':
        """
        Return a city copy containing only geometries at one LoD.

        :param lod: level of detail to keep.
        :return: filtered City copy.
        """
        city = deepcopy(self)
        city.cityobjects = self.cityobjects.at_lod(lod)
        return city

    def get_objects_by_attribute(self, name: str, value) -> list[CityObject]:
        """
        Return CityObjects whose attribute equals a value.

        :param name: name of the attribute.
        :param value: value to match.
        :return: matching CityObjects.
        """
        return self.cityobjects.get_objects_by_attribute(name, value)

    def get_by_attribute(self, name: str, value) -> list[CityObject]:
        """
        Return CityObjects whose attribute equals a value.

        :param name: name of the attribute.
        :param value: value to match.
        :return: matching CityObjects.
        """
        return self.get_objects_by_attribute(name, value)

    def declare_extension(self, name: str, url: str, version: str) -> None:
        """
        Declare a CityJSON extension used by the city.

        :param name: string, name of the extension.
        :param url: string, address of the schema of the extension.
        :param version: string, version of the extension.
        :return: None.
        """
        self.extensions[name] = {'url': url, 'version': version}

    def object_type_aliases(self) -> dict[str, str]:
        """
        Get the aliases of the object types. A file with invalid aliases raises an error.

        :return: dict[str, str], copy of the aliases by object type.
        """
        aliases = self.extra_root_properties.get(OBJECT_TYPE_ALIAS_KEY, {})
        _validate_aliases(aliases, {cityobject.type for cityobject in self.cityobjects})
        return dict(aliases)

    def set_object_type_alias(self, object_type: str, alias: str) -> None:
        """
        Name an object type. An alias cannot be the name of another object type, or the alias of another one.

        :param object_type: string, CityObject type, or `Project` for the city itself.
        :param alias: string, alias, or an empty string to remove it.
        :return: None.
        """
        aliases = self.object_type_aliases()
        if alias == '' and _is_object_type(object_type):
            aliases.pop(object_type, None)
        else:
            _validate_alias(aliases, object_type, alias, {cityobject.type for cityobject in self.cityobjects})
            aliases[object_type] = alias.strip()
        if aliases:
            self.extra_root_properties[OBJECT_TYPE_ALIAS_KEY] = aliases
            self.declare_extension(OBJECT_TYPE_ALIAS_EXTENSION, f'{EXTENSIONS_URL}/object-type-alias.ext.json', '1.0.0')
        else:
            self.extra_root_properties.pop(OBJECT_TYPE_ALIAS_KEY, None)
            self.extensions.pop(OBJECT_TYPE_ALIAS_EXTENSION, None)

    def get_object_type(self, name: str) -> str:
        """
        Find an object type by its name or its alias.

        :param name: string, CityObject type or alias.
        :return: string, CityObject type, or the given name when it is not an alias.
        """
        return next((kind for kind, alias in self.object_type_aliases().items() if alias == name), name)

    def get_by_type(self, name: str) -> list[CityObject]:
        """
        Return the CityObjects of a type.

        :param name: string, CityObject type or alias.
        :return: list[CityObject], matching objects.
        """
        return self.cityobjects.get_by_type(self.get_object_type(name))

    def precision(self) -> int:
        """
        returns the number of decimal places to save the vertices
        3 decimal places is the default value and gives a precision of 1 mm
        2 decimal places gives a precision of 1 cm
        """
        return max(
            max(0, -Decimal(str(scale)).as_tuple().exponent)
            for scale in self.scale
        )

    def set_origin(self, vertex=None):
        """
        Set the origin (base point) of the city model
        Will not change the coordinates of the vertices or move the city objects
        :param vertex: The coordinates of the origin
        """
        if vertex is None:
            vertex = self.vertices.get_min()
        self.origin = vertex

    def epsg(self) -> int | None:
        """
        return the EPSG code of the city model
        """
        if 'referenceSystem' not in self.metadata:
            return None
        epsg_path = self.metadata['referenceSystem']
        return int(epsg_path.split('/')[-1])

    def set_epsg(self, epsg=2950) -> None:
        """
        Set the projection standard of the city model
        :param epsg: The EPSG code of the projection standard
        """
        self.metadata['referenceSystem'] = f'https://www.opengis.net/def/crs/EPSG/0/{epsg}'

    def set_geographical_extent(self) -> list[float] | None:
        """
        Set minimum and maximum coordinates of the city model
        Will only use the vertices of the city objects that were loaded from a file
        Save and reopen the file to update the geographical extent with new city objects
        """
        if len(self.vertices) == 0:
            self.metadata.pop('geographicalExtent', None)
            return None

        min_x, min_y, min_z = self.vertices.get_min()
        max_x, max_y, max_z = self.vertices.get_max()
        self.metadata['geographicalExtent'] = [
            min_x,
            min_y,
            min_z,
            max_x,
            max_y,
            max_z,
        ]
        return self.metadata['geographicalExtent']

    def get_bounding_box(self) -> tuple[float, float, float, float] | None:
        """
        Return the Y and X limits of this city.

        :return: tuple containing y minimum, y maximum, x minimum, x maximum.
        """
        vertices = self.vertices.tolist()
        if not vertices:
            return None
        return _bounding_box_from_vertices(vertices)

    def is_coordinate_inside(
        self,
        coordinate: Vertex,
        bounding_box: bool = False,
    ) -> bool:
        """
        Return whether a coordinate is inside any city object.

        :param coordinate: x and y coordinate to test.
        :param bounding_box: use all city vertices for the bounding box.
        :return: True when the coordinate is inside.
        """
        if bounding_box:
            return _coordinate_in_bounding_box(coordinate, self.get_bounding_box())
        return any(
            city_object.is_coordinate_inside(coordinate)
            for city_object in self.cityobjects
        )
