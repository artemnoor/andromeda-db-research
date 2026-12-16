"""Loopback HTTP boundary for the Stage 04 experiment."""
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from queue import Queue
from urllib.parse import parse_qs,urlsplit

import psycopg

SQL="SELECT a041.web_read(%s,%s,%s,%s,%s,%s)"
EMIT="SELECT a041.web_emit(%s,%s,%s)"


class Pool:
    def __init__(self, factory, size=2):
        self.items=Queue(maxsize=size)
        self.connections=[]
        try:
            for _ in range(size):
                connection=factory()
                self.connections.append(connection)
                self.items.put(connection)
        except Exception:
            self.close()
            raise

    @contextmanager
    def checkout(self):
        conn=self.items.get(timeout=8)
        try:
            with conn.transaction():
                yield conn
        finally:
            self.items.put(conn)

    def close(self):
        for conn in self.connections:
            conn.close()


def payload(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":")).encode("utf-8")


class DeliveryServer(ThreadingHTTPServer):
    daemon_threads=True

    def __init__(self,pool,*,before_gate=None,before_send=None,after_chunk=None):
        self.pool=pool
        self.before_gate=before_gate
        self.before_send=before_send
        self.after_chunk=after_chunk
        super().__init__(("127.0.0.1",0),DeliveryHandler)


class DeliveryHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def request_parameters(self):
        parsed=urlsplit(self.path)
        if parsed.path not in ("/catalog","/search","/export","/stream"):
            raise LookupError
        params=parse_qs(parsed.query,strict_parsing=True)
        if not {"org","release"}<=set(params) or set(params)-{"org","release","offset","limit","term"}:
            raise ValueError
        if any(len(v)!=1 for v in params.values()):
            raise ValueError
        org,ver=params["org"][0],params["release"][0]
        offset=int(params.get("offset",["0"])[0])
        limit=int(params.get("limit",["1" if parsed.path=="/stream" else "25"])[0])
        term=params.get("term",[""])[0]
        if offset<0 or not 1<=limit<=100 or parsed.path=="/stream" and limit!=1:
            raise ValueError
        return parsed.path,(org,ver,offset,limit,term)

    def respond(self,status,body=None,etag=None):
        raw=payload(body) if body is not None else b""
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","private, no-store")
        self.send_header("Content-Length",str(len(raw)))
        if etag:
            self.send_header("ETag",etag)
        self.end_headers()
        if raw:
            self.wfile.write(raw)
            self.wfile.flush()

    def do_GET(self):
        auth=self.headers.get("Authorization","").split(maxsplit=1)
        if len(auth)!=2 or auth[0]!="Bearer" or len(auth[1])>160:
            self.respond(401,{"status":"unauthenticated"})
            return
        try:
            mode,params=self.request_parameters()
        except LookupError:
            self.respond(404,{"status":"unknown_route"})
            return
        except ValueError:
            self.respond(400,{"status":"invalid_request"})
            return
        checksum=hashlib.sha256(auth[1].encode("utf-8")).hexdigest()
        if self.server.before_gate:
            self.server.before_gate(mode)
        if mode=="/stream":
            self.stream(checksum,params)
            return
        try:
            with self.server.pool.checkout() as conn:
                body=conn.execute(SQL,(checksum,*params)).fetchone()[0]
                status={"ok":200,"stale":409,"not_ready":503}[body["status"]]
                if self.server.before_send:
                    self.server.before_send(mode)
                etag='"'+hashlib.sha256(payload(body)).hexdigest()+'"' if status==200 else None
                conn.execute(EMIT,(checksum,*params[:2]))
                if etag and self.headers.get("If-None-Match")==etag:
                    self.respond(304,etag=etag)
                else:
                    self.respond(status,body,etag)
        except psycopg.errors.InsufficientPrivilege:
            self.respond(403,{"status":"denied"})
        except (BrokenPipeError,ConnectionResetError):
            return

    def stream(self,checksum,params):
        org,ver,offset,limit,term=params
        started=False
        for position in range(offset,offset+100):
            try:
                with self.server.pool.checkout() as conn:
                    value=conn.execute(SQL,(checksum,org,ver,position,limit,term)).fetchone()[0]
                    conn.execute(EMIT,(checksum,org,ver))
                    if not started:
                        if value["status"]!="ok":
                            self.respond(409 if value["status"]=="stale" else 503,value)
                            return
                        self.send_response(200)
                        self.send_header("Content-Type","application/x-ndjson")
                        self.send_header("Cache-Control","private, no-store")
                        self.end_headers()
                        started=True
                    if value["status"]!="ok" or not value["items"]:
                        self.wfile.write(payload({"status":value["status"] if value["status"]!="ok" else "end"})+b"\n")
                        self.wfile.flush()
                        return
                    self.wfile.write(payload({"status":"item","item":value["items"][0]})+b"\n")
                    self.wfile.flush()
                if self.server.after_chunk:
                    self.server.after_chunk()
            except psycopg.errors.InsufficientPrivilege:
                if not started:
                    self.respond(403,{"status":"denied"})
                else:
                    self.wfile.write(b'{"status":"denied"}\n')
                    self.wfile.flush()
                return
            except (BrokenPipeError,ConnectionResetError):
                return
