import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from .service import ApiError, CityService

MAX_BODY_BYTES = 512 * 1024 * 1024


def _flag(query: dict, name: str, default: bool) -> bool:
    if name not in query:
        return default
    return query[name][0].lower() in ('1', 'true', 'yes')


class _Handler(BaseHTTPRequestHandler):
    server: 'CityJSONServer'

    def log_message(self, format, *args):
        if self.server.verbose:
            super().log_message(format, *args)

    def _send(self, status: int, body: bytes = b'', content_type: str = 'application/json'):
        self.send_response(status)
        self.send_header('Access-Control-Allow-Origin', self.server.allow_origin)
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, PATCH, DELETE, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data):
        self._send(status, json.dumps(data).encode())

    def _body(self) -> dict:
        length = int(self.headers.get('Content-Length') or 0)
        if length > MAX_BODY_BYTES:
            raise ApiError(413, 'Request body too large')
        if length == 0:
            return {}
        try:
            data = json.loads(self.rfile.read(length))
        except ValueError as e:
            raise ApiError(400, f'Invalid JSON body: {e}') from e
        if not isinstance(data, dict):
            raise ApiError(400, 'JSON body must be an object')
        return data

    def _dispatch(self, method: str):
        try:
            url = urlparse(self.path)
            query = parse_qs(url.query)
            parts = [unquote(p) for p in url.path.strip('/').split('/')]
            self._route(method, parts, query)
        except ApiError as e:
            self._json(e.status, {'error': e.message})
        except Exception as e:
            self._json(500, {'error': f'Internal error: {e}'})

    def _route(self, method: str, parts: list[str], query: dict):
        service = self.server.service
        n = len(parts)
        if parts[0] != 'cities':
            raise ApiError(404, 'Not found')

        if n == 1:
            if method == 'GET':
                return self._json(200, service.list_cities())
            if method == 'POST':
                body = self._body()
                city_id = service.load(body.get('cityjson'), add_uuid=bool(body.get('addUuid', False)))
                return self._json(201, service.summary(city_id))
        elif n == 2:
            city_id = parts[1]
            if method == 'GET':
                return self._json(200, service.summary(city_id))
            if method == 'DELETE':
                service.delete(city_id)
                return self._send(204)
        elif n == 3 and parts[2] == 'cityjson' and method == 'GET':
            return self._json(200, service.export_cityjson(parts[1], _flag(query, 'purgeVertices', True)))
        elif n == 3 and parts[2] == 'obj' and method == 'GET':
            text = service.export_wavefront(parts[1], _flag(query, 'asOneGeometry', False), _flag(query, 'swapYZ', False))
            return self._send(200, text.encode(), 'text/plain; charset=utf-8')
        elif n == 3 and parts[2] == 'objects' and method == 'GET':
            attribute = query.get('attribute', [None])[0]
            value = query.get('value', [None])[0]
            return self._json(200, service.list_objects(parts[1], query.get('type', [None])[0], attribute, value))
        elif n == 4 and parts[2] == 'objects':
            if method == 'GET':
                return self._json(200, service.describe_object(service.get_object(parts[1], parts[3])))
            if method == 'PATCH':
                body = self._body()
                return self._json(200, service.set_attributes(parts[1], parts[3], body.get('attributes', {}), body.get('remove')))
            if method == 'DELETE':
                service.delete_object(parts[1], parts[3])
                return self._send(204)
        elif n == 5 and parts[2] == 'objects' and parts[4] == 'transform' and method == 'POST':
            body = self._body()
            return self._json(200, service.transform_object(parts[1], parts[3], body.get('translate'), body.get('scale'), body.get('rotate')))
        raise ApiError(404, 'Not found')

    def do_GET(self):
        self._dispatch('GET')

    def do_POST(self):
        self._dispatch('POST')

    def do_PATCH(self):
        self._dispatch('PATCH')

    def do_DELETE(self):
        self._dispatch('DELETE')

    def do_OPTIONS(self):
        self._send(204)


class CityJSONServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], service: CityService, allow_origin: str = '*', verbose: bool = False):
        super().__init__(address, _Handler)
        self.service = service
        self.allow_origin = allow_origin
        self.verbose = verbose


def create_server(host: str = '127.0.0.1', port: int = 8000, service: CityService | None = None, **kwargs) -> CityJSONServer:
    return CityJSONServer((host, port), service or CityService(), **kwargs)


def serve(host: str = '127.0.0.1', port: int = 8000, **kwargs) -> None:
    server = create_server(host, port, verbose=True, **kwargs)
    print(f'pycityjson API listening on http://{host}:{server.server_address[1]}')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='pycityjson HTTP API')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--allow-origin', default='*')
    args = parser.parse_args()
    serve(args.host, args.port, allow_origin=args.allow_origin)
