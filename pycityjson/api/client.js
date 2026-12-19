// Minimal JavaScript client (browser / Node 18+) for the pycityjson HTTP API.
// Start the server with: python -m pycityjson.api.server --port 8000
export class PyCityJSON {
  constructor(baseUrl = 'http://127.0.0.1:8000') {
    this.baseUrl = baseUrl.replace(/\/$/, '');
  }

  async #request(method, path, body, { text = false } = {}) {
    const response = await fetch(this.baseUrl + path, {
      method,
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) {
      const { error } = await response.json().catch(() => ({}));
      throw new Error(error ?? `HTTP ${response.status}`);
    }
    if (response.status === 204) return null;
    return text ? response.text() : response.json();
  }

  // `cityjson` is a parsed CityJSON document (e.g. JSON.parse of a .city.json file)
  load(cityjson, { addUuid = false } = {}) { return this.#request('POST', '/cities', { cityjson, addUuid }); }
  list() { return this.#request('GET', '/cities'); }
  get(cityId) { return this.#request('GET', `/cities/${cityId}`); }
  remove(cityId) { return this.#request('DELETE', `/cities/${cityId}`); }
  exportCityJSON(cityId, { purgeVertices = true } = {}) { return this.#request('GET', `/cities/${cityId}/cityjson?purgeVertices=${purgeVertices}`); }
  exportObj(cityId, { asOneGeometry = false, swapYZ = false } = {}) {
    return this.#request('GET', `/cities/${cityId}/obj?asOneGeometry=${asOneGeometry}&swapYZ=${swapYZ}`, undefined, { text: true });
  }

  objects(cityId, { type, attribute, value } = {}) {
    const query = new URLSearchParams(Object.entries({ type, attribute, value }).filter(([, v]) => v !== undefined));
    return this.#request('GET', `/cities/${cityId}/objects?${query}`);
  }
  object(cityId, objectId) { return this.#request('GET', `/cities/${cityId}/objects/${encodeURIComponent(objectId)}`); }
  setAttributes(cityId, objectId, attributes, remove = []) {
    return this.#request('PATCH', `/cities/${cityId}/objects/${encodeURIComponent(objectId)}`, { attributes, remove });
  }
  // transformation: { translate: [x,y,z], scale: [x,y,z], rotate: { x, y, z } (degrees) }
  transform(cityId, objectId, transformation) {
    return this.#request('POST', `/cities/${cityId}/objects/${encodeURIComponent(objectId)}/transform`, transformation);
  }
  removeObject(cityId, objectId) { return this.#request('DELETE', `/cities/${cityId}/objects/${encodeURIComponent(objectId)}`); }
}
