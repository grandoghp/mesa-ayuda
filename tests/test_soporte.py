import http.client
import json
from pathlib import Path
import re
import tempfile
import threading
import unittest
from urllib.parse import urlencode

from soporte.store import Conflict, InvalidTicket, Store
from soporte.web import server


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "test.sqlite3"
        self.store = Store(self.path)

    def test_persistencia_orden_y_busqueda(self):
        low = self.store.create("Impresora", "Atasco", "baja", "Ana")
        high = self.store.create("Red", "Sin conexión", "alta")
        other = Store(self.path)
        self.assertEqual([t["id"] for t in other.list()], [high, low])
        self.assertEqual(other.list(query="ANA")[0]["id"], low)

    def test_cambios_e_historial_atomicos(self):
        ticket = self.store.create("VPN", "No conecta", "alta")
        self.store.update(ticket, 1, "en_curso", "Ana", "Revisando el cliente")
        row = self.store.get(ticket)
        self.assertEqual((row["revision"], row["status"], row["owner"]), (2, "en_curso", "Ana"))
        self.assertEqual(len(self.store.events(ticket)), 2)

    def test_evitar_perdida_de_actualizaciones(self):
        ticket = self.store.create("VPN", "No conecta", "alta")
        self.store.update(ticket, 1, "resuelta", "Ana")
        with self.assertRaises(Conflict):
            self.store.update(ticket, 1, "en_curso", "Otro")
        self.assertEqual(self.store.get(ticket)["status"], "resuelta")
        self.assertEqual(len(self.store.events(ticket)), 2)

    def test_reabrir_es_explicito(self):
        ticket = self.store.create("VPN", "No conecta", "media")
        self.store.update(ticket, 1, "resuelta", "Ana")
        with self.assertRaises(InvalidTicket):
            self.store.update(ticket, 2, "en_curso", "Ana")
        self.store.update(ticket, 2, "abierta", "Ana", "El fallo reaparece")
        self.assertEqual(self.store.get(ticket)["status"], "abierta")

    def test_validacion_no_crea_registros(self):
        for title, detail, priority in [("", "x", "alta"), ("x", "", "alta"),
                                        ("x", "x", "urgente"), ("x" * 121, "x", "baja")]:
            with self.subTest(title=title), self.assertRaises(InvalidTicket):
                self.store.create(title, detail, priority)
        self.assertEqual(self.store.list(), [])


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "http.sqlite3"
        self.app = server(self.path, port=0)
        self.thread = threading.Thread(target=lambda: self.app.serve_forever(poll_interval=0.01), daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)
        _, html = self.request("GET", "/")
        self.csrf = re.search(r'name="csrf" value="([^"]+)"', html).group(1)

    def stop(self):
        self.app.shutdown()
        self.app.server_close()
        self.thread.join(timeout=2)

    def request(self, method, path, form=None, extra_headers=None):
        client = http.client.HTTPConnection("127.0.0.1", self.app.server_port, timeout=3)
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        headers.update(extra_headers or {})
        try:
            client.request(method, path, body=urlencode(form) if form is not None else None, headers=headers)
            response = client.getresponse()
            return response.status, response.read().decode("utf-8")
        finally:
            client.close()

    def create(self, **overrides):
        form = dict(csrf=self.csrf, title="Correo caído", detail="No envía", priority="alta", owner="Ana")
        form.update(overrides)
        return self.request("POST", "/tickets", form)

    def test_crear_filtrar_actualizar_y_consultar_historial(self):
        self.assertEqual(self.create()[0], 303)
        code, raw = self.request("GET", "/api/tickets?estado=abierta&q=correo")
        self.assertEqual(code, 200)
        ticket = json.loads(raw)[0]
        form = dict(csrf=self.csrf, revision=1, status="en_curso", owner="Luis", note="Diagnóstico")
        self.assertEqual(self.request("POST", f'/tickets/{ticket["id"]}', form)[0], 303)
        code, html = self.request("GET", f'/tickets/{ticket["id"]}')
        self.assertEqual(code, 200)
        self.assertIn("Diagnóstico", html)
        self.assertEqual(json.loads(self.request("GET", "/api/tickets?estado=abierta")[1]), [])

    def test_csrf_rechaza_formulario_y_unicode(self):
        for token in ("", "falso", "ñ"):
            self.assertEqual(self.create(csrf=token)[0], 403)
        self.assertEqual(Store(self.path).list(), [])

    def test_html_escapa_texto_no_confiable(self):
        self.assertEqual(self.create(title='<script>alert("x")</script>')[0], 303)
        _, html = self.request("GET", "/tickets/1")
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn('<script>alert', html)

    def test_respuestas_invalidas_y_conflicto(self):
        self.assertEqual(self.request("GET", "/tickets/no")[0], 400)
        self.assertEqual(self.request("GET", "/tickets/99")[0], 404)
        self.assertEqual(self.request("GET", "/api/tickets?estado=otro")[0], 400)
        self.assertEqual(self.create()[0], 303)
        form = dict(csrf=self.csrf, revision=1, status="en_curso", owner="Ana")
        self.assertEqual(self.request("POST", "/tickets/1", form)[0], 303)
        self.assertEqual(self.request("POST", "/tickets/1", form)[0], 409)

    def test_host_ajeno_es_rechazado(self):
        self.assertEqual(self.request("GET", "/", extra_headers={"Host": "otro.example"})[0], 421)


if __name__ == "__main__":
    unittest.main()
