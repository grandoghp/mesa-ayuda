"""Interfaz HTTP local para soporte. Ejecutar con python -m soporte."""

from functools import partial
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import secrets
from urllib.parse import parse_qs, urlsplit

from .store import Conflict, InvalidTicket, PRIORITIES, STATES, Store

STYLE = """
:root{color-scheme:light;font-family:system-ui,sans-serif;color:#142b2a;background:#f4f6f2}
*{box-sizing:border-box}body{margin:0}header{background:#123d38;color:#fff;padding:30px max(5vw,20px)}
header small{color:#b5d5c6;letter-spacing:.12em;text-transform:uppercase}h1{font-size:clamp(2rem,5vw,3.5rem);margin:8px 0}
main{max-width:1150px;margin:auto;padding:28px 20px}a{color:#11675a}header a{color:#d2eee4}
.layout{display:grid;grid-template-columns:320px 1fr;gap:24px}.panel,article{background:#fff;border:1px solid #d9e3d9;border-radius:14px;padding:22px}
article{margin:14px 0;border-left:5px solid #93b9a8}article.alta{border-left-color:#d65c33}
h2{font-size:1.2rem;margin:0 0 14px}h3{margin:8px 0}.meta{font-size:.85rem;color:#526a64}
label{display:block;font-weight:600;margin:14px 0 5px}input,select,textarea,button{font:inherit;padding:10px;border:1px solid #a2b9ae;border-radius:6px;width:100%}
textarea{min-height:90px;resize:vertical}button{background:#166451;color:white;border:0;margin-top:16px;cursor:pointer;font-weight:600}
.toolbar{display:flex;gap:12px;align-items:end}.toolbar div{flex:1}.toolbar button{width:auto}
.summary{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:24px}.summary span{padding:14px 20px;background:#e5ece3;border-radius:8px}
.badge{background:#f6e4d4;color:#873b18;border-radius:20px;padding:3px 9px;font-size:.8rem}
pre{white-space:pre-wrap;font-family:inherit;overflow-wrap:anywhere}.notice{color:#526a64;font-size:.9rem}
:focus-visible{outline:3px solid #c4632b;outline-offset:3px}@media(max-width:760px){.layout{grid-template-columns:1fr}.toolbar{flex-wrap:wrap}}
"""


def options(values, selected=""):
    return "".join(f'<option value="{escape(v)}" {"selected" if v == selected else ""}>'
                   f'{escape(v.replace("_", " "))}</option>' for v in values)


def page(body):
    return f'''<!doctype html><html lang="es"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Mesa de ayuda · Incidencias</title><style>{STYLE}</style>
    <header><small>Operaciones / Soporte</small><h1>Menos pendientes.<br>Más seguimiento.</h1>
    <a href="/">Mesa de ayuda</a></header><main>{body}</main></html>'''


