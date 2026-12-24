import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from contextlib import closing
from wsgiref.simple_server import make_server

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','user')), active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS sessions (
 token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS attempts (
 address TEXT PRIMARY KEY, count INTEGER NOT NULL, since INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tasks (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS products (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, price_cents INTEGER NOT NULL CHECK(price_cents>=0),
 stock INTEGER NOT NULL CHECK(stock>=0), active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS orders (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 total_cents INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'recorded',
 created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS order_items (
 order_id INTEGER NOT NULL REFERENCES orders(id), product_id INTEGER NOT NULL REFERENCES products(id),
 quantity INTEGER NOT NULL, price_cents INTEGER NOT NULL, PRIMARY KEY(order_id, product_id));
CREATE TABLE IF NOT EXISTS ideas (
 id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
 text TEXT NOT NULL, category TEXT NOT NULL, created INTEGER NOT NULL);
"""


class Error(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 600000).hex()
    return salt + '$' + digest


def verify_password(password, stored):
    salt = stored.split('$', 1)[0]
    return hmac.compare_digest(password_hash(password, salt), stored)


def password_check(value):
    if not isinstance(value, str) or not 12 <= len(value) <= 256:
        raise Error(400, 'Password must contain 12–256 characters')
    return password_hash(value)


def string(value, name, limit=200):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise Error(400, f'{name} must contain 1–{limit} characters')
    return value.strip()


def integer(value, name, minimum=0, maximum=100000000):
    if type(value) is not int or not minimum <= value <= maximum:
        raise Error(400, f'{name} must be an integer between {minimum} and {maximum}')
    return value


def boolean(value, name):
    if type(value) is not bool:
        raise Error(400, f'{name} must be a boolean')
    return int(value)


def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value.lower())
                   if not unicodedata.combining(c))


def interpret(value):
    text = string(value, 'text', 2000)
    normalized = normalize(text)
    match = re.match(r'^(?:crea|crear|agrega|agregar|anade|anadir)\s+(?:una?\s+)?tarea\s*[:\-]?\s+(.+)$', normalized)
    if match:
        return {'method': 'POST', 'path': '/tasks', 'body': {'title': text[match.start(1):]}}
    if re.fullmatch(r'(?:lista|listar|muestra|mostrar|ver)(?:\s+(?:mis|los|las|todos|todas))?\s+(tareas|productos|ventas|ideas|usuarios)', normalized):
        kind = normalized.split()[-1]
        path = {'tareas': 'tasks', 'productos': 'products', 'ventas': 'orders',
                'ideas': 'ideas', 'usuarios': 'users'}[kind]
        return {'method': 'GET', 'path': '/' + path}
    match = re.fullmatch(r'(?:vende|vender|registra venta de)\s+(\d{1,6})\s+(?:del? )?producto\s+(\d{1,9})', normalized)
    if match:
        return {'method': 'POST', 'path': '/orders', 'body': {
            'items': [{'product_id': int(match[2]), 'quantity': int(match[1])}]}}
    match = re.fullmatch(r'(?:crea|crear|agrega|agregar|anade|anadir)\s+(?:un\s+)?producto\s+(.+?)\s+precio\s+(\d{1,7})(?:[.,](\d{1,2}))?\s+stock\s+(\d{1,7})', normalized)
    if match:
        cents = int(match[2]) * 100 + int((match[3] or '').ljust(2, '0'))
        return {'method': 'POST', 'path': '/products', 'body': {
            'name': text[match.start(1):match.end(1)], 'price_cents': cents, 'stock': int(match[4])}}
    if re.match(r'^(?:crea|crear|agrega|agregar|anade|anadir)\s+(?:un\s+)?producto\b', normalized):
        return {'needs_clarification': 'Indica nombre, precio y stock. Ejemplo: crea producto Café precio 3.50 stock 10'}
    if re.match(r'^(?:vende|vender|registra venta)\b', normalized):
        return {'needs_clarification': 'Indica cantidad e ID. Ejemplo: vende 2 producto 1'}
    if re.search(r'\b(?:contrasena|password|clave)\b', normalized) or re.match(r'^(?:crea|crear|agrega|agregar)\s+(?:un[ao]?\s+)?usuario\b', normalized):
        return {'needs_clarification': 'Usa el módulo Usuarios para crear o editar cuentas. No escribas contraseñas en ideas.'}
    idea = re.sub(r'^idea\s*:\s*', '', text, flags=re.I).strip()
    category = 'general'
    for label, words in [('tareas', ('tarea', 'proyecto', 'organizar')),
                         ('ventas', ('venta', 'cliente', 'vender')),
                         ('productos', ('producto', 'catalogo', 'inventario'))]:
        if any(word in normalized for word in words):
            category = label
            break
    return {'method': 'POST', 'path': '/ideas', 'body': {'text': idea, 'category': category},
            'note': 'Propuesta para guardar como idea; reformula si querías otra acción.'}


def connect(path):
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def initialize(path, admin_password):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    with closing(connect(path)) as db, db:
        db.executescript(SCHEMA)
        db.execute('BEGIN IMMEDIATE')
        if not db.execute('SELECT 1 FROM users LIMIT 1').fetchone():
            if not admin_password:
                raise RuntimeError('Set API_ADMIN_PASSWORD (at least 12 characters) for first startup')
            db.execute('INSERT INTO users(username,password,role) VALUES(?,?,?)',
                       ('admin', password_check(admin_password), 'admin'))


def json_body(env):
    try:
        length = int(env.get('CONTENT_LENGTH') or 0)
    except ValueError:
        raise Error(400, 'Invalid content length')
    if not 0 < length <= 65536:
        raise Error(413 if length > 65536 else 400, 'JSON body required, maximum 64 KiB')
    if env.get('CONTENT_TYPE', '').split(';')[0].strip().lower() != 'application/json':
        raise Error(415, 'Content-Type must be application/json')
    try:
        data = json.loads(env['wsgi.input'].read(length))
    except (ValueError, UnicodeError):
        raise Error(400, 'Invalid JSON')
    if not isinstance(data, dict):
        raise Error(400, 'JSON object required')
    return data


def authenticate(db, env):
    header = env.get('HTTP_AUTHORIZATION', '')
    if not header.startswith('Bearer ') or len(header) > 200:
        raise Error(401, 'Bearer token required')
    digest = hashlib.sha256(header[7:].encode()).hexdigest()
    user = db.execute('SELECT u.id,u.username,u.role FROM sessions s JOIN users u ON u.id=s.user_id '
                      'WHERE s.token=? AND s.expires>? AND u.active=1', (digest, int(time.time()))).fetchone()
    if not user:
        raise Error(401, 'Invalid or expired token')
    return dict(user)


def login(db, env, data):
    username = string(data.get('username'), 'username', 80)
    password = data.get('password')
    if not isinstance(password, str) or len(password) > 256:
        raise Error(400, 'Invalid password')
    address = env.get('REMOTE_ADDR', 'unknown')
    now = int(time.time())
    attempt = db.execute('SELECT * FROM attempts WHERE address=?', (address,)).fetchone()
    if attempt and now - attempt['since'] < 300 and attempt['count'] >= 5:
        raise Error(429, 'Too many login attempts; try again after five minutes')
    user = db.execute('SELECT * FROM users WHERE username=? AND active=1', (username,)).fetchone()
    stored = user['password'] if user else '0' * 32 + '$' + '0' * 64
    if not verify_password(password, stored) or not user:
        if not attempt or now - attempt['since'] >= 300:
            db.execute('INSERT OR REPLACE INTO attempts VALUES(?,?,?)', (address, 1, now))
        else:
            db.execute('UPDATE attempts SET count=count+1 WHERE address=?', (address,))
        # Persist failed attempts even though the request returns an error.
        db.commit()
        raise Error(401, 'Invalid credentials')
    db.execute('DELETE FROM attempts WHERE address=?', (address,))
    db.execute('DELETE FROM sessions WHERE expires<=?', (now,))
    token = secrets.token_urlsafe(32)
    db.execute('INSERT INTO sessions VALUES(?,?,?)',
               (hashlib.sha256(token.encode()).hexdigest(), user['id'], now + 43200))
    return {'token': token, 'expires_in': 43200, 'user': {
        'id': user['id'], 'username': user['username'], 'role': user['role']}}


def require_admin(user):
    if user['role'] != 'admin':
        raise Error(403, 'Admin access required')


def order_create(db, user, data):
    items = data.get('items')
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise Error(400, 'items must contain 1–100 entries')
    quantities = {}
    for item in items:
        if not isinstance(item, dict):
            raise Error(400, 'Invalid item')
        pid = integer(item.get('product_id'), 'product_id', 1)
        qty = integer(item.get('quantity'), 'quantity', 1, 100000)
        quantities[pid] = integer(quantities.get(pid, 0) + qty, 'quantity', 1, 100000)
    db.execute('BEGIN IMMEDIATE')
    lines, total = [], 0
    for pid, qty in quantities.items():
        row = db.execute('SELECT * FROM products WHERE id=? AND active=1', (pid,)).fetchone()
        if not row or row['stock'] < qty:
            raise Error(409, f'Product {pid} unavailable or insufficient stock')
        total += row['price_cents'] * qty
        lines.append((pid, qty, row['price_cents']))
    oid = db.execute('INSERT INTO orders(user_id,total_cents,created) VALUES(?,?,?)',
                     (user['id'], total, int(time.time()))).lastrowid
    for pid, qty, price in lines:
        db.execute('UPDATE products SET stock=stock-? WHERE id=?', (qty, pid))
        db.execute('INSERT INTO order_items VALUES(?,?,?,?)', (oid, pid, qty, price))
    return order_get(db, oid, user)


def order_get(db, oid, user):
    row = db.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone()
    if not row or (user['role'] != 'admin' and row['user_id'] != user['id']):
        raise Error(404, 'Order not found')
    result = dict(row)
    result['items'] = [dict(r) for r in db.execute(
        'SELECT product_id,quantity,price_cents FROM order_items WHERE order_id=?', (oid,))]
    return result


def route(db, env):
    method = env['REQUEST_METHOD']
    path = env.get('PATH_INFO', '')
    if path == '/health' and method == 'GET':
        db.execute('SELECT 1').fetchone()
        return 200, {'status': 'ok'}
    if path == '/login' and method == 'POST':
        return 200, login(db, env, json_body(env))
    user = authenticate(db, env)
    if path == '/logout' and method == 'POST':
        digest = hashlib.sha256(env['HTTP_AUTHORIZATION'][7:].encode()).hexdigest()
        db.execute('DELETE FROM sessions WHERE token=?', (digest,))
        return 200, {'status': 'logged out'}
    if path == '/interpret' and method == 'POST':
        return 200, {'proposal': interpret(json_body(env).get('text')), 'requires_confirmation': True}
    match = re.fullmatch(r'/(tasks|users|products|orders|ideas)(?:/([1-9][0-9]{0,9}))?(?:/(cancel))?', path)
    if not match:
        raise Error(404, 'Not found')
    table, raw_id, action = match.groups()
    rid = int(raw_id) if raw_id else None
    if table == 'users':
        require_admin(user)
    if table == 'orders':
        if action == 'cancel' and rid and method == 'POST':
            require_admin(user)
            db.execute('BEGIN IMMEDIATE')
            order = order_get(db, rid, user)
            if order['status'] != 'recorded':
                raise Error(409, 'Order already cancelled')
            for item in order['items']:
                db.execute('UPDATE products SET stock=stock+? WHERE id=?', (item['quantity'], item['product_id']))
            db.execute("UPDATE orders SET status='cancelled' WHERE id=?", (rid,))
            return 200, order_get(db, rid, user)
        if action:
            raise Error(404, 'Not found')
        if method == 'POST' and not rid:
            return 201, order_create(db, user, json_body(env))
        if method == 'GET' and rid:
            return 200, order_get(db, rid, user)
        if method == 'GET' and not rid:
            rows = db.execute('SELECT id FROM orders' + ('' if user['role'] == 'admin' else ' WHERE user_id=?')
                              + ' ORDER BY id DESC LIMIT 100', () if user['role'] == 'admin' else (user['id'],))
            return 200, [order_get(db, r['id'], user) for r in rows]
        raise Error(405, 'Method not allowed')
    if action:
        raise Error(404, 'Not found')
    columns = {'tasks': 'id,user_id,title,done', 'ideas': 'id,user_id,text,category,created',
               'users': 'id,username,role,active', 'products': 'id,name,price_cents,stock,active'}
    scoped = table in ('tasks', 'ideas')
    if method == 'GET':
        conditions, params = [], []
        if rid:
            conditions.append('id=?')
            params.append(rid)
        if scoped:
            conditions.append('user_id=?')
            params.append(user['id'])
        sql = 'SELECT ' + columns[table] + ' FROM ' + table
        if conditions:
            sql += ' WHERE ' + ' AND '.join(conditions)
        rows = [dict(r) for r in db.execute(sql + ' ORDER BY id DESC LIMIT 100', params)]
        if rid:
            if not rows:
                raise Error(404, 'Not found')
            return 200, rows[0]
        return 200, rows
    if table == 'products':
        require_admin(user)
    if method not in ('POST', 'PATCH', 'DELETE') or (method == 'POST') != (rid is None):
        raise Error(405, 'Method not allowed')
    if method == 'DELETE':
        if table not in ('tasks', 'ideas'):
            raise Error(405, 'Use PATCH to deactivate')
        result = db.execute('DELETE FROM ' + table + ' WHERE id=? AND user_id=?', (rid, user['id']))
        if not result.rowcount:
            raise Error(404, 'Not found')
        return 200, {'deleted': True}
    data = json_body(env)
    validators = {
        'tasks': {'title': lambda v: string(v, 'title'), 'done': lambda v: boolean(v, 'done')},
        'ideas': {'text': lambda v: string(v, 'text', 2000), 'category': lambda v: string(v, 'category', 50)},
        'products': {'name': lambda v: string(v, 'name'), 'price_cents': lambda v: integer(v, 'price_cents'),
                     'stock': lambda v: integer(v, 'stock'), 'active': lambda v: boolean(v, 'active')},
        'users': {'username': lambda v: string(v, 'username', 80), 'password': password_check,
                  'role': lambda v: v if v in ('admin', 'user') else invalid_role(),
                  'active': lambda v: boolean(v, 'active')}}
    required = {'tasks': ('title',), 'ideas': ('text', 'category'),
                'products': ('name', 'price_cents', 'stock'), 'users': ('username', 'password')}
    if not data or any(k not in validators[table] for k in data):
        raise Error(400, 'Unknown or empty fields')
    if method == 'POST' and any(k not in data for k in required[table]):
        raise Error(400, 'Missing required fields')
    values = {k: validators[table][k](v) for k, v in data.items()}
    if table == 'users' and method == 'POST':
        values.setdefault('role', 'user')
    if table == 'users' and rid == user['id'] and ('role' in values or 'active' in values):
        raise Error(400, 'Cannot change your own role or active status')
    if method == 'POST':
        if scoped:
            values['user_id'] = user['id']
        if table == 'ideas':
            values['created'] = int(time.time())
        keys = list(values)
        rid = db.execute('INSERT INTO ' + table + ' (' + ','.join(keys) + ') VALUES (' +
                         ','.join('?' for _ in keys) + ')', list(values.values())).lastrowid
    else:
        sql = 'UPDATE ' + table + ' SET ' + ','.join(k + '=?' for k in values) + ' WHERE id=?'
        params = list(values.values()) + [rid]
        if scoped:
            sql += ' AND user_id=?'
            params.append(user['id'])
        if not db.execute(sql, params).rowcount:
            raise Error(404, 'Not found')
        if table == 'users' and ('password' in values or 'active' in values):
            db.execute('DELETE FROM sessions WHERE user_id=?', (rid,))
    row = db.execute('SELECT ' + columns[table] + ' FROM ' + table + ' WHERE id=?', (rid,)).fetchone()
    return (201 if method == 'POST' else 200), dict(row)


def invalid_role():
    raise Error(400, 'role must be admin or user')


def create_app(path, admin_password=None):
    initialize(path, admin_password)

    def app(env, start_response):
        assets = {'/': ('index.html', 'text/html; charset=utf-8'),
                  '/ui.js': ('ui.js', 'text/javascript; charset=utf-8'),
                  '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if env.get('REQUEST_METHOD') == 'GET' and env.get('PATH_INFO') in assets:
            name, content_type = assets[env['PATH_INFO']]
            with open(os.path.join(os.path.dirname(__file__), name), 'rb') as asset:
                body = asset.read()
            start_response('200 OK', [('Content-Type', content_type), ('Content-Length', str(len(body))),
                           ('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"),
                           ('X-Content-Type-Options', 'nosniff')])
            return [body]
        try:
            with closing(connect(path)) as db, db:
                status, result = route(db, env)
        except Error as exc:
            status, result = exc.status, {'error': exc.message}
        except sqlite3.IntegrityError:
            status, result = 409, {'error': 'Conflict or duplicate value'}
        except sqlite3.OperationalError:
            status, result = 503, {'error': 'Database unavailable'}
        except Exception:
            status, result = 500, {'error': 'Internal server error'}
        body = json.dumps(result, ensure_ascii=False).encode('utf-8')
        reasons = {200: 'OK', 201: 'Created', 400: 'Bad Request', 401: 'Unauthorized',
                   403: 'Forbidden', 404: 'Not Found', 405: 'Method Not Allowed',
                   409: 'Conflict', 413: 'Payload Too Large', 415: 'Unsupported Media Type',
                   429: 'Too Many Requests', 500: 'Internal Server Error', 503: 'Service Unavailable'}
        start_response(f'{status} {reasons[status]}', [('Content-Type', 'application/json; charset=utf-8'),
                       ('Content-Length', str(len(body))), ('Cache-Control', 'no-store'),
                       ('X-Content-Type-Options', 'nosniff')])
        return [body]
    return app


_lock = threading.Lock()
_app = None


def application(env, start_response):
    global _app
    if _app is None:
        with _lock:
            if _app is None:
                _app = create_app(os.environ.get('API_DB', 'data/tupapi.sqlite3'),
                                  os.environ.get('API_ADMIN_PASSWORD'))
    return _app(env, start_response)


if __name__ == '__main__':
    with make_server('127.0.0.1', 8000, application) as server:
        print('Development server at http://127.0.0.1:8000')
        server.serve_forever()
