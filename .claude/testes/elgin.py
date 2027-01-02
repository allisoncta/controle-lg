#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testa o controle com um ar Elgin (modulo Tuya) e uma nuvem de mentira, tudo dentro deste computador.

Uso: python3 .claude/testes/elgin.py [controle-lg.py]

O ar de mentira segue o que os projetos abertos descrevem. Passar aqui nao prova que o ar de
verdade se comporta igual.
"""
import hashlib
import hmac
import importlib.util
import json
import os
import re
import socket
import struct
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.dont_write_bytecode = True
RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ARQUIVO = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(RAIZ, "controle-lg.py")
PASTA = tempfile.mkdtemp()
P_AR, P_NUVEM, P_PAG, P_AVISO = 17668, 17080, 17765, 17667
os.environ.update(CONTROLE_PASTA=PASTA, CONTROLE_PORTA=str(P_PAG), CONTROLE_TUYA=str(P_AR),
                  CONTROLE_TUYA_NUVEM="http://127.0.0.1:%d" % P_NUVEM, CONTROLE_TUYA_AVISOS=str(P_AVISO),
                  CONTROLE_TUYA_ESCUTA="1.5", CONTROLE_SEM_NAVEGADOR="1")
spec = importlib.util.spec_from_file_location("c", ARQUIVO)
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)

IDENT, CHAVE = "eb0123456789abcdefgh", "k'3<x$P}9a~bC&d0"      # inventados
ACCESS, SEGREDO = "abcdefghij0123456789", "0123456789abcdef0123456789abcdef"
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
        time.sleep(0.1)
    return False


class ArFalso:
    """Um ar que fala 3.3, 3.4 ou 3.5. Monta e confere as mensagens por conta propria."""

    def __init__(self):
        self.versao, self.chave, self.no_ar = "3.4", CHAVE.encode(), True
        self.exigente = False           # modulo 3.3 que so responde do outro jeito
        self.recusa = False
        self.valores = {"1": False, "2": 230, "3": 265, "4": "cold", "5": "auto", "13": True, "19": "C", "20": 0,
                        "102": False, "103": False, "104": False, "105": False, "106": True, "107": 0, "108": 1}
        self.abertas = self.conexoes = self.leituras = 0
        self.mudancas = []
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", P_AR))
        s.listen(8)
        threading.Thread(target=self._porta, args=(s,), daemon=True).start()

    def _porta(self, s):
        while True:
            k, _ = s.accept()
            if not self.no_ar:
                k.close()
                continue
            self.conexoes += 1
            threading.Thread(target=self._conversa, args=(k,), daemon=True).start()

    def _conversa(self, k):
        self.abertas += 1
        try:
            self._atender(k)
        except (OSError, ValueError, AssertionError, struct.error):
            pass
        finally:
            self.abertas -= 1
            k.close()

    def _atender(self, k):
        v, chave, f, minha, n = self.versao, self.chave, k.makefile("rb"), b"", 50
        vazio = v.encode() + bytes(12)

        def mandar(cmd, d, topo=False, cod=0):
            nonlocal n
            n += 1
            if v == "3.5":
                d = struct.pack(">I", cod) + (vazio if topo else b"") + d
                h, iv = struct.pack(">HIII", 0, n, cmd, len(d) + 28), os.urandom(12)
                x, selo = c.AES(chave).gcm(iv, d, h)
                return k.sendall(b"\0\0\x66\x99" + h + iv + x + selo + b"\0\0\x99\x66")
            if v == "3.4":
                d = c.AES(chave).fechar((vazio if topo else b"") + d)
            elif d:
                d = (vazio if topo else b"") + c.AES(chave).fechar(d)
            d = struct.pack(">I", cod) + d
            m = struct.pack(">IIII", 0x55AA, n, cmd, len(d) + (8 if v == "3.3" else 36)) + d
            m += struct.pack(">I", zlib.crc32(m)) if v == "3.3" else hmac.new(chave, m, hashlib.sha256).digest()
            # em pedacos, com um resto de lixo antes: a rede nao entrega tudo de uma vez
            k.sendall(m[:9])
            time.sleep(0.005)
            k.sendall(m[9:] + b"\0\0\xaa\x55")

        while True:
            h = f.read(4)
            if len(h) < 4:
                return
            if v == "3.5":
                assert h == b"\0\0\x66\x99"
                h = f.read(14)
                _, _, cmd, tam = struct.unpack(">HIII", h)
                b = f.read(tam + 4)
                d, selo = c.AES(chave).gcm(b[:12], b[12:-20], h, abrindo=True)
                assert selo == b[-20:-4] and b[-4:] == b"\0\0\x99\x66"
            else:
                assert h == b"\0\0\x55\xaa"
                h += f.read(12)
                _, _, cmd, tam = struct.unpack(">IIII", h)
                b = f.read(tam)
                selo = b[-8:-4] if v == "3.3" else b[-36:-4]
                d = b[:-8] if v == "3.3" else b[:-36]
                assert selo == (struct.pack(">I", zlib.crc32(h + d)) if v == "3.3"
                                else hmac.new(chave, h + d, hashlib.sha256).digest())
                if v == "3.3" and cmd in (7, 13):
                    assert d[:15] == vazio
                    d = d[15:]
                d = c.AES(chave).abrir(d)
            if v != "3.3" and cmd in (7, 13):
                assert d[:15] == vazio
                d = d[15:]
            if cmd == 3:
                minha, dele = os.urandom(16), d
                mandar(4, minha + hmac.new(self.chave, dele, hashlib.sha256).digest())
            elif cmd == 5:
                assert d == hmac.new(self.chave, minha, hashlib.sha256).digest()
                nova = bytes(a ^ b for a, b in zip(dele, minha))
                chave = c.AES(self.chave).fechar(nova, completa=False) if v == "3.4" \
                    else c.AES(self.chave).gcm(dele[:12], nova)[0]
            elif cmd == (10 if v == "3.3" else 16):
                assert v == "3.3" or chave != self.chave
                self.leituras += 1
                if self.exigente:
                    mandar(cmd, b"json obj data unvalid")
                else:
                    mandar(cmd, json.dumps({"dps": self.valores}).encode())
            elif cmd == 13 and v == "3.3":
                mandar(13, b"")
                mandar(8, json.dumps({"dps": self.valores}).encode(), True)
            elif cmd == (7 if v == "3.3" else 13):
                d = json.loads(d)
                novos = d["dps"] if v == "3.3" else d["data"]["dps"]
                if self.recusa:
                    mandar(cmd, b"", cod=1)
                    continue
                self.mudancas.append(novos)
                self.valores.update(novos)
                mandar(cmd, b"")
                corpo = {"dps": novos} if v == "3.3" else {"protocol": 4, "t": 1, "data": {"dps": novos}}
                mandar(8, json.dumps(corpo).encode(), True)


ar = ArFalso()


class Nuvem(BaseHTTPRequestHandler):
    """A nuvem da Tuya, com a assinatura conferida."""
    modo, pedidos = "normal", []
    categoria = "kt"

    def log_message(self, *a):
        pass

    def do_GET(self):
        h, passe = self.headers, self.headers.get("access_token") or ""
        self.pedidos.append((self.path, dict(h)))
        certo = hmac.new(SEGREDO.encode(), (ACCESS + passe + h["t"] + "GET\n" + hashlib.sha256(b"").hexdigest()
                                            + "\n\n" + self.path).encode(), hashlib.sha256).hexdigest().upper()
        r = {"success": True}
        if h["client_id"] != ACCESS or h["sign"] != certo:
            r = {"success": False, "code": 1004, "msg": "sign invalid"}
        elif self.modo == "sem-permissao":
            r = {"success": False, "code": 28841002, "msg": "expired"}
        elif self.path == "/v1.0/token?grant_type=1":
            r["result"] = {"access_token": "passe1", "uid": "u"}
        elif passe != "passe1":
            r = {"success": False, "code": 1010}
        elif self.path.startswith("/v1.0/iot-01/associated-users/devices?"):
            tomada = {"id": "tomada0000000000", "category": "cz", "name": "Tomada", "local_key": "x" * 16}
            meu = {"id": IDENT, "category": self.categoria, "name": "Smart air conditioner", "local_key": CHAVE}
            if self.modo == "vazia":
                r["result"] = {"devices": [], "has_more": False}
            elif "last_row_key" in self.path:
                r["result"] = {"devices": [meu], "has_more": False}
            else:
                r["result"] = {"devices": [tomada], "has_more": True, "last_row_key": "aaa"}
        elif self.path == "/v2.0/cloud/thing/%s/model" % IDENT and self.modo != "sem-lista":
            b = {"type": "bool"}
            lista = [(1, "switch", b), (2, "temp_set", {"type": "value", "min": 160, "max": 320, "scale": 1, "step": 10}),
                     (3, "temp_current", {"type": "value", "min": 0, "max": 500, "scale": 1}),
                     (4, "mode", {"type": "enum", "range": ["cold", "wet", "wind", "auto"]}),
                     (5, "windspeed", {"type": "enum", "range": ["auto", "mute", "low", "mid", "high"]}),
                     (13, "light", b), (102, "sleep", b), (103, "clean", b), (104, "fangmei", b), (105, "swing", b),
                     (106, "health", b), (107, "fault", {"type": "bitmap"}), (108, "type", {"type": "bitmap"})]
            r["result"] = {"model": json.dumps({"services": [{"properties": [
                {"abilityId": i, "code": k, "typeSpec": t} for i, k, t in lista]}]})}
        else:
            r = {"success": False, "code": 2001}
        b = json.dumps(r).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", P_NUVEM), Nuvem).serve_forever, daemon=True).start()

# nada sai deste computador
anuncia, varridas = [True], []
c.procurar_tvs = lambda completa=False: []


def varrer(teste, alvos):
    varridas.append(len(alvos))
    return [a for a in [teste("127.0.0.1")] if a]


c.varrer, c.meu_ip = varrer, lambda: "192.168.0.77"


def anunciar():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    while True:
        time.sleep(0.4)
        if anuncia[0] and ar.no_ar:
            d = json.dumps({"ip": "127.0.0.1", "gwId": IDENT, "version": ar.versao}).encode()
            if ar.versao == "3.5":
                m = c.tuya_lacrar(c.TUYA_CHAVE_AVISO, 0, 0x13, b"\0\0\0\0" + d)
            else:
                d = b"\0\0\0\0" + c.AES(c.TUYA_CHAVE_AVISO).fechar(d)
                m = struct.pack(">IIII", 0x55AA, 0, 0x13, len(d) + 8) + d
                m += struct.pack(">I", zlib.crc32(m)) + b"\0\0\xaa\x55"
            s.sendto(b"lixo", ("127.0.0.1", P_AVISO))
            s.sendto(m, ("127.0.0.1", P_AVISO))


threading.Thread(target=anunciar, daemon=True).start()

g = c.Gerente()
servidor = c.Servidor(("127.0.0.1", P_PAG), c.Pedido) if hasattr(c, "Servidor") else ThreadingHTTPServer(("127.0.0.1", P_PAG), c.Pedido)
servidor.gerente = g
threading.Thread(target=servidor.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d" % P_PAG
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
aberta = [True]


def api(pedido, **d):
    r = urllib.request.Request(BASE + "/api/" + pedido, json.dumps(d).encode(), {"X-Controle": "1", "Content-Type": "application/json"})
    try:
        return json.loads(LOCAL.open(r, timeout=60).read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


def estado():
    return json.loads(LOCAL.open(BASE + "/api/estado", timeout=10).read())


def pagina():
    while True:
        if aberta[0]:
            estado()
        time.sleep(0.5)


threading.Thread(target=pagina, daemon=True).start()
do_ar = lambda: estado()["ar"] or {}

print("Cifra (numeros dos documentos oficiais)")
h = bytes.fromhex
aes = c.AES(bytes(range(16)))
ok("AES-128 (FIPS 197)", aes.fechar(h("00112233445566778899aabbccddeeff"), False).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a")
ok("ida e volta", all(aes.abrir(aes.fechar(bytes(range(n)))) == bytes(range(n)) for n in range(50)))
claro = h("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b39")
x, selo = c.AES(h("feffe9928665731c6d6a8f9467308308")).gcm(h("cafebabefacedbaddecaf888"), claro, h("feedfacedeadbeeffeedfacedeadbeefabaddad2"))
ok("AES-GCM (caso 4)", x.hex() == "42831ec2217774244b7221b784d0d49ce3aa212f2c02a4e035c17e2329aca12e21d514b25466931c7d8f6a5aac84aa05"
   "1ba30b396a0aac973d58e091" and selo.hex() == "5bc94fbc3221a5db94fae95ae7121a47", (x.hex(), selo.hex()))

print("Buscar a chave")
ok("codigo mal copiado: explica", "Access ID" in api("el_conectar", id="abc", segredo="x").get("erro", ""))
ok("segredo errado: explica", "não reconheceu" in api("el_conectar", id=ACCESS, segredo="f" * 32).get("erro", ""))
Nuvem.modo = "sem-permissao"
ok("sem permissao: explica", "IoT Core" in api("el_conectar", id=ACCESS, segredo=SEGREDO).get("erro", ""))
Nuvem.modo = "vazia"
ok("projeto sem o ar: explica", "Link App Account" in api("el_conectar", id=ACCESS, segredo=SEGREDO).get("erro", ""))
ok("ate aqui nada entrou na lista", not estado()["aparelhos"] and not estado()["el"])
Nuvem.modo = "normal"
r = api("el_conectar", id=" %s " % ACCESS, segredo=SEGREDO + "\n")
e = estado()
ok("conecta e escolhe o ar", "erro" not in r and e["ativo"] == "ar:" + IDENT and e["el"], r)
ok("so o ar entra, a tomada nao", [(a["nome"], a["info"], a["modelo"]) for a in e["aparelhos"]] == [("Ar Elgin", "Ar-condicionado Elgin", None)], e["aparelhos"])
salvo = open(os.path.join(PASTA, "config.json")).read()
ok("os dois codigos nao ficam guardados", ACCESS not in salvo and SEGREDO not in salvo and CHAVE in json.dumps(json.loads(salvo)))
ok("o segredo nunca vai pela internet", not any(SEGREDO in json.dumps(p) for p in Nuvem.pedidos))
ok("a chave nao vai para a pagina", CHAVE not in json.dumps(estado()) and "k'3<" not in json.dumps(estado()))

for versao in ("3.4", "3.5", "3.3"):
    print("Protocolo " + versao)
    ar.versao = versao
    g.el.soltar()
    api("tentar")
    ok("le o ar", espera(lambda: do_ar().get("pronto")), do_ar())
    e = do_ar()
    ok("temperaturas", (e["alvo"], e["ambiente"], e["min"], e["max"], e["passo"]) == (23, 26.5, 16, 32, 1), e)
    ok("modos e ventos que ele informa", e["modos"] == ["COOL", "AIR_DRY", "FAN", "AUTO"] and e["ventos"] == ["AUTO", "SLOW", "LOW", "MID", "HIGH"], e)
    ok("desligado: limpeza e antimofo aparecem", e["limpeza"] is False and e["mofo"] is False)
    ok("sem horario, economia ou lados", not e["horarios"] and e["economia"] is None and e["lados"] is None)
    ok("desligado nao muda a temperatura", "Ligue" in api("ar", acao="alvo", valor=20).get("erro", ""))
    ar.mudancas.clear()
    for acao, valor, manda in (("ligado", True, {"1": True}), ("alvo", 20, {"2": 200}), ("modo", "AIR_DRY", {"4": "wet"}),
                               ("modo", "COOL", {"4": "cold"}), ("vento", "SLOW", {"5": "mute"}), ("vertical", True, {"105": True}),
                               ("dormir", True, {"102": True}), ("visor", False, {"13": False}), ("ion", False, {"106": False})):
        r = api("ar", acao=acao, valor=valor)
        if "erro" in r or ar.mudancas[-1:] != [manda] or do_ar().get(acao) != valor:
            ok("%s %s" % (acao, valor), False, (r, ar.mudancas[-1:], do_ar()))
            break
    else:
        ok("todos os botoes chegam certos", len(ar.mudancas) == 9, ar.mudancas)
    e = do_ar()
    ok("ligado: limpeza e antimofo somem", e["limpeza"] is None and e["mofo"] is None)
    ok("limites de temperatura", all("de 16 a 32" in api("ar", acao="alvo", valor=v).get("erro", "") for v in (15, 33, "x", True, None)))
    ok("opcao que nao existe", all("não tem" in api("ar", acao=a, valor=v).get("erro", "") for a, v in (("modo", "HEAT"), ("vento", "POWER"), ("economia", True), ("limpeza2", 1))))
    ar.valores["2"] = 250           # mudou no controle de mao
    ok("mudanca feita no controle de mao aparece", espera(lambda: do_ar().get("alvo") == 25, 10), do_ar())
    ok("usa uma conversa so", ar.abertas == 1, ar.abertas)
    api("ar", acao="modo", valor="FAN")
    ok("ventilar nao usa temperatura", do_ar()["muda_alvo"] is False and "temperatura" in api("ar", acao="alvo", valor=22).get("erro", ""))
    ar.recusa = True
    ok("recusa do ar aparece", "não aceitou" in api("ar", acao="modo", valor="COOL").get("erro", ""))
    ar.recusa = False
    ar.valores.update({"1": False, "2": 230, "4": "cold", "5": "auto", "13": True, "102": False, "105": False, "106": True})
    espera(lambda: do_ar().get("ligado") is False and do_ar().get("alvo") == 23)

print("Modulo 3.3 que so responde do outro jeito")
ar.exigente = True
g.el.soltar()
g.el._lido.clear()
ok("le mesmo assim", espera(lambda: do_ar().get("pronto") and not do_ar()["erro"]) and g.el._falar(g.cfg.ares[0])["2"] == 230, do_ar())
ar.exigente = False

print("Voz")
fala = lambda t: api("falar", texto=t, agora=600)
ok("liga e muda a temperatura", "erro" not in fala("liga o ar e coloca em 21 graus") and ar.valores["1"] and ar.valores["2"] == 210, ar.valores)
ok("oscilar", "erro" not in fala("oscila o ar") and ar.valores["105"])
r = fala("desliga o visor do ar")
ok("desligar o visor nao desliga o ar", ar.valores["13"] is False and ar.valores["1"] is True, (r, ar.valores))
ok("limpeza com ele ligado: explica", "desligado" in fala("liga a limpeza do ar").get("erro", ""))
r = fala("desliga o ar às 23 horas")
ok("horario: manda para o Smart Life", "Smart Life" in r.get("erro", ""), r)
ok("desliga", "erro" not in fala("desliga o ar") and ar.valores["1"] is False)
ok("limpeza com ele desligado", "erro" not in fala("liga a limpeza do ar") and ar.valores["103"] is True)
ok("horario pela tela tambem explica", "Smart Life" in api("horario", acao="ligar", em=60).get("erro", ""))
ar.valores["103"] = False

print("Botao do relogio")
ar.valores["1"] = False
time.sleep(5.2)
ok("desligado: liga e diz a hora e a temperatura", re.match(r"Liguei às \d\d:\d\d, em 21°$", api("alternar", id="ar:" + IDENT).get("aviso") or "") and ar.valores["1"] is True, ar.valores)
ok("de novo: desliga", (api("alternar", id="ar:" + IDENT).get("aviso") or "").startswith("Desliguei") and ar.valores["1"] is False, ar.valores)
g._alternou.clear()
ar.valores["1"] = True                      # ligaram pelo controle dele
time.sleep(5.2)
ok("ligado por outro controle: desliga", (api("alternar", id="ar:" + IDENT).get("aviso") or "").startswith("Desliguei") and ar.valores["1"] is False, ar.valores)
ok("aparelho que nao e ar ou nao existe: avisa", all("lista" in api("alternar", id=x).get("erro", "") for x in ("ar:nada", "tv:x")))
g._alternou.clear()
estado_certo, g.el.estado = g.el.estado, lambda i: dict(estado_certo(i), erro="O ar não respondeu.")
ok("sem saber como ele esta, nao mexe", api("alternar", id="ar:" + IDENT).get("erro") == "O ar não respondeu." and ar.valores["1"] is False, ar.valores)
del g.el.estado

print("Rede quieta com a pagina fechada")
aberta[0] = False
ok("fecha a conversa com o ar", espera(lambda: ar.abertas == 0, 12), ar.abertas)
antes = (ar.leituras, ar.conexoes)
time.sleep(3)
ok("nao procura nem le nada", (ar.leituras, ar.conexoes) == antes)
aberta[0] = True
ok("volta a ler ao abrir", espera(lambda: ar.leituras > antes[0]))

print("Fora da casa do ar")
ar.no_ar = False
g.cfg.ares[0]["ip"] = "127.0.0.2"           # nesse endereco nao tem nada
g.el.soltar()
g.el._lido.clear()
ok("explica que ele so responde la", espera(lambda: "só responde na casa" in (do_ar().get("erro") or ""), 15), do_ar())
ok("nao testa a rede inteira sozinho", not varridas, varridas)
t = time.time()
ok("botao avisa", "casa onde está" in api("ar", acao="ligado", valor=True).get("erro", "") and time.time() - t < 10)
g.cfg.ares[0]["ip"] = "127.0.0.1"           # outro aparelho no mesmo endereco
g.el._lido.clear()
ok("outro aparelho no endereco: nao culpa so a chave", espera(lambda: "Se você está lá" in (do_ar().get("erro") or ""), 15), do_ar())
ar.no_ar, anuncia[0] = True, False
g.cfg.ares[0]["ip"] = "127.0.0.2"           # o modem trocou o endereco e o anuncio nao chega
c._testar_tuya, original = (lambda ip: original(ip) if ip == "127.0.0.1" else None), c._testar_tuya
ok("Tentar de novo testa a rede e acha", "erro" not in api("tentar") and do_ar().get("pronto") and len(varridas) == 1, (do_ar(), varridas))
anuncia[0] = True

print("Chave trocada")
ar.chave = b"0000000000000000"
for versao in ("3.3", "3.4", "3.5"):
    ar.versao = versao
    g.el.soltar()
    api("tentar")
    ok("%s: explica o que fazer" % versao, "recusou a chave" in (do_ar().get("erro") or ""), do_ar())
ar.chave, ar.versao = CHAVE.encode(), "3.4"

print("Conectar de novo, sem a lista da Tuya")
api("editar", id="ar:" + IDENT, nome="Ar da sala", comodo="Sala", casa="Terceira casa")
Nuvem.modo, Nuvem.categoria = "sem-lista", "kt"
r = api("el_conectar", id=ACCESS, segredo=SEGREDO)
a = estado()["aparelhos"][0]
ok("mantem nome, comodo e casa", "erro" not in r and (a["nome"], a["comodo"], a["casa"]) == ("Ar da sala", "Sala", "Terceira casa"), (r, a))
ok("usa os numeros de costume", espera(lambda: do_ar().get("pronto")) and do_ar()["alvo"] == 21 and do_ar()["ion"] is True and "HEAT" not in do_ar()["modos"] and "POWER" not in do_ar()["ventos"], do_ar())
del ar.valores["104"]
g.el._estados.clear(); g.el._lido.clear()
ok("ar de outra familia: nao mostra botao duvidoso", espera(lambda: do_ar().get("pronto")) and do_ar()["ion"] is None and do_ar()["dormir"] is None and do_ar()["alvo"] == 21, do_ar())
ar.valores["104"] = False
Nuvem.modo, Nuvem.categoria = "normal", "qt"
ok("categoria diferente: reconhece pelas funcoes", "erro" not in api("el_conectar", id=ACCESS, segredo=SEGREDO) and len(estado()["aparelhos"]) == 1)
api("el_sair")
e = estado()
ok("desconectar tira da lista e apaga a chave", not e["aparelhos"] and not e["el"] and "k'3<" not in open(os.path.join(PASTA, "config.json")).read())
ok("o programa segue de pe", re.match(r"\d", estado()["versao"]))

print("\n%s" % ("TUDO CERTO" if not falhas else "FALHAS: %s" % falhas))
os._exit(1 if falhas else 0)
