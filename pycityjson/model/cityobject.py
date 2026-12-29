from copy import deepcopy
from typing import Any, get_args

import numpy as np

from pycityjson.guid import guid, is_guid

from ._attribute import _to_attribute_value
from ._distance import DistanceMode, _distance_to_edges, _get_edges
from .geometry import ORIGIN_LOD, CityGeometry, GeometryPrimitive
from .matrix import TransformationMatrix
from .primitive import MultiPoint, Point, _bounding_box_from_vertices, _coordinate_in_bounding_box
from .vertices import Vertex


class CityObject:
    def __init__(
        self,
        cityobjects: 'CityObjects',
        type: str,
        attributes: dict = None,
        geometries: list[CityGeometry] = None,
        children=None,
        parents=None,
        address: list[dict] | None = None,
        uuid: str | None = None,
    ):
        self.cityobjects: 'CityObjects' = cityobjects

        self.attributes = {} if attributes is None else attributes
        self.geometries: list[CityGeometry] = [] if geometries is None else geometries  # todo verify that it is a list of geometries

        self.children: list[CityObject] | list[str] = [] if children is None else children
        self.parents: list[CityObject] | list[str] = [] if parents is None else parents
        self.address: list[dict] | None = address

        self.__uuid: str = uuid or self.attributes.get('uuid', guid())
        self.type: str = type  # todo verify with types
        self.geo_extent: Vertex = None  # [minx, miny, minz, maxx, maxy, maxz]

    def __repr__(self) -> str:
        return f'CityObject({self.type}({self.__uuid}))'

    def __str__(self) -> str:
        return f'{self.__uuid}'

    def __iter__(self):
        return iter(self.geometries)

    def add_parent(self, parent: 'CityObject') -> None:
        """
        :param parent: one of the parents of the CityObject
        """
        if parent not in self.parents:
            self.parents.append(parent)
            parent.add_child(self)
        self.cityobjects.add_cityobject(parent)

    def add_child(self, child: 'CityObject'):
        """
        :param child: one of the children of the CityObject
        """
        if child not in self.children:
            self.children.append(child)
            child.add_parent(self)
        self.cityobjects.add_cityobject(child)

    def get_attribute(self, key: str):
        """
        CityObject attributes are stored in a dictionary.
        They can contain any information about the object.
        :param key: the key of the attribute
        :return: the value of the attribute or None if it does not exist
        """
        return self.attributes[str(key)] if str(key) in self.attributes else None

    def set_attribute(self, key: str, value: Any = '', load_content: bool = False) -> None:
        """
        The value of the attribute is stored in a dictionary.
        If the key already exists, the value is overwritten.
        The key 'uuid' is reserved for the uuid of the CityObject and can be changed.
        :param key: the key of the attribute
        :param value: the value of the attribute, stored literally by default
        :param load_content: bool, if True, `value` is a file path or an HTTP(S) URL and the name and data of the file are stored.
        """
        value = _to_attribute_value(value, load_content)
        self.attributes[str(key)] = value
        if key == 'uuid':
            self.__uuid = value
            self.attributes['uuid'] = value

    def set_uuid(self, uuid: str | None = None) -> None:
        """
        Set the UUID of this object.

        :param uuid: UUID to use, or a generated UUID when omitted.
        """
        self.__uuid = guid() if uuid is None else uuid
        if 'uuid' in self.attributes:
            self.attributes['uuid'] = self.__uuid

    def add_uuid_as_attribute(self) -> None:
        """
        Add the current UUID to this object's attributes.
        """
        self.attributes['uuid'] = self.__uuid

    def remove_uuid_as_attribute(self) -> None:
        """
        Remove the UUID from this object's attributes.
        """
        self.attributes.pop('uuid', None)

    def uuid(self) -> str:
        """
        :return: the uuid of the CityObject as a string.
        """
        return self.__uuid

    def round_attribute(self, attribute: str, decimals=0) -> None:
        """
        May throw an error if the attribute is not a number
        :param attribute: the key of the attribute
        :param decimals: the number of decimals to round the attribute to. If 0, the attribute is rounded and converted to an integer
        """
        if attribute in self.attributes:
            self.set_attribute(attribute, round(self.get_attribute(attribute), decimals))
        if decimals == 0:
            self.set_attribute(attribute, int(self.get_attribute(attribute)))

    def rename_attribute(self, old_key: str, new_key: str) -> None:
        """
        Changes the key of an attribute.
        If the old key does not exist, nothing happens.
        Does not change the value of the attribute.
        :param old_key: the current key of the attribute
        :param new_key: the new key of the attribute
        """
        if old_key in self.attributes:
            self.attributes[new_key] = self.attributes.pop(old_key)

    def duplicate_attribute(self, old_key: str, new_key: str) -> None:
        """
        Duplicates an attribute.
        If the old key does not exist, nothing happens.
        :param old_key: the current key of the attribute
        :param new_key: the new key of the new attribute
        """
        if old_key in self.attributes:
            self.attributes[new_key] = self.attributes[old_key]

    def add_geometry(self, geometry: CityGeometry) -> None:
        """
        Adds a geometry to the CityObject.
        It should have a different LOD than the existing geometries.
        :param geometry: the geometry to add
        """
        self.geometries.append(geometry)

    def get_geometry(self, *, lod: str = '1') -> CityGeometry | None:
        """
        :param lod: the level of detail of the geometry
        :return: the geometry with the specified LOD or None if it does not exist
        """
        for geometry in self.geometries:
            if geometry.lod == lod:
                return geometry
        return None

    def set_geometry_lod(self, index: int, lod: str | int) -> None:
        """Set the level of detail of a geometry by its index."""
        if index < 0 or index >= len(self.geometries):
            raise IndexError(f'Geometry index out of range: {index}')
        self.geometries[index].set_lod(lod)

    def set_lod(self, lod: str | int) -> None:
        """
        Set the LoD of every geometry in this object, except its origin.

        :param lod: level of detail to assign.
        """
        for geometry in self._get_shapes():
            geometry.set_lod(lod)

    def at_lod(self, lod: str | int) -> 'CityObject':
        """
        Return a copy containing only the origin and the geometries at the requested LoD.

        :param lod: level of detail to keep.
        :return: filtered CityObject copy.
        """
        geometries = [
            geometry.duplicate()
            for geometry in self.geometries
            if geometry.get_lod() in (str(lod), ORIGIN_LOD)
        ]
        return CityObject(
            self.cityobjects,
            self.type,
            attributes=deepcopy(self.attributes),
            geometries=geometries,
            children=self.children.copy(),
            parents=self.parents.copy(),
            address=deepcopy(self.address),
            uuid=self.uuid(),
        )

    def _get_shapes(self) -> list[CityGeometry]:
        """
        Get the geometries that describe the object, without its origin.

        :return: list[CityGeometry], geometries of the object.
        """
        return [geometry for geometry in self.geometries if geometry.get_lod() != ORIGIN_LOD]

    def get_origin(self) -> Vertex | None:
        """
        Get the anchor point of the object: the point of its geometry at LoD `origin`.

        :return: Vertex | None, absolute coordinates in meters, or None without this geometry.
        """
        origin = self.get_origin_geometry()
        return None if origin is None else origin.get_vertices(flatten=True)[0]

    def get_origin_geometry(self) -> CityGeometry | None:
        """
        Get the geometry that holds the anchor point of the object.

        :return: CityGeometry | None, geometry at LoD `origin`, or None.
        """
        return next((geometry for geometry in self.geometries if geometry.get_lod() == ORIGIN_LOD), None)

    def set_origin(self, vertex: Vertex, move_geometries: bool = True) -> None:
        """
        Move the anchor point of the object, or create it.

        :param vertex: Vertex, absolute coordinates in meters.
        :param move_geometries: bool, move the geometries with an existing anchor point, or leave them in place.
        """
        origin = self.get_origin_geometry()
        if origin is None:
            self.geometries.append(GeometryPrimitive(MultiPoint([Point(*vertex)]), ORIGIN_LOD))
            return
        vector = [new - old for new, old in zip(vertex, self.get_origin())]
        for geometry in self.geometries if move_geometries else [origin]:
            geometry.transform(TransformationMatrix().translate(vector), [0, 0, 0])
        _ = self.set_geographical_extent()

    def get_vertices(self, flatten=False) -> list:
        """
        Returns the vertices of all the geometries of the CityObject, without its origin.
        :param flatten: if True, the vertices are returned as a single list of vertices. If False, the vertices are returned as the boundaries of the geometries.
        """
        vertices = []
        for g in self._get_shapes():
            if flatten:
                vertices += g.get_vertices(flatten)
            else:
                vertices.append(g.get_vertices(flatten))
        return vertices

    def get_bounding_box(self) -> tuple[float, float, float, float] | None:
        """
        Return the Y and X limits of this object.

        :return: tuple containing y minimum, y maximum, x minimum, x maximum.
        """
        vertices = self.get_vertices(flatten=True)
        if not vertices:
            return None
        return _bounding_box_from_vertices(vertices)

    def is_coordinate_inside(
        self,
        coordinate: Vertex,
        bounding_box: bool = False,
    ) -> bool:
        """
        Return whether a coordinate is inside any object geometry.

        :param coordinate: x and y coordinate to test.
        :param bounding_box: use all object vertices for the bounding box.
        :return: True when the coordinate is inside.
        """
        if bounding_box:
            return _coordinate_in_bounding_box(coordinate, self.get_bounding_box())
        return any(
            geometry.is_coordinate_inside(coordinate)
            for geometry in self._get_shapes()
        )

    def _get_measured_geometries(self) -> list[CityGeometry]:
        """
        Get the geometries used to measure distances: those of the children when the object has none.

        :return: list[CityGeometry], geometries of the object or of its descendants.
        """
        measured: list[CityGeometry] = []
        seen: set[int] = set()
        pending: list[CityObject] = [self]
        while pending:
            cityobject = pending.pop(0)
            if id(cityobject) in seen:
                continue
            seen.add(id(cityobject))
            shapes = cityobject._get_shapes()
            measured += shapes
            if not shapes:
                pending += [child for child in cityobject.children if isinstance(child, CityObject)]
        return measured

    def get_center(self) -> Vertex | None:
        """
        Get the center of the base of the object: middle of the bounding box in X and Y, minimum in Z.

        :return: Vertex | None, center, or None without geometry.
        """
        vertices = [vertex for geometry in self._get_measured_geometries() for vertex in geometry.get_vertices(flatten=True)]
        if not vertices:
            return None
        lower, upper = np.min(vertices, axis=0), np.max(vertices, axis=0)
        return [*((lower + upper) / 2)[:2].tolist(), float(lower[2])]

    def distance_to(self, other: 'CityObject', mode: DistanceMode = 'center_to_edge', use_z: bool = False) -> float | None:
        """
        Measure the smallest distance to another object.
        An edge is a segment of a surface outline: a center inside a footprint still has a distance to its edges.

        :param other: CityObject, object to measure to.
        :param mode: string, `center_to_center`, `center_to_edge` (center of this object, closest edge of `other`) or `edge_to_center`.
        :param use_z: bool, measure in 3D if True, horizontally otherwise.
        :return: float | None, distance in the units of the city, or None when an object has no geometry.
        """
        if mode not in get_args(DistanceMode):
            raise ValueError(f'Unknown distance mode: {mode}')
        if mode == 'edge_to_center':
            return other.distance_to(self, 'center_to_edge', use_z)
        center = self.get_center()
        if mode == 'center_to_center':
            target = other.get_center()
            edges = np.array([] if target is None else [[target, target]])
        else:
            edges = _get_edges(other._get_measured_geometries())
        if center is None or len(edges) == 0:
            return None
        dimensions = 3 if use_z else 2
        return _distance_to_edges(np.array(center[:dimensions]), edges[..., :dimensions])

    def set_geographical_extent(self, overwrite=True) -> Vertex | None:
        """
        Sets the minimum and maximum coordinates of the CityObject.
        If the CityObject has no geometries, the extent is set to None.
        :param overwrite: if True, the extent is recalculated even if it already exists. If False, the extent is only calculated if it does not exist.
        """
        if overwrite is False and self.geo_extent is not None:
            return self.geo_extent
        if len(self._get_shapes()) == 0:
            return None

        vertices = np.array(self.get_vertices(flatten=True))
        o_min = np.min(vertices, axis=0)
        o_max = np.max(vertices, axis=0)
        self.geo_extent = [o_min[0], o_min[1], o_min[2], o_max[0], o_max[1], o_max[2]]
        return self.geo_extent

    def is_uuid_valid(self):
        """
        This is only to check if it is a unique identifier.
        This is not a CityJSON requirement. Just good practice.
        :return: True if the uuid is a valid IFC GUID or UUID, False otherwise.
        """
        return is_guid(self.__uuid)

    def correct_uuid(self):
        """
        Sets the uuid to a new GUID if it is not a valid GUID.
        This is not a CityJSON requirement. Just good practice.
        :return: the new uuid of the CityObject
        """
        if not is_guid(self.__uuid):
            self.set_attribute('uuid', guid())
        return self.__uuid

    def is_cityobjectgroup(self) -> bool:
        """
        :return: True if the CityObject type is a CityObjectGroup, False otherwise.
        """
        return self.type == 'CityObjectGroup'

    def to_cityobjectgroup(self, children_roles=None) -> 'CityObjectGroup':
        """
        Converts the CityObject to a CityObjectGroup.
        It has an additional attribute to store the roles of the children. It is not mandatory in CityJSON.
        :param children_roles: the roles of the children of the CityObjectGroup
        :return: the CityObjectGroup
        """
        return CityObjectGroup(
            self.cityobjects,
            self.attributes,
            self.geometries,
            self.children,
            self.parents,
            children_roles,
            self.address,
            self.uuid(),
        )

    def transform(self, matrix: TransformationMatrix, center: Vertex = None) -> None:
        """
        The center by default is the origin of the object, or the center of its geographical extent at ground level.
        The center of an instance geometry is used if it exists so the transformations are consistent.
        :param matrix: the transformation matrix to apply to all the geometries
        :param center: the center from which the transformation is applied
        """
        origin = self.get_origin()
        if center is None and origin is not None:
            self._transform_around_origin(matrix, origin)
            return
        if center is None:
            # default center if no center is given
            geo_extent = self.set_geographical_extent()
            center = [
                (geo_extent[0] + geo_extent[3]) / 2,
                (geo_extent[1] + geo_extent[4]) / 2,
                geo_extent[2],
            ]
            # find the center of an instance geometry for consistency
            for geometry in self.geometries:
                if geometry.is_geometry_instance():
                    center = geometry.get_origin()
                    break

        for geometry in self.geometries:
            geometry.transform(matrix, center)
        _ = self.set_geographical_extent()

    def _transform_around_origin(self, matrix: TransformationMatrix, origin: Vertex) -> None:
        """
        Transform all the geometries around the anchor point of the object.

        :param matrix: TransformationMatrix, transformation to apply.
        :param origin: Vertex, anchor point.
        """
        rotation = matrix.recenter()
        for geometry in self.geometries:
            position = geometry.get_origin() if geometry.is_geometry_instance() else origin
            geometry.transform(matrix, origin)
            # An instance turns around its own position, which must also turn around the anchor point.
            offset = [value - anchor for value, anchor in zip(position, origin)]
            if any(offset):
                shift = [new - old for new, old in zip(rotation.reproject_vertex(offset), offset)]
                geometry.matrix = geometry.matrix.translate(shift)
        _ = self.set_geographical_extent()

    def to_geometry_primitive(self) -> None:
        """
        Converts all the geometries of the CityObject to GeometryPrimitive so no GeometryInstance are used.
        """
        for i, geometry in enumerate(self.geometries):
            self.geometries[i] = geometry.to_geometry_primitive()


