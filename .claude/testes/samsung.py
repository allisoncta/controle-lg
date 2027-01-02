#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testa o controle com uma Samsung de mentira, sem mandar nada para a rede da casa.

Uso: python3 .claude/testes/samsung.py [controle-lg.py]

A TV de mentira segue o que os projetos abertos descrevem. Passar aqui nao prova que uma
Samsung de verdade se comporta igual.
"""
import base64
import hashlib
import importlib.util
import json
import os
import socketserver
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ARQUIVO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(RAIZ, "controle-lg.py")
PASTA = tempfile.mkdtemp()
P_HTTP, P_WSS, P_PAG = 18001, 18002, 18765
os.environ.update(CONTROLE_PASTA=PASTA, CONTROLE_PORTA=str(P_PAG), CONTROLE_SAMSUNG=str(P_HTTP),
                  CONTROLE_SAMSUNG_WSS=str(P_WSS), CONTROLE_ROKU="18060", CONTROLE_TV_WSS="18003",
                  CONTROLE_TV_WS="18004", CONTROLE_SEM_NAVEGADOR="1")


class TVFalsa:
    def __init__(self):
        self.energia, self.pede, self.quadro, self.antiga = "on", True, False, False
        self.manda_lista, self.acorda_com_sinal, self.no_ar = True, True, True
        self.resposta = "espera"            # ao pedido na tela: espera, aceita, nega, some
        self.tipo, self.uuid = "Samsung SmartTV", "uuid:ABC-123"
        self.chaves, self.recebido, self.pedidos, self.abertos = {"9999"}, [], [], []
        self.conexoes = self.consultas = self.popups = 0

    def info(self):
        return {"device": {"FrameTVSupport": str(self.quadro).lower(), "OS": "Tizen", "PowerState": self.energia,
                           "TokenAuthSupport": str(self.pede).lower(), "duid": self.uuid, "modelName": "UN50AU7700",
                           "name": "[TV] Samsung 7 Series (50)", "type": self.tipo, "wifiMac": "aa:bb:cc:dd:ee:ff"},
                "type": self.tipo, "version": "2.0.25"}


tv = TVFalsa()
APPS = {"3201907018807": "Netflix", "111299001912": "YouTube", "3201910019365": "Prime Video"}


class Atende(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def json(self, codigo, d):
        b = json.dumps(d).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        self.do_GET()

    def do_GET(self):
        if not tv.no_ar:
            self.close_connection = True
            return self.connection.close()
        if self.headers.get("Upgrade"):
            return self.canal()
        if self.path == "/api/v2/":
            tv.consultas += 1
            return self.json(200, tv.info())
        app = self.path.rsplit("/", 1)[1]
        tv.pedidos.append((self.command, app))
        if app not in APPS:
            return self.json(404, {"code": 404})
        self.json(200, {"ok": True} if self.command == "POST" else {"id": app, "name": APPS[app], "running": False})

    def manda(self, d):
        b = json.dumps(d).encode()
        self.connection.sendall(b"\x81" + (bytes([len(b)]) if len(b) < 126 else b"\x7e" + struct.pack(">H", len(b))) + b)

    def canal(self):
        self.close_connection = True
        seguro = isinstance(self.connection, ssl.SSLSocket)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        assert base64.b64decode(q["name"][0]).decode() == "Controle de Casa"
        aceite = base64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"]
                                                + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.connection.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                 "Sec-WebSocket-Accept: %s\r\n\r\n" % aceite).encode())
        tv.conexoes += 1
        tv.abertos.append(self.connection)
        try:
            self.conversa(seguro, q.get("token", [""])[0])
        except (OSError, struct.error):
            pass

    def conversa(self, seguro, chave):
        dados = {"clients": [], "id": "x"}
        if tv.pede and chave not in tv.chaves:
            tv.popups += 1
            tv.resposta = "espera"
            while tv.resposta == "espera":
                time.sleep(0.05)
            if tv.resposta == "nega":
                return self.manda({"event": "ms.channel.unauthorized"})
            if tv.resposta == "some":
                return self.manda({"event": "ms.channel.timeOut"})
            tv.chaves.add("12345")
            dados["token"] = "12345"
        assert seguro or not tv.pede
        self.manda({"event": "ed.edenTV.update", "data": {}})
        self.manda({"event": "ms.channel.connect", "data": dados})
        f = self.rfile
        while True:
            a, b = f.read(2)
            n = b & 127
            n = struct.unpack(">H", f.read(2))[0] if n == 126 else n
            m = f.read(4)
            corpo = bytes(x ^ m[i & 3] for i, x in enumerate(f.read(n)))
            if a & 15 == 9:
                self.connection.sendall(bytes([0x8A, len(corpo)]) + corpo)
            if a & 15 != 1:
                continue
            d = json.loads(corpo)
            p = d["params"]
            tv.recebido.append(p)
            if tv.antiga and d["method"] == "ms.remote.control":
                self.manda({"event": "ms.error", "data": {"message": "unrecognized method value : ms.remote.control"}})
            if p.get("event") == "ed.installedApp.get" and tv.manda_lista:
                self.manda({"event": "ed.installedApp.get", "data": {"data": [
                    {"appId": "111299001912", "app_type": 2, "name": "YouTube"},
                    {"appId": "3201907018807", "app_type": 2, "name": "Netflix"},
                    {"appId": "org.tizen.browser", "app_type": 4, "name": "Internet"}]}})
            if p.get("DataOfCmd") == "KEY_POWER" and p["Cmd"] in ("Click", "Release"):
                tv.energia = "standby" if tv.energia == "on" else "on"


class Servidor(socketserver.ThreadingTCPServer):
    allow_reuse_address = daemon_threads = True

    def handle_error(self, *a):
        pass


pem = os.path.join(PASTA, "tv.pem")
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=SmartViewSDK",
                "-days", "2", "-keyout", pem, "-out", pem + ".crt"], check=True, capture_output=True)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(pem + ".crt", pem)
claro, cifrado = Servidor(("127.0.0.1", P_HTTP), Atende), Servidor(("127.0.0.1", P_WSS), Atende)
cifrado.socket = ctx.wrap_socket(cifrado.socket, server_side=True)
for x in (claro, cifrado):
    threading.Thread(target=x.serve_forever, daemon=True).start()

sys.dont_write_bytecode = True
esp = importlib.util.spec_from_file_location("controle", ARQUIVO)
c = importlib.util.module_from_spec(esp)
esp.loader.exec_module(c)

# Nada sai para a rede: perguntas gerais, varredura e chamado de ligar sao respondidos aqui.
sinais, varridas, responde = [], [], [True]


def ssdp(tipo, espera):
    if "RenderingControl" in tipo and responde[0]:
        yield "127.0.0.1", "HTTP/1.1 200 OK\r\nSERVER: SHP, UPnP/1.0, Samsung UPnP SDK/1.0\r\n"


def acordar(macs, ip):
    sinais.append(list(macs))
    if tv.acorda_com_sinal and len(sinais) >= 2:
        tv.no_ar, tv.energia = True, "on"
    return 12, ""


def varrer(teste, alvos):
    varridas.append(teste.__name__)
    return [teste("127.0.0.1")] if teste.__name__ == "_testar_samsung" else []


c.Uso.FOLGA = 4
c._perguntar_ssdp, c.acordar, c.varrer, c.meu_ip = ssdp, acordar, varrer, lambda: "192.168.0.9"

falhas = []


def ok(nome, valor, detalhe=""):
    print(("  ok    " if valor else "  FALHA ") + nome + ("" if valor else "  -> %s" % (detalhe,)))
    if not valor:
        falhas.append(nome)


def espera(f, s=8):
    fim = time.time() + s
    while time.time() < fim:
        if f():
            return True
        time.sleep(0.05)
    return False


serv = c.Servidor(("127.0.0.1", P_PAG), c.Pedido)
serv.gerente = g = c.Gerente(None)
threading.Thread(target=serv.serve_forever, daemon=True).start()


def api(pedido, **d):
    try:
        with urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/api/%s" % (P_PAG, pedido),
                                    json.dumps(d).encode(), {"X-Controle": "1"}), timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.load(e)


def estado():
    with urllib.request.urlopen("http://127.0.0.1:%d/api/estado" % P_PAG, timeout=5) as r:
        return json.load(r)


aberta = [True]                             # a pagina aberta pergunta o estado sem parar


def pagina():
    while True:
        if aberta[0]:
            estado()
        time.sleep(0.5)


threading.Thread(target=pagina, daemon=True).start()
sit = lambda: (estado()["tv"] or {}).get("situacao")
teclas = lambda: [p["DataOfCmd"] for p in tv.recebido if p.get("TypeOfRemote") == "SendRemoteKey"]

print("Achar e autorizar")
ok("aparece sozinha e com a marca certa", espera(lambda: estado()["aparelhos"]) and estado()["aparelhos"][0]["info"] == "Samsung · 127.0.0.1", estado()["aparelhos"])
ok("nome limpo", estado()["aparelhos"][0]["nome"] == "Samsung 7 Series (50)", estado()["aparelhos"][0])
ok("achar pela pergunta geral nao varre a rede atras da Samsung", "_testar_samsung" not in varridas, varridas)
ok("avisa para aceitar na TV", espera(lambda: sit() == "autorizar"), sit())
tv.resposta = "aceita"
ok("conecta depois de aceitar", espera(lambda: sit() == "conectada"), sit())
ok("guarda a chave e o endereco de rede", g.cfg.tvs[0].get("chave") == "12345" and g.cfg.tvs[0].get("macs") == ["aabbccddeeff"], g.cfg.tvs)
ok("marca salva no arquivo", json.load(open(os.path.join(PASTA, "config.json")))["tvs"][0]["marca"] == "samsung")
ok("nao oferece o desenho do controle da LG", estado()["aparelhos"][0]["modelo"] is None)

print("Botoes, apps e texto")
ok("lista de apps", espera(lambda: [a["nome"] for a in estado()["tv"]["apps"]] == ["Internet", "Netflix", "YouTube"]), estado()["tv"]["apps"])
tv.recebido.clear()
for b in estado()["tv"]["botoes"]:
    r = api("botao", nome=b)
    if r.get("erro"):
        ok("botao " + b, False, r)
espera(lambda: len(teclas()) == len(c.Samsung.TECLAS))
ok("todos os %d botoes chegam, na ordem" % len(c.Samsung.TECLAS), teclas() == ["KEY_" + x for x in c.Samsung.TECLAS.values()], teclas())
ok("botao que nao existe avisa", "erro" in api("botao", nome="SEARCH"))
tv.recebido.clear(); tv.pedidos.clear()
api("app", id="3201907018807")
ok("abre app", ("POST", "3201907018807") in tv.pedidos)
api("app", id="org.tizen.browser")
ok("app que a TV nao abre por um caminho vai pelo outro", espera(lambda: any(p.get("data", {}).get("action_type") == "NATIVE_LAUNCH" for p in tv.recebido)), tv.recebido)
ok("recusa endereco estranho no lugar do app", "erro" in api("app", id="../../x"))
api("app", id="com.webos.app.livetv")
api("entrada", id="KEY_HDMI")
ok("TV ao vivo e HDMI", espera(lambda: teclas() == ["KEY_TV", "KEY_HDMI"]), teclas())
ok("entrada desconhecida avisa", "erro" in api("entrada", id="KEY_POWER"))
tv.recebido.clear()
api("texto", texto="Olá"); api("texto", texto=" mundo"); api("apagar", n=2); api("confirmar")
txt = lambda: [base64.b64decode(p["Cmd"]).decode() for p in tv.recebido if p.get("TypeOfRemote") == "SendInputString"]
ok("texto com acento, juntar e apagar", espera(lambda: tv.recebido and tv.recebido[-1].get("TypeOfRemote") == "SendInputEnd") and txt() == ["Olá", "Olá mundo", "Olá mun"], txt())

print("Voz")
tv.recebido.clear()
r = api("falar", texto="aumenta 5 o volume")
ok("aumenta 5 o volume", espera(lambda: teclas() == ["KEY_VOLUP"] * 5), (r, teclas()))
ok("volume exato explica o que da para fazer", "aumenta 5" in api("falar", texto="volume em 10").get("erro", ""))
tv.recebido.clear(); tv.pedidos.clear()
r = api("falar", texto="abre a netflix")
ok("abre a netflix", ("POST", "3201907018807") in tv.pedidos, r)
r = api("falar", texto="canal 5 ponto 1")
ok("canal 5.1", espera(lambda: teclas() == ["KEY_5", "KEY_PLUS100", "KEY_1", "KEY_ENTER"]), (r, teclas()))
r = api("falar", texto="desliga a samsung")
ok("desliga a samsung", espera(lambda: tv.energia == "standby"), r)

print("Ligar, desligar e em espera")
ok("aparece como desligada", espera(lambda: sit() == "desligada", 3), sit())
n = tv.conexoes
time.sleep(7)
ok("em espera, nao abre a conversa (isso ligaria algumas TVs)", tv.conexoes == n and tv.energia == "standby", (tv.conexoes, n))
r = api("energia")
ok("liga pela rede e reconecta sem pedir de novo", espera(lambda: sit() == "conectada", 15) and tv.popups == 1, (r, sit(), tv.popups))
ok("chama com o endereco certo", bool(sinais) and sinais[-1] == ["aabbccddeeff"], sinais)
tv.energia, tv.acorda_com_sinal = "standby", False
ok("percebe quando desligam pelo controle dela", espera(lambda: sit() == "desligada", 9), sit())
api("energia")
ok("se o chamado nao basta, aperta o botao por dentro, uma vez so", espera(lambda: sit() == "conectada", 20) and tv.energia == "on", (sit(), tv.energia))
tv.quadro = True
g.tv()._quadro_tv = True
tv.recebido.clear()
api("energia")
ok("The Frame: segura o botao para desligar", espera(lambda: tv.energia == "standby", 9) and [p["Cmd"] for p in tv.recebido if p.get("DataOfCmd") == "KEY_POWER"] == ["Press"] * 40 + ["Release"], len(tv.recebido))
time.sleep(5)
ok("desligar logo depois de ligar vale: ela nao religa", tv.energia == "standby")
tv.quadro, tv.energia = False, "on"
ok("volta sozinha", espera(lambda: sit() == "conectada", 14), sit())

print("Rede quieta com a pagina fechada")
aberta[0] = False
time.sleep(c.USO.FOLGA + 6)      # termina o que ja tinha comecado
a = tv.consultas
time.sleep(8)
ok("nenhuma pergunta com a pagina fechada", tv.consultas == a, tv.consultas - a)
aberta[0] = True

print("Pedido pelo relogio, com a pagina fechada")
espera(lambda: sit() == "conectada", 14)
tv.energia = "standby"
ok("a TV dorme com a pagina aberta", espera(lambda: sit() == "desligada", 14), sit())
aberta[0] = False
time.sleep(0.6)
c.USO._visto = 0
time.sleep(5)
tv.energia = "on"                           # ligaram pelo controle dela
tv.recebido.clear()
r = api("falar", texto="aumenta 2 o volume da samsung", central=True)
ok("nao responde com a situacao velha", espera(lambda: teclas() == ["KEY_VOLUP"] * 2), (r, teclas()))
aberta[0] = True

print("Recusas")
tv.chaves.clear()
g.tv()._recomecar()
ok("chave que nao vale mais pede de novo", espera(lambda: sit() == "autorizar"), sit())
tv.resposta = "nega"
ok("recusada na TV: explica o caminho", espera(lambda: sit() == "negado") and "Permitir" in estado()["tv"]["recado"], sit())
n = tv.popups
time.sleep(5)
ok("nao fica repetindo o pedido na tela da TV", tv.popups == n, tv.popups - n)
api("tentar")
espera(lambda: sit() == "autorizar")
tv.resposta = "some"
ok("pedido ignorado tambem para", espera(lambda: sit() == "negado"), sit())
api("tentar")
espera(lambda: sit() == "autorizar")
tv.resposta = "aceita"
ok("tentar de novo conecta", espera(lambda: sit() == "conectada"), sit())
tv.antiga = True
api("botao", nome="UP")
ok("modelo antigo: explica", espera(lambda: sit() == "negado") and "2016" in estado()["tv"]["recado"], sit())
tv.antiga = False

print("Outros casos")
api("remover", id=estado()["ativo"])
tv.pede, tv.manda_lista = False, False
ok("adicionar pelo endereco reconhece a marca", "erro" not in api("adicionar", ip="127.0.0.1") and estado()["tv"]["marca"] == "samsung", estado()["tv"])
ok("lista de apps perguntando um a um", espera(lambda: [a["nome"] for a in estado()["tv"]["apps"]] == ["Netflix", "YouTube", "Prime Video"], 12), estado()["tv"]["apps"])
api("remover", id=estado()["ativo"])
cifrado.shutdown(); cifrado.server_close()
api("adicionar", ip="127.0.0.1")
ok("as de 2016, sem conexao cifrada", espera(lambda: sit() == "conectada"), sit())
api("remover", id=estado()["ativo"])
varridas.clear(); responde[0] = False
api("procurar", completa=True)
ok("busca completa testa a rede", espera(lambda: "_testar_samsung" in varridas and estado()["achadas"]), varridas)
tv.tipo = "Samsung Refrigerator"
ok("geladeira da marca nao vira TV", c._testar_samsung("127.0.0.1") is None)

print("\n%s" % ("TUDO CERTO" if not falhas else "FALHAS: %s" % falhas))
os._exit(1 if falhas else 0)
