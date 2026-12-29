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