class CityObjectGroup(CityObject):
    """
    This class extends CityObject to represent a CityObjectGroup.
    It can also contain geometries and attributes.
    It has an additional attribute that can be used to store the roles of the children.
    """

    def __init__(
        self,
        cityobjects: 'CityObjects',
        attributes: dict = None,
        geometries: list[CityGeometry] = None,
        children: list[CityObject] = None,
        parent: list[CityObject] = None,
        children_roles: list[str] = None,
        address: list[dict] | None = None,
        uuid: str | None = None,
    ):
        """
        :param cityobjects: the parent class containing all the CityObjects
        :param attributes: the attributes of the CityObjectGroup
        :param geometries: the geometries of the CityObjectGroup
        :param children: the children of the CityObjectGroup
        """
        super().__init__(cityobjects, 'CityObjectGroup', attributes, geometries, children, parent, address, uuid)
        self.children_roles = [] if children_roles is None else children_roles

    def add_child(self, child: CityObject, role: str = None) -> None:
        """
        Adds a child to the CityObjectGroup with a role.
        :param child: the child to add
        :param role: the role of the child. Not mandatory in CityJSON.
        """
        len_before = len(self.children)
        super().add_child(child)
        if len(self.children) > len_before and role is not None:
            self.children_roles.append(role)