def form_create(token):
    return f'''<section class="panel"><h2>Nueva incidencia</h2><form method="post" action="/tickets">
    <input type="hidden" name="csrf" value="{token}">
    <label for="title">Título</label><input id="title" name="title" maxlength="120" required>
    <label for="detail">Qué está pasando</label><textarea id="detail" name="detail" maxlength="2000" required></textarea>
    <label for="priority">Prioridad</label><select id="priority" name="priority">{options(PRIORITIES, 'media')}</select>
    <label for="owner">Responsable</label><input id="owner" name="owner" maxlength="80">
    <button>Crear incidencia</button></form><p class="notice">Datos guardados en este equipo. Sin cuentas de usuario.</p></section>'''


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, store, csrf, **kwargs):
        self.store, self.csrf = store, csrf
        super().__init__(*args, **kwargs)

    def reply(self, code, body, content_type="text/html; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
            return self.reply(421, page("<h2>Usa la dirección local del servicio.</h2>"))
        route = urlsplit(self.path)
        params = parse_qs(route.query)
        try:
            if route.path in ("/", "/api/tickets"):
                status, query = params.get("estado", [""])[0], params.get("q", [""])[0]
                tickets = self.store.list(status, query)
                if route.path == "/api/tickets":
                    return self.reply(200, json.dumps(tickets, ensure_ascii=False), "application/json; charset=utf-8")
                all_tickets = self.store.list()
                summary = '<div class="summary">' + "".join(
                    f'<span><strong>{sum(t["status"] == s for t in all_tickets)}</strong> {s.replace("_", " ")}</span>' for s in STATES) + '</div>'
                toolbar = f'''<form class="toolbar" method="get"><div><label for="q">Buscar</label>
                    <input id="q" name="q" value="{escape(query, quote=True)}" placeholder="Título o responsable"></div>
                    <div><label for="estado">Estado</label><select id="estado" name="estado">
                    <option value="">Todos</option>{options(STATES, status)}</select></div><button>Filtrar</button></form>'''
                cards = "".join(f'''<article class="{t['priority']}"><span class="badge">{t['priority']}</span>
                    <h3><a href="/tickets/{t['id']}">#{t['id']} · {escape(t['title'])}</a></h3>
                    <p class="meta">{t['status'].replace('_', ' ')} · {escape(t['owner'] or 'Sin asignar')}</p></article>''' for t in tickets)
                return self.reply(200, page(summary + '<div class="layout">' + form_create(self.csrf)
                                           + '<section><h2>Cola de trabajo</h2>' + toolbar + (cards or '<p>No hay incidencias para este filtro.</p>') + '</section></div>'))
            if route.path.startswith("/tickets/"):
                ticket = self.store.get(int(route.path.rsplit("/", 1)[-1]))
                if not ticket:
                    return self.reply(404, page("<h2>Incidencia no encontrada</h2>"))
                history = "".join(f'<li><small>{escape(e["created_at"])}</small><p>{escape(e["message"])}</p></li>'
                                  for e in self.store.events(ticket["id"]))
                body = f'''<a href="/">← Volver a la cola</a><article><span class="badge">{ticket['priority']}</span>
                    <h2>#{ticket['id']} · {escape(ticket['title'])}</h2><pre>{escape(ticket['detail'])}</pre>
                    <form method="post" action="/tickets/{ticket['id']}">
                    <input type="hidden" name="csrf" value="{self.csrf}">
                    <input type="hidden" name="revision" value="{ticket['revision']}">
                    <label for="status">Estado</label><select id="status" name="status">{options(STATES, ticket['status'])}</select>
                    <label for="owner">Responsable</label><input id="owner" name="owner" maxlength="80" value="{escape(ticket['owner'], quote=True)}">
                    <label for="note">Nota de seguimiento</label><textarea id="note" name="note" maxlength="1000"></textarea>
                    <button>Guardar seguimiento</button></form></article><section class="panel"><h2>Historial</h2><ol>{history}</ol></section>'''
                return self.reply(200, page(body))
            return self.reply(404, page("<h2>Página no encontrada</h2>"))
        except (InvalidTicket, ValueError):
            return self.reply(400, page("<h2>Filtro o identificador inválido</h2>"))

    def do_POST(self):
        if self.headers.get("Host") not in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"):
            return self.reply(421, page("<h2>Usa la dirección local del servicio.</h2>"))
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size <= 0 or size > 16384:
                return self.reply(413, page("<h2>Formulario demasiado grande o vacío</h2>"))
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                return self.reply(415, page("<h2>Formato no admitido</h2>"))
            form = parse_qs(self.rfile.read(size).decode("utf-8"), keep_blank_values=True, max_num_fields=10)
            if any(len(v) != 1 for v in form.values()):
                raise InvalidTicket("Campos repetidos")
            form = {k: v[0] for k, v in form.items()}
            if not secrets.compare_digest(form.get("csrf", "").encode("utf-8"), self.csrf.encode("ascii")):
                return self.reply(403, page("<h2>Formulario caducado. Vuelve a abrir la página.</h2>"))
            route = urlsplit(self.path).path
            if route == "/tickets":
                ticket_id = self.store.create(form.get("title", ""), form.get("detail", ""),
                                              form.get("priority", ""), form.get("owner", ""))
            elif route.startswith("/tickets/"):
                ticket_id = int(route.rsplit("/", 1)[-1])
                self.store.update(ticket_id, int(form.get("revision", "0")), form.get("status", ""),
                                  form.get("owner", ""), form.get("note", ""))
            else:
                return self.reply(404, page("<h2>Página no encontrada</h2>"))
            self.send_response(303)
            self.send_header("Location", f"/tickets/{ticket_id}")
            self.send_header("Content-Length", "0")
            self.end_headers()
        except Conflict as error:
            return self.reply(409, page(f"<h2>{escape(str(error))}</h2><a href='/'>Volver</a>"))
        except KeyError:
            return self.reply(404, page("<h2>Incidencia no encontrada</h2>"))
        except (ValueError, UnicodeError) as error:
            return self.reply(400, page(f"<h2>Datos inválidos</h2><p>{escape(str(error))}</p>"))


def server(path, host="127.0.0.1", port=8080):
    return ThreadingHTTPServer((host, port), partial(Handler, store=Store(path), csrf=secrets.token_urlsafe(32)))
