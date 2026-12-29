from functools import reduce
from operator import getitem
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from ifccityjson.cityjson2ifc import Cityjson2ifc
from ifccityjson.cityjson2ifc.geometry import GeometryIO

from pycityjson.model import ORIGIN_LOD

if TYPE_CHECKING:
    import ifcopenshell
    from cjio.models import Geometry


_IFC_LABEL_LENGTH = 255


def _flatten_attributes(attributes: dict[str, Any], prefix: str = '') -> dict[str, Any]:
    """
    Flatten nested attributes: an IFC property cannot contain a dictionary.

    :param attributes: dict[str, Any], CityJSON attributes.
    :param prefix: string, prefix of the keys.
    :return: dict[str, Any], values by dotted key, such as `photo.name`.
    """
    flat: dict[str, Any] = {}
    for key, value in attributes.items():
        if isinstance(value, dict):
            flat.update(_flatten_attributes(value, f'{prefix}{key}.'))
        else:
            flat[f'{prefix}{key}'] = value
    return flat


class _ScaledGeometryIO(GeometryIO):
    """GeometryIO that also scales MultiPoint geometries and supports the semantic surfaces of solids."""

    def create_IFC_cartesian_point_list3D(
        self,
        IFC_model: 'ifcopenshell.file',
        geometry: 'Geometry',
    ) -> 'ifcopenshell.entity_instance':
        """
        Create the IFC point list of a MultiPoint geometry.

        :param IFC_model: ifcopenshell.file, model receiving the point list.
        :param geometry: Geometry, MultiPoint with untransformed coordinates.
        :return: ifcopenshell.entity_instance, IfcCartesianPointList3D with scaled coordinates.
        """
        scale = self.scale or (1.0, 1.0, 1.0)
        points = [[float(value) * factor for value, factor in zip(point, scale)] for point in geometry.boundaries]
        return IFC_model.create_entity('IfcCartesianPointList3D', points)

    def create_IFC_surface(
        self,
        IFC_model: 'ifcopenshell.file',
        geometry: 'Geometry',
        surface_id: int | None = None,
    ) -> 'ifcopenshell.entity_instance | None':
        """
        Create the IFC surface of a geometry, or of one of its semantic surfaces at any depth (Solid, MultiSolid).

        :param IFC_model: ifcopenshell.file, model receiving the surface.
        :param geometry: Geometry, geometry containing the surface.
        :param surface_id: int | None, semantic surface to export, or None for the whole geometry.
        :return: ifcopenshell.entity_instance | None, IfcShellBasedSurfaceModel, None without faces.
        """
        if surface_id is not None:
            face_indexes = geometry.surfaces[surface_id]['surface_idx']
            if face_indexes is None:
                return None
            geometry = SimpleNamespace(boundaries=[reduce(getitem, index, geometry.boundaries) for index in face_indexes])
        return super().create_IFC_surface(IFC_model, geometry)


class _CityConverter(Cityjson2ifc):
    """Cityjson2ifc that keeps the CityJSON translation when there is no reference system."""

    def __init__(self) -> None:
        """
        Initialize the converter with the scaled geometry writer.
        """
        super().__init__()
        self.geometry = _ScaledGeometryIO()

    def create_IFC_classes(self) -> None:
        """
        Create the IFC products and place them when no IfcMapConversion holds the translation.
        """
        self._remove_origins()
        self._set_missing_lods()
        self._rename_generic_objects()
        super().create_IFC_classes()
        if not self.IFC_model.by_type('IfcMapConversion'):
            self._place_products()

    def create_property_set(self, CJ_attributes: dict[str, Any], IFC_entity: 'ifcopenshell.entity_instance') -> None:
        """
        Create the property set of the attributes, with IfcText for strings too long for an IfcLabel.

        :param CJ_attributes: dict[str, Any], CityJSON attributes.
        :param IFC_entity: ifcopenshell.entity_instance, product receiving the properties.
        """
        attributes = _flatten_attributes(CJ_attributes)
        for key, value in attributes.items():
            if isinstance(value, str) and len(value) > _IFC_LABEL_LENGTH:
                attributes[key] = self.IFC_model.create_entity('IfcText', value)
        super().create_property_set(attributes, IFC_entity)

    def _remove_origins(self) -> None:
        """
        Remove the anchor points of the objects, which are not shapes.
        """
        for cityobject in self.city_model.get_cityobjects().values():
            cityobject.geometry = [geometry for geometry in cityobject.geometry if geometry.lod != ORIGIN_LOD]

    def _set_missing_lods(self) -> None:
        """
        Set the LoD to '0' on geometries without one: IfcCityJSON requires a value.
        """
        for cityobject in self.city_model.get_cityobjects().values():
            for geometry in cityobject.geometry:
                if geometry.lod is None:
                    geometry.lod = '0'

    def _rename_generic_objects(self) -> None:
        """
        Rename GenericCityObject to the only spelling that IfcCityJSON converts, '+GenericCityObject'.
        """
        for cityobject in self.city_model.get_cityobjects().values():
            if cityobject.type == 'GenericCityObject':
                cityobject.type = '+GenericCityObject'

    def _create_placement(
        self,
        coordinates: tuple[float, float, float],
        relative_to: 'ifcopenshell.entity_instance | None' = None,
    ) -> 'ifcopenshell.entity_instance':
        """
        Create an unrotated local placement.

        :param coordinates: tuple[float, float, float], origin of the placement in metres.
        :param relative_to: ifcopenshell.entity_instance | None, parent placement.
        :return: ifcopenshell.entity_instance, the created IfcLocalPlacement.
        """
        point = self.IFC_model.create_entity('IfcCartesianPoint', coordinates)
        axis = self.IFC_model.create_entity('IfcAxis2Placement3D', Location=point)
        return self.IFC_model.create_entity('IfcLocalPlacement', PlacementRelTo=relative_to, RelativePlacement=axis)

    def _place_products(self) -> None:
        """
        Put the CityJSON translation on the IfcSite and place every other product relative to it.
        """
        translation = self.properties['local_translation']
        origin = tuple(float(translation[key]) for key in ('Eastings', 'Northings', 'OrthogonalHeight'))
        self.IFC_site.ObjectPlacement = self._create_placement(origin)
        for product in self.IFC_model.by_type('IfcProduct'):
            if product.ObjectPlacement is None:
                product.ObjectPlacement = self._create_placement((0.0, 0.0, 0.0), self.IFC_site.ObjectPlacement)
