#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testa o botao "Ver de fora de casa" sem Tailscale e sem outro celular.

Uso: python3 .claude/testes/fora.py [--abrir]     (--abrir deixa a pagina aberta para olhar)

A Internet de Casa de verdade faz o papel do celular que fica em casa, neste computador.
"""
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PASTA = tempfile.mkdtemp()
P_PAG, P_FORA = 18775, 18770
os.environ.update(CONTROLE_PASTA=PASTA, CONTROLE_PORTA=str(P_PAG), CONTROLE_TAILSCALE="127.0.0.0/8",
                  CONTROLE_INTERNET=os.path.join(RAIZ, "internet-de-casa.py"), INTERNET_PORTA=str(P_FORA),
                  INTERNET_PASTA=PASTA)
sys.dont_write_bytecode = True


def carregar(nome, arquivo):
    esp = importlib.util.spec_from_file_location(nome, os.path.join(RAIZ, arquivo))
    m = importlib.util.module_from_spec(esp)
    esp.loader.exec_module(m)
    return m


c, net = carregar("controle", "controle-lg.py"), carregar("internet", "internet-de-casa.py")
c.procurar_tvs = lambda completa=False: []
falhas = []


def ok(nome, valor, detalhe=""):
    print(("  ok    " if valor else "  FALHA ") + nome + ("" if valor else "  -> %s" % (detalhe,)))
    if not valor:
        falhas.append(nome)


def api(**d):
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:%d/api/fora" % P_PAG, json.dumps(d).encode(),
                                                      {"X-Controle": "1"}), timeout=30).close()
        return ""
    except urllib.error.HTTPError as e:
        return json.load(e)["erro"]


serv = c.Servidor(("127.0.0.1", P_PAG), c.Pedido)
serv.gerente = c.Gerente(None)
threading.Thread(target=serv.serve_forever, daemon=True).start()

ok("sem Tailscale neste computador, ele percebe", c.tailscale_ligado() is False, c.tailscale_ligado())
real = c.REDE_TAILSCALE
c.REDE_TAILSCALE = c.ipaddress.ip_network("100.64.0.0/10")
for bom in ("100.64.0.10", "100.64.0.10:8770", "http://100.64.0.10:8770", " http://100.64.0.10:8770/ "):
    ok("aceita %r" % bom, c.endereco_de_fora(bom) == "http://100.64.0.10:8770/")
for ruim in ("192.168.0.1", "100.200.0.1", "google.com", "100.64.0.10:99999", "100.64.0.10/x", "100.64.0.999", "http://100.64.0.10@x.com"):
    try:
        ok("recusa %r" % ruim, False, c.endereco_de_fora(ruim))
    except c.Falha:
        ok("recusa %r" % ruim, True)
c.REDE_TAILSCALE = real

ok("sem endereco, pede", "Falta o endereço" in api())
c.tailscale_ligado = lambda: True
e = api(endereco="127.0.0.2:%d" % P_FORA)
ok("programa fechado la: diz o que digitar", e == c.FORA_FECHADA, e)
ok("endereco fica guardado", json.load(open(os.path.join(PASTA, "config.json")))["fora"] == "http://127.0.0.2:%d/" % P_FORA)
c.tailscale_ligado = lambda: False
ok("Tailscale desligado aqui", api() == c.FORA_DESLIGADO)

# o celular de casa, com a pagina protegida por senha
casa = ThreadingHTTPServer(("127.0.0.2", P_FORA), net.Pedido)
h = net.Historico()
casa.daemon_threads, casa.remoto, casa.porteiro = True, True, net.Porteiro(h)
casa.medidor = casa.modem = type("Parado", (), {"estado": lambda self: {}})()
casa.porteiro.ligar("senha-de-teste")
threading.Thread(target=casa.serve_forever, daemon=True).start()
c.tailscale_ligado = lambda: True
ok("com tudo ligado, abre", api() == "", api())
r = urllib.request.urlopen(urllib.request.Request("http://127.0.0.2:%d/api/abrir" % P_FORA, b'{"senha": "senha-de-teste"}', {"X-Internet": "1"}))
# com Strict, o navegador esconde a entrada guardada quando a pagina e aberta pelo botao, e a senha e pedida toda vez
ok("a senha fica lembrada ao abrir pelo botao", "SameSite=Lax" in r.headers["Set-Cookie"], r.headers["Set-Cookie"].split(";")[1:])
c.tailscale_ligado = lambda: None
ok("sem conseguir saber do Tailscale, tenta mesmo assim", api() == "")

mudo = socket.create_server(("127.0.0.3", P_FORA))      # recebe e nunca responde
for ligado, esperado, limite in ((False, c.FORA_DESLIGADO, 6), (True, c.FORA_MUDO, 13)):
    c.tailscale_ligado = lambda v=ligado: v
    t = time.time()
    e = api(endereco="127.0.0.3:%d" % P_FORA)
    ok("sem resposta, Tailscale %s: avisa em ate %d s" % ("ligado" if ligado else "desligado", limite), e == esperado and time.time() - t < limite, (e, time.time() - t))


class Outro(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.server.bom else 404)
        self.end_headers()
        self.wfile.write(b"outra pagina")

    def log_message(self, *a):
        pass


outro = ThreadingHTTPServer(("127.0.0.4", P_FORA), Outro)
threading.Thread(target=outro.serve_forever, daemon=True).start()
for outro.bom in (True, False):
    e = api(endereco="127.0.0.4:%d" % P_FORA)
    ok("outra coisa nesse endereco (%s)" % ("pagina" if outro.bom else "erro"), e == c.OUTRA_COISA, e)

print("\n%s" % ("TUDO CERTO" if not falhas else "FALHAS: %s" % falhas))
if "--abrir" in sys.argv:
    serv.gerente.cfg.fora = ""
    print("Aberto em http://127.0.0.1:%d/" % P_PAG, flush=True)
    time.sleep(40)
os._exit(1 if falhas else 0)
