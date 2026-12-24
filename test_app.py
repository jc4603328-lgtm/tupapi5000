import io
import json
import os
import tempfile
import unittest
from wsgiref.util import setup_testing_defaults

from app import create_app, interpret


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = create_app(os.path.join(self.directory.name, 'test.sqlite3'), 'admin-test-password')
        self.admin = self.call('POST', '/login', {'username': 'admin', 'password': 'admin-test-password'})[1]['token']

    def call(self, method, path, body=None, token=None, address='127.0.0.1'):
        env = {}
        setup_testing_defaults(env)
        raw = json.dumps(body).encode() if body is not None else b''
        env.update(REQUEST_METHOD=method, PATH_INFO=path, CONTENT_TYPE='application/json',
                   CONTENT_LENGTH=str(len(raw)), REMOTE_ADDR=address)
        env['wsgi.input'] = io.BytesIO(raw)
        if token:
            env['HTTP_AUTHORIZATION'] = 'Bearer ' + token
        status = []
        result = b''.join(self.app(env, lambda s, h: status.append(s)))
        return int(status[0].split()[0]), json.loads(result)

    def create_user(self):
        status, user = self.call('POST', '/users', {
            'username': 'ana', 'password': 'user-test-password'}, self.admin)
        self.assertEqual(status, 201)
        self.assertNotIn('password', user)
        return self.call('POST', '/login', {'username': 'ana', 'password': 'user-test-password'})[1]['token']

    def test_health_and_auth(self):
        self.assertEqual(self.call('GET', '/health'), (200, {'status': 'ok'}))
        self.assertEqual(self.call('GET', '/tasks')[0], 401)
        self.assertEqual(self.call('POST', '/logout', token=self.admin)[0], 200)
        self.assertEqual(self.call('GET', '/tasks', token=self.admin)[0], 401)

    def test_tasks_are_private(self):
        user = self.create_user()
        status, task = self.call('POST', '/tasks', {'title': 'Llamar'}, user)
        self.assertEqual(status, 201)
        self.assertEqual(self.call('GET', '/tasks', token=self.admin)[1], [])
        self.assertEqual(self.call('PATCH', '/tasks/' + str(task['id']), {'done': True}, self.admin)[0], 404)
        status, updated = self.call('PATCH', '/tasks/' + str(task['id']), {'done': True}, user)
        self.assertEqual((status, updated['done']), (200, 1))

    def test_role_permissions(self):
        user = self.create_user()
        self.assertEqual(self.call('GET', '/users', token=user)[0], 403)
        self.assertEqual(self.call('POST', '/products', {'name': 'Café', 'price_cents': 350, 'stock': 5}, user)[0], 403)

    def test_sale_and_cancellation(self):
        user = self.create_user()
        _, product = self.call('POST', '/products', {'name': 'Café', 'price_cents': 350, 'stock': 5}, self.admin)
        pid = product['id']
        status, order = self.call('POST', '/orders', {'items': [{'product_id': pid, 'quantity': 2}]}, user)
        self.assertEqual((status, order['total_cents'], order['status']), (201, 700, 'recorded'))
        self.assertEqual(self.call('GET', '/products/' + str(pid), token=user)[1]['stock'], 3)
        self.assertEqual(self.call('POST', '/orders', {'items': [{'product_id': pid, 'quantity': 4}]}, user)[0], 409)
        self.assertEqual(self.call('GET', '/products/' + str(pid), token=user)[1]['stock'], 3)
        self.assertEqual(self.call('POST', '/orders/' + str(order['id']) + '/cancel', token=user)[0], 403)
        self.assertEqual(self.call('POST', '/orders/' + str(order['id']) + '/cancel', token=self.admin)[0], 200)
        self.assertEqual(self.call('GET', '/products/' + str(pid), token=user)[1]['stock'], 5)
        self.assertEqual(self.call('POST', '/orders/' + str(order['id']) + '/cancel', token=self.admin)[0], 409)

    def test_interpret_only_proposes(self):
        status, result = self.call('POST', '/interpret', {'text': 'Crea una tarea llamar al cliente'}, self.admin)
        self.assertEqual(status, 200)
        self.assertTrue(result['requires_confirmation'])
        self.assertEqual(result['proposal']['body']['title'], 'llamar al cliente')
        self.assertEqual(self.call('GET', '/tasks', token=self.admin)[1], [])
        self.assertEqual(interpret('crea producto Café precio 3.50 stock 10')['body'],
                         {'name': 'Café', 'price_cents': 350, 'stock': 10})
        self.assertEqual(interpret('vende 2 producto 1')['body']['items'][0]['quantity'], 2)
        self.assertIn('needs_clarification', interpret('vende café'))
        self.assertEqual(interpret('Idea: mejorar el catálogo')['path'], '/ideas')

    def test_ideas_and_validation(self):
        self.assertEqual(self.call('POST', '/ideas', {'text': 'Plan', 'category': 'general'}, self.admin)[0], 201)
        self.assertEqual(self.call('POST', '/products', {'name': 'X', 'price_cents': -1, 'stock': 3}, self.admin)[0], 400)
        self.assertEqual(self.call('POST', '/tasks', {'title': 'X', 'user_id': 999}, self.admin)[0], 400)

    def test_login_throttling(self):
        for _ in range(5):
            self.assertEqual(self.call('POST', '/login', {'username': 'admin', 'password': 'wrong'}, address='other')[0], 401)
        self.assertEqual(self.call('POST', '/login', {'username': 'admin', 'password': 'admin-test-password'}, address='other')[0], 429)


if __name__ == '__main__':
    unittest.main()