class CityObjects:
    def __init__(self, cityobjects: list[CityObject] = None):
        self.__cityobjects: list[CityObject] = [] if cityobjects is None else cityobjects

    def __len__(self) -> int:
        """
        returns the number of CityObject
        """
        return len(self.__cityobjects)

    def __repr__(self):
        return f'{self.__cityobjects}'

    def __getitem__(self, key: int | str) -> CityObject | None:
        """
        Returns a CityObject by index or by uuid
        :param key: the index or the uuid of the CityObject
        :return: the CityObject or None if it does not exist
        """
        if isinstance(key, int):
            if key < len(self.__cityobjects) and key >= 0:
                return self.__cityobjects[key]
            return None
        return self.get_by_uuid(key)

    def __iter__(self):
        """
        Iterates over the CityObjects
        """
        return iter(self.__cityobjects)

    def get_by_type(self, citytype: str) -> list[CityObject]:
        """
        :param citytype: the type of the CityObject
        :return: a list of CityObject of the specified type. Empty list if none are found.
        """
        city_objects = []
        for cityobject in self.__cityobjects:
            if cityobject.type == citytype:
                city_objects.append(cityobject)
        return city_objects

    def set_uuid(self, uuid: str | None = None) -> None:
        """
        Set the UUID of every CityObject.

        :param uuid: UUID to use, or generated UUIDs when omitted.
        """
        for city_object in self.__cityobjects:
            city_object.set_uuid(uuid)

    def add_uuid_as_attribute(self) -> None:
        """
        Add UUID attributes to all CityObjects.
        """
        for city_object in self.__cityobjects:
            city_object.add_uuid_as_attribute()

    def remove_uuid_as_attribute(self) -> None:
        """
        Remove UUID attributes from all CityObjects.
        """
        for city_object in self.__cityobjects:
            city_object.remove_uuid_as_attribute()

    def set_attribute(self, name: str, value: Any = '', load_content: bool = False) -> None:
        """
        Set an attribute on all CityObjects.

        :param name: name of the attribute.
        :param value: value to assign, stored literally by default.
        :param load_content: bool, if True, `value` is a file path or an HTTP(S) URL and the name and data of the file are stored.
        """
        value = _to_attribute_value(value, load_content)
        for city_object in self.__cityobjects:
            city_object.set_attribute(name, deepcopy(value) if load_content else value)

    def set_lod(self, lod: str | int) -> None:
        """
        Set the LoD of every geometry in all CityObjects.

        :param lod: level of detail to assign.
        """
        for city_object in self.__cityobjects:
            city_object.set_lod(lod)

    def at_lod(self, lod: str | int) -> 'CityObjects':
        """
        Return a collection containing objects filtered to one LoD.

        :param lod: level of detail to keep.
        :return: filtered CityObjects copy.
        """
        filtered = CityObjects()
        for city_object in self.__cityobjects:
            object_copy = city_object.at_lod(lod)
            object_copy.cityobjects = filtered
            filtered.add_cityobject(object_copy)
        return filtered

    def round_attribute(self, attribute: str, decimals=0):
        """
        Rounds an attribute of all the CityObjects if it exists.
        :param attribute: the key of the attribute
        :param decimals: the number of decimals to round the attribute to. If 0, the attribute is rounded and converted to an integer
        """
        for cityobject in self.__cityobjects:
            if attribute in cityobject.attributes:
                cityobject.round_attribute(attribute, decimals)

    def get_by_uuid(self, uuid: str) -> CityObject | None:
        """
        :param uuid: the uuid of the CityObject
        :return: the CityObject with the specified uuid or None if it does not exist
        """
        for city_object in self.__cityobjects:
            if city_object.uuid() == uuid:
                return city_object
        return None

    def get_closest(
        self,
        cityobject: CityObject,
        citytype: str,
        mode: DistanceMode = 'center_to_edge',
        use_z: bool = False,
    ) -> CityObject | None:
        """
        Find the closest object of a type. The given object is never returned.

        :param cityobject: CityObject, object to measure from.
        :param citytype: string, type of the object to find.
        :param mode: string, see `CityObject.distance_to`.
        :param use_z: bool, measure in 3D if True, horizontally otherwise.
        :return: CityObject | None, closest object, or None when no object of the type has a geometry.
        """
        candidates = [candidate for candidate in self.get_by_type(citytype) if candidate is not cityobject]
        distances = [(cityobject.distance_to(candidate, mode, use_z), candidate) for candidate in candidates]
        measured = [item for item in distances if item[0] is not None]
        return min(measured, key=lambda item: item[0])[1] if measured else None

    def add_cityobject(self, cityobject: CityObject) -> None:
        """
        Adds a CityObject to the collection if it does not already exist.
        :param cityobject: the CityObject to add
        """
        city_object = self.get_by_uuid(cityobject.uuid())
        if city_object is None:
            self.__cityobjects.append(cityobject)

    def remove_cityobject(self, uuid: str) -> None:
        """
        Removes a CityObject from the collection if it exists.
        :param cityobject: the CityObject to remove
        """
        city_object = self.get_by_uuid(uuid)
        if city_object is not None:
            self.__cityobjects.remove(city_object)

    def get_by_attribute(self, attribute: str, value) -> list[CityObject]:
        """
        :param attribute: the key of the attribute
        :param value: the value of the attribute
        :return: a list of CityObject with the attribute which has the specified value. Empty list if none are found.
        """
        city_objects = []
        for city_object in self.__cityobjects:
            if attribute in city_object.attributes and city_object.attributes[attribute] == value:
                city_objects.append(city_object)
        return city_objects

    def get_objects_by_attribute(self, name: str, value) -> list[CityObject]:
        """
        Return CityObjects whose attribute equals a value.

        :param name: name of the attribute.
        :param value: value to match.
        :return: matching CityObjects.
        """
        return self.get_by_attribute(name, value)

    def tolist(self) -> list[CityObject]:
        """
        :return: a list of all the CityObjects
        """
        return [cityobject for cityobject in self.__cityobjects]
