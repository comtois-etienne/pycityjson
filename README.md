# PyCityJSON
Python CityJSON io, editor and modeling library

Loading a file :  
```py
import pycityjson.io as cjio
import pycityjson.model as cj

city = cjio.read_cityjson('railway.city.json')
```

Selecting an object :  
```py
# SolitaryVegetationObject with GeometryInstance
uuid = 'GMLID_SO0286258_965_2893'
cityobject = city[uuid]
```

Applying a transformation on an object :  
```py
matrix = cj.TransformationMatrix().translate((0, 0, 12))
cityobject.transform(matrix)
```

Setting an attribute, literally or with the content of a file (path or URL) :  
```py
cityobject.set_attribute('photo', 'images/tree.jpg')                     # 'images/tree.jpg'
cityobject.set_attribute('photo', 'images/tree.jpg', load_content=True)  # {'name': 'tree.jpg', 'data': 'data:image/jpeg;base64,...'}
```

Measuring the distance between objects and finding the closest one (horizontal, or in 3D with `use_z=True`) :  
```py
tree.distance_to(building, 'center_to_center')
tree.distance_to(building, 'center_to_edge')  # default: center of the tree, closest edge of the building
tree.distance_to(building, 'edge_to_center')  # closest edge of the tree, center of the building
city.cityobjects.get_closest(tree, 'Building')
```

Saving the modified CityJSON file :  
```py
cjio.write_as_cityjson(city, 'railway_modified.city.json', pretty=False, purge_vertices=True)
```

Saving the modified CityJSON to wavefront :  
```py
cjio.write_as_wavefront(city, 'railway_modified.obj', as_one_geometry=False, swap_yz=True)
```

