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

# Versions
`VersionedCity` saves the versions of a city in the city itself. It works with regular and typed cities :  
```py
from pycityjson.versioning import Author, VersionedCity

versioned = VersionedCity(city)                   # `typed.city` for a TypedCity
versioned.save_version('First version')           # ID of the version, or None when nothing changed
city['room-1'].set_attribute('height', 3)
versioned.has_changes()                           # True
versioned.save_version('Raise room 1', author=Author('Etienne'))

versioned.log()                                   # author, date, message and parents, newest first
versioned.object_history('room-1')                # versions that changed one object
versioned.diff(first_id, second_id).changed       # {'room-1': {'attributes/height': Change(before=2.5, after=3)}}
versioned.open_version(first_id)                  # separate City
versioned.restore(first_id)                       # saves the old content as a new version
versioned.move_to(first_id)                       # goes back to a version, without a new one
```
Methods that take a version accept its ID, a branch or a tag. `restore`, `move_to` and `switch_branch` replace the content of the same `City`, so its CityObjects must be selected again.

Branches, tags and merges :  
```py
versioned.create_tag('Permit set')
versioned.create_branch('option-b')
versioned.switch_branch('option-b')
versioned.common_version('main', 'option-b')      # starting point of a merge
versioned.save_version('Merge', merged='main')    # version with two parents
```
The library does not merge the content of two branches : the application changes the model, then saves it with `merged`.

Exporting without the versions :  
```py
from pycityjson.versioning import create_unversioned_cityjson, write_as_unversioned_cityjson

write_as_unversioned_cityjson(city, 'railway.city.json')
create_unversioned_cityjson(city)                 # same document, as a dictionary
```
Objects and values that were removed stay in the versions, with the names of the authors. Export without the versions, or call `remove_history()`, before sharing a file that contained something private. `remove_versions_before(version)` only keeps the recent versions.

### Format
The model stays in `CityObjects`, and other software opens its latest state. The versions are in the root member `+versioning` of the [`Versioning`](extensions/versioning.ext.json) CityJSON extension. It has the member names of the [CityJSON versioning proposal](https://www.cityjson.org/experimental/versioning/), but not its storage, so files in that format are not read as versions.

| Key | Content |
| --- | --- |
| `current` | branch of the model in `CityObjects` |
| `branches`, `tags` | version ID by name |
| `versions` | `author`, `date`, `message`, `parents`, and the hashes of the `objects` and other root `members` that changed |
| `contents` | each saved object with its vertices, value or long text, once, by hash |

- `metadata`, `appearance`, `transform` and the members of any extension are saved entry by entry. The geometry templates, and members that are not JSON objects, are saved as one block.
- The author is optional and given by the application. The email is only stored when it is passed.
- `VersionedCity(city, ignored=[('+app', 'zoom')])` leaves an entry out of the versions.
- An extension that refers to vertices by index cannot be restored, because the vertices are numbered again.
- The first version stores the whole model again, and the next ones only store what changed.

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
