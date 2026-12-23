"""A small in-memory stand-in for the parts of the Zabbix 7.0 API that the playbooks use."""
import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "test-token"
PATH = "/zabbix/api_jsonrpc.php"


class MockZabbix:
    def __init__(self, certfile):
        self.groups = {"Linux servers": "2", "Databases": "3"}
        self.templates = {"Linux by Zabbix agent": "10", "Apache by HTTP": "11"}
        self.proxies = {"proxy01.example.com": "20"}
        self.hosts = {}
        self.writes = []
        self.next_id = 100
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                body = {"jsonrpc": "2.0", "id": request["id"]}
                method = request["method"]
                authorised = self.headers.get("Authorization") == f"Bearer {TOKEN}"
                if self.path != PATH:
                    self.send_error(404)
                    return
                if method != "apiinfo.version" and not authorised:
                    body["error"] = {"code": -32602, "message": "Invalid params.", "data": "Not authorized."}
                else:
                    try:
                        body["result"] = mock.call(method, request["params"])
                    except KeyError as error:
                        body["error"] = {"code": -32601, "message": "Mock error", "data": str(error)}
                payload = json.dumps(body).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certfile)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"https://127.0.0.1:{self.server.server_port}/zabbix/"

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def new_id(self):
        self.next_id += 1
        return str(self.next_id)

    def call(self, method, params):
        if method.split(".")[1] in ("create", "update", "delete"):
            self.writes.append((method, params))
        return getattr(self, method.replace(".", "_"))(params)

    def __getattr__(self, name):
        raise KeyError(name)

    @staticmethod
    def by_name(table, key, wanted):
        wanted = [wanted] if isinstance(wanted, str) else wanted
        return [{key: table[name], "name": name} for name in wanted if name in table]

    def host_for(self, hostids):
        hostid = hostids[0] if isinstance(hostids, list) else hostids
        return next(h for h in self.hosts.values() if h["hostid"] == hostid)

    def apiinfo_version(self, params):
        return "7.0.0"

    def hostgroup_get(self, params):
        if "hostids" in params:
            return [dict(g) for g in self.host_for(params["hostids"])["groups"]]
        found = self.by_name(self.groups, "groupid", params["filter"]["name"])
        return [{"groupid": g["groupid"]} for g in found]

    def template_get(self, params):
        if "hostids" in params:
            return [dict(t) for t in self.host_for(params["hostids"])["templates"]]
        return self.by_name(self.templates, "templateid", params["filter"]["host"])

    def proxy_get(self, params):
        return self.by_name(self.proxies, "proxyid", params["filter"]["name"])

    def host_get(self, params):
        if "hostids" in params:
            return [self.host_for(params["hostids"])]
        wanted = params["filter"]["host"]
        wanted = [wanted] if isinstance(wanted, str) else wanted
        return [self.hosts[name] for name in wanted if name in self.hosts]

    def hostinterface_get(self, params):
        return self.host_for(params["hostids"])["interfaces"]

    def host_create(self, params):
        host = {"hostid": self.new_id(), "name": params["host"], "flags": "0", "status": "0",
                "proxyid": "0", "proxy_groupid": "0", "monitored_by": "0", "description": "",
                "tls_connect": "1", "tls_accept": "1", "inventory": [], "inventory_mode": "-1",
                "templates": [], "macros": [], "tags": [], "interfaces": [], "groups": []}
        self.hosts[params["host"]] = host
        self.apply(host, params)
        return {"hostids": [host["hostid"]]}

    def host_update(self, params):
        host = self.host_for(params["hostid"])
        self.apply(host, {k: v for k, v in params.items() if k != "hostid"})
        return {"hostids": [host["hostid"]]}

    def host_delete(self, params):
        del self.hosts[self.host_for(params)["host"]]
        return {"hostids": params}

    def apply(self, host, params):
        """Store values the way Zabbix returns them: as strings, without the write-only key."""
        for key, value in params.items():
            if key == "interfaces":
                host[key] = [{"interfaceid": self.new_id(), "hostid": host["hostid"],
                              **{k: v if k == "details" else str(v) for k, v in i.items()}}
                             for i in value]
            elif key == "macros":
                host[key] = [{"hostmacroid": self.new_id(), "hostid": host["hostid"], **m} for m in value]
            elif key not in ("tls_psk", "tls_psk_identity", "templates_clear"):
                host[key] = str(value) if isinstance(value, int) else value