Exporting CityJSON to IFC uses the [IfcCityJSON](https://docs.ifcopenshell.org/ifccityjson.html) Python API and requires it to be installed in the same Python environment:
```sh
pip install ifccityjson
```
```py
cjio.write_as_ifc(city, 'railway.ifc', name='identificatie', project_name='Railway')  # project_name is 'CityJSON' by default
```

Naming the object types and selecting objects by type or alias :  
```py
city.set_object_type_alias('BuildingRoom', 'Room')
city.get_by_type('Room')                          # same as city.get_by_type('BuildingRoom')
city.get_object_type('Room')                      # 'BuildingRoom'
city.object_type_aliases()                        # {'BuildingRoom': 'Room'}
city.set_object_type_alias('BuildingRoom', '')    # removes the alias
```
An alias cannot be the name of another object type, and two types cannot share an alias, whatever the case. Aliases are saved in the root member `+ObjectTypeAlias` of the [`ObjectTypeAlias`](extensions/object-type-alias.ext.json) CityJSON extension. They work in regular and typed cities, and in the `type` filter of the HTTP API.

# Typed CityJSON
A CityJSON project is either regular or typed. In a typed project, attributes are declared with a name, a type and a unit.
`TypedCity` opens any `City`. A regular one becomes typed: attributes written by `to_untyped` get their type back, and the others are declared as `Text`.
```py
from pycityjson.typed import TypedCity, is_typed

is_typed(city)                                                                   # False for a regular CityJSON
typed = TypedCity(city)                                                          # or TypedCity() for an empty project
typed.add_object_type('BuildingRoom')
height = typed.add_type_attribute('BuildingRoom', 'Height', attribute_type='Length')   # every BuildingRoom has it
room = typed.add_cityobject(cj.CityObject(city.cityobjects, 'BuildingRoom'), {height: 2.4})
typed.add_instance_attribute(room.uuid(), 'Glazing', 6, 'Area')                  # only this room has it
typed.add_project_attribute('Budget', 100000, 'Currency')                        # stored for the city itself
cjio.write_as_cityjson(typed.city, 'typed.city.json')
```

Measurements are stored in metric base units (m, m², s, ...). Attribute types and units are listed in [`pycityjson/typed/units.py`](pycityjson/typed/units.py), and `set_unit_setting` selects the unit used to write each type.

`to_untyped` returns a separate regular `City`, with attributes such as `"Height (<ID>)": "2400 mm"`. Image attributes, textures, anchor points and members starting with `+` are left out :
```py
cjio.write_as_cityjson(typed.to_untyped(), 'regular.city.json')
```

`from_untyped` converts such a file back, and raises an error if no attribute is named `name (ID)` :
```py
city = cjio.read_cityjson('regular.city.json')
typed = TypedCity.from_untyped(city)                                             # types read from the values
typed = TypedCity.from_untyped(city, {'<ID>': 'Distance'})                       # or given by attribute ID
```
A regular file does not name the types, so they are read from the values and their units: `"2400 mm"` is a `Length`, `"12 m²"` an `Area`, `"12"` an `Integer`. `Length` and `Distance` share their units: `m` is read as a `Distance` and the others as a `Length`. An attribute without values is `Text`. An attribute that only one of several objects of a type has is an instance attribute.

### Dimensions
Values are always saved in base units (meters for lengths). `get_dimension` and `set_dimension` use the unit of the project, so changing this unit does not change the saved values. `set_attribute` and the `attributes` of an object stay in base units.
```py
typed.set_unit_setting('Length', {'system': 'metric', 'unit': 'mm', 'decimalPlaces': 0, 'fullPrecision': False, 'currency': ''})
typed.set_dimension(room.uuid(), height, 2400)                                   # saved as 2.4
typed.get_dimension(room.uuid(), height)                                         # 2400
```
Without a setting, `Length` uses `mm` and the other types their first metric unit. `typed.unit('Length')` returns the unit in use.

### Anchor point
Every object of a typed city has a geometry at LoD `origin`: a point used as the center of `CityObject.transform`. An object without one gets it at the minimum corner of its bounding cube when the city is opened or the object is added, or at `[0, 0, 0]` when neither the object nor its children have a geometry.
```py
typed.get_origin(room.uuid())
typed.set_origin(room.uuid(), [5000, 0, 0])                                      # moves the geometries too
typed.set_origin(room.uuid(), [5000, 0, 0], move_geometries=False)               # moves the anchor point only
typed.add_geometry(room.uuid(), geometry)                                        # placed from the anchor point
vertices = typed.get_vertices(room.uuid(), lod='1')                              # distinct vertices, from the anchor point
typed.set_vertex(room.uuid(), 0, [0, 0, 100], lod='1')
typed.set_vertices(room.uuid(), vertices, lod='1')
typed.get_vertices(room.uuid(), mode='absolute')                                 # city coordinates
```
Coordinates are given in the `Length` unit of the project. `mode` is `relative` (default) or `absolute`. The file always holds absolute coordinates in meters, so other CityJSON software shows the objects at the right place. Its precision is one millimeter by default, and becomes one micrometer when a coordinate needs it. The anchor points are left out of `to_untyped`, IFC and OBJ files.

### Stored members
The declarations are in the root member `+typing` of the [`Typing`](extensions/typing.ext.json) CityJSON extension. The `metadata` of the file only has the standard members :

| Location | Key | Content |
| --- | --- | --- |
| `+typing` | `objectTypes` | enabled CityObject types |
| `+typing` | `attributes` | attribute names by attribute ID, for each type and `Project` |
| `+typing` | `attributeOrders` | attribute IDs in order, where `""` is the object ID, for each type and `Project` |
| `+typing` | `attributeTypes` | attribute types by attribute ID |
| `+typing` | `unitSettings` | unit and precision by attribute type |
| `+typing` | `projectValues` | values of the project attributes by attribute ID |
| `attributes` of an object | `+instanceAttributes` | names by attribute ID of the attributes that only this object has |

The values of the objects are stored by attribute ID in their `attributes`. `TypedCity` moves the typing of older files, which was in `metadata`, to `+typing` when it opens them.

# JavaScript / HTTP API
Start the backend (stdlib only, CORS enabled):
```sh
python -m pycityjson.api.server --port 8000
```

Use it from JavaScript with [`pycityjson/api/client.js`](pycityjson/api/client.js):
```js
import { PyCityJSON } from './client.js';
const api = new PyCityJSON('http://127.0.0.1:8000');
const city = await api.load(JSON.parse(text));          // {id, objectCount, ...}
const [first] = await api.objects(city.id, { type: 'Building' });
await api.setAttributes(city.id, first.id, { color: 'red' });
await api.transform(city.id, first.id, { translate: [0, 0, 12] });
const cityjson = await api.exportCityJSON(city.id);
```

Endpoints: `POST/GET /cities`, `GET/DELETE /cities/{id}`, `GET /cities/{id}/cityjson`, `GET /cities/{id}/obj`,
`GET /cities/{id}/objects?type=&attribute=&value=`, `GET/PATCH/DELETE /cities/{id}/objects/{oid}`,
`POST /cities/{id}/objects/{oid}/transform` (`translate`, `scale`, `rotate{x,y,z}`).

# Conda
Create the development environment from [`environment.yml`](environment.yml):
```sh
conda env create -f environment.yml
conda activate pycityjson
```

# Specifications
https://www.cityjson.org/specs/2.0.1/

# Dataset
https://www.cityjson.org/datasets/

# Ruff
- lint `ruff check --fix .`
- format `ruff format .`

# TODO / WIP  
- Materials export  
- Textures (input & output)
- Extensions  
