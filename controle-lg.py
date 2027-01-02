#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Controle de Casa - controle remoto para TVs LG (webOS), Samsung (Tizen) e Roku, ar-condicionado
LG (ThinQ), Hisense (ConnectLife) e Elgin (Smart Life) e lampada por infravermelho.

Roda no Termux (Android) ou em qualquer computador com Python 3.8 ou mais novo.
Nao precisa instalar mais nada. A pagina do controle so abre neste aparelho.

Uso:
  python controle-lg.py                  procura a TV sozinho
  python controle-lg.py 192.168.0.50     adiciona a TV desse endereco IP
  python controle-lg.py --esquecer       apaga tudo o que foi salvo
  python controle-lg.py --voltar         volta para a versao anterior

O texto de registro enviado a TV (MANIFESTO) e o usado por projetos abertos
como o aiowebostv (licenca Apache 2.0).
"""

import base64
import functools
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import select
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import warnings
import xml.etree.ElementTree as ElementTree
import zlib
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSAO = "1.30"
URL_ATUALIZACAO = os.environ.get(
    "CONTROLE_ATUALIZAR", "https://raw.githubusercontent.com/allisoncta/controle-lg/main/controle-lg.py")
PORTA = int(os.environ.get("CONTROLE_PORTA", "8765"))
PASTA = os.path.expanduser(os.environ.get("CONTROLE_PASTA", "~/.controle-lg"))
ARQ_CONFIG = os.path.join(PASTA, "config.json")
PORTA_WSS = int(os.environ.get("CONTROLE_TV_WSS", "3001"))
PORTA_WS = int(os.environ.get("CONTROLE_TV_WS", "3000"))
PORTA_ROKU = int(os.environ.get("CONTROLE_ROKU", "8060"))
PORTA_SAMSUNG = int(os.environ.get("CONTROLE_SAMSUNG", "8001"))
PORTA_SAMSUNG_WSS = int(os.environ.get("CONTROLE_SAMSUNG_WSS", "8002"))
PORTA_EMISSOR = int(os.environ.get("CONTROLE_EMISSOR", "8767"))
ARQ_EMISSOR = os.path.join(PASTA, "emissor.json")
NO_TERMUX = "com.termux" in os.environ.get("PREFIX", "")
PORTA_INTERNET = int(os.environ.get("INTERNET_PORTA", "8770"))
PORTA_FORA = 8770
REDE_TAILSCALE = ipaddress.ip_network(os.environ.get("CONTROLE_TAILSCALE", "100.64.0.0/10"))

BOTOES = set(
    "LEFT RIGHT UP DOWN ENTER BACK EXIT HOME MENU INFO GUIDE LIST DASH MUTE "
    "VOLUMEUP VOLUMEDOWN CHANNELUP CHANNELDOWN RED GREEN YELLOW BLUE "
    "PLAY PAUSE STOP REWIND FASTFORWARD SAP CC "
    "SEARCH INPUT_HUB LIVE_ZOOM RECORD FAVORITES FLASHBACK SCREEN_REMOTE ALEXA "
    "0 1 2 3 4 5 6 7 8 9".split()
)

MANIFESTO = {
    "forcePairing": False,
    "pairingType": "PROMPT",
    "manifest": {
        "appVersion": "1.1",
        "manifestVersion": 1,
        "permissions": [
            "LAUNCH", "LAUNCH_WEBAPP", "APP_TO_APP", "CLOSE", "TEST_OPEN",
            "TEST_PROTECTED", "CONTROL_AUDIO", "CONTROL_DISPLAY",
            "CONTROL_INPUT_JOYSTICK", "CONTROL_INPUT_MEDIA_RECORDING",
            "CONTROL_INPUT_MEDIA_PLAYBACK", "CONTROL_INPUT_TV",
            "CONTROL_POWER", "CONTROL_TV_SCREEN", "READ_APP_STATUS",
            "READ_CURRENT_CHANNEL", "READ_INPUT_DEVICE_LIST",
            "READ_NETWORK_STATE", "READ_RUNNING_APPS", "READ_TV_CHANNEL_LIST",
            "WRITE_NOTIFICATION_TOAST", "READ_POWER_STATE",
            "READ_COUNTRY_INFO", "CONTROL_INPUT_TEXT",
            "CONTROL_MOUSE_AND_KEYBOARD", "READ_INSTALLED_APPS",
            "READ_SETTINGS",
        ],
        "signatures": [{
            "signatureVersion": 1,
            "signature": (
                "eyJhbGdvcml0aG0iOiJSU0EtU0hBMjU2Iiwia2V5SWQiOiJ0ZXN0LXNpZ25pbm"
                "ctY2VydCIsInNpZ25hdHVyZVZlcnNpb24iOjF9.hrVRgjCwXVvE2OOSpDZ58hR"
                "+59aFNwYDyjQgKk3auukd7pcegmE2CzPCa0bJ0ZsRAcKkCTJrWo5iDzNhMBWRy"
                "aMOv5zWSrthlf7G128qvIlpMT0YNY+n/FaOHE73uLrS/g7swl3/qH/BGFG2Hu4"
                "RlL48eb3lLKqTt2xKHdCs6Cd4RMfJPYnzgvI4BNrFUKsjkcu+WD4OO2A27Pq1n"
                "50cMchmcaXadJhGrOqH5YmHdOCj5NSHzJYrsW0HPlpuAx/ECMeIZYDh6RMqaFM"
                "2DXzdKX9NmmyqzJ3o/0lkk/N97gfVRLW5hA29yeAwaCViZNCP8iC9aO0q9fQoj"
                "oa7NQnAtw=="
            ),
        }],
        "signed": {
            "appId": "com.lge.test",
            "created": "20140509",
            "localizedAppNames": {
                "": "LG Remote App",
                "ko-KR": "\ub9ac\ubaa8\ucee8 \uc571",
                "zxx-XX": "\u041b\u0413 R\u044d\u043cot\u044d A\u041f\u041f",
            },
            "localizedVendorNames": {"": "LG Electronics"},
            "permissions": [
                "TEST_SECURE", "CONTROL_INPUT_TEXT",
                "CONTROL_MOUSE_AND_KEYBOARD", "READ_INSTALLED_APPS",
                "READ_LGE_SDX", "READ_NOTIFICATIONS", "SEARCH",
                "WRITE_SETTINGS", "WRITE_NOTIFICATION_ALERT", "CONTROL_POWER",
                "READ_CURRENT_CHANNEL", "READ_RUNNING_APPS",
                "READ_UPDATE_INFO", "UPDATE_FROM_REMOTE_APP",
                "READ_LGE_TV_INPUT_EVENTS", "READ_TV_CURRENT_TIME",
            ],
            "serial": "2f930e2d2cfe083771f68e4fe7bb07",
            "vendorId": "com.lge",
        },
    },
}


def manifesto(assinado=True):
    """As TVs atualizadas recusam a assinatura antiga; ai vai sem ela."""
    if assinado:
        return dict(MANIFESTO)
    m = MANIFESTO["manifest"]
    return dict(MANIFESTO, manifest={
        "appVersion": m["appVersion"], "manifestVersion": m["manifestVersion"],
        "permissions": sorted(set(m["permissions"]) | set(m["signed"]["permissions"]))})


class Falha(Exception):
    """Erro com mensagem pronta para mostrar na tela."""


# --------------------------------------------------------------- WebSocket

class WebSocket:
    """Cliente WebSocket minimo, so com a biblioteca padrao."""

    def __init__(self, url, espera=4):
        p = urllib.parse.urlsplit(url)
        seguro = p.scheme == "wss"
        porta = p.port or (443 if seguro else 80)
        s = socket.create_connection((p.hostname, porta), timeout=espera)
        try:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if seguro:
                # As TVs usam certificado proprio e, as vezes, criptografia antiga.
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    try:
                        ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
                        ctx.minimum_version = ssl.TLSVersion.TLSv1
                    except (ssl.SSLError, ValueError):
                        pass
                s = ctx.wrap_socket(s, server_hostname=p.hostname)
            chave = base64.b64encode(os.urandom(16)).decode()
            caminho = (p.path or "/") + ("?" + p.query if p.query else "")
            s.sendall((
                "GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
                "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
                % (caminho, p.hostname, porta, chave)).encode())
            dados = b""
            while b"\r\n\r\n" not in dados:
                parte = s.recv(4096)
                if not parte or len(dados) > 65536:
                    raise OSError("resposta invalida")
                dados += parte
            cab, self._sobra = dados.split(b"\r\n\r\n", 1)
            if b" 101" not in cab.split(b"\r\n", 1)[0]:
                raise OSError("a porta respondeu, mas nao e uma TV")
        except Exception:
            s.close()
            raise
        s.settimeout(None)
        self._s = s
        self._trava = threading.Lock()
        self.ultimo = time.time()       # quando a TV deu o ultimo sinal de vida

    def _ler(self, n):
        while len(self._sobra) < n:
            parte = self._s.recv(65536)
            if not parte:
                raise OSError("conexao encerrada")
            self.ultimo = time.time()
            self._sobra += parte
        saida, self._sobra = self._sobra[:n], self._sobra[n:]
        return saida

    def _quadro(self, op, dados):
        n = len(dados)
        cab = bytes([0x80 | op])
        if n < 126:
            cab += bytes([0x80 | n])
        elif n < 65536:
            cab += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            cab += bytes([0x80 | 127]) + struct.pack(">Q", n)
        m = os.urandom(4)
        corpo = bytes(b ^ m[i & 3] for i, b in enumerate(dados))
        with self._trava:
            self._s.sendall(cab + m + corpo)

    def enviar(self, texto):
        self._quadro(1, texto.encode("utf-8"))

    def ping(self):
        self._quadro(9, b"ok")

    def receber(self):
        """Devolve o proximo texto. Levanta OSError quando a conexao cai."""
        juntos = b""
        while True:
            a, b = self._ler(2)
            op, n = a & 15, b & 127
            if n == 126:
                n = struct.unpack(">H", self._ler(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._ler(8))[0]
            if n > 32 * 1024 * 1024:
                raise OSError("mensagem grande demais")
            m = self._ler(4) if b & 128 else None
            dados = self._ler(n)
            if m:
                dados = bytes(x ^ m[i & 3] for i, x in enumerate(dados))
            if op == 8:
                raise OSError("conexao encerrada pela TV")
            if op == 9:
                self._quadro(10, dados)
            elif op in (0, 1, 2):
                juntos += dados
                if a & 128:
                    return juntos.decode("utf-8", "replace")

    def fechar(self):
        try:
            self._s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self._s.close()
        except OSError:
            pass


# ------------------------------------------------------------- Achar a TV

def meu_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 53))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


class Uso:
    """Sabe se alguem esta com a pagina aberta: ela pergunta o estado a cada segundo.

    Sem ninguem usando, o controle nao procura nem tenta conectar em nada. Insistir
    a noite toda em uma TV desligada pesa no Wi-Fi da casa.
    """
    FOLGA = 20                      # segundos sem a pagina ate considerar fechada

    def __init__(self):
        self._visto = 0
        self._mudou = threading.Condition()
        self.vez = 0                # muda cada vez que a pagina volta a ser usada

    def marcar(self):
        with self._mudou:
            if not self.agora():
                self.vez += 1
            self._visto = time.time()
            self._mudou.notify_all()

    def agora(self):
        return 0 <= time.time() - self._visto < self.FOLGA

    def esperar(self):
        with self._mudou:
            while not self.agora():
                self._mudou.wait()


USO = Uso()
VARRENDO = threading.Lock()


def varrer(teste, alvos):
    """Testa os enderecos da rede, uma busca por vez e poucos juntos, para nao afogar o modem."""
    with VARRENDO, ThreadPoolExecutor(24) as grupo:
        return [a for a in grupo.map(teste, alvos) if a]


def _perguntar_ssdp(tipo, espera):
    """Uma pergunta so para a rede toda. Devolve (ip, resposta) de quem respondeu."""
    msg = ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n"
           'MAN: "ssdp:discover"\r\nMX: 2\r\nST: %s\r\n\r\n' % tipo).encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        for _ in range(2):
            s.sendto(msg, ("239.255.255.250", 1900))
        fim = time.time() + espera
        while time.time() < fim:
            s.settimeout(max(0.1, fim - time.time()))
            dados, origem = s.recvfrom(4096)
            yield origem[0], dados.decode("utf-8", "replace")
    except OSError:
        pass
    finally:
        s.close()


def procurar_ssdp(espera=3.0):
    achadas = {}
    for ip, texto in _perguntar_ssdp("urn:lge-com:service:webos-second-screen:1", espera):
        if "lge-com" not in texto.lower():
            continue
        nome = re.search(r"(?im)^DLNADeviceName\.lge\.com:\s*(.+?)\s*$", texto)
        uid = re.search(r"(?im)^USN:\s*uuid:([0-9a-f-]+)", texto)
        achadas[ip] = {
            "ip": ip,
            "nome": urllib.parse.unquote(nome.group(1)) if nome else "TV LG",
            "uid": uid.group(1).lower() if uid else "",
        }
    return list(achadas.values())


def procurar_rokus(espera=3.0):
    """Os Rokus tambem respondem a pergunta geral, sem precisar testar cada endereco."""
    ips = {ip for ip, texto in _perguntar_ssdp("roku:ecp", espera) if "roku" in texto.lower()}
    return [a for a in map(_testar_roku, sorted(ips)) if a]


def _testar_ip(ip):
    for esquema, porta in (("wss", PORTA_WSS), ("ws", PORTA_WS)):
        try:
            WebSocket("%s://%s:%d/" % (esquema, ip, porta), 1.0).fechar()
            return {"ip": ip, "nome": "TV LG", "uid": ""}
        except (OSError, ValueError):
            pass
    return None


def roku_info(ip, espera=2.0):
    """Le nome, modelo e serie do Roku. None se o IP nao for de um Roku."""
    try:
        x = urllib.request.urlopen("http://%s:%d/query/device-info" % (ip, PORTA_ROKU),
                                   timeout=espera).read(200000)
        raiz = ElementTree.fromstring(x)
    except (OSError, ValueError, ElementTree.ParseError):
        return None
    if raiz.tag != "device-info":
        return None
    return {f.tag: (f.text or "").strip() for f in raiz}


def _testar_roku(ip):
    try:
        socket.create_connection((ip, PORTA_ROKU), 0.8).close()
    except OSError:
        return None
    d = roku_info(ip)
    if d is None:
        return None
    nome = d.get("user-device-name") or d.get("friendly-device-name") or d.get("model-name") or "Roku"
    return {"ip": ip, "nome": nome if "roku" in nome.lower() else "Roku " + nome,
            "uid": "roku-" + d.get("serial-number", ip), "marca": "roku"}


def samsung_info(ip, espera=2.0):
    """O que a Samsung conta de si, ate em espera. None se o IP nao for de uma TV dela."""
    sem_certificado = ssl.create_default_context()      # a TV usa um certificado proprio
    sem_certificado.check_hostname = False
    sem_certificado.verify_mode = ssl.CERT_NONE
    d = None
    for url in ("http://%s:%d/api/v2/" % (ip, PORTA_SAMSUNG), "https://%s:%d/api/v2/" % (ip, PORTA_SAMSUNG_WSS)):
        try:
            with urllib.request.urlopen(url, timeout=espera, context=sem_certificado) as r:
                d = json.loads(r.read(200000))
            break
        except (OSError, ValueError) as e:
            if not isinstance(getattr(e, "reason", e), ConnectionRefusedError):
                return None             # so tenta a outra porta se a primeira estiver fechada
    a = d.get("device") if isinstance(d, dict) else None
    # Geladeiras e caixas de som da marca tambem respondem aqui.
    if not isinstance(a, dict) or "tv" not in str(a.get("type") or d.get("type")).lower():
        return None
    mac = re.sub("[^0-9a-f]", "", str(a.get("wifiMac") or "").lower())
    nome = re.sub(r"^\[TV\]\s*", "", str(a.get("name") or d.get("name") or "")).strip()[:32]
    uid = re.sub("^uuid:", "", str(a.get("duid") or a.get("id") or d.get("id") or "").lower())
    return {"nome": nome if "samsung" in nome.lower() else ("Samsung " + nome).strip(),
            "uid": "samsung-" + uid if uid else "", "mac": mac if len(mac) == 12 and int(mac, 16) else "",
            "pede_chave": str(a.get("TokenAuthSupport")).lower() == "true",
            "quadro": str(a.get("FrameTVSupport")).lower() == "true",
            "dormindo": str(a.get("PowerState") or "on").lower() != "on"}


def _testar_samsung(ip):
    try:
        socket.create_connection((ip, PORTA_SAMSUNG), 0.8).close()
    except ConnectionRefusedError:
        pass
    except OSError:
        return None
    d = samsung_info(ip)
    return d and {"ip": ip, "nome": d["nome"], "uid": d["uid"], "marca": "samsung"}


def procurar_samsungs(espera=3.0):
    """As mais antigas respondem como controle remoto; as novas, como aparelho que toca midia."""
    def perguntar(tipo):
        return {ip for ip, texto in _perguntar_ssdp(tipo, espera) if "samsung" in texto.lower()}
    with ThreadPoolExecutor(2) as grupo:
        ips = set().union(*grupo.map(perguntar, ("urn:samsung.com:device:RemoteControlReceiver:1",
                                                 "urn:schemas-upnp-org:service:RenderingControl:1")))
    return [a for a in map(_testar_samsung, sorted(ips)) if a]


def procurar_tvs(completa=False):
    with ThreadPoolExecutor(3) as grupo:
        achadas, rokus, samsungs = [f.result() for f in [
            grupo.submit(f) for f in (procurar_ssdp, procurar_rokus, procurar_samsungs)]]
    # Testar a rede toda pesa no modem: a Samsung so entra nisso se a pessoa pedir ou se nada apareceu.
    falta_samsung = not samsungs and (completa or not (achadas or rokus))
    ip = meu_ip()
    # So varre redes tipicas de casa; nunca a rede de dados moveis.
    if ip and (ip.startswith("192.168.") or ip.startswith("172.")) \
            and ipaddress.ip_address(ip).is_private:
        base = ip.rsplit(".", 1)[0]
        alvos = [x for x in ("%s.%d" % (base, i) for i in range(1, 255)) if x != ip]
        if not achadas:
            achadas = varrer(_testar_ip, alvos)
        if not rokus:
            rokus = varrer(_testar_roku, alvos)
        if falta_samsung:
            samsungs = varrer(_testar_samsung, alvos)
    return achadas + samsungs + rokus


def acordar(macs, ip):
    """Wake-on-LAN: pede para a TV ligar pela rede. Devolve quantos sairam e o ultimo erro."""
    destinos = ["255.255.255.255"]
    if ip:
        destinos += [ip.rsplit(".", 1)[0] + ".255", ip]
    saidas, foram, erro = [], 0, ""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        saidas.append(s)
        # Com Wi-Fi e 5G ligados juntos, prende uma das saidas ao lado em que a TV esta.
        if ip:
            local = None
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as v:
                try:
                    v.connect((ip, 9))
                    local = v.getsockname()[0]
                except OSError:
                    pass
            if local:
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                saidas.append(s)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.bind((local, 0))
    except OSError as e:
        erro = e.strerror or str(e)
    try:
        for _ in range(3):
            for mac in macs:
                pacote = b"\xff" * 6 + bytes.fromhex(re.sub("[^0-9a-fA-F]", "", mac)) * 16
                for s in saidas:
                    for d in destinos:
                        for porta in (9, 7):
                            try:
                                s.sendto(pacote, (d, porta))
                                foram += 1
                            except OSError as e:
                                erro = e.strerror or str(e)
            time.sleep(0.1)
    finally:
        for s in saidas:
            s.close()
    return foram, erro


# ---------------------------------------------------------- Configuracao

AJUSTES_PADRAO = {
    "favoritos": None,          # None = escolhe os apps mais comuns sozinho
    "cor": "areia",
    "grande": False,
    "vibrar": True,
}
CORES = ("areia", "azul", "verde", "laranja", "rosa")


class Config:
    def __init__(self):
        self.trava = threading.RLock()
        try:
            with open(ARQ_CONFIG, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict):
            d = {}
        if d.get("ip"):             # formato da versao 1.0, com uma TV so
            d["id"] = "tv1"
            d = {"tvs": [d], "ativo": "tv:tv1"}
        self.tvs = [t for t in d.get("tvs", []) if t.get("ip") and t.get("id")]
        self.ativo = d.get("ativo")
        self.lg = d.get("lg") or {}
        self.hs = d.get("hisense") or {}
        self.ares = d.get("ares") or []
        self.emissores = d.get("emissores") or []   # celulares que mandam infravermelho
        self.infra = d.get("infra") or []           # aparelhos que obedecem por eles
        for x in self.infra:
            # Ate a 1.20 o sinal ia longo demais e nenhum codigo funcionava: volta ao primeiro.
            if x.get("sinal") != "curto":
                x.update(codigos=0, sinal="curto")
        self.fora = d.get("fora") or ""     # endereco, no Tailscale, do celular que vigia a internet
        self.casa = d.get("casa") or ""     # casa mostrada na lista de aparelhos
        self.ajustes = dict(AJUSTES_PADRAO, **(d.get("ajustes") or {}))
        self.ajustes.pop("blocos", None)    # ate a 1.10 dava para montar os paineis

    def aparelhos(self):
        return self.tvs + self.ares + self.infra

    def salvar(self):
        with self.trava:
            os.makedirs(PASTA, mode=0o700, exist_ok=True)
            tmp = ARQ_CONFIG + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({"tvs": self.tvs, "ativo": self.ativo, "lg": self.lg,
                           "hisense": self.hs, "ares": self.ares, "casa": self.casa,
                           "emissores": self.emissores, "infra": self.infra,
                           "fora": self.fora, "ajustes": self.ajustes},
                          f, ensure_ascii=False, indent=1)
            os.replace(tmp, ARQ_CONFIG)

    def mudar_ajustes(self, novos):
        a = dict(self.ajustes)
        if "favoritos" in novos:
            f = novos["favoritos"]
            if f is not None and (not isinstance(f, list) or len(f) > 60 or any(
                    not isinstance(x, str) or len(x) > 200 for x in f)):
                raise Falha("Ajuste inválido.")
            a["favoritos"] = f
        if "cor" in novos:
            if novos["cor"] not in CORES:
                raise Falha("Ajuste inválido.")
            a["cor"] = novos["cor"]
        for k in ("grande", "vibrar"):
            if k in novos:
                a[k] = bool(novos[k])
        self.ajustes = a
        self.salvar()


# --------------------------------------------------------------------- TV

_icones_lidos = {}


def baixar_icone(url):
    """(dados, tipo) de uma imagem da TV, ou None. Guarda na memoria."""
    if url in _icones_lidos:
        return _icones_lidos[url]
    sem_certificado = ssl.create_default_context()      # a TV usa um certificado proprio
    sem_certificado.check_hostname = False
    sem_certificado.verify_mode = ssl.CERT_NONE
    r = None
    try:
        with urllib.request.urlopen(url, timeout=6, context=sem_certificado) as f:
            b = f.read(1500001)
    except (OSError, ValueError):
        return None                                     # tenta de novo na proxima vez
    for inicio, tipo in ((b"\x89PNG", "image/png"), (b"\xff\xd8", "image/jpeg"),
                         (b"GIF8", "image/gif"), (b"RIFF", "image/webp")):
        if b.startswith(inicio) and len(b) <= 1500000:
            r = (b, tipo)
    if len(_icones_lidos) > 150:
        _icones_lidos.clear()
    _icones_lidos[url] = r
    return r


class TV:
    """Uma TV. So a TV escolhida na tela fica conectada."""

    def __init__(self, cfg, salvar):
        self.cfg = cfg
        self._salvar = salvar
        self.situacao = "conectando"   # conectando, autorizar, negado, conectada, desligada
        self.motivo = ""               # o que a TV respondeu ao recusar
        self.apps = []
        self._icones = {}
        self.entradas = []
        self.volume = None
        self.mudo = False
        self.externo = False           # som saindo por barra de som ou receiver
        self.ativa = threading.Event()
        self.removida = False
        self._ws = None
        self._ponteiro = None
        self._trava_ponteiro = threading.Lock()
        self._respostas = {}
        self._assinaturas = {}
        self._numero = 0
        self._trava = threading.Lock()
        self._acordar_laco = threading.Event()
        self._calma = 0                 # logo depois de desligar, nao religa a conversa
        self._chamando = threading.Lock()
        self._busca = None              # em que vez de uso ja procurou a TV na rede
        self.alerta = ""                # o que houve no ultimo pedido de ligar que nao deu certo
        threading.Thread(target=self._rodar, daemon=True).start()

    # laco principal -----------------------------------------------------
    def _rodar(self):
        falhas = 0
        while not self.removida:
            if not self.ativa.is_set():
                self.ativa.wait()
                falhas = 0
                self.situacao = "conectando"
                continue
            if not USO.agora():         # ninguem usando: deixa a rede em paz
                self.situacao = "conectando"    # o que se sabia fica velho: um pedido pelo relogio tem que esperar
                USO.esperar()
                falhas = 0
                self.situacao = "conectando"
                continue
            self._acordar_laco.clear()
            pausa = 3
            try:
                self._conectar()
                falhas = 0
                self._escutar()          # fica aqui enquanto conectada
            except Falha:
                self.situacao = "negado"
                pausa = 3600
            except (OSError, ValueError, KeyError):
                falhas += 1
                if self.ativa.is_set():
                    self.situacao = "desligada"
                    if falhas >= 2 and self._busca != USO.vez:
                        self._busca = USO.vez
                        self._seguir_tv()
            finally:
                self._desligar_conexao()
            if self.ativa.is_set():
                self._acordar_laco.wait(max(pausa, self._calma - time.time()))

    def ativar(self):
        if not self.ativa.is_set():
            self.situacao = "conectando"
            self.ativa.set()

    def desativar(self):
        self.ativa.clear()
        self._recomecar()

    def remover(self):
        self.removida = True
        self.ativa.set()
        self._recomecar()

    def tentar(self):
        if self.motivo:                # autorizacao antiga nao vale mais: pede outra
            self.cfg.pop("chave", None)
        self._busca = None
        self.situacao = "conectando"
        self._recomecar()

    def _recomecar(self):
        ws = self._ws
        if ws:
            ws.fechar()
        self._acordar_laco.set()

    def _seguir_tv(self):
        """O roteador pode ter trocado o IP da TV: acha de novo pelo numero dela."""
        uid = self.cfg.get("uid")
        if not uid:
            return
        for a in procurar_ssdp():
            if a["uid"] == uid and a["ip"] != self.cfg["ip"]:
                self.cfg["ip"] = a["ip"]
                self._salvar()
                self._acordar_laco.set()

    # conexao ------------------------------------------------------------
    def _conectar(self):
        ip, erro = self.cfg["ip"], None
        for esquema, porta in (("wss", PORTA_WSS), ("ws", PORTA_WS)):
            try:
                ws = WebSocket("%s://%s:%d/" % (esquema, ip, porta))
                break
            except (OSError, ValueError) as e:
                erro = e
        else:
            raise OSError("sem resposta de %s (%s)" % (ip, erro))
        self._ws = ws
        if not self.ativa.is_set():
            raise OSError("outra TV foi escolhida")
        assinado = not self.cfg.get("sem_assinatura")
        self._registrar(ws, assinado)
        trocou, mostrou = False, False
        while True:
            m = json.loads(ws.receber())
            p = m.get("payload")
            p = p if isinstance(p, dict) else {}
            if m.get("type") == "registered":
                if p.get("client-key"):
                    self.cfg["chave"] = p["client-key"]
                self.cfg["sem_assinatura"] = not assinado
                self.motivo = ""
                break
            if m.get("type") == "error":
                self.motivo = str(m.get("error") or "")[:200]
                if not mostrou and not trocou:
                    trocou, assinado = True, not assinado
                    self._registrar(ws, assinado)
                    continue
                if self.cfg.get("chave"):
                    # TV ja autorizada pode recusar enquanto esta ligando.
                    raise OSError("a TV ainda nao aceitou: " + self.motivo)
                raise Falha("A conexão foi recusada na TV.")
            if p.get("pairingType"):
                if self.cfg.get("chave") and self._outra_tv():
                    raise OSError("outra TV esta usando esse IP")
                mostrou = True
                self.situacao = "autorizar"
        self._salvar()

    def _registrar(self, ws, assinado):
        pedido = manifesto(assinado)
        if self.cfg.get("chave"):
            pedido["client-key"] = self.cfg["chave"]
        ws.enviar(json.dumps({"id": "registro", "type": "register", "payload": pedido}))

    def _outra_tv(self):
        """Em outra casa, uma TV diferente pode ter o mesmo endereco IP."""
        uid = self.cfg.get("uid")
        return bool(uid) and any(a["ip"] == self.cfg["ip"] and a["uid"] and a["uid"] != uid
                                 for a in procurar_ssdp(2))

    def _escutar(self):
        ws = self._ws
        self.situacao = "conectada"
        threading.Thread(target=self._preparar, args=(ws,), daemon=True).start()
        threading.Thread(target=self._vigiar, args=(ws,), daemon=True).start()
        while True:
            try:
                m = json.loads(ws.receber())
            except ValueError:
                continue
            ident = m.get("id")
            p = m.get("payload")
            if ident in self._assinaturas and isinstance(p, dict):
                self._assinaturas[ident](p)
            fila = self._respostas.pop(ident, None)
            if fila:
                fila["m"] = m
                fila["ok"].set()

    @staticmethod
    def _vigiar(ws):
        """A TV dorme sem avisar: a conexao parece aberta, mas ninguem responde."""
        try:
            while time.time() - ws.ultimo < 25:
                ws.ping()
                time.sleep(8)
        except OSError:
            pass
        ws.fechar()

    def _desligar_conexao(self):
        if self._ws:
            self._ws.fechar()
        self._ws = None
        self._fechar_ponteiro()
        self._assinaturas.clear()
        for fila in list(self._respostas.values()):
            fila["ok"].set()
        self._respostas.clear()

    def pedir(self, uri, dados=None, assinar=None, espera=5):
        ws = self._ws
        if not ws or self.situacao not in ("conectada", "desligada"):
            raise Falha("A TV não está conectada.")
        with self._trava:
            self._numero += 1
            ident = "c%d" % self._numero
        fila = {"ok": threading.Event(), "m": None}
        self._respostas[ident] = fila
        if assinar:
            self._assinaturas[ident] = assinar
        try:
            ws.enviar(json.dumps({
                "id": ident, "type": "subscribe" if assinar else "request",
                "uri": "ssap://" + uri, "payload": dados or {}}))
        except OSError:
            self._respostas.pop(ident, None)
            raise Falha("A conexão com a TV caiu. Tentando de novo.")
        fila["ok"].wait(espera)
        self._respostas.pop(ident, None)
        m = fila["m"]
        if m is None:
            if time.time() - ws.ultimo > espera:
                ws.fechar()             # nem sinal de vida: refaz a conexao
            raise Falha("A TV não respondeu.")
        p = m.get("payload")
        p = p if isinstance(p, dict) else {}
        if m.get("type") == "error" or p.get("returnValue") is False:
            raise Falha("A TV não aceitou esse comando.")
        return p

    def _preparar(self, ws):
        """Logo depois de conectar: apps, entradas, volume e dados da TV."""
        def tenta(f):
            if self._ws is ws:
                try:
                    f()
                except (Falha, OSError, KeyError, TypeError, ValueError):
                    pass

        def apps():
            lista = self.pedir("com.webos.applicationManager/listLaunchPoints")["launchPoints"]
            lista = [a for a in lista if a.get("id")]
            self._icones = {a["id"]: str(a.get("mediumLargeIcon") or a.get("largeIcon") or a.get("icon") or "")
                            for a in lista}
            cor = lambda a: a["iconColor"] if re.fullmatch(r"#[0-9a-fA-F]{6}", str(a.get("iconColor"))) else ""
            self.apps = [{"id": a["id"], "nome": a.get("title") or a["id"], "cor": cor(a),
                          "icone": self._icones[a["id"]].startswith("http")} for a in lista]

        def entradas():
            lista = self.pedir("tv/getExternalInputList")["devices"]
            self.entradas = [{"id": e["id"], "nome": e.get("label") or e["id"],
                              "ligada": bool(e.get("connected"))} for e in lista]

        def rede():
            p = self.pedir("com.webos.service.connectionmanager/getinfo")
            guarda({"cabo": (p.get("wiredInfo") or {}).get("macAddress"),
                    "Wi-Fi": (p.get("wifiInfo") or {}).get("macAddress")})

        def rede2():
            guarda({"sistema": self.pedir("com.webos.service.update/getCurrentSWInformation").get("device_id")})

        def guarda(novos):
            """Junta os enderecos de rede da TV: e por eles que ela e chamada para ligar."""
            limpo = lambda m: re.sub("[^0-9a-f]", "", str(m or "").lower())
            tem = dict(self.cfg.get("redes") or {})
            tem.update((k, limpo(m)) for k, m in novos.items() if len(limpo(m)) == 12 and int(limpo(m), 16))
            if tem and tem != self.cfg.get("redes"):
                self.cfg["redes"] = tem
                self.cfg["macs"] = list(dict.fromkeys(tem.values()))
                self._salvar()

        tenta(lambda: self.pedir("audio/getVolume", assinar=self._ouvir_volume))
        tenta(lambda: self.pedir("com.webos.service.apiadapter/audio/getSoundOutput",
                                 assinar=self._ouvir_saida))
        tenta(lambda: self.pedir("com.webos.service.tvpower/power/getPowerState",
                                 assinar=self._ouvir_energia))
        tenta(apps)
        tenta(entradas)
        tenta(rede)
        tenta(rede2)
        tenta(self._abrir_ponteiro)
        if not self.cfg.get("uid"):
            for a in procurar_ssdp(2):
                if a["ip"] == self.cfg["ip"]:
                    self.cfg["uid"] = a["uid"]
                    if self.cfg.get("nome") == "TV LG":
                        self.cfg["nome"] = a["nome"]
                    self._salvar()

    def _ouvir_volume(self, p):
        v = p.get("volumeStatus") or p
        self._ouvir_saida({"soundOutput": v.get("soundOutput") or p.get("scenario")})
        if isinstance(v.get("volume"), int):
            self.volume = v["volume"]
        self.mudo = bool(v.get("muteStatus", v.get("muted", v.get("mute", False))))

    def _ouvir_saida(self, p):
        saida = p.get("soundOutput")
        if isinstance(saida, str):
            self.externo = saida.startswith("external") or "_ext_" in saida or "arc" in saida

    def _ouvir_energia(self, p):
        estado = p.get("state")
        if estado:
            dorme = estado in ("Suspend", "Active Standby", "Power Off")
            self.situacao = "desligada" if dorme else "conectada"

    # comandos -----------------------------------------------------------
    def _abrir_ponteiro(self):
        with self._trava_ponteiro:
            if self._ponteiro:
                return self._ponteiro
            p = self.pedir("com.webos.service.networkinput/getPointerInputSocket")
            try:
                self._ponteiro = WebSocket(p["socketPath"])
            except (OSError, ValueError, KeyError):
                raise Falha("A TV não liberou os botões. Tente de novo.")
            threading.Thread(target=self._drenar, args=(self._ponteiro,), daemon=True).start()
            return self._ponteiro

    def _drenar(self, ws):
        """Le o canal dos botoes para responder aos pings e notar quedas."""
        try:
            while True:
                ws.receber()
        except OSError:
            pass
        ws.fechar()
        if self._ponteiro is ws:
            self._ponteiro = None

    def _fechar_ponteiro(self):
        ws, self._ponteiro = self._ponteiro, None
        if ws:
            ws.fechar()

    def _entrada(self, texto):
        for _ in (1, 2):
            try:
                self._abrir_ponteiro().enviar(texto + "\n\n")
                return
            except OSError:
                self._fechar_ponteiro()
        raise Falha("A conexão com a TV caiu. Tentando de novo.")

    def botao(self, nome):
        if nome not in BOTOES:
            raise Falha("Botão desconhecido.")
        self._entrada("type:button\nname:" + nome)

    def mover(self, dx, dy):
        self._entrada("type:move\ndx:%d\ndy:%d\ndown:0" % (dx, dy))

    def rolar(self, dy):
        self._entrada("type:scroll\ndx:0\ndy:%d" % dy)

    def clicar(self):
        self._entrada("type:click")

    def texto(self, t):
        self.pedir("com.webos.service.ime/insertText", {"text": t, "replace": 0})

    def apagar(self, n):
        self.pedir("com.webos.service.ime/deleteCharacters", {"count": n})

    def confirmar_texto(self):
        self.pedir("com.webos.service.ime/sendEnterKey")

    def abrir(self, ident):
        self.pedir("system.launcher/launch", {"id": ident}, espera=10)

    def canal(self, numero):
        raise Falha("Nesta TV, use os números do controle.")

    def trocar_entrada(self, ident):
        self.pedir("tv/switchInput", {"inputId": ident}, espera=10)

    def energia(self):
        if self.situacao == "conectada" and self._acordada():
            try:
                self.pedir("system/turnOff")
            except Falha:
                if self._ws and time.time() - self._ws.ultimo < 5:
                    raise               # ela esta ai e recusou
            # A TV corta o Wi-Fi sem se despedir; quem encerra a conversa e o controle.
            self._calma = time.time() + 8
            self.situacao = "desligada"
            if self._ws:
                self._ws.fechar()
            return "Desligando a TV"
        self._calma = 0
        macs = self.cfg.get("macs")
        if not macs:
            raise Falha("Ligue a TV pelo botão dela desta vez. Depois eu aprendo a ligar.")
        if not self._chamando.locked():
            threading.Thread(target=self._chamar, args=(macs,), daemon=True).start()
        return "Pedi para a TV ligar"

    def _acordada(self):
        """Pergunta antes de desligar: a TV pode ter dormido sem avisar."""
        ws = self._ws
        try:
            self.pedir("com.webos.service.tvpower/power/getPowerState", espera=2.5)
        except Falha:
            if ws is None or time.time() - ws.ultimo > 2.4:
                if ws:
                    ws.fechar()
                self.situacao = "desligada"
        return self.situacao == "conectada"

    def _chamar(self, macs):
        """Repete o chamado: no Wi-Fi, um so as vezes se perde com a TV dormindo."""
        with self._chamando:
            self.alerta = ""
            fim, seguidas, sinais, erro, atendeu = time.time() + 45, 0, 0, "", False
            procura = time.time() + 12
            while time.time() < fim and not self.removida and seguidas < 3:
                USO.marcar()                    # termina de ligar mesmo se a pagina fechar
                if time.time() > procura:       # pode ter acordado com outro endereco
                    self._busca, procura = None, time.time() + 12
                # "conectada" so vale se durar: em espera, a TV aceita a conexao e avisa depois
                seguidas = seguidas + 1 if self.situacao == "conectada" else 0
                if not seguidas:
                    n, e = acordar(macs, self.cfg["ip"])
                    sinais, erro = sinais + n, e or erro
                    if self._ws and self.situacao == "desligada":
                        atendeu = True          # em espera, mas atendendo: pede direto a ela
                        try:
                            self.pedir("system/turnOn", espera=1)
                        except Falha:
                            pass
                    self._acordar_laco.set()
                time.sleep(1)
            if seguidas or self.removida:
                return
            tem = self.cfg.get("redes") or {}
            self.alerta = "A TV não ligou. Sinais enviados: %d. Endereços da TV: %s. Ela respondeu dormindo: %s.%s" % (
                sinais, ", ".join(tem) or "sem detalhe", "sim" if atendeu else "não",
                " Erro: %s." % erro if erro else "")

    def icone(self, app):
        """Desenho do app, buscado na propria TV."""
        u = urllib.parse.urlsplit(self._icones.get(app, ""))
        if u.scheme not in ("http", "https") or u.hostname != self.cfg["ip"]:
            return None
        return baixar_icone(u.geturl())

    def estado(self):
        if self.situacao == "conectada" and not self._chamando.locked():
            self.alerta = ""
        return {"situacao": self.situacao, "motivo": self.motivo, "externo": self.externo, "volume": self.volume, "mudo": self.mudo,
                "alerta": self.alerta, "modelo": self.cfg.get("modelo") or "",
                "apps": self.apps, "entradas": self.entradas}


# ------------------------------------------------------------------- Roku

class Roku:
    """Um Roku. Responde aos mesmos pedidos que a classe TV."""

    TECLAS = {
        "UP": "Up", "DOWN": "Down", "LEFT": "Left", "RIGHT": "Right", "ENTER": "Select",
        "BACK": "Back", "HOME": "Home", "MENU": "Info", "INFO": "Info", "PLAY": "Play",
        "PAUSE": "Play", "REWIND": "Rev", "FASTFORWARD": "Fwd", "REPLAY": "InstantReplay",
    }
    TECLAS_TV = {
        "VOLUMEUP": "VolumeUp", "VOLUMEDOWN": "VolumeDown", "MUTE": "VolumeMute",
        "CHANNELUP": "ChannelUp", "CHANNELDOWN": "ChannelDown",
    }
    AJUSTE = ("O Roku está bloqueando comandos. Nele, abra Configurações > Sistema > Configurações "
              "avançadas do sistema > Controle por aplicativos móveis e escolha Ativado.")

    def __init__(self, cfg, salvar):
        self.cfg = cfg
        self._salvar = salvar
        self.situacao = "conectando"
        self.motivo = ""
        self.apps, self.entradas = [], []
        self.volume, self.mudo, self.externo = None, False, False
        self.eh_tv = bool(cfg.get("eh_tv"))     # TV com Roku embutido (tem volume e liga/desliga)
        self.ligada = True
        self.limitado = False
        self.ativa = threading.Event()
        self.removida = False
        self._ja = threading.Event()
        self._busca = None                      # em que vez de uso ja procurou na rede
        self._varrer = False                    # so quando a pessoa pede: testa a rede toda
        self._varreu = 0
        threading.Thread(target=self._rodar, daemon=True).start()

    def _http(self, metodo, caminho, espera=5):
        req = urllib.request.Request("http://%s:%d/%s" % (self.cfg["ip"], PORTA_ROKU, caminho),
                                     b"" if metodo == "POST" else None, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=espera) as r:
                return r.read(2000000)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                self.limitado = True
                raise Falha(self.AJUSTE)
            raise Falha("O Roku não aceitou esse comando.")
        except (OSError, ValueError):
            raise Falha("O Roku não respondeu. Confira se ele está ligado e no mesmo Wi-Fi.")

    def _rodar(self):
        falhas = 0
        while not self.removida:
            if not self.ativa.is_set():
                self.ativa.wait()
                self.situacao = "conectando"
                falhas = 0
                continue
            if not USO.agora():         # ninguem usando: deixa a rede em paz
                self.situacao = "conectando"    # o que se sabia fica velho: um pedido pelo relogio tem que esperar
                USO.esperar()
                self.situacao = "conectando"
                falhas = 0
                continue
            self._ja.clear()
            d = roku_info(self.cfg["ip"])
            if d is not None and self.cfg.get("uid", "").startswith("roku-") \
                    and d.get("serial-number") and self.cfg["uid"] != "roku-" + d["serial-number"]:
                d = None                # outro Roku pegou este endereco
            if d is None:
                falhas += 1
                if falhas >= 2 or self.situacao != "conectada":
                    self.situacao = "desligada"
                if self._varrer or (falhas >= 2 and self._busca != USO.vez):
                    self._busca = USO.vez
                    self._seguir()
            else:
                falhas, self._varrer = 0, False
                self.eh_tv = d.get("is-tv") == "true"
                self._guardar(d)
                self.ligada = not self.eh_tv or d.get("power-mode") == "PowerOn"
                self.limitado = d.get("ecp-setting-mode", "").lower() in ("limited", "disabled")
                self.situacao = "conectada" if self.ligada else "desligada"
                if not self.apps:
                    self._ler_apps()
            self._ja.wait(1 if falhas == 1 else 5)

    def _ler_apps(self):
        try:
            raiz = ElementTree.fromstring(self._http("GET", "query/apps"))
        except (Falha, ElementTree.ParseError):
            return
        lista = [{"id": a.get("id"), "nome": (a.text or a.get("id")).strip(), "icone": True}
                 for a in raiz.iter("app") if a.get("id")]
        self.entradas = [dict(a, ligada=False) for a in lista if a["id"].startswith("tvinput.")]
        self.apps = [a for a in lista if not a["id"].startswith("tvinput.")]

    def _guardar(self, d):
        """Guarda o que e preciso para ligar a TV depois que ela dormir."""
        macs = [d.get(k) or "" for k in ("wifi-mac", "ethernet-mac")]
        macs = [m for m in macs if len(re.sub("[^0-9a-fA-F]", "", m)) == 12]
        novo = {"eh_tv": self.eh_tv, "macs": macs or self.cfg.get("macs") or []}
        if any(self.cfg.get(k) != v for k, v in novo.items()):
            self.cfg.update(novo)
            self._salvar()

    def _seguir(self):
        """O roteador pode ter trocado o IP do Roku."""
        completa, self._varrer = self._varrer, False
        if not self.cfg.get("uid") or self._achou(procurar_rokus()):
            return
        ip = meu_ip()
        if completa and ip and ip.startswith("192.168.") and time.time() - self._varreu > 60:
            base = ip.rsplit(".", 1)[0]
            self._achou(varrer(_testar_roku, ["%s.%d" % (base, i) for i in range(1, 255)]))
            self._varreu = time.time()

    def _achou(self, lista):
        a = next((a for a in lista if a["uid"] == self.cfg["uid"]), None)
        if a and a["ip"] != self.cfg["ip"]:
            self.cfg["ip"] = a["ip"]
            self._salvar()
            self._ja.set()
        return bool(a)

    def icone(self, app):
        if not any(a["id"] == app for a in self.apps):
            return None
        return baixar_icone("http://%s:%d/query/icon/%s" % (
            self.cfg["ip"], PORTA_ROKU, urllib.parse.quote(app, safe="")))

    def ativar(self):
        if not self.ativa.is_set():
            self.situacao = "conectando"
            self.ativa.set()

    def desativar(self):
        self.ativa.clear()
        self._ja.set()

    def remover(self):
        self.removida = True
        self.ativa.set()
        self._ja.set()

    def tentar(self):
        self._varrer = True
        self.situacao = "conectando"
        self._ja.set()

    def botao(self, nome):
        tecla = self.TECLAS.get(nome) or (self.TECLAS_TV.get(nome) if self.eh_tv else None)
        if not tecla:
            raise Falha("O Roku não tem esse botão." if nome not in self.TECLAS_TV else
                        "O volume e os canais ficam na TV em que o Roku está ligado, não nele.")
        self._http("POST", "keypress/" + tecla)

    def mover(self, *a):
        raise Falha("O Roku não tem ponteiro. Use as setas.")

    rolar = clicar = mover

    def texto(self, t):
        for c in t:
            self._http("POST", "keypress/Lit_" + urllib.parse.quote(c, safe=""))

    def apagar(self, n):
        for _ in range(min(n, 50)):
            self._http("POST", "keypress/Backspace")

    def confirmar_texto(self):
        self._http("POST", "keypress/Enter")

    def abrir(self, ident):
        if not re.fullmatch(r"[\w.\-]{1,80}", ident):
            raise Falha("App desconhecido.")
        self._http("POST", "launch/" + ident, 10)

    trocar_entrada = abrir

    def canal(self, numero):
        """O Roku nao recebe os numeros um a um: abre a antena direto no canal."""
        if not self.eh_tv:
            raise Falha("Os canais ficam na TV em que o Roku está ligado, não nele.")
        if not re.fullmatch(r"\d{1,3}(\.\d{1,3})?", numero):
            raise Falha("Esse canal não parece certo. Exemplo: 5.1")
        self._http("POST", "launch/tvinput.dtv?ch=" + numero, 10)

    def pedir(self, *a, **k):
        raise Falha("O Roku não aceita esse pedido.")

    def energia(self):
        if not self.eh_tv:
            raise Falha("Este Roku fica sempre ligado. Desligue a TV em que ele está.")
        d = roku_info(self.cfg["ip"])
        if d and d.get("power-mode") == "PowerOn":
            self._http("POST", "keypress/PowerOff")
            self._ja.set()
            return "Desligando a TV"
        if d is None and not self.cfg.get("macs"):
            raise Falha("Desta vez, ligue pelo controle da TV. Depois eu aprendo a ligar daqui.")
        threading.Thread(target=self._ligar, daemon=True).start()
        return "Pedi para a TV ligar"

    def _ligar(self):
        """Dormindo, a TV nao responde a comandos: so acorda com o chamado pela rede."""
        fim = time.time() + 20
        while time.time() < fim and not self.removida:
            d = roku_info(self.cfg["ip"], 1.5)
            if d and d.get("power-mode") == "PowerOn":
                break
            try:
                if d:
                    self._http("POST", "keypress/PowerOn")
                elif self.cfg.get("macs"):
                    acordar(self.cfg["macs"], self.cfg["ip"])
            except Falha:
                pass
            time.sleep(1.5)
        self._busca = None                      # se nao apareceu, pode ter mudado de endereco
        self._ja.set()

    def estado(self):
        botoes = list(self.TECLAS) + (list(self.TECLAS_TV) if self.eh_tv else [])
        return {"marca": "roku", "situacao": self.situacao, "motivo": "", "externo": False,
                "volume": None, "mudo": False, "apps": self.apps, "entradas": self.entradas,
                "botoes": botoes, "energia": self.eh_tv,
                "alerta": self.AJUSTE if self.limitado and self.situacao == "conectada" else ""}


# ---------------------------------------------------------------- Samsung

class Samsung(TV):
    """Uma Samsung de 2016 em diante (Tizen).

    Conferido com projetos abertos (samsungtvws, Home Assistant e openHAB): na primeira
    conexao a TV pergunta se pode, e devolve uma chave que vale dai em diante.
    """

    NOME = "Controle de Casa"               # aparece no pedido que surge na tela da TV
    TECLAS = {
        "UP": "UP", "DOWN": "DOWN", "LEFT": "LEFT", "RIGHT": "RIGHT", "ENTER": "ENTER",
        "BACK": "RETURN", "HOME": "HOME", "EXIT": "EXIT", "MENU": "MENU", "INFO": "INFO",
        "GUIDE": "GUIDE", "LIST": "CH_LIST", "DASH": "PLUS100", "MUTE": "MUTE",
        "VOLUMEUP": "VOLUP", "VOLUMEDOWN": "VOLDOWN", "CHANNELUP": "CHUP", "CHANNELDOWN": "CHDOWN",
        "RED": "RED", "GREEN": "GREEN", "YELLOW": "YELLOW", "BLUE": "CYAN",
        "PLAY": "PLAY", "PAUSE": "PAUSE", "REWIND": "REWIND", "FASTFORWARD": "FF",
    }
    TECLAS.update((n, n) for n in "0123456789")
    # As Samsung mais novas nao mandam a lista de apps: pergunta por estes, um a um. O nome
    # mostrado e o que a TV responde; numero que ela nao conhece simplesmente nao aparece.
    APPS = ("3201907018807 11101200001 111299001912 3201910019365 3201512006785 3201901017640 "
            "3202204027038 3201908019022 3202301029760 3201601007230 3201807016597 3201606009684 "
            "3201808016802 3201611010983 3201608010191 org.tizen.browser").split()
    RECUSOU = ("Toque em “Tentar de novo” e escolha Permitir na tela da TV. Se o pedido não aparecer, abra na TV "
               "Configurações > Geral (ou Conexão) > Gerenciador de dispositivos externos > Gerenciador de conexão "
               "de dispositivos, e libere o “Controle de Casa”.")
    ANTIGA = ("Esta Samsung é de um modelo mais antigo, que conversa de outro jeito. Por enquanto este controle "
              "só funciona com as Samsung de 2016 em diante.")

    def __init__(self, cfg, salvar):
        self.recado = ""
        self._escrito = ""                  # a TV troca o texto inteiro a cada envio
        self._tipos = {}
        self._quadro_tv = cfg.get("quadro") is True     # The Frame: desligar e segurar o botao
        self._lista = threading.Event()
        self._passo = threading.Lock()
        self._ultima = 0
        self._ligando = False
        super().__init__(cfg, salvar)
        self.mudo = None                    # ela nao conta se esta no mudo
        self.entradas = [{"id": "KEY_HDMI", "nome": "HDMI", "ligada": False},
                         {"id": "KEY_SOURCE", "nome": "Escolher na tela da TV", "ligada": False}]

    # conexao ------------------------------------------------------------
    def _abrir_canal(self, seguro=True):
        url = "%s://%s:%d/api/v2/channels/samsung.remote.control?name=%s" % (
            "wss" if seguro else "ws", self.cfg["ip"], PORTA_SAMSUNG_WSS if seguro else PORTA_SAMSUNG,
            urllib.parse.quote(base64.b64encode(self.NOME.encode()).decode(), safe=""))
        if seguro and self.cfg.get("chave"):
            url += "&token=" + urllib.parse.quote(self.cfg["chave"], safe="")
        return WebSocket(url)

    def _conectar(self):
        d = samsung_info(self.cfg["ip"])
        if d is None:
            raise OSError("sem resposta de " + self.cfg["ip"])
        if self.cfg.get("uid") and d["uid"] and self.cfg["uid"] != d["uid"]:
            raise OSError("outra TV esta usando esse IP")
        self._guardar(d)
        if d["dormindo"]:                   # em algumas, so abrir a conversa ja liga a TV
            raise OSError("a TV esta em espera")
        try:
            ws = self._abrir_canal()
        except (OSError, ValueError):
            if d["pede_chave"]:
                raise
            ws = self._abrir_canal(seguro=False)        # as primeiras, de 2016
        self._ws = ws
        if not self.ativa.is_set():
            raise OSError("outra TV foi escolhida")
        respondeu = threading.Event()

        def perguntando():                  # sem resposta logo, o pedido esta na tela da TV
            if not respondeu.wait(0.8 if d["pede_chave"] and not self.cfg.get("chave") else 3) \
                    and self._ws is ws and self.ativa.is_set():
                self.situacao = "autorizar"
                if not respondeu.wait(90):  # a TV sumiu com o pedido aberto
                    ws.fechar()
        threading.Thread(target=perguntando, daemon=True).start()
        try:
            while True:
                m = self._evento(ws)
                evento = m.get("event")
                if evento == "ms.channel.connect":
                    break
                if evento == "ms.error":
                    self._recusou(self.ANTIGA)
                if evento == "ms.channel.unauthorized":
                    self._recusou(self.RECUSOU)
                if evento == "ms.channel.timeOut":
                    raise OSError("ninguem respondeu ao pedido")
        except (OSError, ValueError):
            # Insistir faria o pedido voltar a tela da TV sem parar.
            if self.situacao == "autorizar" and self._ws is ws and not getattr(ws, "meu", False):
                self._recusou(self.RECUSOU)
            raise
        finally:
            respondeu.set()
        chave = (m.get("data") or {}).get("token")
        self.motivo = self.recado = ""
        if chave and str(chave) != self.cfg.get("chave"):
            self.cfg["chave"] = str(chave)
            self._salvar()

    def _recusou(self, recado):
        self.motivo, self.recado = "recusou", recado
        raise Falha(recado)

    def _recomecar(self):
        if self._ws:
            self._ws.meu = True             # quem encerrou foi o controle, nao a TV
        super()._recomecar()

    @staticmethod
    def _evento(ws):
        m = json.loads(ws.receber())
        return m if isinstance(m, dict) else {}

    def _guardar(self, d):
        """Guarda o que e preciso para reconhecer e ligar a TV depois que ela dormir."""
        novo = {"uid": self.cfg.get("uid") or d["uid"], "quadro": d["quadro"]}
        if d["mac"]:
            novo["macs"] = [d["mac"]]
        self._quadro_tv = d["quadro"]
        if any(self.cfg.get(k) != v for k, v in novo.items()):
            self.cfg.update(novo)
            self._salvar()

    def _seguir_tv(self):
        """O roteador pode ter trocado o IP da TV: acha de novo pelo numero dela."""
        uid = self.cfg.get("uid")
        for a in procurar_samsungs() if uid else ():
            if a["uid"] == uid and a["ip"] != self.cfg["ip"]:
                self.cfg["ip"] = a["ip"]
                self._salvar()
                self._acordar_laco.set()

    def _escutar(self):
        ws = self._ws
        self._escrito = ""
        self.situacao = "conectada"
        threading.Thread(target=self._preparar, args=(ws,), daemon=True).start()
        threading.Thread(target=self._olhar_energia, args=(ws,), daemon=True).start()
        threading.Thread(target=self._vigiar, args=(ws,), daemon=True).start()
        while True:
            try:
                m = self._evento(ws)
            except ValueError:
                continue
            evento = m.get("event")
            if evento == "ed.installedApp.get":
                self._receber_apps(m)
            elif evento in ("ms.remote.imeStart", "ms.remote.imeEnd"):
                self._escrito = ""          # abriu ou fechou um campo de texto
            elif evento == "ms.error" and "ms.remote.control" in str(m.get("data")):
                self._recusou(self.ANTIGA)

    def _olhar_energia(self, ws):
        """Em espera, a TV ainda responde na rede: pergunta de vez em quando se ela dormiu."""
        while self._ws is ws:
            time.sleep(5)
            if USO.agora() and self._ws is ws:
                d = samsung_info(self.cfg["ip"])
                if d and d["dormindo"]:
                    self.situacao = "desligada"
                    ws.fechar()

    def _preparar(self, ws):
        self._lista.clear()
        try:
            self._mandar("ms.channel.emit", {"event": "ed.installedApp.get", "to": "host"})
        except Falha:
            return
        if self._lista.wait(4) or self.apps:
            return
        achados = []
        for ident in self.APPS:
            if self._ws is not ws:
                return
            nome = self._app(ident)
            if nome and nome not in [a["nome"] for a in achados]:
                achados.append({"id": ident, "nome": nome})
        self.apps = achados

    def _receber_apps(self, m):
        lista = (m.get("data") or {}).get("data")
        lista = [a for a in lista if isinstance(a, dict) and a.get("appId")] if isinstance(lista, list) else []
        if lista:
            self._tipos = {str(a["appId"]): a.get("app_type") for a in lista}
            self.apps = sorted(({"id": str(a["appId"]), "nome": str(a.get("name") or a["appId"])} for a in lista),
                               key=lambda a: a["nome"].casefold())
            self._lista.set()

    def _app(self, ident, abrir=False):
        """Pergunta por um app, ou abre. Devolve o nome dele, ou None se a TV nao aceitou."""
        try:
            with urllib.request.urlopen(urllib.request.Request(
                    "http://%s:%d/api/v2/applications/%s" % (self.cfg["ip"], PORTA_SAMSUNG, ident),
                    b"" if abrir else None, method="POST" if abrir else "GET"), timeout=4) as r:
                d = json.loads(r.read(100000) or b"{}")
        except (OSError, ValueError):
            return None
        return (str(d.get("name") or "") or ident) if isinstance(d, dict) else None

    # comandos -----------------------------------------------------------
    def _mandar(self, metodo, dados):
        ws = self._ws
        if not ws or self.situacao != "conectada":
            raise Falha("A TV não está conectada.")
        try:
            ws.enviar(json.dumps({"method": metodo, "params": dados}))
        except OSError:
            ws.fechar()
            raise Falha("A conexão com a TV caiu. Tentando de novo.")

    def _tecla(self, tecla, jeito="Click"):
        with self._passo:                   # toques colados demais se perdem
            time.sleep(max(0, min(0.1, self._ultima + 0.1 - time.time())))
            self._mandar("ms.remote.control", {"Cmd": jeito, "DataOfCmd": tecla, "Option": "false",
                                               "TypeOfRemote": "SendRemoteKey"})
            self._ultima = time.time()

    def botao(self, nome):
        if nome not in self.TECLAS:
            raise Falha("A Samsung não tem esse botão.")
        self._tecla("KEY_" + self.TECLAS[nome])

    def mover(self, *a):
        raise Falha("Nesta TV, use as setas.")

    rolar = clicar = mover

    def _escrever(self, texto):
        self._mandar("ms.channel.emit", {"event": "custom.remote.textReceived", "to": "broadcast"})
        self._mandar("ms.remote.control", {"Cmd": base64.b64encode(texto.encode()).decode(),
                                           "DataOfCmd": "base64", "TypeOfRemote": "SendInputString"})
        self._escrito = texto

    def texto(self, t):
        self._escrever(self._escrito + t)

    def apagar(self, n):
        self._escrever(self._escrito[:-n])

    def confirmar_texto(self):
        self._mandar("ms.remote.control", {"TypeOfRemote": "SendInputEnd"})
        self._escrito = ""

    def abrir(self, ident):
        if ident == "com.webos.app.livetv":     # o botao "TV ao vivo" da pagina
            return self._tecla("KEY_TV")
        if not re.fullmatch(r"[\w.\-]{1,80}", ident):
            raise Falha("App desconhecido.")
        if self.situacao != "conectada":
            raise Falha("A TV não está conectada.")
        if self._app(ident, abrir=True) is None:
            self._mandar("ms.channel.emit", {"event": "ed.apps.launch", "to": "host", "data": {
                "appId": ident, "metaTag": "",
                "action_type": "NATIVE_LAUNCH" if self._tipos.get(ident, 2) != 2 else "DEEP_LINK"}})

    def trocar_entrada(self, ident):
        if ident not in [e["id"] for e in self.entradas]:
            raise Falha("Entrada desconhecida.")
        self._tecla(ident)

    def pedir(self, *a, **k):
        raise Falha("Esta TV não aceita um número exato de volume. Diga: aumenta 5 o volume, ou abaixa 5 o volume.")

    def icone(self, app):
        return None

    def energia(self):
        if self._ligando and self.situacao != "conectada":
            return "Pedi para a TV ligar"
        d = samsung_info(self.cfg["ip"], 1.5)
        if self.situacao == "conectada" and not (d and d["dormindo"]):
            self._ligando = False           # se ainda estava chamando, para: senao ligaria de novo
            if self._quadro_tv:
                threading.Thread(target=self._segurar_desliga, args=(self._ws,), daemon=True).start()
            else:
                self._tecla("KEY_POWER")
                self._desligou(self._ws)
            return "Desligando a TV"
        if not d and not self.cfg.get("macs"):
            raise Falha("Ligue a TV pelo botão dela desta vez. Depois eu aprendo a ligar.")
        self._ligando = True
        threading.Thread(target=self._chamar, args=(self.cfg.get("macs") or [],), daemon=True).start()
        return "Pedi para a TV ligar"

    def _segurar_desliga(self, ws):
        """Na The Frame um toque so mostra o quadro; segurando, ela desliga."""
        try:
            for _ in range(40):
                self._tecla("KEY_POWER", "Press")
            self._tecla("KEY_POWER", "Release")
        except Falha:
            return
        self._desligou(ws)

    def _desligou(self, ws):
        self._calma = time.time() + 8
        time.sleep(0.3)
        self.situacao = "desligada"
        if ws:
            ws.fechar()

    def _chamar(self, macs):
        """Liga pela rede. Se ela atender em espera e nao ligar, aperta o botao por dentro."""
        with self._chamando:
            self.alerta, self._calma = "", 0
            comeco = time.time()
            sinais, atendeu, aperto, procura = 0, False, comeco + 6, comeco + 12
            while time.time() < comeco + 45 and self._ligando and not self.removida:
                USO.marcar()                    # termina de ligar mesmo se a pagina fechar
                d = samsung_info(self.cfg["ip"], 1.5)
                if d and not d["dormindo"]:
                    self._acordar_laco.set()
                    if self.situacao in ("conectada", "autorizar", "negado"):
                        self._ligando = False
                elif self._ligando:
                    atendeu = atendeu or bool(d)
                    if macs:
                        sinais += acordar(macs, self.cfg["ip"])[0]
                    if d and time.time() > aperto and self.cfg.get("chave"):
                        self._apertar_dormindo()
                        aperto = time.time() + 12
                    if not d and time.time() > procura:     # pode ter acordado com outro endereco
                        self._seguir_tv()
                        procura = time.time() + 12
                time.sleep(1)
            if self._ligando and not self.removida:
                self._ligando = False
                self.alerta = ("A TV não ligou. Ligue pelo controle dela desta vez e procure, nas configurações de "
                               "rede da TV, a opção de ligar pelo celular. Sinais enviados: %d. Ela respondeu "
                               "dormindo: %s." % (sinais, "sim" if atendeu else "não"))

    def _apertar_dormindo(self):
        ws = None
        try:
            ws = self._abrir_canal()
            time.sleep(1.5)
            d = samsung_info(self.cfg["ip"], 1.5)
            if d and d["dormindo"]:             # abrir a conversa pode ter bastado: ai nao aperta
                ws.enviar(json.dumps({"method": "ms.remote.control", "params": {
                    "Cmd": "Click", "DataOfCmd": "KEY_POWER", "Option": "false", "TypeOfRemote": "SendRemoteKey"}}))
                time.sleep(0.5)
        except (OSError, ValueError):
            pass
        finally:
            if ws:
                ws.fechar()

    def estado(self):
        if self.situacao == "conectada":
            self.alerta = ""
        return {"marca": "samsung", "situacao": self.situacao, "motivo": "", "recado": self.recado,
                "externo": False, "volume": None, "mudo": False, "alerta": self.alerta, "modelo": "",
                "apps": self.apps, "entradas": self.entradas, "botoes": list(self.TECLAS), "energia": True}


def nova_tv(cfg, salvar):
    return {"roku": Roku, "samsung": Samsung}.get(cfg.get("marca"), TV)(cfg, salvar)


# ------------------------------------------------ Ar-condicionado LG (ThinQ)

# Chave publica do kit oficial da LG (pacote thinqconnect, licenca Apache 2.0).
LG_CHAVE_PUBLICA = "v6GFvkweNo7DK7yD3ylIZ9w52aKBU0eJ7wLXkSR3"
LG_URL = os.environ.get("CONTROLE_LG_URL", "https://api-aic.lgthinq.com")
LG_ERROS = {
    "1103": "A LG não reconheceu esse token. Confira se copiou inteiro.",
    "1218": "A LG não reconheceu esse token. Confira se copiou inteiro.",
    "1302": "A LG não reconheceu esse token. Confira se copiou inteiro.",
    "1303": "A LG não achou essa conta. Confira se o país da conta é o Brasil.",
    "1304": "Abra o app ThinQ e aceite os termos novos. Depois tente de novo.",
    "1305": "O token não tem permissão. Crie outro marcando todas as opções.",
    "1309": "O token não tem permissão. Crie outro marcando todas as opções.",
    "1308": "O token não tem permissão. Crie outro marcando todas as opções.",
    "1306": "A LG limitou os pedidos por enquanto. Espere alguns minutos.",
    "1307": "A LG não liberou esse acesso para o país da conta.",
    "1222": "O ar está sem Wi-Fi ou fora da tomada.",
    "2201": "O ar não aceita essa opção ou temperatura.",
    "2301": "O controle à distância está desligado no ar.",
    "2302": "O ar não aceita isso no estado atual.",
    "2304": "Ligue o ar primeiro.",
    "2305": "O ar não aceita isso no modo atual.",
}


def juntar_ares(cfg, marca, novos):
    """Troca os ares de uma marca pelos da conta, mantendo nome, comodo e casa."""
    antes = {a["id"]: a for a in cfg.ares if a.get("marca", "") == marca}
    prontos = []
    for a in novos:
        a = dict(a, casa=cfg.casa)
        a.update({k: v for k, v in antes.get(a["id"], {}).items() if k in ("nome", "comodo", "casa", "horarios", "modelo")})
        if marca:
            a["marca"] = marca
        prontos.append(a)
    cfg.ares = [a for a in cfg.ares if a.get("marca", "") != marca] + prontos


def acertar_hora(em, relogio, agora):
    """Confere o pedido e devolve (daqui a quantos minutos, minutos do dia)."""
    for v, teto in ((em, 24 * 60), (relogio, 24 * 60 - 1), (agora, 24 * 60 - 1)):
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= teto):
            raise Falha("Esse horário não vale. Escolha até 24 horas.")
    if em is None and relogio is None:
        raise Falha("Diga o horário, como: 23:30.")
    if agora is None:
        t = time.localtime()
        agora = t.tm_hour * 60 + t.tm_min
    if em is None:
        em = (relogio - agora) % (24 * 60)
    else:
        relogio = (agora + em) % (24 * 60)
    if em < 1:
        raise Falha("Esse horário é agora. Escolha um mais tarde.")
    return em, relogio


class ContaLG:
    """Fala com a API oficial da LG. Precisa de internet."""

    def __init__(self, cfg):
        self.cfg = cfg
        self._perfis = {}
        self._estados = {}
        self._lidos = {}
        self._quando = {}       # hora real da ultima leitura de cada ar
        self._marcas = {}       # horarios marcados por aqui: (ar, acao) -> fim
        self.erro = None
        self._trava = threading.Lock()

    def _http(self, metodo, caminho, corpo=None, token=None, cliente=None):
        cab = {
            "Authorization": "Bearer " + (token or self.cfg.lg.get("token", "")),
            "x-country": "BR",
            "x-message-id": base64.urlsafe_b64encode(uuid.uuid4().bytes)[:-2].decode(),
            "x-client-id": cliente or self.cfg.lg.get("cliente", ""),
            "x-api-key": LG_CHAVE_PUBLICA,
            "x-service-phase": "OP",
            "Accept": "application/json",
        }
        dados = None
        if corpo is not None:
            dados = json.dumps(corpo).encode()
            cab["Content-Type"] = "application/json"
            cab["x-conditional-control"] = "true"
        req = urllib.request.Request(LG_URL + "/" + caminho, dados, cab, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read() or b"{}").get("response")
        except urllib.error.HTTPError as e:
            try:
                erro = json.loads(e.read()).get("error") or {}
            except (ValueError, AttributeError):
                erro = {}
            cod = str(erro.get("code", e.code))
            raise Falha(LG_ERROS.get(cod, "A LG recusou o pedido (código %s)." % cod))
        except (OSError, ValueError):
            raise Falha("Não consegui falar com a LG. Confira a internet do celular.")

    def conectar(self, token):
        token = "".join(token.split())
        if not re.fullmatch(r"[\x21-\x7e]{10,1000}", token):
            raise Falha("Esse token não parece certo. Copie de novo no site da LG.")
        cliente = self.cfg.lg.get("cliente") or "thinq-open-" + str(uuid.uuid4())
        ares = self._listar(token, cliente)
        if not ares:
            raise Falha("A conta conectou, mas não tem ar-condicionado LG nela.")
        self.cfg.lg = {"token": token, "cliente": cliente}
        juntar_ares(self.cfg, "", ares)
        self._perfis.clear()
        self.erro = None
        self.cfg.salvar()

    def _listar(self, token=None, cliente=None):
        ares = []
        for d in self._http("GET", "devices", token=token, cliente=cliente) or []:
            info = d.get("deviceInfo") or {}
            if info.get("deviceType") == "DEVICE_AIR_CONDITIONER":
                ares.append({"id": d["deviceId"], "nome": info.get("alias") or "Ar LG",
                             "modelo": info.get("modelName", "")})
        return ares

    def sair(self):
        self.cfg.lg = {}
        juntar_ares(self.cfg, "", [])
        self._perfis.clear()
        self._estados.clear()
        self.cfg.salvar()

    # leitura ------------------------------------------------------------
    def _perfil(self, ident):
        if ident not in self._perfis:
            p = (self._http("GET", "devices/%s/profile" % ident) or {}).get("property") or {}
            self._perfis[ident] = p[0] if isinstance(p, list) else p
        return self._perfis[ident]

    def atualizar(self, ident, idade=60):
        """Le o estado do ar, no maximo uma vez a cada 'idade' segundos."""
        with self._trava:
            if time.time() - self._lidos.get(ident, 0) < idade:
                return
            self._lidos[ident] = time.time()
            try:
                self._perfil(ident)
                self._estados[ident] = self._http("GET", "devices/%s/state" % ident) or {}
                self._quando[ident] = time.time()
                self.erro = None
            except Falha as e:
                self.erro = str(e)

    @staticmethod
    def _escrita(prop):
        """Valores que o ar aceita, ou None se nao der para mudar."""
        if isinstance(prop, dict) and "w" in (prop.get("mode") or []):
            v = prop.get("value")
            return v.get("w") if isinstance(v, dict) else True
        return None

    @staticmethod
    def _temperatura(bloco):
        if isinstance(bloco.get("temperatureInUnits"), list):
            for t in bloco["temperatureInUnits"]:
                if t.get("unit") == "C":
                    return "temperatureInUnits", t
        t = bloco.get("temperature")
        return "temperature", t if isinstance(t, dict) else {}

    def _alvo(self, ident, modo):
        """Qual campo de temperatura usar no modo atual, e os limites dele."""
        recurso, perfil = self._temperatura(self._perfis.get(ident) or {})
        proprio = {"COOL": "coolTargetTemperature", "HEAT": "heatTargetTemperature",
                   "AUTO": "autoTargetTemperature"}.get(modo)
        for campo in (proprio, "targetTemperature"):
            faixa = self._escrita(perfil.get(campo)) if campo else None
            if faixa:
                return recurso, campo, faixa if isinstance(faixa, dict) else {}
        return recurso, None, {}

    def estado(self, ident):
        p, e = self._perfis.get(ident), self._estados.get(ident)
        if p is None or e is None:
            return {"pronto": False, "erro": self.erro}
        modo = (e.get("airConJobMode") or {}).get("currentJobMode")
        _, t = self._temperatura(e)
        _, campo, faixa = self._alvo(ident, modo)
        alvo = t.get("targetTemperature")
        if alvo is None and campo:
            alvo = t.get(campo)
        fluxo_p, fluxo = p.get("airFlow") or {}, e.get("airFlow") or {}
        v = "windStrengthDetail" if "windStrengthDetail" in fluxo_p else "windStrength"
        dir_p, direcao = p.get("windDirection") or {}, e.get("windDirection") or {}

        def chave(bloco_p, bloco, nome):
            return bool(bloco.get(nome)) if self._escrita(bloco_p.get(nome)) else None

        lista = self._escrita((p.get("airConJobMode") or {}).get("currentJobMode"))
        luz = self._luz(ident)
        ventos = self._escrita(fluxo_p.get(v))
        return {
            "pronto": True, "erro": self.erro,
            "ligado": (e.get("operation") or {}).get("airConOperationMode") == "POWER_ON",
            "modo": modo, "modos": lista if isinstance(lista, list) else [],
            "alvo": alvo, "ambiente": t.get("currentTemperature"),
            "muda_alvo": bool(campo),
            "min": faixa.get("min", 18), "max": faixa.get("max", 30),
            "passo": faixa.get("step", 1) or 1,
            "vento": fluxo.get(v), "ventos": ventos if isinstance(ventos, list) else [],
            "vertical": chave(dir_p, direcao, "rotateUpDown"),
            "lados": chave(dir_p, direcao, "rotateLeftRight"),
            "economia": chave(p.get("powerSave") or {}, e.get("powerSave") or {}, "powerSaveEnabled"),
            "luz": (e.get("display") or {}).get("light") != luz[False] if luz else None,
            "horarios": {a: self._horario(ident, a) for a in ("ligar", "desligar")
                         if self._campos_hora(ident, a)},
        }

    def _luz(self, ident):
        """Como este ar chama a luz do visor acesa e apagada, ou None se nao der para mudar."""
        v = self._escrita(((self._perfis.get(ident) or {}).get("display") or {}).get("light"))
        v = v if isinstance(v, list) else []
        apaga = [x for x in v if str(x).upper().endswith(("OFF", "FALSE"))]
        acende = [x for x in v if x not in apaga]
        return {True: acende[0], False: apaga[0]} if apaga and acende else None

    # horarios -----------------------------------------------------------
    def _campos_hora(self, ident, acao):
        """Onde este ar guarda o horario: [(tipo, bloco, final do campo)]."""
        p = self._perfis.get(ident) or {}
        fim = "Start" if acao == "ligar" else "Stop"
        opcoes = [("relativo", "timer", fim), ("relogio", "timer", fim)]
        if acao == "desligar":
            opcoes.append(("relativo", "sleepTimer", fim))
        return [o for o in opcoes
                if self._escrita((p.get(o[1]) or {}).get(self._campo(o[0], "Hour", fim)))]

    @staticmethod
    def _campo(tipo, parte, fim):
        prefixo = "relative" if tipo == "relativo" else "absolute"
        return prefixo + fim + "Timer" if parte == "Timer" else prefixo + parte + "To" + fim

    def _horario(self, ident, acao):
        """O que esta marcado agora: {"fim": epoch}, {"relogio": minutos do dia} ou None."""
        e = self._estados.get(ident) or {}
        for tipo, bloco, fim in self._campos_hora(ident, acao):
            b = e.get(bloco) or {}
            h, m = (b.get(self._campo(tipo, x, fim)) for x in ("Hour", "Minute"))
            sinal = b.get(self._campo(tipo, "Timer", fim))
            h = h if isinstance(h, int) else -1
            m = m if isinstance(m, int) else 0
            if sinal == "UNSET" or h < 0 or m < 0 or (sinal != "SET" and h == m == 0):
                continue
            if tipo == "relogio":
                return {"relogio": h * 60 + m}
            resta = h * 60 + m
            lido = self._quando.get(ident, time.time()) + resta * 60
            marca, pedido = self._marcas.get((ident, acao), (0, 0))
            # Alguns ares repetem as horas pedidas em vez de contar o que falta.
            if marca > time.time() and (abs(lido - marca) <= 180 or resta == pedido):
                lido = marca
            return {"fim": int(lido)}
        return None

    def marcar(self, ident, acao, em=None, relogio=None, agora=None):
        """Grava no ar um horario para ligar ou desligar.

        em: daqui a quantos minutos. relogio: minutos do dia (3h30 = 210).
        agora: minutos do dia no celular, para converter um no outro.
        """
        if not self.estado(ident)["pronto"]:
            raise Falha(self.erro or "Ainda estou lendo o ar. Tente de novo em instantes.")
        campos = self._campos_hora(ident, acao)
        if not campos:
            raise Falha("Este ar não aceita horário por aqui. Use o app ThinQ.")
        quer = "relogio" if em is None else "relativo"
        em, relogio = acertar_hora(em, relogio, agora)
        tipo, bloco, fim = next((c for c in campos if c[0] == quer), campos[0])
        h, m = divmod(em if tipo == "relativo" else relogio, 60)
        corpo = {self._campo(tipo, "Hour", fim): h}
        # Sem os minutos, alguns ares respondem que sim e ignoram o pedido.
        if self._escrita((self._perfis[ident].get(bloco) or {}).get(self._campo(tipo, "Minute", fim))):
            corpo[self._campo(tipo, "Minute", fim)] = m
        elif m:
            raise Falha("Este ar só aceita horas cheias. Tente: daqui a %d h." % (h + 1))
        inicio = time.time() // 60 * 60         # minuto cheio, como o relogio mostra
        self._marcas.pop((ident, acao), None)
        self._http("POST", "devices/%s/control" % ident, {bloco: corpo})
        # A LG pode dizer que sim e o ar ignorar: so confirma depois de ler de volta.
        ficou = None
        for _ in range(4):
            time.sleep(2)
            self.atualizar(ident, 0)
            if self.erro:
                continue
            ficou = self._horario(ident, acao)
            if ficou and self._perto(ficou, inicio + em * 60, relogio):
                self._marcas[ident, acao] = (inicio + em * 60, em)
                return relogio
        if self.erro:
            raise Falha("Pedi o horário, mas não consegui confirmar. " + self.erro)
        if ficou:
            raise Falha("O ar marcou um horário diferente do pedido. Confira na tela do ar.")
        raise Falha("O ar não aceitou esse horário." + (
            " Tente em horas cheias, como: daqui a %d h." % (h + 1) if m and tipo == "relativo" else ""))

    @staticmethod
    def _perto(ficou, fim, relogio):
        if "fim" in ficou:
            return abs(ficou["fim"] - fim) <= 180
        return ficou["relogio"] == relogio

    def desmarcar(self, ident, acao):
        campos = self._campos_hora(ident, acao)
        if not campos:
            raise Falha("Este ar não aceita horário por aqui. Use o app ThinQ.")
        self._marcas.pop((ident, acao), None)
        for tipo, bloco, fim in campos:
            p = self._perfis[ident].get(bloco) or {}
            pode = self._escrita(p.get(self._campo(tipo, "Timer", fim)))
            if pode is True or (isinstance(pode, list) and "UNSET" in pode):
                corpo = {self._campo(tipo, "Timer", fim): "UNSET"}
            else:
                zero = 0 if tipo == "relativo" else -1
                corpo = {self._campo(tipo, x, fim): zero for x in ("Hour", "Minute")
                         if self._escrita(p.get(self._campo(tipo, x, fim)))}
            if len(campos) > 1 and not self._marcado_em(ident, tipo, bloco, fim):
                continue
            self._http("POST", "devices/%s/control" % ident, {bloco: corpo})
        for _ in range(4):
            time.sleep(1.5)
            self.atualizar(ident, 0)
            if not self.erro and not self._horario(ident, acao):
                return
        raise Falha("Não consegui confirmar o cancelamento. Confira no app ThinQ.")

    def _marcado_em(self, ident, tipo, bloco, fim):
        b = (self._estados.get(ident) or {}).get(bloco) or {}
        sinal = b.get(self._campo(tipo, "Timer", fim))
        if sinal:
            return sinal == "SET"
        h, m = (b.get(self._campo(tipo, x, fim)) or 0 for x in ("Hour", "Minute"))
        return h >= 0 and h + m > 0

    # comandos -----------------------------------------------------------
    def comandar(self, ident, acao, valor):
        est = self.estado(ident)
        if not est["pronto"]:
            raise Falha(self.erro or "Ainda estou lendo o ar. Tente de novo em instantes.")
        fluxo = (self._perfis[ident].get("airFlow") or {})
        v = "windStrengthDetail" if "windStrengthDetail" in fluxo else "windStrength"
        if acao == "ligado":
            corpo = {"operation": {"airConOperationMode": "POWER_ON" if valor else "POWER_OFF"}}
        elif acao == "modo" and valor in est["modos"]:
            corpo = {"airConJobMode": {"currentJobMode": valor}}
        elif acao == "vento" and valor in est["ventos"]:
            corpo = {"airFlow": {v: valor}}
        elif acao == "vertical" and est["vertical"] is not None:
            corpo = {"windDirection": {"rotateUpDown": bool(valor)}}
        elif acao == "lados" and est["lados"] is not None:
            corpo = {"windDirection": {"rotateLeftRight": bool(valor)}}
        elif acao == "economia" and est["economia"] is not None:
            corpo = {"powerSave": {"powerSaveEnabled": bool(valor)}}
        elif acao == "luz" and est["luz"] is not None:
            corpo = {"display": {"light": self._luz(ident)[bool(valor)]}}
        elif acao == "alvo":
            if not est["ligado"]:
                raise Falha("Ligue o ar primeiro.")
            recurso, campo, _ = self._alvo(ident, est["modo"])
            if not campo:
                raise Falha("Este modo não usa temperatura.")
            if isinstance(valor, bool) or not isinstance(valor, (int, float)) \
                    or not est["min"] <= valor <= est["max"]:
                raise Falha("O ar aceita de %g a %g graus." % (est["min"], est["max"]))
            corpo = {recurso: {campo: valor, "unit": "C"}}
        else:
            raise Falha("Este ar não tem essa opção.")
        self._http("POST", "devices/%s/control" % ident, corpo)
        # Mostra logo a mudanca e confere com o ar alguns segundos depois.
        with self._trava:
            e = self._estados[ident]
            for bloco, campos in corpo.items():
                if acao == "alvo":
                    _, t = self._temperatura(e)
                    t[campo] = t["targetTemperature"] = valor
                else:
                    e.setdefault(bloco, {}).update(campos)
            self._lidos[ident] = time.time() - 55


# --------------------------------------- Ar-condicionado Hisense (ConnectLife)

# A Hisense nao tem acesso oficial para programas. Este e o caminho do app
# ConnectLife, mapeado pela comunidade (github.com/bilan/connectlife-api-connector,
# licenca MIT). As chaves sao do app, iguais para todos, e nao da conta de ninguem.
HS_CONTA = os.environ.get("CONTROLE_HS", "https://accounts.eu1.gigya.com")
HS_LOGIN = os.environ.get("CONTROLE_HS", "https://oauth.hijuconn.com")
HS_API = os.environ.get("CONTROLE_HS", "https://clife-eu-gateway.hijuconn.com")
HS_SITE = "4_yhTWQmHFpZkQZDSV1uV-_A"
HS_ID = "5065059336212"
HS_SEGREDO = "07swfKgvJhC3ydOUS9YV_SwVz0i4LKqlOLGNUukYHVMsJRF1b-iWeUGcNlXyYCeK"
HS_VOLTA = "https://api.connectlife.io/swagger/oauth2-redirect.html"
HS_APP = "47110565134383"
HS_APP_SEGREDO = "yOzhz6junYno-nmULM3Wr7PU_dpSZN22ZdluvVWZ4uW5ZwwG8fIGCHTbrhcnU-iv"
HS_SUFIXO = "D9519A4B756946F081B7BB5B5E8D1197"
HS_CHAVE = int(os.environ.get("CONTROLE_HS_CHAVE") or (
    "cb25ab346eaae3be47207bbbb0c56ebc7a1feaf9603de8b19b16b810bfd4b2f56f1cfcf7dcd9d6a107ad42a8adf5304d"
    "cd48cc5f0d0a958f4f5cce22a8751453e752c8d0ead636562222760b615c729a6cc09b4828bdcd44c16f4fd3c587a365"
    "3ffe0551c40aa2380a15b17b29a71c24f2981e5c1a3bbaa0a088cbc401e548e5c6a6e70970e90fcd3d84aac4959d6f2c"
    "9fc91e9ef3668215c36b2860c6c87a032c4ae247a12699449e65ff89809f36815792719c2ea15661c720073ddfc9bbf1"
    "df40bfd08814d7df342fc42c500bf97ac66637cba09db4602d1c4a46591040bc5002264c65d293031ebae587e54f760c"
    "1c9bc4144f1cd97160a311f348c73807"), 16)
DESPERTAR = float(os.environ.get("CONTROLE_DESPERTAR", 5))
HS_MODOS = {"0": "FAN", "1": "HEAT", "2": "COOL", "3": "AIR_DRY", "4": "AUTO"}
HS_VENTOS = {"0": "AUTO", "5": "LOW", "6": "LOW_MID", "7": "MID", "8": "MID_HIGH", "9": "HIGH"}
HS_CHAVES = {"vertical": "t_up_down", "lados": "t_left_right", "economia": "t_eco",
             "silencio": "t_fan_mute", "rapido": "t_super", "dormir": "t_sleep"}
HS_PALETA = "765432"          # posicoes fixas da paleta, de cima para baixo (0 e 1 oscilam)
HS_ENTRAR = ("A Hisense pediu para entrar de novo. Na tela inicial, toque em "
             "Adicionar ar-condicionado Hisense e entre com a senha.")


class LoginRecusado(Falha):
    """A Hisense nao aceita mais este acesso: precisa entrar de novo."""


class ContaHisense:
    """Fala com a nuvem da Hisense. Mesmos metodos da ContaLG. Precisa de internet."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.erro = None
        self._estados = {}      # id -> propriedades, tudo em texto
        self._fora = set()      # ares sem Wi-Fi
        self._valores = {}      # (tipo, recurso) -> {propriedade: valores aceitos}
        self._lido = 0
        self._trava = threading.Lock()
        self._trava_token = threading.RLock()
        self._recados = {}      # ar -> o que aconteceu com o ultimo horario
        threading.Thread(target=self._despertar, daemon=True).start()

    # login --------------------------------------------------------------
    def conectar(self, email, senha):
        """Entra com a conta do ConnectLife. A senha nao fica guardada."""
        c = self._formulario(HS_CONTA + "/accounts.login",
                             {"loginID": email.strip(), "password": senha, "APIKey": HS_SITE})
        cod = str(c.get("errorCode") or 0)
        if cod in ("403042", "403043", "403047"):
            raise Falha("E-mail ou senha não conferem. Use a senha do ConnectLife, não a do Gmail.")
        if cod == "206001":
            raise Falha("Abra o app ConnectLife e aceite os termos novos. Depois tente de novo.")
        if cod == "403120":
            raise Falha("A Hisense bloqueou a conta por enquanto, por muitas tentativas. Espere um pouco.")
        if cod != "0":
            raise Falha("A Hisense não aceitou o login (código %s)." % cod)
        try:
            passe = self._formulario(HS_CONTA + "/accounts.getJWT", {
                "APIKey": HS_SITE, "login_token": c["sessionInfo"]["cookieValue"]})["id_token"]
            codigo = self._pedir_token("/oauth/authorize", json.dumps({
                "client_id": HS_ID, "redirect_uri": HS_VOLTA, "idToken": passe, "response_type": "code",
                "thirdType": "CDC", "thirdClientId": c["UID"]}).encode(), "application/json")["code"]
        except (KeyError, TypeError):
            raise Falha("O login entrou, mas a Hisense não liberou o acesso. Tente de novo mais tarde.")
        self._guardar(self._token({"grant_type": "authorization_code", "code": codigo}), nova=True)
        try:
            ares = self._listar()
            if not ares:
                raise Falha("A conta entrou, mas não tem ar-condicionado nela.")
            for a in ares:
                try:
                    self._aceitos(a)
                except Falha:
                    pass                    # sem a lista, vale o que o ar informa
        except Falha:
            self.cfg.hs = {}
            raise
        juntar_ares(self.cfg, "hisense", ares)
        self.erro = None
        self.cfg.salvar()
        return "ar:" + ares[0]["id"]

    def sair(self):
        self.cfg.hs = {}
        juntar_ares(self.cfg, "hisense", [])
        self._estados.clear()
        self.cfg.salvar()

    @staticmethod
    def _enviar(url, corpo, tipo):
        req = urllib.request.Request(url, corpo, {
            "User-Agent": "controle-lg", "Accept": "application/json", "Content-Type": tipo})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                d = json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500:
                raise LoginRecusado(HS_ENTRAR)
            raise Falha("A Hisense está fora do ar agora. Tente mais tarde.")
        except (OSError, ValueError):
            raise Falha("Não consegui falar com a Hisense. Confira a internet do celular.")
        return d if isinstance(d, dict) else {}

    def _formulario(self, url, dados):
        return self._enviar(url, urllib.parse.urlencode(dados).encode(), "application/x-www-form-urlencoded")

    def _pedir_token(self, caminho, corpo, tipo):
        return self._enviar(HS_LOGIN + caminho, corpo, tipo)

    def _token(self, dados):
        t = self._formulario(HS_LOGIN + "/oauth/token", dict(
            dados, client_id=HS_ID, client_secret=HS_SEGREDO, redirect_uri=HS_VOLTA))
        if not t.get("access_token"):
            raise LoginRecusado(HS_ENTRAR)
        return t

    def _guardar(self, t, nova=False):
        antes = {} if nova else self.cfg.hs
        try:
            dura = int(t.get("expires_in") or 3600)
        except (TypeError, ValueError):
            dura = 3600
        self.cfg.hs = {"token": t["access_token"], "renova": t.get("refresh_token") or antes.get("renova", ""),
                       "vence": time.time() + dura - 120}
        self.cfg.salvar()

    def _acesso(self, recusado=None):
        """Token valido, renovado quando vence ou quando a Hisense recusa o atual."""
        with self._trava_token:
            h = self.cfg.hs
            if not h.get("token"):
                raise Falha(HS_ENTRAR)
            if h["token"] == recusado or time.time() >= h.get("vence", 0):
                if not h.get("renova"):
                    raise Falha(HS_ENTRAR)
                try:
                    self._guardar(self._token({"grant_type": "refresh_token", "refresh_token": h["renova"]}))
                except LoginRecusado:
                    self.cfg.hs = {}        # a tela volta a pedir a senha; os ares ficam na lista
                    self.cfg.salvar()
                    raise
            return self.cfg.hs["token"]

    # pedidos ------------------------------------------------------------
    @staticmethod
    def _assinar(corpo):
        """Assinatura que o app manda: SHA-256 dos campos, cifrado com a chave publica (RSA PKCS#1 v1.5)."""
        texto = "&".join("%s=%s" % (k, json.dumps(v, separators=(",", ":")) if isinstance(v, (dict, list)) else v)
                         for k, v in sorted(corpo.items()))
        resumo = hashlib.sha256((texto + HS_SUFIXO).encode()).digest()
        tam = (HS_CHAVE.bit_length() + 7) // 8
        enche = bytes(secrets.randbelow(255) + 1 for _ in range(tam - 3 - len(resumo)))
        bloco = int.from_bytes(b"\0\2" + enche + b"\0" + resumo, "big")
        return base64.b64encode(pow(bloco, 65537, HS_CHAVE).to_bytes(tam, "big")).decode()

    def _http(self, metodo, caminho, dados=None, tentativa=0, recusado=None):
        token = self._acesso(recusado)
        corpo = {"accessToken": token, "appId": HS_APP, "appSecret": HS_APP_SEGREDO, "languageId": "1",
                 "randStr": secrets.token_hex(16), "timeStamp": str(int(time.time() * 1000)),
                 "timezone": "1.0", "version": "5.0", **(dados or {})}
        corpo["sign"] = self._assinar(corpo)
        url, envio, cab = HS_API + caminho, None, {"User-Agent": "controle-lg", "Accept": "application/json"}
        if metodo == "GET":
            url += "?" + urllib.parse.urlencode(corpo)
        else:
            envio = json.dumps(corpo).encode()
            cab["Content-Type"] = "application/json"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, envio, cab, method=metodo), timeout=20) as r:
                situacao, resp = 200, json.loads(r.read())
        except urllib.error.HTTPError as e:
            situacao, resp = e.code, {}
        except (OSError, ValueError):
            raise Falha("Não consegui falar com a Hisense. Confira a internet do celular.")
        if situacao == 401 and tentativa < 1:
            return self._http(metodo, caminho, dados, 1, token)
        if situacao != 200 or not isinstance(resp, dict):
            raise Falha("A Hisense recusou o pedido (resposta %s)." % situacao)
        if isinstance(resp.get("response"), dict):
            resp = resp["response"]
        if str(resp.get("resultCode", 0)) == "0":
            return resp
        cod = str(resp.get("errorCode", resp.get("resultCode")))
        if tentativa < 1 and cod in ("100026", "101005"):   # token recusado; pedido repetido
            return self._http(metodo, caminho, dados, 1, token if cod == "100026" else None)
        if cod == "100026":
            raise Falha(HS_ENTRAR)
        raise Falha("O ar não aceitou isso agora (código %s)." % cod)

    def _listar(self):
        """Le todos os aparelhos da conta de uma vez, ja com o estado de cada um."""
        ares = []
        for d in self._http("GET", "/clife-svc/pu/get_device_status_list").get("deviceList") or []:
            e = d.get("statusList")
            e = {k: str(v) for k, v in e.items()} if isinstance(e, dict) else {}
            tipo, ident = str(d.get("deviceTypeCode")), str(d.get("deviceId") or "")
            if tipo not in ("006", "008", "009") or not ident or not d.get("puid"):
                continue
            if tipo == "006" and "t_work_mode" not in e:    # 006 tambem e desumidificador
                continue
            if e:
                self._estados[ident] = e
            (self._fora.add if str(d.get("offlineState")) == "0" else self._fora.discard)(ident)
            ares.append({"id": ident, "puid": d["puid"], "nome": d.get("deviceNickName") or "Ar Hisense",
                         "tipo": tipo, "recurso": str(d.get("deviceFeatureCode") or "")})
        self._lido = time.time()
        return ares

    def _aceitos(self, a):
        """Valores que este modelo aceita em cada propriedade."""
        chave = (a.get("tipo"), a.get("recurso"))
        if chave not in self._valores:
            r = self._http("GET", "/clife-svc/get_property_list",
                           {"deviceTypeCode": chave[0], "deviceFeatureCode": chave[1]})
            lista = next((r[k] for k in ("status", "data", "propertyList") if isinstance(r.get(k), list)), [])
            self._valores[chave] = {p["propertyKey"]: str(p.get("propertyValueList") or "")
                                    for p in lista if isinstance(p, dict) and p.get("propertyKey")}
        return self._valores[chave]

    # leitura ------------------------------------------------------------
    def _ar(self, ident):
        a = next((a for a in self.cfg.ares if a["id"] == ident and a.get("marca") == "hisense"), None)
        if a is None:
            raise Falha("Esse aparelho não está mais na lista.")
        return a

    def atualizar(self, ident, idade=60):
        with self._trava:
            if time.time() - self._lido < idade and ident in self._estados:
                return
            if self.erro and time.time() - self._lido < min(idade, 20):
                return
            self._lido = time.time()
            try:
                self._listar()
                self.erro = None
            except Falha as e:
                self.erro = str(e)
                return
            try:
                self._aceitos(self._ar(ident))
            except Falha:
                pass                        # sem a lista, vale o que o ar informa

    def estado(self, ident):
        e, a = self._estados.get(ident), self._ar(ident)
        erro = self.erro or ("O ar está sem Wi-Fi ou fora da tomada." if ident in self._fora else None)
        if e is None:
            return {"pronto": False, "erro": erro}
        val = self._valores.get((a.get("tipo"), a.get("recurso"))) or {}
        m = a.get("horarios") or {}

        def opcoes(chave, nomes):
            aceitos = set(val.get(chave, "").split(",")) & set(nomes)
            return [n for v, n in nomes.items() if not aceitos or v in aceitos] if chave in e else []

        def numero(chave):
            try:
                n = float(e.get(chave, ""))
                return int(n) if n == int(n) else n
            except ValueError:
                return None

        def chave(nome):
            k = HS_CHAVES[nome]
            if k not in e or (val and k not in val) or (nome == "lados" and a.get("recurso") == "199"):
                return None
            return e[k] not in ("0", "")

        # so mostra a posicao quando o ar informa e aceita posicoes fixas
        aceitas = val.get("t_swing_angle", "").split(",")
        alturas = [v for v in HS_PALETA if not val or v in aceitas] if "t_swing_angle" in e else []
        paleta = {"total": len(alturas), "lugar": alturas.index(e["t_swing_angle"]) + 1
                  if e["t_swing_angle"] in alturas and e.get("t_up_down") != "1" else None} if len(alturas) > 1 else None
        modo, alvo = HS_MODOS.get(e.get("t_work_mode")), numero("t_temp")
        alvo = alvo or None                 # 0 quer dizer: modo sem temperatura
        faixas = [(int(x), int(y)) for x, y in re.findall(r"(\d+)~(\d+)", val.get("t_temp", ""))]
        minimo, maximo = next((f for f in faixas if alvo is None or f[0] <= alvo <= f[1]), (16, 30))
        return {
            "pronto": True, "erro": erro, "ligado": e.get("t_power") == "1",
            "modo": modo, "modos": opcoes("t_work_mode", HS_MODOS),
            "alvo": alvo, "ambiente": numero("f_temp_in") or None,
            "muda_alvo": modo != "FAN" and alvo is not None,
            "min": minimo, "max": maximo, "passo": 1,
            "vento": HS_VENTOS.get(e.get("t_fan_speed")), "ventos": opcoes("t_fan_speed", HS_VENTOS),
            "horarios": {k: {"fim": int(m[k])} if m.get(k) else None for k in ("ligar", "desligar")},
            "pelo_celular": True, "recado": self._recados.get(ident, ""),
            "paleta": paleta, "_alturas": alturas,
            # nesta propriedade o 1 apaga o visor
            "luz": e["t_dimmer"] != "1" if "t_dimmer" in e and (not val or "t_dimmer" in val) else None,
            **{n: chave(n) for n in HS_CHAVES},
        }

    # comandos -----------------------------------------------------------
    def comandar(self, ident, acao, valor):
        est = self.estado(ident)
        if not est["pronto"]:
            raise Falha(est["erro"] or "Ainda estou lendo o ar. Tente de novo em instantes.")
        if ident in self._fora:
            raise Falha(est["erro"])
        if acao != "ligado" and not est["ligado"]:
            raise Falha("Ligue o ar primeiro.")
        if acao == "ligado":
            muda = {"t_power": "1" if valor else "0"}
        elif acao == "modo" and valor in est["modos"]:
            if valor == est["modo"]:
                return                      # repetir o modo faria o ar perder a temperatura
            muda = {"t_work_mode": next(k for k, v in HS_MODOS.items() if v == valor)}
        elif acao == "vento" and valor in est["ventos"]:
            muda = {"t_fan_speed": next(k for k, v in HS_VENTOS.items() if v == valor)}
        elif acao == "alvo":
            if not est["muda_alvo"]:
                raise Falha("Este modo não usa temperatura.")
            if isinstance(valor, bool) or not isinstance(valor, (int, float)) \
                    or not est["min"] <= valor <= est["max"]:
                raise Falha("O ar aceita de %g a %g graus." % (est["min"], est["max"]))
            muda = {"t_temp": "%d" % round(valor)}
        elif acao == "paleta" and est["paleta"] and valor in ("cima", "baixo"):
            p = est["paleta"]
            # oscilando nao da para saber onde ela esta: comeca do meio
            lugar = (p["total"] + 1) // 2 if p["lugar"] is None else p["lugar"] + (1 if valor == "baixo" else -1)
            if not 1 <= lugar <= p["total"]:
                raise Falha("A paleta já está toda para %s." % valor)
            muda = {"t_swing_angle": est["_alturas"][lugar - 1]}
            if self._estados[ident].get("t_up_down") == "1":
                muda["t_up_down"] = "0"
        elif acao == "luz" and est["luz"] is not None:
            muda = {"t_dimmer": "0" if valor else "1"}
        elif acao in HS_CHAVES and est[acao] is not None:
            muda = {HS_CHAVES[acao]: "1" if valor else "0"}
        else:
            raise Falha("Este ar não tem essa opção.")
        self._http("POST", "/device/pu/property/set", {"puid": self._ar(ident)["puid"], "properties": muda})
        # Mostra logo a mudanca e confere com o ar alguns segundos depois.
        with self._trava:
            self._estados[ident].update(muda)
            self._lido = time.time() - 55

    # horarios -----------------------------------------------------------
    # O Hisense nao guarda horario por este acesso: quem manda na hora e este programa.
    ATRASO = 15 * 60            # depois disso o horario perdido nao vale mais

    def marcar(self, ident, acao, em=None, relogio=None, agora=None):
        em, relogio = acertar_hora(em, relogio, agora)
        a = self._ar(ident)
        a["horarios"] = dict(a.get("horarios") or {}, **{acao: time.time() // 60 * 60 + em * 60})
        self._recados.pop(ident, None)
        self.cfg.salvar()
        return relogio

    def desmarcar(self, ident, acao):
        a = self._ar(ident)
        a["horarios"] = {k: v for k, v in (a.get("horarios") or {}).items() if k != acao}
        self._recados.pop(ident, None)
        self.cfg.salvar()

    def _despertar(self):
        while True:
            time.sleep(DESPERTAR)
            for a in list(self.cfg.ares):
                if a.get("marca") != "hisense":
                    continue
                for acao, hora in sorted((a.get("horarios") or {}).items(), key=lambda x: x[1]):
                    if time.time() >= hora:
                        try:
                            self._cumprir(a, acao, hora)
                        except Exception:       # um erro aqui nao pode parar os proximos
                            pass

    def _cumprir(self, a, acao, hora):
        ident, verbo = a["id"], "ligar" if acao == "ligar" else "desligar"
        quando = time.strftime("%H:%M", time.localtime(hora))
        if time.time() - hora > self.ATRASO:
            recado = "Não deu para %s às %s. O celular estava sem internet ou com o Termux fechado." % (verbo, quando)
        else:
            self._http("POST", "/device/pu/property/set",      # se falhar, tenta de novo em segundos
                       {"puid": a["puid"], "properties": {"t_power": "1" if acao == "ligar" else "0"}})
            recado = "Pedi para %s às %s." % (verbo, quando)
            with self._trava:
                self._estados.get(ident, {})["t_power"] = "1" if acao == "ligar" else "0"
                self._lido = time.time() - 55
        if (a.get("horarios") or {}).get(acao) == hora:     # pode ter sido remarcado enquanto isso
            self.desmarcar(ident, acao)
        self._recados[ident] = recado


# ---------------------------------------- Ar-condicionado Elgin (modulo Tuya)

# O ar fala direto com o celular pelo Wi-Fi da casa. A nuvem da Tuya so e usada uma vez,
# para pegar a chave dele. O protocolo foi mapeado pela comunidade (github.com/jasonacox/tinytuya,
# licenca MIT) e os numeros das funcoes vem do github.com/make-all/tuya-local (licenca MIT).
TUYA_NUVENS = (os.environ.get("CONTROLE_TUYA_NUVEM")
               or "https://openapi.tuyaus.com https://openapi-ueaz.tuyaus.com https://openapi.tuyaeu.com").split()
PORTA_TUYA = int(os.environ.get("CONTROLE_TUYA", "6668"))
TUYA_AVISOS = [int(x) for x in os.environ.get("CONTROLE_TUYA_AVISOS", "6666 6667 7000").split()]
TUYA_ESCUTA = float(os.environ.get("CONTROLE_TUYA_ESCUTA", 7))      # os modulos se anunciam a cada 5 segundos
TUYA_CHAVE_AVISO = hashlib.md5(b"yGAdlopoPVldABfn").digest()        # igual para todos os aparelhos
TUYA_VERSOES = ("3.4", "3.5", "3.3")
EL_MODOS = {"cold": "COOL", "cool": "COOL", "hot": "HEAT", "heat": "HEAT", "wet": "AIR_DRY", "dry": "AIR_DRY",
            "wind": "FAN", "fan": "FAN", "auto": "AUTO"}
EL_VENTOS = {"auto": "AUTO", "mute": "SLOW", "low": "LOW", "low_mid": "LOW_MID", "mid": "MID", "middle": "MID",
             "mid_high": "MID_HIGH", "high": "HIGH", "strength": "POWER", "strong": "POWER", "turbo": "POWER"}
# funcao -> (numero nos ares iguais a este, nomes que a nuvem usa)
EL_FUNCOES = {
    "ligado": ("1", r"switch|power|switch_1"), "alvo": ("2", r"temp_set|set_temp|temperature_set"),
    "ambiente": ("3", r"temp_current|temp_indoor|indoor_temp|current_temp"), "modo": ("4", r"mode|work_mode"),
    "vento": ("5", r"windspeed|wind_speed|fan_speed|fan_speed_enum|fan_level"),
    "visor": ("13", r"light|screen|display|lamp"), "dormir": ("102", r"sleep"),
    "limpeza": ("103", r"(?:self_?)?clean(?:ing)?"), "mofo": ("104", r".*(?:mou?ld|mildew).*"),
    "vertical": ("105", r"swing|switch_vertical|swing_vertical|windshake|shake|u_?d_?swing|swing_u_?d"),
    "ion": ("106", r"health|anion|ion|ionizer|uv"),
}
EL_CHAVES = ("vertical", "dormir", "visor", "ion", "limpeza", "mofo")
EL_PARADO = ("limpeza", "mofo")         # so funcionam com o ar desligado
EL_FAMILIA = {"102", "103", "104", "105"}       # quem tem estes usa os numeros de costume
EL_LONGE = ("Não achei o ar neste Wi-Fi. Ele só responde na casa onde está. "
            "Confira se o celular está no Wi-Fi de lá e se o ar tem energia.")
EL_DUVIDA = ("Não consegui falar com o ar. Ele só responde na casa onde está. Se você está lá, a chave pode ter "
             "mudado: na tela inicial, toque em Ar-condicionado Elgin, desconecte e conecte outra vez.")
EL_RECUSOU = ("O ar recusou a chave. Isso acontece quando ele sai do Smart Life e entra de novo. "
              "Na tela inicial, toque em Ar-condicionado Elgin, desconecte e conecte outra vez.")


def _tabelas_aes():
    pot, x = [], 1
    for _ in range(255):
        pot.append(x)
        x ^= (x << 1) ^ (0x11B if x & 0x80 else 0)
    onde = {v: i for i, v in enumerate(pot)}
    vezes = {n: [0] + [pot[(onde[n] + onde[v]) % 255] for v in range(1, 256)] for n in (2, 3, 9, 11, 13, 14)}
    troca = []
    for v in range(256):
        b = s = pot[-onde[v] % 255] if v else 0
        for _ in range(4):
            b = (b << 1 | b >> 7) & 255
            s ^= b
        troca.append(s ^ 0x63)
    return troca, [troca.index(v) for v in range(256)], vezes


class AES:
    """AES de 128 bits, so o que o protocolo da Tuya usa. O Python do Termux nao traz um pronto."""
    TROCA, VOLTA, VEZES = _tabelas_aes()

    def __init__(self, chave):
        if len(chave) != 16:
            raise ValueError("chave com tamanho errado")
        w, rodada = [list(chave[i:i + 4]) for i in range(0, 16, 4)], 1
        for i in range(4, 44):
            t = list(w[-1])
            if i % 4 == 0:
                t = [self.TROCA[b] for b in t[1:] + t[:1]]
                t[0] ^= rodada
                rodada = self.VEZES[2][rodada]
            w.append([a ^ b for a, b in zip(w[-4], t)])
        self._ch = [sum(w[i:i + 4], []) for i in range(0, 44, 4)]

    def _mistura(self, s, fatores):
        t = [self.VEZES[f] if f > 1 else range(256) for f in fatores]
        return [t[0][s[c + r]] ^ t[1][s[c + (r + 1) % 4]] ^ t[2][s[c + (r + 2) % 4]] ^ t[3][s[c + (r + 3) % 4]]
                for c in (0, 4, 8, 12) for r in range(4)]

    def _bloco(self, b):
        s = [x ^ k for x, k in zip(b, self._ch[0])]
        for n in range(1, 11):
            s = [self.TROCA[s[(i + 4 * (i % 4)) % 16]] for i in range(16)]
            if n < 10:
                s = self._mistura(s, (2, 3, 1, 1))
            s = [x ^ k for x, k in zip(s, self._ch[n])]
        return bytes(s)

    def _desfaz(self, b):
        s = [x ^ k for x, k in zip(b, self._ch[10])]
        for n in range(9, -1, -1):
            s = [self.VOLTA[s[(i - 4 * (i % 4)) % 16]] for i in range(16)]
            s = [x ^ k for x, k in zip(s, self._ch[n])]
            if n:
                s = self._mistura(s, (14, 11, 13, 9))
        return bytes(s)

    def fechar(self, dados, completa=True):
        if completa:
            n = 16 - len(dados) % 16
            dados += bytes([n]) * n
        return b"".join(self._bloco(dados[i:i + 16]) for i in range(0, len(dados), 16))

    def abrir(self, dados):
        if not dados or len(dados) % 16:
            raise ValueError("mensagem cortada")
        d = b"".join(self._desfaz(dados[i:i + 16]) for i in range(0, len(dados), 16))
        n = d[-1]
        if not 1 <= n <= 16 or d[-n:] != bytes([n]) * n:
            raise ValueError("chave errada")
        return d[:-n]

    def gcm(self, iv, dados, junto=b"", abrindo=False):
        """Modo GCM. Devolve (resultado, selo). O selo vale sobre os dados fechados."""
        fluxo = b"".join(self._bloco(iv + struct.pack(">I", i + 2)) for i in range((len(dados) + 15) // 16))
        fora = bytes(a ^ b for a, b in zip(dados, fluxo))
        fechado = dados if abrindo else fora
        h, y = int.from_bytes(self._bloco(bytes(16)), "big"), 0
        tudo = b"".join(x + bytes(-len(x) % 16) for x in (junto, fechado)) \
            + struct.pack(">QQ", len(junto) * 8, len(fechado) * 8)
        for i in range(0, len(tudo), 16):
            x, v, y = y ^ int.from_bytes(tudo[i:i + 16], "big"), h, 0
            for n in range(127, -1, -1):
                if x >> n & 1:
                    y ^= v
                v = v >> 1 ^ (0xE1 << 120 if v & 1 else 0)
        selo = y ^ int.from_bytes(self._bloco(iv + b"\0\0\0\1"), "big")
        return fora, selo.to_bytes(16, "big")


def tuya_lacrar(chave, n, cmd, dados):
    """Mensagem no formato da versao 3.5."""
    topo = struct.pack(">HIII", 0, n, cmd, len(dados) + 28)
    iv = os.urandom(12)
    fechado, selo = AES(chave).gcm(iv, dados, topo)
    return b"\0\0\x66\x99" + topo + iv + fechado + selo + b"\0\0\x99\x66"


def tuya_deslacrar(chave, msg):
    """O conteudo de uma mensagem 3.5 inteira, ja sem o codigo de resposta: (codigo, conteudo)."""
    dados, selo = AES(chave).gcm(msg[18:30], msg[30:-20], msg[4:18], abrindo=True)
    if not hmac.compare_digest(selo, msg[-20:-4]):
        raise ValueError("chave errada")
    return (dados[3], dados[4:]) if dados[:3] == b"\0\0\0" and len(dados) >= 4 else (0, dados)


def ouvir_tuya(ident, espera):
    """Espera o anuncio que o modulo faz sozinho na rede. Devolve (ip, versao) ou None."""
    portas = []
    try:
        for p in TUYA_AVISOS:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            try:
                s.bind(("", p))
            except OSError:
                s.close()
                continue
            portas.append(s)
        try:            # os mais novos so se anunciam quando alguem pergunta
            pergunta = json.dumps({"from": "app", "ip": meu_ip() or ""}).encode()
            portas[-1].sendto(tuya_lacrar(TUYA_CHAVE_AVISO, 0, 0x25, pergunta), ("255.255.255.255", TUYA_AVISOS[-1]))
        except (OSError, IndexError):
            pass
        fim = time.time() + espera
        while portas and time.time() < fim:
            for s in select.select(portas, [], [], max(0, fim - time.time()))[0]:
                msg, origem = s.recvfrom(4096)
                try:
                    if msg[:4] == b"\0\0\x66\x99":
                        d = tuya_deslacrar(TUYA_CHAVE_AVISO, msg)[1].rstrip(b"\0")
                    else:
                        d = msg[20:-8] if msg[:4] == b"\0\0\x55\xaa" else msg
                        d = d if d[:1] == b"{" else AES(TUYA_CHAVE_AVISO).abrir(d)
                    d = json.loads(d)
                    if d.get("gwId") == ident and ipaddress.ip_address(origem[0]).is_private:
                        return origem[0], str(d.get("version") or "")
                except (ValueError, AttributeError, IndexError):
                    pass
    except OSError:
        pass
    finally:
        for s in portas:
            s.close()
    return None


def _testar_tuya(ip):
    try:
        socket.create_connection((ip, PORTA_TUYA), timeout=1.5).close()
        return ip
    except OSError:
        return None


class LinhaTuya:
    """Uma conversa aberta com o ar, nas versoes 3.3, 3.4 e 3.5 do protocolo."""

    def __init__(self, ip, ident, chave, versao):
        self.ip, self.ident, self.versao = ip, ident, versao
        self._chave, self._n, self._sobra, self._outro_jeito = chave.encode(), 0, b"", False
        self._s = socket.create_connection((ip, PORTA_TUYA), timeout=3)
        try:
            self._s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if versao != "3.3":
                self._combinar()
        except BaseException:
            self.fechar()
            raise

    def fechar(self):
        self._s.close()

    def _combinar(self):
        """Da 3.4 em diante, cada conversa usa uma chave propria."""
        meu = os.urandom(16)
        self._enviar(3, meu)
        fim = time.time() + 3
        while True:
            cmd, _, r = self._receber(fim)
            if cmd == 4:
                break
        if len(r) < 48 or not hmac.compare_digest(hmac.new(self._chave, meu, hashlib.sha256).digest(), r[16:48]):
            raise ValueError("chave errada")
        self._enviar(5, hmac.new(self._chave, r[:16], hashlib.sha256).digest())
        nova, aes = bytes(a ^ b for a, b in zip(meu, r)), AES(self._chave)
        self._chave = aes.fechar(nova, completa=False) if self.versao == "3.4" else aes.gcm(meu[:12], nova)[0]

    def _enviar(self, cmd, dados):
        self._n += 1
        topo = self.versao.encode() + bytes(12) if cmd in (7, 13) else b""
        if self.versao == "3.5":
            return self._s.sendall(tuya_lacrar(self._chave, self._n, cmd, topo + dados))
        aes = AES(self._chave)
        corpo = topo + aes.fechar(dados) if self.versao == "3.3" else aes.fechar(topo + dados)
        selo = 8 if self.versao == "3.3" else 36
        msg = struct.pack(">IIII", 0x55AA, self._n, cmd, len(corpo) + selo) + corpo
        msg += struct.pack(">I", zlib.crc32(msg)) if selo == 8 else hmac.new(self._chave, msg, hashlib.sha256).digest()
        self._s.sendall(msg + b"\0\0\xaa\x55")

    def _receber(self, fim):
        """A proxima mensagem do ar: (comando, codigo, conteudo aberto)."""
        while True:
            b = self._sobra
            i = min((x for x in (b.find(b"\0\0\x55\xaa"), b.find(b"\0\0\x66\x99")) if x >= 0), default=-1)
            if i >= 0:
                b = self._sobra = b[i:]
                novo = b[2] == 0x66
                topo = 18 if novo else 16
                if len(b) >= topo:
                    cmd, tam = struct.unpack(">II", b[topo - 8:topo])
                    if tam > 65536:
                        raise ValueError("mensagem estranha")
                    total = topo + tam + (4 if novo else 0)
                    if len(b) >= total:
                        self._sobra = b[total:]
                        return (cmd,) + self._abrir(b[:total], novo)
            falta = fim - time.time()
            if falta <= 0:
                raise OSError("o ar nao respondeu")
            self._s.settimeout(falta)
            mais = self._s.recv(4096)
            if not mais:
                raise OSError("o ar fechou a conversa")
            self._sobra += mais

    def _abrir(self, msg, novo):
        if novo:
            cod, d = tuya_deslacrar(self._chave, msg)
        else:
            selo = 8 if self.versao == "3.3" else 36
            cod, d = 0, msg[16:-selo]
            if selo == 36 and not hmac.compare_digest(
                    hmac.new(self._chave, msg[:-selo], hashlib.sha256).digest(), msg[-selo:-4]):
                raise ValueError("chave errada")
            if len(d) >= 4 and (d[:3] == b"\0\0\0" or (selo == 36 and len(d) % 16 == 4)):
                cod, d = d[3], d[4:]
            if d[:3] == b"3.3":
                d = d[15:]
            if d and len(d) % 16 == 0:
                d = AES(self._chave).abrir(d)
        return cod, d[15:] if d[:3] in (b"3.4", b"3.5") else d

    @staticmethod
    def _valores(d):
        try:
            d = json.loads(d)
            return dict(d.get("dps") or (d.get("data") or {}).get("dps") or {})
        except (ValueError, AttributeError, TypeError):
            return {}

    def _atrasadas(self):
        """Os avisos que chegaram desde a ultima vez. Na fila, um deles passaria pela resposta da proxima leitura."""
        veio = {}
        while self._sobra or select.select([self._s], [], [], 0)[0]:
            veio.update(self._valores(self._receber(time.time() + 1)[2]))
        return veio

    def ler(self):
        """Tudo o que o ar informa: {numero da funcao: valor}."""
        antes = self._atrasadas()
        for _ in range(2):
            quem = {"gwId": self.ident, "devId": self.ident, "uid": self.ident, "t": str(int(time.time()))}
            if self._outro_jeito:       # alguns modulos 3.3 so respondem assim
                cmd, quem = 13, dict(quem, dps={str(n): None for n in (1, 2, 3, 4, 5, 13, 102, 103, 104, 105, 106)})
                quem.pop("gwId")
            elif self.versao == "3.3":
                cmd = 10
            else:
                cmd, quem = 16, {}
            self._enviar(cmd, json.dumps(quem, separators=(",", ":")).encode())
            tudo, fim = {}, time.time() + 3
            while True:
                veio, _, d = self._receber(fim)
                tudo.update(self._valores(d))
                if tudo and (veio == cmd or self._outro_jeito):
                    return dict(antes, **tudo)
                if veio == cmd and not self._outro_jeito:
                    break
            if self.versao != "3.3" or self._outro_jeito:
                break
            self._outro_jeito = True
        raise OSError("o ar nao informou nada")

    def mudar(self, valores):
        """Manda os valores e espera o ar confirmar. Devolve o que ele avisou que mudou."""
        agora = int(time.time())
        if self.versao == "3.3":
            cmd, d = 7, {"devId": self.ident, "uid": self.ident, "t": str(agora), "dps": valores}
        else:
            cmd, d = 13, {"protocol": 5, "t": agora, "data": {"dps": valores}}
        self._enviar(cmd, json.dumps(d, separators=(",", ":")).encode())
        mudou, fim = {}, time.time() + 4
        while True:
            veio, cod, d = self._receber(fim)
            mudou.update(self._valores(d))
            if veio == cmd:
                if cod:
                    raise Falha("O ar não aceitou esse pedido.")
                return mudou


class ContaElgin:
    """Ar com modulo Tuya, direto pelo Wi-Fi da casa. Mesmos metodos da ContaLG."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.erro = None
        self._erros = {}        # ar -> por que nao respondeu
        self._estados = {}      # ar -> {numero da funcao: valor}
        self._lido = {}
        self._linhas = {}
        self._trava = threading.RLock()

    # chave --------------------------------------------------------------
    @staticmethod
    def _nuvem(base, ident, segredo, caminho, passe=""):
        t = str(int(time.time() * 1000))
        texto = ident + passe + t + "GET\n" + hashlib.sha256(b"").hexdigest() + "\n\n" + caminho
        cab = {"client_id": ident, "t": t, "sign_method": "HMAC-SHA256", "User-Agent": "controle-lg",
               "sign": hmac.new(segredo.encode(), texto.encode(), hashlib.sha256).hexdigest().upper()}
        if passe:
            cab["access_token"] = passe
        try:
            with urllib.request.urlopen(urllib.request.Request(base + caminho, headers=cab), timeout=15) as r:
                d = json.loads(r.read(4000000))
        except (OSError, ValueError):
            raise Falha("Não consegui falar com a Tuya. Confira a internet do celular.")
        if not isinstance(d, dict) or not d.get("success"):
            cod = str(d.get("code") if isinstance(d, dict) else "")
            if cod in ("1004", "1005", "2009"):
                raise Falha("A Tuya não reconheceu os códigos. Copie de novo o Access ID e o Access Secret do projeto.")
            if cod == "1013":
                raise Falha("A hora do celular está errada. Ative a data e hora automáticas e tente de novo.")
            if cod in ("28841002", "28841101", "28841105", "1106"):
                raise Falha("Falta uma permissão no projeto da Tuya. Nele, abra Service API e ative o IoT Core.")
            raise Falha("A Tuya não aceitou o pedido (código %s)." % cod)
        return d.get("result")

    def conectar(self, ident, segredo):
        """Pega na Tuya a chave dos ares. Os dois codigos do projeto nao ficam guardados."""
        ident, segredo = ident.strip(), segredo.strip()
        if not re.fullmatch(r"[A-Za-z0-9]{10,64}", ident) or not re.fullmatch(r"[A-Za-z0-9]{10,64}", segredo):
            raise Falha("Os códigos não parecem certos. Copie o Access ID e o Access Secret do projeto da Tuya.")
        ares, motivo = [], None
        for base in TUYA_NUVENS:        # o projeto existe em uma regiao so
            try:
                ares = self._buscar(base, ident, segredo)
            except Falha as e:
                motivo = motivo or e
            if ares:
                break
        if not ares:
            raise motivo or Falha("Não achei ar-condicionado nesse projeto. Confira se ele está no Smart Life e se "
                                  "você ligou o Smart Life ao projeto, em Link App Account.")
        with self._trava:
            self.soltar()
            self._estados.clear()
            self._lido.clear()
            self._erros.clear()
            self.erro = None
            juntar_ares(self.cfg, "elgin", ares)
            self.cfg.salvar()
        return "ar:" + ares[0]["id"]

    def _buscar(self, base, ident, segredo):
        passe = (self._nuvem(base, ident, segredo, "/v1.0/token?grant_type=1") or {}).get("access_token", "")
        aparelhos, depois = [], ""
        for _ in range(10):
            r = self._nuvem(base, ident, segredo, "/v1.0/iot-01/associated-users/devices?%ssize=50"
                            % (depois and "last_row_key=%s&" % depois), passe) or {}
            aparelhos += r.get("devices") or []
            depois = r.get("last_row_key") or ""
            if not r.get("has_more") or not depois:
                break
        aparelhos = [d for d in aparelhos if re.fullmatch(r"[A-Za-z0-9]{8,40}", str(d.get("id") or ""))]
        certos, ares = [d for d in aparelhos if d.get("category") == "kt"], []      # kt: ar-condicionado
        for d in certos or aparelhos:
            mapa = self._mapa(base, ident, segredo, d["id"], passe)
            if not certos and not {"alvo", "modo"} <= set(mapa):
                continue
            chave = d.get("local_key") or (self._nuvem(
                base, ident, segredo, "/v1.0/devices/" + d["id"], passe) or {}).get("local_key") or ""
            if len(chave.encode()) != 16:
                raise Falha("A Tuya não enviou a chave do ar. Confira se o projeto é do tipo Smart Home.")
            nome = str(d.get("name") or "")
            ares.append({"id": d["id"], "nome": "Ar Elgin" if nome.lower() in ("", "smart air conditioner") else nome[:40],
                         "chave": chave, "mapa": mapa})
        return ares

    def _mapa(self, base, ident, segredo, ar, passe):
        """Funcoes do ar, com o numero de cada uma. Sem a lista da Tuya, vale a dos ares iguais."""
        try:
            modelo = json.loads(self._nuvem(base, ident, segredo, "/v2.0/cloud/thing/%s/model" % ar, passe)["model"])
            lista = {str(p["abilityId"]): (str(p.get("code") or "").lower(), p.get("typeSpec") or {})
                     for s in modelo["services"] for p in s.get("properties") or []}
        except (Falha, KeyError, TypeError, ValueError):
            return {}
        tipos = {"alvo": "value", "ambiente": "value", "modo": "enum", "vento": "enum"}
        mapa, usados = {}, set()
        for comum in (False, True):         # primeiro pelo nome, depois pelo numero de costume
            for f, (numero, nomes) in EL_FUNCOES.items():
                for n, (codigo, tipo) in lista.items():
                    if f in mapa or n in usados or tipo.get("type") != tipos.get(f, "bool"):
                        continue
                    if (n == numero and (len(n) < 3 or EL_FAMILIA <= set(lista))) if comum \
                            else re.fullmatch(nomes, codigo):
                        mapa[f] = {"n": n}
                        usados.add(n)
                        if tipo["type"] == "enum":
                            mapa[f]["valores"] = [str(v) for v in tipo.get("range") or []]
                        elif tipo["type"] == "value":
                            escala = 10 ** int(tipo.get("scale") or 0)
                            mapa[f].update(escala=escala)
                            if "min" in tipo and "max" in tipo:
                                mapa[f].update(min=tipo["min"] / escala, max=tipo["max"] / escala)
        return mapa if "ligado" in mapa else {}

    def sair(self):
        with self._trava:
            self.soltar()
            self._estados.clear()
            self._erros.clear()
            juntar_ares(self.cfg, "elgin", [])
            self.cfg.salvar()

    # conversa -----------------------------------------------------------
    def _ar(self, ident):
        a = next((a for a in self.cfg.ares if a["id"] == ident and a.get("marca") == "elgin"), None)
        if a is None:
            raise Falha("Esse aparelho não está mais na lista.")
        return a

    def soltar(self):
        """Fecha a conversa quando ninguem usa: o modulo aceita poucas ao mesmo tempo."""
        if self._linhas and self._trava.acquire(blocking=False):
            try:
                while self._linhas:
                    self._linhas.popitem()[1].fechar()
            finally:
                self._trava.release()

    def _tentar(self, a, ip, versao=""):
        """Abre a conversa e confere se e mesmo este ar. Devolve (valores ou None, chave recusada)."""
        recusou = False
        for v in (versao,) if versao in TUYA_VERSOES else TUYA_VERSOES:
            linha = None
            try:
                linha = LinhaTuya(ip, a["id"], a["chave"], v)
                valores = linha.ler()
            except (OSError, ValueError) as e:
                if linha:
                    linha.fechar()
                if linha is None and isinstance(e, OSError) and not _testar_tuya(ip):
                    return None, False          # nao tem nada nesse endereco
                recusou = True
                continue
            self._linhas[a["id"]] = linha
            if (a.get("ip"), a.get("versao")) != (ip, v):
                a.update(ip=ip, versao=v)
                self.cfg.salvar()
            return valores, False
        return None, recusou

    def _falar(self, a, completa=False):
        """Le o ar, abrindo a conversa se preciso."""
        linha = self._linhas.get(a["id"])
        if linha:
            try:
                return linha.ler()
            except (OSError, ValueError):       # ele fecha sozinho de vez em quando
                self._linhas.pop(a["id"]).fechar()
        recusou = False
        if a.get("ip"):
            valores, recusou = self._tentar(a, a["ip"], a.get("versao", ""))
            if valores:
                return valores
        achado = ouvir_tuya(a["id"], TUYA_ESCUTA)
        if achado:
            valores, recusou = self._tentar(a, *achado)
            if valores:
                return valores
            raise Falha(EL_RECUSOU if recusou else "O ar está na rede, mas não respondeu. Tente de novo.")
        eu = meu_ip() if completa else None
        if eu and ipaddress.ip_address(eu).is_private:
            rede = [str(x) for x in ipaddress.ip_network(eu + "/24", strict=False).hosts() if str(x) != eu]
            for ip in varrer(_testar_tuya, rede):
                valores, negou = self._tentar(a, ip)
                if valores:
                    return valores
                recusou = recusou or negou
        raise Falha(EL_DUVIDA if recusou else EL_LONGE)      # sem o anuncio, nao da para saber se era ele

    # leitura ------------------------------------------------------------
    def atualizar(self, ident, idade=4, completa=False):
        with self._trava:
            espera = max(idade, 20) if self._erros.get(ident) and not completa else idade
            if time.time() - self._lido.get(ident, 0) < espera:
                return
            try:
                a = self._ar(ident)
                self._estados[ident] = dict(self._estados.get(ident) or {}, **self._falar(a, completa))
                self.erro = None
            except Falha as e:
                self.erro = str(e)
                self._estados.pop(ident, None)
            self._erros[ident] = self.erro
            self._lido[ident] = time.time()

    def _achar(self, a, e, f):
        """(descricao, valor bruto) de uma funcao. O valor e None se este ar nao tem."""
        if a.get("mapa"):
            d = a["mapa"].get(f) or {}
        else:
            n = EL_FUNCOES[f][0]
            d = {"n": n} if len(n) < 3 or EL_FAMILIA <= set(e) else {}
        return d, e.get(d.get("n"))

    def estado(self, ident):
        a, e = self._ar(ident), self._estados.get(ident)
        if not e:
            return {"pronto": False, "erro": self._erros.get(ident)}

        def graus(f):
            d, v = self._achar(a, e, f)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return None, 1
            escala = d.get("escala") or 1
            if v / escala > 60:         # vem em decimos de grau
                escala *= 10
            v = v / escala
            return int(v) if v == int(v) else v, escala

        def opcoes(f, nomes):
            d, v = self._achar(a, e, f)
            if not isinstance(v, str):
                return None, {}
            aceitos = {}
            for x in d.get("valores") or list(nomes):
                aceitos.setdefault(nomes.get(x), x)
            aceitos.pop(None, None)
            if not d.get("valores"):        # sem a lista da Tuya: so os nomes que os ares iguais usam
                aceitos = {n: x for n, x in aceitos.items() if n not in ("LOW_MID", "MID_HIGH", "POWER")}
            if nomes.get(v):
                aceitos[nomes[v]] = v
            return nomes.get(v), aceitos

        ligado = self._achar(a, e, "ligado")[1] is True
        modo, modos = opcoes("modo", EL_MODOS)
        vento, ventos = opcoes("vento", EL_VENTOS)
        tipo = e.get("108")                 # o bit 8 diz se o ar tambem esquenta
        if modo != "HEAT" and isinstance(tipo, int) and not tipo & 8:
            modos.pop("HEAT", None)
        (alvo, escala), (ambiente, _) = graus("alvo"), graus("ambiente")
        d = self._achar(a, e, "alvo")[0]
        chaves = {}
        for f in EL_CHAVES:
            v = self._achar(a, e, f)[1]
            chaves[f] = v if isinstance(v, bool) and not (f in EL_PARADO and ligado and not v) else None
        return {
            "pronto": True, "erro": self._erros.get(ident), "ligado": ligado,
            "modo": modo, "modos": [m for m in ("COOL", "HEAT", "AIR_DRY", "FAN", "AUTO") if m in modos],
            "vento": vento, "ventos": [v for v in dict.fromkeys(EL_VENTOS.values()) if v in ventos],
            "alvo": alvo, "ambiente": ambiente, "muda_alvo": modo != "FAN" and alvo is not None,
            "min": d.get("min", 16), "max": d.get("max", 32), "passo": 1, "_escala": escala,
            "_modos": modos, "_ventos": ventos, "horarios": {}, "paleta": None,
            "lados": None, "economia": None, "silencio": None, "rapido": None, "luz": None, **chaves,
        }

    # comandos -----------------------------------------------------------
    def comandar(self, ident, acao, valor):
        with self._trava:
            a, est = self._ar(ident), self.estado(ident)
            if not est["pronto"]:
                raise Falha(est["erro"] or "Ainda estou lendo o ar. Tente de novo em instantes.")
            if acao in EL_PARADO and valor and est["ligado"]:
                raise Falha("Esta função só começa com o ar desligado.")
            if acao not in ("ligado",) + EL_PARADO and not est["ligado"]:
                raise Falha("Ligue o ar primeiro.")
            if acao == "modo" and valor in est["modos"]:
                novo = est["_modos"][valor]
            elif acao == "vento" and valor in est["ventos"]:
                novo = est["_ventos"][valor]
            elif acao == "alvo":
                if not est["muda_alvo"]:
                    raise Falha("Este modo não usa temperatura.")
                if isinstance(valor, bool) or not isinstance(valor, (int, float)) \
                        or not est["min"] <= valor <= est["max"]:
                    raise Falha("O ar aceita de %g a %g graus." % (est["min"], est["max"]))
                novo = int(round(valor * est["_escala"]))
            elif acao == "ligado" or (acao in EL_CHAVES and est[acao] is not None):
                novo = bool(valor)
            else:
                raise Falha("Este ar não tem essa opção.")
            muda = {self._achar(a, self._estados[ident], acao)[0]["n"]: novo}
            for vez in range(2):
                try:
                    if ident not in self._linhas:
                        self._falar(a)
                    veio = self._linhas[ident].mudar(muda)
                    break
                except (OSError, ValueError):
                    if ident in self._linhas:
                        self._linhas.pop(ident).fechar()
                    if vez:
                        raise Falha("O ar não respondeu. Tente de novo.")
            # Mostra logo a mudanca e confere com o ar em seguida.
            self._estados[ident].update(veio)
            self._estados[ident].update(muda)
            self._lido[ident] = time.time() - 2

    def marcar(self, *_, **__):
        raise Falha("Este ar não aceita horário por aqui. Marque no Smart Life, em Schedule.")

    desmarcar = marcar


# ----------------------------------------------------------- Infravermelho
# O celular do controle pode nao ter infravermelho. Um celular antigo que tenha
# fica no comodo rodando "controle --emissor" e repassa os sinais.

# Botoes do controle de 24 teclas, na ordem do controle. Os tres jogos de codigos
# sao os que aparecem nas listas publicas para esse tipo de lampada.
TECLAS_LUZ = ("mais menos desliga liga vermelho verde azul branco "
              "laranja celeste anil piscar ambar ciano roxo estrobo "
              "amarelo petroleo rosa suave volta toca avanca troca").split()
CODIGOS_LUZ = (
    (0x00, 0xEF, list(range(24))),
    (0x00, 0xFF, [0x05, 0x04, 0x06, 0x07, 0x09, 0x08, 0x0A, 0x0B, 0x0D, 0x0C, 0x0E, 0x0F,
                  0x15, 0x14, 0x16, 0x17, 0x19, 0x18, 0x1A, 0x1B, 0x11, 0x10, 0x12, 0x13]),
    (0x00, 0xFF, [0x09, 0x1D, 0x1F, 0x0D, 0x19, 0x1B, 0x11, 0x15, 0x17, 0x12, 0x16, 0x4D,
                  0x40, 0x4C, 0x04, 0x00, 0x0A, 0x1E, 0x0E, 0x1A, 0x1C, 0x14, 0x0F, 0x0C]),
)


def pulsos_nec(a, b, comando, repete=0):
    """Tempos em microssegundos: aceso, apagado, aceso...

    Um aperto vai uma vez so e sem silencio no fim. Mandar o aperto repetido em um
    envio longo nao funcionou no celular emissor (testado na lampada em 28/12/2026).
    """
    p = [9000, 4500]
    for byte in (a, b, comando, comando ^ 0xFF):
        for i in range(8):
            p += [560, 1690 if byte >> i & 1 else 560]
    p += [560]
    if repete:                      # e o que o controle manda enquanto o botao fica apertado
        p.append(108000 - sum(p))
        p += ([9000, 2250, 560, 96190] * repete)[:-1]
    return p


class Emissores:
    """Fala com os celulares que tem infravermelho."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.erro = {}              # aparelho -> ultimo problema
        self._varreu = 0

    @staticmethod
    def _pedir(ip, rota, corpo=None, token="", espera=9):
        req = urllib.request.Request(
            "http://%s:%d/%s" % (ip, PORTA_EMISSOR, rota),
            None if corpo is None else json.dumps(corpo).encode(),
            {"X-Controle": "1", "X-Token": token, "Content-Type": "application/json"})
        try:
            with REDE_LOCAL.open(req, timeout=espera) as r:
                d = json.loads(r.read(20000))
        except urllib.error.HTTPError as e:
            try:
                texto = str(json.loads(e.read(20000))["erro"])
            except (ValueError, KeyError, TypeError, OSError):
                texto = "O celular emissor recusou o pedido."
            raise Falha(texto)
        except (OSError, ValueError):
            raise ConnectionError
        if not isinstance(d, dict):
            raise ConnectionError
        return d

    def _testar(self, ip):
        try:
            socket.create_connection((ip, PORTA_EMISSOR), 0.8).close()
            d = self._pedir(ip, "emissor", espera=3)
        except (OSError, Falha):
            return None
        return {"ip": ip, "uid": str(d["emissor"])} if d.get("emissor") else None

    def procurar(self):
        ip = meu_ip()
        if os.environ.get("CONTROLE_EMISSOR_IPS"):
            alvos = os.environ["CONTROLE_EMISSOR_IPS"].split(",")
        elif ip and ipaddress.ip_address(ip).is_private and ip.startswith(("192.168.", "172.", "10.0.")):
            alvos = ["%s.%d" % (ip.rsplit(".", 1)[0], i) for i in range(1, 255)]
        else:
            return []
        return varrer(self._testar, alvos)

    def conectar(self, codigo, ip=""):
        codigo = re.sub(r"\D", "", codigo)
        if len(codigo) != 6:
            raise Falha("O código tem 6 números. Ele aparece no Termux do outro celular.")
        if ip:
            try:
                if not ipaddress.IPv4Address(ip.strip()).is_private:
                    raise ValueError
            except ValueError:
                raise Falha("Esse endereço não parece certo. Exemplo: 192.168.0.50")
            achados = [a for a in [self._testar(ip.strip())] if a]
        else:
            achados = self.procurar()
        if not achados:
            raise Falha("Não achei o outro celular. Confira se os dois estão no mesmo Wi-Fi "
                        "e se o Termux está aberto nele com: controle --emissor")
        erro = None
        for a in achados:
            try:
                r = self._pedir(a["ip"], "parear", {"codigo": codigo})
            except Falha as e:
                erro = e
                continue
            except OSError:
                continue
            self.cfg.emissores = [x for x in self.cfg.emissores if x["uid"] != a["uid"]] \
                + [dict(a, token=str(r.get("token", "")))]
            self.cfg.salvar()
            return a["uid"]
        raise erro or Falha("O outro celular não respondeu. Tente de novo.")

    def mandar(self, aparelho, pulsos, freq=38000):
        em = next((x for x in self.cfg.emissores if x["uid"] == aparelho["emissor"]), None)
        if not em:
            raise Falha("Conecte de novo o celular que tem infravermelho.")
        corpo = {"freq": freq, "pulsos": pulsos}
        try:
            try:
                self._pedir(em["ip"], "enviar", corpo, em["token"])
            except ConnectionError:
                # O roteador pode ter dado outro endereco ao celular.
                # Procura no maximo uma vez por minuto, e nao a cada toque.
                achados = []
                if time.time() - self._varreu > 60:
                    achados, self._varreu = self.procurar(), time.time()
                novo = next((a for a in achados if a["uid"] == em["uid"] and a["ip"] != em["ip"]), None)
                if not novo:
                    raise Falha("O celular com infravermelho não respondeu. Veja se ele está ligado, "
                                "no mesmo Wi-Fi e com o Termux aberto.")
                em["ip"] = novo["ip"]
                self.cfg.salvar()
                try:
                    self._pedir(em["ip"], "enviar", corpo, em["token"])
                except ConnectionError:
                    raise Falha("O celular com infravermelho não respondeu.")
        except Falha as e:
            self.erro[aparelho["id"]] = str(e)
            raise
        self.erro.pop(aparelho["id"], None)

    def luz(self, aparelho, tecla):
        segura = {"volume_mais": "avanca", "volume_menos": "volta"}
        nome = segura.get(tecla, tecla)
        if nome not in TECLAS_LUZ:
            raise Falha("Pedido inválido.")
        a, b, codigos = CODIGOS_LUZ[aparelho.get("codigos", 0) % len(CODIGOS_LUZ)]
        # curto troca a musica; segurando, muda o volume
        self.mandar(aparelho, pulsos_nec(a, b, codigos[TECLAS_LUZ.index(nome)],
                                       9 if tecla in segura else 0))


REDE_LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class PedidoEmissor(BaseHTTPRequestHandler):
    """O lado do celular que tem infravermelho."""
    protocol_version = "HTTP/1.1"
    timeout = 15

    def log_message(self, *a):
        pass

    def _responder(self, codigo, corpo):
        dados = json.dumps(corpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        if self.path == "/emissor":
            return self._responder(200, {"emissor": self.server.dados["uid"], "versao": VERSAO})
        self._responder(404, {"erro": "Não encontrado."})

    def do_POST(self):
        s = self.server
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        # O cabecalho proprio impede que um site aberto no navegador mande pedidos.
        if not 0 <= n <= 50000 or self.headers.get("X-Controle") != "1":
            self.close_connection = True
            return self._responder(403, {"erro": "Acesso negado."})
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict):
                raise ValueError
            if self.path == "/parear":
                return self._responder(200, {"token": s.parear(str(d.get("codigo")))})
            if self.path != "/enviar":
                return self._responder(404, {"erro": "Comando desconhecido."})
            if not s.conhece(self.headers.get("X-Token") or ""):
                return self._responder(403, {"erro": "Conecte de novo o celular que tem infravermelho."})
            s.enviar(d.get("freq"), d.get("pulsos"))
        except Falha as e:
            return self._responder(409, {"erro": str(e)})
        except ValueError:
            return self._responder(400, {"erro": "Pedido inválido."})
        self._responder(200, {"ok": True})


class ServidorEmissor(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, onde):
        self.trava = threading.Lock()
        try:
            with open(ARQ_EMISSOR, encoding="utf-8") as f:
                self.dados = json.load(f)
            self.dados["uid"], self.dados["tokens"]
        except (OSError, ValueError, KeyError, TypeError):
            self.dados = {"uid": uuid.uuid4().hex, "tokens": []}
        super().__init__(onde, PedidoEmissor)
        self._salvar()
        self.novo_codigo()

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)

    def _salvar(self):
        os.makedirs(PASTA, mode=0o700, exist_ok=True)
        fd = os.open(ARQ_EMISSOR + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.dados, f)
        os.replace(ARQ_EMISSOR + ".tmp", ARQ_EMISSOR)

    def novo_codigo(self, calado=False):
        self.erros, self.codigo = 0, "%06d" % secrets.randbelow(10 ** 6)
        if calado:
            return
        print("\n  Codigo para conectar:  %s %s\n" % (self.codigo[:3], self.codigo[3:]), flush=True)

    def parear(self, codigo):
        with self.trava:
            if not hmac.compare_digest(codigo.encode(), self.codigo.encode()):
                self.erros += 1
                if self.erros >= 5:
                    self.novo_codigo()
                    raise Falha("Muitas tentativas. Apareceu um código novo no outro celular.")
                raise Falha("Esse código não confere. Veja de novo no Termux do outro celular.")
            token = secrets.token_hex(24)
            self.dados["tokens"] = (self.dados["tokens"] + [token])[-8:]
            self._salvar()
            self.novo_codigo(calado=True)
            print("\n  CONECTADO. Pode deixar este celular aqui, na tomada.\n"
                  "  Para conectar mais um celular, feche e abra de novo.\n", flush=True)
            return token

    def conhece(self, token):
        return any(hmac.compare_digest(token.encode(), t.encode()) for t in self.dados["tokens"])

    def enviar(self, freq, pulsos):
        certo = lambda v, a, b: isinstance(v, int) and not isinstance(v, bool) and a <= v <= b
        if not certo(freq, 30000, 60000) or not isinstance(pulsos, list) or not 2 <= len(pulsos) <= 1000 \
                or not all(certo(p, 1, 500000) for p in pulsos) or sum(pulsos) >= 1950000:
            raise Falha("Pedido inválido.")
        with self.trava:
            saida = comando_ir("termux-infrared-transmit", "-f", str(freq), ",".join(map(str, pulsos)))
        print("  %s  %s" % (time.strftime("%H:%M:%S"), "FALHOU: " + saida[:100] if saida else "sinal enviado"), flush=True)
        if saida:
            raise Falha("O outro celular não conseguiu mandar o sinal: " + saida[:150])


def comando_ir(*cmd):
    try:
        r = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=7)
    except FileNotFoundError:
        raise Falha("Falta instalar o termux-api no outro celular: pkg install termux-api")
    except subprocess.TimeoutExpired:
        raise Falha("O aplicativo Termux:API não respondeu no outro celular. "
                    "Confira se ele está instalado e liberado para iniciar sozinho.")
    except OSError:
        raise Falha("O outro celular não conseguiu mandar o sinal.")
    return (r.stdout + r.stderr).decode("utf-8", "replace").strip()


def ser_emissor():
    """Modo do celular antigo: so recebe pedidos e manda infravermelho."""
    try:
        servidor = ServidorEmissor((os.environ.get("CONTROLE_EMISSOR_ONDE", "0.0.0.0"), PORTA_EMISSOR))
    except OSError:
        sys.exit("O emissor ja esta aberto neste celular, ou a porta %d esta ocupada." % PORTA_EMISSOR)
    print("  Este celular agora e o emissor de infravermelho.")
    print("  Endereco dele no Wi-Fi: %s" % (meu_ip() or "sem Wi-Fi"))
    try:
        faixas = comando_ir("termux-infrared-frequencies")
        if not re.search(r"\d", faixas):
            print("  ATENCAO: nao achei infravermelho neste celular. " + faixas[:150])
        else:
            print("  Infravermelho: pronto.")
    except Falha as e:
        print("  ATENCAO: " + str(e))
    print("  Deixe esta janela aberta. Da proxima vez, digite so:  controle", flush=True)
    if NO_TERMUX:
        rodar_comando("termux-wake-lock")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\n  Emissor fechado.")
    finally:
        if NO_TERMUX:
            rodar_comando("termux-wake-unlock")


# ---------------------------------------------------------------- Gerente

class Gerente:
    """Junta as TVs, o ar e os ajustes."""

    def __init__(self, ip=None):
        self.cfg = Config()
        self.lg = ContaLG(self.cfg)
        self.hs = ContaHisense(self.cfg)
        self.el = ContaElgin(self.cfg)
        self.ir = Emissores(self.cfg)
        self._paleta = threading.Lock()
        self.voz = Voz(self)
        self.tvs = {t["id"]: nova_tv(t, self.cfg.salvar) for t in self.cfg.tvs}
        self.procurando = False
        self.achadas = []
        self._visto = 0
        self._alternando = {}           # ar -> trava do botao do relogio
        self._alternou = {}             # ar -> (quando, como ficou)
        if ip:
            self.adicionar(ip)
        elif not self.tvs:
            self.procurar(sozinho=True)
        if not self._existe(self.cfg.ativo):
            self.cfg.ativo = self._primeiro()
        self._ativar()
        threading.Thread(target=self._cuidar_do_ar, daemon=True).start()

    def _ids(self):
        return ["tv:" + t["id"] for t in self.cfg.tvs] + ["ar:" + a["id"] for a in self.cfg.ares] \
            + ["ir:" + x["id"] for x in self.cfg.infra]

    def _existe(self, ident):
        return ident in self._ids()

    def _primeiro(self):
        return next(iter(self._ids()), None)

    def _ativar(self):
        for ident, tv in list(self.tvs.items()):
            if self.cfg.ativo == "tv:" + ident:
                tv.ativar()
            else:
                tv.desativar()

    def _cuidar_do_ar(self):
        while True:
            time.sleep(0.5)
            tipo, _, ident = (self.cfg.ativo or "").partition(":")
            conta = self.conta(ident) if tipo == "ar" and time.time() - self._visto < 5 else None
            if conta is not self.el:
                self.el.soltar()
            if conta:
                conta.atualizar(ident)

    # aparelhos ----------------------------------------------------------
    def tv(self):
        tipo, _, ident = (self.cfg.ativo or "").partition(":")
        if tipo != "tv" or ident not in self.tvs:
            raise Falha("Escolha uma TV primeiro.")
        return self.tvs[ident]

    def alternar(self, ident):
        """O botao do relogio: liga o ar desligado e desliga o ligado. Sem saber como ele esta, nao mexe."""
        d = self._dados(ident) if ident.startswith("ar:") else None
        if not d:
            raise Falha("Esse aparelho não está mais na lista.")
        trava = self._alternando.setdefault(ident, threading.Lock())
        if not trava.acquire(blocking=False):
            raise Falha("Ainda estou fazendo o pedido anterior.")
        try:
            i = d["id"]
            conta = self.conta(i)
            conta.atualizar(i, 5)
            e = conta.estado(i)
            if not e["pronto"] or e["erro"]:
                raise Falha(e["erro"] or "Não consegui ler o ar. Tente de novo.")
            quando, ficou = self._alternou.get(ident, (0, None))
            # logo depois de um toque, a nuvem ainda pode contar como ele estava antes
            ligado = ficou if 0 <= time.time() - quando < 15 else e["ligado"]
            conta.comandar(i, "ligado", not ligado)
            self._alternou[ident] = (time.time(), not ligado)
            hora = time.strftime("%H:%M")
            if ligado:
                return "Desliguei às " + hora
            alvo = conta.estado(i).get("alvo")
            return "Liguei às " + hora + ("" if alvo is None else ", em " + ("%g" % alvo).replace(".", ",") + "°")
        finally:
            trava.release()

    def conta(self, ident):
        """A conta que cuida deste ar."""
        return {"hisense": self.hs, "elgin": self.el}.get(self._dados("ar:" + ident).get("marca"), self.lg)

    def mexer_paleta(self, ident, tempo):
        """Anda um pouco com a paleta: liga a oscilacao, espera e desliga.

        O ar demora a obedecer, mas demora igual nos dois comandos; por isso o
        tempo e contado entre os envios.
        """
        conta = self.conta(ident)
        if not self._paleta.acquire(blocking=False):
            raise Falha("A paleta ainda está mexendo.")
        try:
            e = conta.estado(ident)
            if e["pronto"] and not e["ligado"]:
                raise Falha("Ligue o ar primeiro.")
            inicio = time.time()
            if not e.get("vertical"):
                conta.comandar(ident, "vertical", True)
                time.sleep(max(0, tempo - (time.time() - inicio)))
            for vez in range(4):
                try:
                    return conta.comandar(ident, "vertical", False)
                except Falha:
                    time.sleep(1)
            raise Falha("Não consegui parar a paleta. Desligue a oscilação aqui embaixo.")
        finally:
            self._paleta.release()

    def ar(self):
        tipo, _, ident = (self.cfg.ativo or "").partition(":")
        if tipo != "ar":
            raise Falha("Escolha um ar-condicionado primeiro.")
        return ident

    def selecionar(self, ident):
        if not self._existe(ident):
            raise Falha("Esse aparelho não está mais na lista.")
        self.cfg.ativo = ident
        self.cfg.casa = self._dados(ident).get("casa", "")
        self.cfg.salvar()
        self._ativar()

    def _dados(self, ident):
        tipo, _, i = ident.partition(":")
        lista = {"tv": self.cfg.tvs, "ar": self.cfg.ares, "ir": self.cfg.infra}.get(tipo, [])
        return next((d for d in lista if d["id"] == i), {})

    @staticmethod
    def _mesma(salva, achada):
        """A mesma TV? Em casas diferentes o IP pode se repetir."""
        if salva.get("uid") and achada.get("uid"):
            return salva["uid"] == achada["uid"]
        return salva["ip"] == achada["ip"]

    def ver_casa(self, nome):
        if nome not in [d.get("casa", "") for d in self.cfg.aparelhos()]:
            raise Falha("Essa casa não está mais na lista.")
        self.cfg.casa = nome
        self.cfg.salvar()

    def procurar(self, sozinho=False, completa=False):
        if self.procurando:
            return
        self.procurando = True

        def busca():
            try:
                self.achadas = procurar_tvs(completa)
                if sozinho and len(self.achadas) == 1 and not self.cfg.tvs:
                    self.adicionar(self.achadas[0]["ip"])
            finally:
                self.procurando = False
        threading.Thread(target=busca, daemon=True).start()

    def adicionar(self, ip):
        try:
            end = ipaddress.IPv4Address(ip.strip())
        except ValueError:
            raise Falha("Esse endereço não parece certo. Exemplo: 192.168.0.50")
        if not end.is_private:
            raise Falha("Use o endereço da TV dentro da sua rede, como 192.168.0.50")
        ip = str(end)
        achada = next((a for a in self.achadas if a["ip"] == ip), None) \
            or _testar_roku(ip) or _testar_samsung(ip) or _testar_roku(ip) or {"ip": ip}      # um Roku lento nao pode virar TV LG
        cfg = next((t for t in self.cfg.tvs if self._mesma(t, achada)), None)
        if cfg is None:
            cfg = {"id": uuid.uuid4().hex[:8], "ip": ip,
                   "nome": achada.get("nome") or "TV LG", "uid": achada.get("uid", ""),
                   "casa": self.cfg.casa}
            if achada.get("marca"):
                cfg["marca"] = achada["marca"]
            self.cfg.tvs.append(cfg)
            self.tvs[cfg["id"]] = nova_tv(cfg, self.cfg.salvar)
        self.selecionar("tv:" + cfg["id"])

    def editar(self, ident, nome, comodo, casa):
        d = self._dados(ident)
        nome, comodo, casa = (" ".join(x.split())[:40] for x in (nome, comodo, casa))
        if not d:
            raise Falha("Esse aparelho não está mais na lista.")
        if not nome:
            raise Falha("Escreva um nome para o aparelho.")
        # "sala" e "Sala" viram o mesmo comodo
        for o in self.cfg.aparelhos():
            if o is not d:
                if o.get("comodo", "").casefold() == comodo.casefold():
                    comodo = o.get("comodo", "")
                if o.get("casa", "").casefold() == casa.casefold():
                    casa = o.get("casa", "")
        d.update(nome=nome, comodo=comodo, casa=casa)
        self.cfg.casa = casa
        self.cfg.salvar()

    def mudar_modelo(self, ident, modelo):
        """Troca o desenho do controle de uma TV ou de um ar: simples ou igual ao original."""
        d = self._dados(ident)
        if not d:
            raise Falha("Esse aparelho não está mais na lista.")
        if not ident.startswith(("tv:", "ar:")) or d.get("marca") == "samsung":
            raise Falha("Esse aparelho só tem um modelo de controle.")
        if modelo not in ("", "original") and not (modelo == "magic" and ident.startswith("tv:") and not d.get("marca")):
            raise Falha("Escolha um dos modelos de controle.")
        d["modelo"] = modelo
        self.cfg.salvar()

    def remover(self, ident):
        tipo, _, i = ident.partition(":")
        if tipo == "ir" and self._existe(ident):
            self.cfg.infra = [x for x in self.cfg.infra if x["id"] != i]
            usados = {x["emissor"] for x in self.cfg.infra}
            self.cfg.emissores = [x for x in self.cfg.emissores if x["uid"] in usados]
            return self._acertar_ativo()
        if tipo != "tv" or i not in self.tvs:
            raise Falha("Esse aparelho não está mais na lista.")
        self.tvs.pop(i).remover()
        self.cfg.tvs = [t for t in self.cfg.tvs if t["id"] != i]
        self._acertar_ativo()

    def luz(self):
        tipo, _, ident = (self.cfg.ativo or "").partition(":")
        if tipo != "ir":
            raise Falha("Escolha uma lâmpada primeiro.")
        return self._dados("ir:" + ident)

    def conectar_emissor(self, codigo, ip=""):
        uid = self.ir.conectar(codigo, ip)
        d = next((x for x in self.cfg.infra if x["emissor"] == uid), None)
        if d is None:
            d = {"id": uuid.uuid4().hex[:8], "tipo": "luz", "emissor": uid, "codigos": 0, "sinal": "curto",
                 "nome": "Lâmpada", "casa": self.cfg.casa}
            self.cfg.infra.append(d)
        self.selecionar("ir:" + d["id"])

    def outro_codigo(self):
        d = self.luz()
        d["codigos"] = (d.get("codigos", 0) + 1) % len(CODIGOS_LUZ)
        self.cfg.salvar()

    def conectar_lg(self, token):
        self.lg.conectar(token)
        self.selecionar(next("ar:" + a["id"] for a in self.cfg.ares if not a.get("marca")))

    def conectar_hisense(self, email, senha):
        self.selecionar(self.hs.conectar(email, senha))

    def sair_hisense(self):
        self.hs.sair()
        self._acertar_ativo()

    def conectar_elgin(self, ident, segredo):
        self.selecionar(self.el.conectar(ident, segredo))

    def sair_elgin(self):
        self.el.sair()
        self._acertar_ativo()

    def sair_lg(self):
        self.lg.sair()
        self._acertar_ativo()

    def _acertar_ativo(self):
        if not self._existe(self.cfg.ativo):
            self.cfg.ativo = self._primeiro()
        if self.cfg.casa not in [d.get("casa", "") for d in self.cfg.aparelhos()]:
            self.cfg.casa = self._dados(self.cfg.ativo or "").get("casa", "")
        self.cfg.salvar()
        self._ativar()

    def estado(self):
        USO.marcar()
        self._visto = time.time()
        ativo = self.cfg.ativo
        tipo, _, ident = (ativo or "").partition(":")

        def lugar(d):
            return {"nome": d.get("nome") or "TV LG", "comodo": d.get("comodo", ""),
                    "casa": d.get("casa", "")}
        return {
            "versao": VERSAO, "ativo": ativo, "tipo": tipo,
            "aparelhos": [dict(lugar(t), id="tv:" + t["id"], marca=t.get("marca") or "", modelo=None if t.get("marca") == "samsung" else t.get("modelo") or "",
                               info={"roku": "Roku · ", "samsung": "Samsung · "}.get(t.get("marca"), "TV · ") + t["ip"])
                           for t in self.cfg.tvs]
                         + [dict(lugar(a), id="ar:" + a["id"], marca=a.get("marca") or "", modelo=None if a.get("marca") == "elgin" else a.get("modelo") or "",
                                 info="Ar-condicionado " + {"hisense": "Hisense", "elgin": "Elgin"}.get(a.get("marca"), "LG"))
                            for a in self.cfg.ares]
                         + [dict(lugar(x), id="ir:" + x["id"], info="Lâmpada · infravermelho") for x in self.cfg.infra],
            "casa": self.cfg.casa,
            "procurando": self.procurando,
            "achadas": [a for a in self.achadas
                        if not any(self._mesma(t, a) for t in self.cfg.tvs)],
            "tv": self.tvs[ident].estado() if tipo == "tv" and ident in self.tvs else None,
            "ar": self.conta(ident).estado(ident) if tipo == "ar" else None,
            "ir": {"erro": self.ir.erro.get(ident), "codigos": self._dados(ativo).get("codigos", 0),
                   "total": len(CODIGOS_LUZ)} if tipo == "ir" else None,
            "lg": bool(self.cfg.lg.get("token")), "hs": bool(self.cfg.hs.get("token")),
            "el": any(a.get("marca") == "elgin" for a in self.cfg.ares),
            "ajustes": self.cfg.ajustes,
            "internet": PORTA_INTERNET if arquivo_internet() else 0,
            "fora": self.cfg.fora,
        }


# -------------------------------------------------------------------- Voz

NUMEROS = {p: i for i, p in enumerate(
    "zero um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze "
    "dezesseis dezessete dezoito dezenove vinte".split())}
NUMEROS.update(uma=1, duas=2, catorze=14, meia=6, trinta=30, quarenta=40, cinquenta=50,
               sessenta=60, setenta=70, oitenta=80, noventa=90, cem=100)
COMODOS = set("sala quarto cozinha escritorio varanda banheiro suite copa garagem lavanderia "
              "corredor hall quintal area sotao porao".split())
VERBO = (r"(?:acende|acender|acenda|apaga|apagar|apague|pisca|piscar|liga|ligar|ligue|desliga|desligar|desligue|abre|abrir|abra|coloca|colocar|coloque|poe|"
         r"por|bota|botar|muda|mudar|mude|aumenta|aumentar|aumente|diminui|diminuir|diminua|sobe|"
         r"abaixa|abaixar|abaixe|baixa|baixar|pausa|pausar|pause|volta|voltar|vai|tira|silencia|deixa|"
         r"cancela|cancelar|cancele|desmarca|programa|programar|agenda|agendar|"
         r"escreve|digita|esfria|esquenta|oscila|para|troca|trocar|aperta|entra|sai|fecha)")
APELIDOS = {"disney plus": "disney", "disney mais": "disney", "prime": "prime video",
            "amazon": "prime video", "hbo": "max", "hbo max": "max", "globo play": "globoplay",
            "you tube": "youtube", "net flix": "netflix"}
EXEMPLO = "Tente algo como: liga o ar do quarto."
HORARIO = "horarios?|temporizador|timer|programacao|agendamento"


def achar_hora(t, agora):
    """Le o horario de uma frase ja simplificada ("meia" chega aqui como 6).

    Devolve ("em", minutos), ("por", minutos), ("as", minutos do dia),
    ("ate", minutos do dia) ou None.
    """
    t = t.replace("6 noite", "0 h").replace("meio dia", "12 h da tarde")
    t = re.sub(r"(?<!\d )\b6 hora\b", "30 minutos", t)
    t = re.sub(r"\b(\d+)(?:hs?|horas?)(\d*)\b", r"\1 h \2", t)
    t = re.sub(r"\b(\d+)min\b", r"\1 minutos", t)
    t = " ".join(re.sub(r"\b(?:horas?|hs)\b", "h", t).split())
    m = re.search(r"\b(em|daqui a|daqui|dentro de|depois de|por) "
                  r"(?:(\d+) h(?: (?:e )?(\d+))?|(\d+) minutos?)\b", t)
    if m:
        total = int(m[4]) if m[4] else int(m[2]) * 60 + (30 if m[3] == "6" else int(m[3] or 0))
        return "por" if m[1] == "por" else "em", total
    m = re.search(r"\b(ate )?(?:as|(?:a|ao)(?= \d+ h)) (\d{1,2})(?: h)?( da tarde)?"
                  r"(?: (?:e )?(\d{1,2})(?: minutos?)?)?(?: (?:da|de) (manha|madrugada|tarde|noite))?\b", t)
    if not m:
        return None
    h, mi, parte = int(m[2]), 30 if m[4] == "6" else int(m[4] or 0), m[5] or ("tarde" if m[3] else "")
    if h > 24 or mi > 59:
        raise Falha("Não entendi o horário. Diga algo como: às 23 e 30.")
    h %= 24
    if parte in ("tarde", "noite"):
        if h == 12 and parte == "noite":
            h = 0
        elif 0 < h < 12:
            h += 12
    elif parte:
        h %= 12
    elif 0 < h <= 12:
        # "as 7" sem dizer o periodo: vale o proximo que chegar
        h = min((h % 12, h % 12 + 12), key=lambda x: (x * 60 + mi - agora - 1) % (24 * 60))
    return "ate" if m[1] else "as", h * 60 + mi


def relogio(minutos):
    return "%02d:%02d" % divmod(minutos % (24 * 60), 60)


def simples(t):
    """Minusculas, sem acento nem pontuacao, com os numeros em algarismos."""
    t = unicodedata.normalize("NFD", t.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"(\d)[.,](\d)", r"\1 ponto \2", t.replace("+", " plus ").replace("°", " graus "))
    saida = []
    for p in re.sub(r"[^a-z0-9]+", " ", t).split():
        n = NUMEROS.get(p)
        # "vinte e dois" -> 22 ("um" sozinho pode ser artigo, mas nao atrapalha)
        if n is not None and 0 < n < 10 and len(saida) > 1 and saida[-1] == "e" \
                and saida[-2] in ("20", "30", "40", "50", "60", "70", "80", "90"):
            saida.pop()
            saida[-1] = str(int(saida[-1]) + n)
        else:
            saida.append(p if n is None else str(n))
    return " ".join(saida)


class Voz:
    """Entende pedidos falados ou escritos, sem depender de frase decorada."""

    def __init__(self, gerente):
        self.g = gerente
        self.trava = threading.Lock()
        self.agora = 0          # minutos do dia, na hora do celular
        self.agendou = None
        self.central = False    # falando na tela inicial, sem aparelho aberto

    def fazer(self, original, agora=None, central=False):
        if isinstance(agora, bool) or not isinstance(agora, int) or not 0 <= agora < 24 * 60:
            h = time.localtime()
            agora = h.tm_hour * 60 + h.tm_min
        t = simples(original)
        t = re.sub(r"^(?:(?:ei|oi|ok|por favor|voce|pode|poderia|quero|queria|que|eu|claude|controle) )+", "", t)
        if not t:
            raise Falha("Não ouvi nada. " + EXEMPLO)
        if not self.trava.acquire(blocking=False):
            raise Falha("Ainda estou fazendo o pedido anterior.")
        self.agora, self.agendou, self.central = agora, None, central
        try:
            m = re.match(r"(?:escreve|escrever|escreva|digita|digitar|digite) ", t)
            if m:
                tv = self._tv_pronta(self._escolher("tv", ""))
                texto = original.strip().split(None, 1)[1]
                tv.texto(texto)
                return "Escrevi: " + texto
            # "desliga a tv e o ar" -> "desliga a tv e desliga o ar"
            dois = re.sub(r"\b(liga|ligar|desliga|desligar|apaga|acende)\b((?: (?!e )\w+)+) e (?=(?:[oa] )?(?:ar|tv|televisao|luz|lampada)\b)",
                          r"\1\2 e \1 ", t)
            if dois != t and achar_hora(t, agora):
                raise Falha("Horário só dá para marcar em um ar por vez. Diga: desliga o ar às 23 horas.")
            t = dois
            partes = re.split(r" (?:e|depois|e depois|e tambem) (?=%s\b)" % VERBO, t)
            feitos, antes = [], None
            for parte in partes:
                try:
                    msg, antes = self._parte(parte, antes)
                except Falha as e:
                    raise Falha(". ".join(feitos + [str(e)]))
                feitos.append(msg)
            return ". ".join(feitos)
        finally:
            self.trava.release()

    # quem ---------------------------------------------------------------
    def _aparelhos(self, tipo):
        lista = {"tv": self.g.cfg.tvs, "ar": self.g.cfg.ares}.get(tipo) if tipo != "ir" \
            else getattr(self.g.cfg, "infra", [])
        return [(tipo + ":" + d["id"], d) for d in lista]

    def _escolher(self, tipo, t):
        """Acha o aparelho pelo comodo, pelo nome ou pela casa."""
        rotulo = {"tv": "TV", "ar": "ar", "ir": "lâmpada"}[tipo]
        todos = self._aparelhos(tipo)
        if not todos:
            raise Falha("Nenhuma TV foi adicionada ainda." if tipo == "tv"
                        else "Nenhuma lâmpada foi adicionada ainda." if tipo == "ir"
                        else "Nenhum ar foi adicionado ainda.")
        falado = set(t.split())
        casa = [x for x in todos if x[1].get("casa") and
                re.search(r"\b%s\b" % re.escape(simples(x[1]["casa"])), t)]
        aqui = casa or [x for x in todos if x[1].get("casa", "") == self.g.cfg.casa] or todos
        vazias = set("tv lg ar do da de o a condicionado webos televisao lampada luz luzes 1".split())

        def pontos(d):
            return len(falado & (set(simples(d.get("comodo", "") + " " + d["nome"]).split()) - vazias))

        lugares = {p for _, d in self._aparelhos("tv") + self._aparelhos("ar") + self._aparelhos("ir")
                   for p in simples(d.get("comodo", "")).split()} | COMODOS
        pediu = falado & (lugares - vazias)
        melhor = max(pontos(d) for _, d in aqui)
        if pediu and not melhor:
            raise Falha("Não achei %s em: %s. Confira o cômodo na lista de aparelhos."
                        % (rotulo, " ".join(sorted(pediu))))
        certos = [x for x in aqui if pontos(x[1]) == melhor]
        if len(certos) == 1:
            return certos[0][0]
        if not self.central and self.g.cfg.ativo in [i for i, _ in certos]:
            return self.g.cfg.ativo
        nomes = ", ".join(d.get("comodo") or d["nome"] for _, d in certos)
        raise Falha("Qual %s? Diga o cômodo. Tenho: %s." % (rotulo, nomes))

    def _tv_pronta(self, ident, ligada=True):
        if self.g.cfg.ativo != ident:
            self.g.selecionar(ident)
        tv = self.g.tv()
        fim = time.time() + 10
        while tv.situacao == "conectando" and time.time() < fim:
            time.sleep(0.1)
        if tv.situacao == "autorizar":
            raise Falha("Aceite primeiro o pedido de conexão na tela da TV.")
        if ligada and tv.situacao != "conectada":
            raise Falha("A TV está desligada ou fora do Wi-Fi.")
        return tv

    # o que --------------------------------------------------------------
    def _parte(self, t, antes):
        tem = lambda r: re.search(r"\b(?:%s)\b" % r, t)
        ativo = (self.g.cfg.ativo or "").partition(":")[0]
        if tem("desliga|desligar|desligue|apaga|apagar") and tem("tudo|todos|todas"):
            if achar_hora(t, self.agora):
                raise Falha("Horário só dá para marcar em um ar por vez. Diga: desliga o ar às 23 horas.")
            return self._desligar_tudo(), antes
        fala_ar = tem(r"ar|ar condicionado|paleta|aleta|palheta|temperatura|graus?|vento|ventilacao|ventilador|oscila\w*|"
                      r"horarios?|temporizador|timer|agendamento|esfria\w*|esquenta\w*|gela\w*|refrigera\w*|calor|frio|quente|modo \w+|economia")
        fala_tv = tem(r"tv|teve|televisao|roku|samsung|volume|canal|canais|mudo|som|hdmi|entrada|menu|antena")
        fala_luz = tem(r"luz|luzes|lampada|lampadas|abajur|brilho|acend\w+")
        if not fala_luz and not fala_ar and not tem("tv|teve|televisao|roku|samsung|botao|tecla"):
            # dentro da tela da lampada basta dizer a cor
            fala_luz = (antes or ("" if self.central else self.g.cfg.ativo) or "").startswith("ir:") \
                and self._tecla_luz(t, tem)
        if fala_luz and not tem("ar|tv|teve|televisao|roku|samsung"):
            tipo = "ir"
        elif fala_ar and not (fala_tv and not tem("ar")):
            tipo = "ar"
        elif fala_tv or self._destino_tv(t, so_testar=True):
            tipo = "tv"
        elif antes:
            tipo = antes.partition(":")[0]
        elif self.central and tem("liga|ligar|ligue|desliga|desligar|desligue"):
            raise Falha("Diga se é a TV ou o ar, e o cômodo. Exemplo: liga o ar da sala.")
        elif self.central:
            tipo = "tv"
        else:
            tipo = ativo or "tv"
        citou = tem("tv|teve|televisao|roku|samsung|ar|luz|lampada") or set(t.split()) & COMODOS
        if antes and antes.startswith(tipo) and not citou:
            ident = antes
        else:
            ident = self._escolher(tipo, t)
        msg = {"ar": self._ar, "ir": self._luz}.get(tipo, self._tv)(ident, t, tem, antes == ident)
        return msg, ident

    def _desligar_tudo(self):
        feitos = []
        for ident, d in self._aparelhos("ar"):
            if d.get("casa", "") == self.g.cfg.casa:
                i = ident[3:]
                conta = self.g.conta(i)
                conta.atualizar(i, 5)
                if conta.estado(i).get("ligado"):
                    conta.comandar(i, "ligado", False)
                    feitos.append(d["nome"])
        fim = time.time() + 4       # a pagina pode ter acabado de abrir
        while (self.g.cfg.ativo or "").startswith("tv:") and self.g.tv().situacao == "conectando" and time.time() < fim:
            time.sleep(0.1)
        if (self.g.cfg.ativo or "").startswith("tv:") and self.g.tv().situacao == "conectada":
            self.g.tv().energia()
            feitos.append(self.g._dados(self.g.cfg.ativo)["nome"])
        for ident, d in self._aparelhos("ir"):
            if d.get("casa", "") == self.g.cfg.casa:
                try:
                    self.g.ir.luz(d, "desliga")
                    feitos.append(d["nome"])
                except Falha:
                    pass
        if not feitos:
            return "Não achei nada ligado"
        return "Desliguei: " + ", ".join(feitos)

    # lampada ------------------------------------------------------------
    @staticmethod
    def _tecla_luz(t, tem):
        for frase, tecla, diz in (
                ("desliga|desligar|desligue|apaga|apagar|apague", "desliga", "apagada"),
                ("azul claro|azul clara|celeste", "celeste", "azul-claro"), ("anil|indigo|azul escuro", "anil", "anil"),
                ("vermelh[oa]", "vermelho", "vermelha"), ("verde agua|petroleo", "petroleo", "verde-petróleo"),
                ("verde", "verde", "verde"), ("azul", "azul", "azul"), ("ciano|turquesa", "ciano", "ciano"),
                ("branc[oa]", "branco", "branca"), ("laranja", "laranja", "laranja"), ("ambar", "ambar", "âmbar"),
                ("amarel[oa]", "amarelo", "amarela"), ("rox[oa]|lilas|violeta", "roxo", "roxa"),
                ("rosa|pink", "rosa", "rosa"), ("estrobo|strobo|estroboscopio", "estrobo", "em estrobo"),
                ("pisca|piscar|piscando", "piscar", "piscando"), ("suave|fade", "suave", "em troca suave"),
                (r"mais forte|mais clar[oa]|aumenta\w*|sobe", "mais", "mais forte"),
                (r"mais frac[oa]|mais escur[oa]|diminui\w*|abaix\w+|baixa", "menos", "mais fraca"),
                (r"liga|ligar|ligue|acende|acender|acenda", "liga", "acesa")):
            if tem(frase):
                return tecla, diz
        return None

    def _luz(self, ident, t, tem, seguido):
        if achar_hora(t, self.agora):
            raise Falha("Horário só dá para marcar no ar.")
        d, r = self.g._dados(ident), self._tecla_luz(t, tem)
        if not r:
            raise Falha("Não entendi o que fazer com a lâmpada. Tente: lâmpada azul.")
        # a lampada apagada so obedece depois de acesa
        if r[0] not in ("liga", "desliga") and tem("liga|ligar|ligue|acende|acender|acenda"):
            self.g.ir.luz(d, "liga")
        self.g.ir.luz(d, r[0])
        return "%s %s" % (d["nome"], r[1])

    # ar -----------------------------------------------------------------
    def _ar(self, ident, t, tem, seguido):
        i = ident[3:]
        lg = self.g.conta(i)
        nome = self.g._dados(ident)["nome"]
        lg.atualizar(i, 5)
        e = lg.estado(i)
        if not e["pronto"]:
            raise Falha(lg.erro or "Não consegui ler o ar. Tente de novo.")

        def manda(acao, valor):
            try:
                lg.comandar(i, acao, valor)
            except Falha:
                if not seguido:
                    raise
                time.sleep(3)           # acabou de ligar: da um tempo e tenta de novo
                lg.comandar(i, acao, valor)

        graus = lambda v: ("%g" % v).replace(".", ",") + "°"
        feito = self._horario_do_ar(i, nome, e, t, tem, manda)
        if feito:
            return feito
        desligar = tem("desliga|desligar|desligue|apaga|apagar|tira|para|parar")
        if tem("qual|quantos|quanto") and tem("temperatura|graus"):
            fala = [] if e["ambiente"] is None else ["Ambiente em " + graus(e["ambiente"])]
            if e["ligado"] and e["alvo"] is not None:
                fala.append("ar em " + graus(e["alvo"]))
            return ", ".join(fala) or "O ar não informou a temperatura"
        if tem("paleta|aleta|palheta") and tem(r"sobe|subir|suba|levanta\w*|cima|desce|descer|desca|abaix\w+|baixa|baixo"):
            if not e.get("paleta"):
                raise Falha("Este ar não deixa escolher se a paleta sobe ou desce. Diga: mexe a paleta.")
            rumo = "cima" if tem(r"sobe|subir|suba|levanta\w*|cima") else "baixo"
            manda("paleta", rumo)
            return "Paleta um pouco para " + rumo
        if tem("paleta|aleta|palheta") and e["vertical"] is not None:
            if desligar:
                manda("vertical", False)
                return "Paleta parada"
            if tem(r"mexe\w*|mexa|anda|ande|ajusta\w*|move\w*|muda\w*"):
                self.g.mexer_paleta(i, 3 if tem("mais|bastante|muito") else 1)
                return "Mexi a paleta"
        if tem(r"oscila\w*|balanca\w*|girar?"):
            if e["vertical"] is None and e["lados"] is None:
                raise Falha("Este ar não muda a oscilação pelo aplicativo.")
            manda("lados" if e["vertical"] is None or (tem("lados?") and e["lados"] is not None)
                  else "vertical", not desligar)
            return "Oscilação " + ("desligada" if desligar else "ligada")
        if tem("economia|economico") and e["economia"] is not None:
            manda("economia", not desligar)
            return "Economia " + ("desligada" if desligar else "ligada")
        for r, acao, titulo in (("visor|display|painel", "visor", "Visor"), (r"ioni\w+|ions", "ion", "Ionizador"),
                                (r"(?:auto)?limpeza|limpa\w*", "limpeza", "Limpeza"), (r"anti ?mofo|mofo", "mofo", "Antimofo")):
            if tem(r) and acao in e:
                if e[acao] is None:
                    raise Falha("Esta função só começa com o ar desligado." if acao in EL_PARADO and e["ligado"]
                                else "Este ar não tem essa opção.")
                manda(acao, not desligar)
                return titulo + (" desligado" if desligar else " ligado").replace("o", "a" if acao == "limpeza" else "o")
        if tem("desliga|desligar|desligue|apaga|apagar"):
            for r, acao in (("silencioso", "silencio"), ("turbo|rapido", "rapido"), ("dormir|noturno", "dormir")):
                if tem("modo") and tem(r) and e.get(acao) is not None:
                    manda(acao, False)
                    return "Modo desligado"
            manda("ligado", False)
            return nome + " desligado"

        feito = []
        if tem("liga|ligar|ligue|acende"):
            if not e["ligado"]:
                manda("ligado", True)
                seguido = True
                e = lg.estado(i)
                feito.append(nome + " ligado")
            else:
                feito.append(nome + " já estava ligado")

        for r, acao, titulo in (("silencioso|silencio", "silencio", "Modo silencioso"),
                                ("turbo|rapido|potente", "rapido", "Resfriamento rápido"),
                                ("dormir|sono|noturno", "dormir", "Modo dormir")):
            if tem(r) and e.get(acao) is not None:
                tira = tem("desativa|tira|tirar|para|sai|sem")
                manda(acao, not tira)
                return ". ".join(feito + [titulo + (" desligado" if tira else " ligado")])

        vento = tem("vento|ventilacao|ventilador|velocidade")
        if vento and not tem("modo"):
            for r, nomes in (("silencioso|silencio", ["SLOW", "LOW"]),
                             ("baixo|baixa|fraco|fraca|minimo|minima|diminui|abaixa", ["LOW", "SLOW"]),
                             ("medio|media", ["MID"]), ("turbo|maximo|maxima", ["POWER", "HIGH"]),
                             ("alto|alta|forte|aumenta", ["HIGH", "POWER"]),
                             ("automatico|automatica|auto", ["AUTO"])):
                v = next((n for n in nomes if n in e["ventos"]), None)
                if tem(r) and v:
                    manda("vento", v)
                    return ". ".join(feito + ["Vento ajustado"])
            raise Falha("Diga se o vento é baixo, médio, alto ou automático.")

        for r, m in (("modo (?:de )?(?:frio|gelar|refrigerar|refrigeracao)|refrigera", "COOL"),
                     ("modo (?:de )?(?:quente|calor|aquecer|aquecimento)|aquece", "HEAT"),
                     ("modo (?:de )?(?:ventilar|ventilacao|ventilador|vento)|so ventilar?", "FAN"),
                     ("modo (?:de )?(?:seco|secar|desumidificar)|desumidifica", "AIR_DRY"),
                     ("modo (?:de )?(?:automatico|auto)|no automatico", "AUTO")):
            if tem(r):
                if m not in e["modos"]:
                    raise Falha("Este ar não tem esse modo.")
                manda("modo", m)
                e = lg.estado(i)
                feito.append("Modo ajustado")
                break

        n = re.search(r"\b(\d+)(?: e (meia|6))?\b", re.sub(r"\b1 pouco\b", "", t))
        sobe = tem(r"aumenta\w*|aumente|sobe|subir|mais quente|esquenta\w*|(?:com|muito|ta|esta|fazendo) frio")
        desce = tem(r"diminui\w*|diminua|abaixa\w*|abaixe|baixa|baixar|mais frio|mais gelado|esfria\w*|"
                    r"gela\w*|calor|(?:muito|ta|esta) quente")
        alvo = None
        if n and int(n.group(1)) >= 14:
            alvo = int(n.group(1))
        elif (sobe or desce) and not (feito and "Modo" in feito[-1]):
            if e["alvo"] is None:
                raise Falha("Diga a temperatura, como: 22 graus.")
            passo = int(n.group(1)) if n else 1
            alvo = e["alvo"] + (passo if sobe else -passo)
        if alvo is not None:
            if not e["ligado"] and self.agendou == i:
                raise Falha("A temperatura não dá para marcar junto. Ele liga com o último ajuste")
            if not e["ligado"]:
                raise Falha("O ar está desligado. Diga: liga o ar e coloca em %d graus." % alvo)
            manda("alvo", alvo)
            feito.append("%s em %s" % (nome, graus(alvo)))
        if not feito:
            raise Falha("Não entendi o que fazer com o ar. " + EXEMPLO)
        return ". ".join(feito)

    def _horario_do_ar(self, i, nome, e, t, tem, manda):
        """Trata "desliga as 23h", "liga daqui a 2 horas" e "cancela o horario"."""
        marcados = e.get("horarios") or {}
        desliga = tem("desliga|desligar|desligue|desligado|desligamento|apaga|apagar")
        liga = tem("liga|ligar|ligue|ligado|acende")
        if tem("cancela|cancelar|cancele|desmarca|desmarcar|tira|tirar|remove|remover") or (
                tem(HORARIO) and tem("apaga|apagar")):
            if not (tem(HORARIO) or liga or desliga):
                return None
            acoes = ["desligar"] if desliga and not tem("apaga|apagar") else ["ligar"] if liga \
                else [a for a, v in marcados.items() if v]
            acoes = [a for a in acoes if marcados.get(a)]
            if not acoes:
                raise Falha("Não tem horário marcado nesse ar.")
            for a in acoes:
                self.g.conta(i).desmarcar(i, a)
            return "Horário cancelado"
        hora = achar_hora(t, self.agora)
        if not hora:
            if tem(HORARIO + "|programa|programar|agenda|agendar"):
                raise Falha("Diga se é para ligar ou desligar, e a hora. "
                            "Exemplo: desliga o ar às 23 horas.")
            return None
        if not (liga or desliga):
            return None
        tipo, valor = hora
        acao = "desligar" if desliga else "ligar"
        inicio = ""
        if tipo in ("por", "ate"):
            # "liga o ar por 2 horas": liga agora e marca para desligar
            acao = "desligar"
            if liga and not desliga and not e["ligado"]:
                manda("ligado", True)
                inicio = nome + " ligado. "
        try:
            fim = self.g.conta(i).marcar(i, acao, **{"em" if tipo in ("em", "por") else "relogio": valor},
                                         agora=self.agora)
        except Falha as x:
            raise Falha(inicio + str(x))
        self.agendou = i if acao == "ligar" else None
        return "%s%s %s às %s" % (inicio, nome, "liga" if acao == "ligar" else "desliga", relogio(fim))

    # TV -----------------------------------------------------------------
    def _destino_tv(self, t, tv=None, so_testar=False):
        """App ou entrada citados na frase."""
        if tv is None:
            i = (self.g.cfg.ativo or "").partition(":")[2]
            tv = self.g.tvs.get(i) or next(iter(self.g.tvs.values()), None)
        if tv is None:
            return None
        frase = " %s " % t
        for a, b in sorted(APELIDOS.items(), key=lambda x: -len(x[0])):
            frase = frase.replace(" %s " % a, " %s " % b)
        opcoes = [("entrada", e["id"], e["nome"]) for e in tv.entradas] \
            + [("app", a["id"], a["nome"]) for a in tv.apps]
        achou = []
        for tipo, ident, nome in opcoes:
            n = re.sub(r" plus$", "", simples(nome))
            curto = n.split(" ")[0] if len(n.split()) > 3 else n   # "spotify musica e podcasts"
            for alvo in {n, curto, re.sub(r"^hdmi (\d)$", r"hdmi \1", n)}:
                if len(alvo) > 2 and " %s " % alvo in frase:
                    achou.append((len(alvo), tipo, ident, nome))
        return max(achou)[1:] if achou else None

    def _tv(self, ident, t, tem, seguido):
        nome = self.g._dados(ident)["nome"]
        if tem("desliga|desligar|desligue|liga|ligar|ligue") and achar_hora(t, self.agora):
            raise Falha("Horário eu só marco no ar. Na TV, use os temporizadores das configurações dela.")
        if tem("desliga|desligar|desligue") and not tem("mudo|som"):
            tv = self._tv_pronta(ident, ligada=False)
            if tv.situacao != "conectada":
                return nome + " já está desligada"
            tv.energia()
            return nome + " desligada"
        if tem("liga|ligar|ligue") and not tem("som"):
            tv = self._tv_pronta(ident, ligada=False)
            if tv.situacao == "conectada":
                return nome + " já está ligada"
            tv.energia()
            fim = time.time() + 20
            while tv.situacao != "conectada" and time.time() < fim:
                time.sleep(0.2)
            if tv.situacao != "conectada":
                return "Pedi para ligar, mas %s ainda não respondeu" % nome
            return nome + " ligada"

        tv = self._tv_pronta(ident)
        fim = time.time() + 4
        while not tv.apps and time.time() < fim:   # acabou de conectar
            time.sleep(0.1)
        num = re.search(r"\b(\d+)\b", re.sub(r"\b1 pouco\b", "", t))
        n = int(num.group(1)) if num else None

        def aperta(b, vezes=1, pausa=0.12):
            for k in range(vezes):
                if k:
                    time.sleep(pausa)
                tv.botao(b)

        if tem("desmuta|tira do mudo|sai do mudo|desliga o mudo|(?:volta|liga|devolve)(?: com)? o som"):
            if tv.mudo is not False:        # a Samsung nao conta se esta no mudo
                aperta("MUTE")
            return "Som ligado"
        if tem("mudo|muta|silencia|silencio|sem som|(?:tira|corta|desliga) o som"):
            if not tv.mudo:
                aperta("MUTE")
            return "TV no mudo"
        mais = tem(r"aumenta\w*|aumente|sobe|subir|mais alto|mais volume")
        menos = tem(r"diminui\w*|diminua|abaixa\w*|abaixe|baixa|baixar|desce|mais baixo|menos volume")
        if tem("canal|canais"):
            c = re.search(r"\b(\d{1,4})(?: (?:ponto|traco) (\d{1,2}))?\b", t)
            if c:
                for d in c.group(1):
                    aperta(d)
                    time.sleep(0.15)
                if c.group(2):
                    aperta("DASH")
                    for d in c.group(2):
                        time.sleep(0.15)
                        aperta(d)
                time.sleep(0.15)
                aperta("ENTER")
                return "Canal " + c.group(1) + ("." + c.group(2) if c.group(2) else "")
            if menos or tem("anterior|volta|voltar"):
                aperta("CHANNELDOWN")
                return "Canal anterior"
            if mais or tem("proximo|passa|passar|muda|mudar|troca|trocar|outro"):
                aperta("CHANNELUP")
                return "Próximo canal"
        if isinstance(tv, Roku) and not tv.eh_tv and (mais or menos or tem("volume|canal|canais")):
            tv.botao("VOLUMEUP")           # explica que o volume e da TV
        if tem("volume") and n is not None and not (
                (mais or menos) and n <= 10 and not tem("para|pra|em|no|ate")):
            if n > 100:
                raise Falha("O volume vai de 0 a 100.")
            if tv.externo:
                raise Falha("O som sai pela barra de som, e a TV não consegue pôr um número exato "
                            "nela. Diga: aumenta 5 o volume, ou abaixa 5 o volume.")
            tv.pedir("audio/setVolume", {"volume": n})
            return "Volume em %d" % n
        if mais or menos:
            vezes = min(n or 3, 20)
            aperta("VOLUMEUP" if mais else "VOLUMEDOWN", vezes, 0.4 if tv.externo else 0.12)
            return "%s o volume%s" % ("Aumentei" if mais else "Abaixei",
                                      " da barra de som em %d" % vezes if tv.externo else "")

        destino = self._destino_tv(t, tv)
        if destino:
            tipo, alvo, titulo = destino
            (tv.trocar_entrada if tipo == "entrada" else tv.abrir)(alvo)
            return "Abrindo " + titulo
        if tem("tv ao vivo|antena|ao vivo|tv aberta"):
            tv.abrir("com.webos.app.livetv")
            return "Abrindo a TV ao vivo"
        for r, b, msg in (
                ("pausa|pausar|pause", "PAUSE", "Pausado"),
                ("play|continua|continuar|despausa|toca|tocar|da play", "PLAY", "Tocando"),
                ("avanca|avancar|adianta", "FASTFORWARD", "Avançando"),
                ("retrocede|recua|recuar|rebobina", "REWIND", "Recuando"),
                ("inicio|home|tela inicial|pagina inicial", "HOME", "Tela inicial"),
                ("ok|okay|confirma|confirmar|seleciona|selecionar|enter", "ENTER", "OK"),
                ("menu|configuracoes|ajustes", "MENU", "Abrindo o menu"),
                ("guia|programacao", "GUIDE", "Abrindo o guia"),
                ("sai|sair|fecha|fechar", "EXIT", "Saindo"),
                ("cima", "UP", "Para cima"), ("baixo", "DOWN", "Para baixo"),
                ("esquerda", "LEFT", "Para a esquerda"), ("direita", "RIGHT", "Para a direita"),
                ("volta|voltar|volte", "BACK", "Voltando")):
            if tem(r):
                aperta(b, min(n or 1, 20) if b in ("UP", "DOWN", "LEFT", "RIGHT") else 1, 0.25)
                return msg
        m = re.search(r"\b(?:na|no|para a|para o|pra|pro)(?: canal)? (.+)$", t)
        if m:
            procura = re.sub(r"\b(?:tv|televisao|da|do|sala|quarto)\b", " ", m.group(1)).split()
            try:
                canais = tv.pedir("tv/getChannelList", espera=10).get("channelList") or []
            except Falha:
                canais = []
            for c in canais:
                nomes = simples(c.get("channelName") or "").split()
                if procura and all(p in nomes for p in procura) and c.get("channelId"):
                    tv.pedir("tv/openChannel", {"channelId": c["channelId"]})
                    return "Canal " + c["channelName"]
        raise Falha("Não entendi. Você pode dizer: abre a Netflix, volume em 10, liga o ar do quarto.")


# ------------------------------------------------------------- Atualizacao

def numero_versao(codigo):
    m = re.search(r'(?m)^VERSAO = "(\d+(?:\.\d+)*)"', codigo)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def arquivo_instalado():
    return os.path.expanduser("~/controle-lg.py") if NO_TERMUX else os.path.abspath(__file__)


def baixar_atualizacao():
    try:
        req = urllib.request.Request(URL_ATUALIZACAO, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read(2 * 1024 * 1024).decode("utf-8")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise Falha("Ainda não há atualização publicada.")
        raise Falha("O endereço de atualização não respondeu. Tente mais tarde.")
    except (OSError, ValueError):
        raise Falha("Não consegui baixar. Confira a internet do celular.")


def aplicar_atualizacao(codigo):
    """Confere a versao nova, guarda a atual e troca. Devolve a mensagem."""
    nova = numero_versao(codigo)
    if not nova or "class Gerente" not in codigo:
        raise Falha("Esse arquivo não é o Controle de Casa.")
    if nova == numero_versao('VERSAO = "%s"' % VERSAO):
        return "Você já está na versão mais nova.", False
    if nova < numero_versao('VERSAO = "%s"' % VERSAO):
        raise Falha("Esse arquivo é de uma versão mais antiga.")
    destino = arquivo_instalado()
    tmp = destino + ".novo"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(codigo)
        teste = subprocess.run([sys.executable, tmp, "--testar"], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=30)
        if teste.returncode != 0:
            raise Falha("A versão nova veio com defeito. Mantive a atual.")
        if os.path.exists(destino):
            shutil.copyfile(destino, destino + ".anterior")
        os.replace(tmp, destino)
    except (OSError, subprocess.TimeoutExpired):
        raise Falha("Não consegui gravar a versão nova. Mantive a atual.")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return "Atualizado para a versão %s" % ".".join(map(str, nova)), True


def reiniciar():
    time.sleep(0.7)
    os.execv(sys.executable, [sys.executable, arquivo_instalado(), "--sem-abrir"])


# ----------------------------------------------------------------- Pagina

PAGINA = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#17191c">
<title>Controle de Casa</title>
<link rel="icon" href="/icone.svg" type="image/svg+xml">
<link rel="manifest" href="/manifesto.json">
<style>
:root{--fundo:#17191c;--poco:#0f1113;--tecla:#2a2e33;--tecla2:#3b4149;--linha:#555c66;--txt:#f3f1ec;--txt2:#b4b8be;--verm:#ff6157;--ok:#59c98e;--cor:#f3f1ec;--k:1}
body[data-cor=azul]{--cor:#8ab8ff}body[data-cor=verde]{--cor:#7fd6a8}body[data-cor=laranja]{--cor:#ffb27a}body[data-cor=rosa]{--cor:#ff9fc0}
body.grande{--k:1.18}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{height:100%;margin:0}
body{background:var(--fundo);color:var(--txt);font:16px/1.35 system-ui,Roboto,sans-serif;display:flex;flex-direction:column;max-width:460px;margin:0 auto;user-select:none;-webkit-user-select:none;overscroll-behavior:none}
button,input{font:inherit;color:inherit}
button{background:var(--tecla);border:0;border-radius:16px;min-height:calc(50px*var(--k));padding:0 12px;cursor:pointer;touch-action:manipulation;transition:background .12s,transform .08s}
button:active,button.ap{background:var(--tecla2);transform:scale(.96)}
button:disabled{opacity:.45;cursor:default}
button:focus-visible,input:focus-visible,a:focus-visible{outline:3px solid #8ab8ff;outline-offset:2px}
svg{width:26px;height:26px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round;stroke-linejoin:round;display:block;flex:none}
[hidden],.vazio{display:none!important}
header{display:flex;align-items:center;gap:8px;padding:calc(10px + env(safe-area-inset-top)) 16px 6px}
#troca{flex:1;min-width:0;background:none;text-align:left;padding:4px 8px 4px 0;border-radius:10px;min-height:52px}
#troca b{font-size:17px;font-weight:600;display:flex;align-items:center;gap:4px}
#troca b span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* nome que nao cabe: letra menor e ate duas linhas, sem aumentar o topo */
#troca.longo{padding:0}#troca.longo b{font-size:15px;line-height:1.1;gap:2px}#troca.longo b svg{flex:none}
#troca.longo b span{white-space:normal;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow-wrap:anywhere}#troca.longo #sit{line-height:18px}
#troca svg{width:20px;height:20px}
#sit{font-size:14px;color:var(--txt2);display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#sit::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--txt2);margin-right:7px}
.on #sit::before{background:var(--ok)}
.red{width:52px;height:52px;min-height:52px;border-radius:50%;padding:0;display:grid;place-items:center;flex:none}
#engrenagem,#mic,#modelo{background:none;width:44px}header:has(#modelo:not([hidden])){gap:4px}
#energia{color:var(--verm)}
main{flex:1;overflow-y:auto;padding:4px 16px 10px;display:flex;flex-direction:column}
main>section{display:flex;flex-direction:column;gap:clamp(8px,1.6dvh,16px);width:100%}
main>section.meio{margin:auto 0}
.l{display:grid;gap:10px}.c2{grid-template-columns:1fr 1fr}.c3{grid-template-columns:repeat(3,1fr)}.c4{grid-template-columns:repeat(4,1fr)}
.r{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;font-size:14px;min-height:calc(62px*var(--k));padding:8px 2px}
#paineis{display:flex;gap:16px;overflow-x:auto;scroll-snap-type:x mandatory;scrollbar-width:none;margin:0 -16px;padding:0 16px;scroll-padding:0 16px;height:calc(148px*var(--k));flex:none}
#paineis::-webkit-scrollbar{display:none}
.pagina{flex:0 0 100%;scroll-snap-align:center;scroll-snap-stop:always;height:100%;min-width:0}
#atalhos{display:contents}
.tiles{display:grid;grid-template-columns:repeat(4,1fr);grid-template-rows:1fr 1fr;gap:8px;background:var(--tecla);border-radius:28px;padding:10px 14px}
.tile{min-height:0;min-width:0;padding:0 4px;border-radius:14px;background:var(--tecla2);overflow:hidden;position:relative;font-size:12px;line-height:1.15;overflow-wrap:anywhere;display:grid;place-items:center}
.tile img{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;background:inherit}
.pm{display:grid;grid-template-columns:1fr 2fr;gap:10px}.pm.sv{grid-template-columns:1fr}
.tile.rk img{object-fit:cover}
.midia{display:grid;grid-template-rows:1fr 1fr;gap:10px;height:100%;min-height:0}
.barra{display:flex;background:var(--tecla);border-radius:999px;overflow:hidden}
.barra button{flex:1;height:100%;min-height:0;border-radius:0;background:none;display:grid;place-items:center;font-size:15px;padding:0}
.barra button:active,.barra button.ap{background:var(--tecla2);transform:none}
.ch{fill:currentColor;stroke-width:1}
#pontos{display:flex;justify-content:center;align-items:center;gap:10px;height:10px;flex:none}
#pontos i{width:7px;height:7px;border-radius:50%;background:var(--linha);transition:.15s}#pontos i.a{width:20px;border-radius:4px;background:var(--cor)}
#dir{position:relative;--d:clamp(176px,calc(100dvh - 446px),262px);height:calc(var(--d)*var(--k));flex:none}
.disco{position:relative;height:100%;aspect-ratio:1;border-radius:50%;background:var(--poco);box-shadow:inset 0 0 0 1px var(--tecla);margin:0 auto;overflow:hidden}
.canto{position:absolute;width:64px;height:58px;min-height:0;padding:0;background:none;font-size:12px;color:var(--txt2);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;z-index:1}
.canto svg{color:var(--txt)}.canto[aria-pressed=true],.canto[aria-pressed=true] svg{color:var(--cor)}#mudo[aria-pressed=true],#mudo[aria-pressed=true] svg{color:var(--verm)}
.k1{left:-6px;top:-4px}.k2{right:-6px;top:-4px}.k3{left:-6px;bottom:-4px}.k4{right:-6px;bottom:-4px}
main>.igual{gap:0;flex:none}
.rem{background:var(--poco);box-shadow:inset 0 0 0 1px var(--tecla);border-radius:34px;padding:16px 14px 20px;display:grid;gap:12px}
.rem button{min-height:calc(46px*var(--k));min-width:0;padding:0 2px;border-radius:12px;font-size:14px;font-weight:600;line-height:1.1;display:grid;place-items:center;text-align:center}
.rem .l{gap:8px 10px}.rem .dig button{font-size:24px}.rem .dig .pal{font-size:14px}
.rem .ponta{display:flex;justify-content:space-between}.rem .ponta button{width:calc(52px*var(--k));min-height:calc(52px*var(--k));border-radius:50%}
.rem #oPw{background:var(--verm);color:#17191c}.rem #oPw:active{filter:brightness(.85)}
.rem .meia{grid-template-rows:repeat(3,1fr)}.rem .meia .col{grid-row:1/4;border-radius:16px}.rem .meia .col:first-child{grid-column:1}.rem .meia .col:last-child{grid-column:3}
.rem .meia>button{grid-column:2}.rem .col button{border-radius:0;min-height:calc(44px*var(--k))}.rem .col span{font-weight:600;color:var(--txt);text-align:center;font-size:14px}
.rem .claro{background:var(--txt);color:#17191c}.rem .claro:active,.rem .claro.ap{background:var(--txt2)}
.rem .seta button{min-height:calc(54px*var(--k))}.rem .ps svg{fill:currentColor}
.rem .cores4 button{min-height:calc(38px*var(--k))}.rem .cores4 button:active,.rem .cores4 button.ap{filter:brightness(.8)}
.rem .mudoB[aria-pressed=true]{color:var(--verm)}
@media(max-width:300px){.rem{padding:14px 8px 18px}.rem button,.rem .dig .pal,.rem .col span{font-size:12px}.rem .l{gap:8px 6px}}
.rem .sem{visibility:hidden}.rem .r2{border-radius:999px}.rem .peq{font-size:13px}.rem .bola button{aspect-ratio:1;border-radius:50%;width:min(100%,calc(84px*var(--k)));justify-self:center;font-size:13px}
.rem button[aria-pressed=true]:not(.mudoB){box-shadow:inset 0 0 0 2px var(--cor)}
/* botoes de streaming com as cores do controle de verdade */
.rem .mk{min-height:calc(50px*var(--k))}.mk svg{height:34px;max-width:94%}.mk:active{filter:brightness(.85)}
.rem .mkN,.rem .mkP,.rem .mkG{border:4px solid #26292e;border-radius:20px}.rem .mkT{border-radius:20px;background:#2f3136;color:#fff}
.rem .mkN{background:#fff;color:#d8232f}.rem .mkP{background:#3f86d2;color:#14305c}.rem .mkG{background:#e5312f;color:#fff}
.rem .mkL{background:#f4f5f7;color:#d5302c;border-radius:9px}.rem .mkA{color:#17191c}.rem .mkC{background:#f4f5f7;color:#17191c;border:5px solid #26292e;border-radius:12px}
.mg{--b:calc(62px*var(--k));position:relative;max-width:340px;width:100%;margin:0 auto;padding:22px 20px 64px;border-radius:112px 112px 46px 46px/92px 92px 46px 46px;color:#e9eaec;background:linear-gradient(90deg,#0000 0 91%,#ffffff12 97%,#0000),linear-gradient(168deg,#3a3c40 0,#232427 16%,#151618 48%,#0c0d0e 74%);box-shadow:inset 0 0 0 1px #55585d,inset 0 2px 3px #8b8f9580,inset 0 0 0 5px #0a0a0b,0 10px 24px #0008}
.mg button{min-height:0;min-width:0;padding:0;display:grid;place-items:center;color:#e9eaec;font-weight:500;line-height:1}
.mg .b{width:var(--b);height:var(--b);border-radius:50%;justify-self:center;background:radial-gradient(circle at 42% 24%,#62666c 0,#45484d 34%,#303236 74%,#26282b);box-shadow:0 2px 3px #000c,0 0 0 2px #0b0b0c,inset 0 1px 1px #ffffff2e;font-size:24px}
.mg .b.ap,.mg .b:active{transform:none;filter:brightness(.72)}.mg .b.pal{font-size:12px;font-weight:600;letter-spacing:.02em}.mg .mudoB[aria-pressed=true]{color:var(--verm)}
.mgT{display:grid;grid-template-columns:repeat(3,1fr);align-items:center;height:calc(62px*var(--k));margin-bottom:10px;position:relative}.mgT #gPw{grid-column:1/3;justify-self:center;margin-right:8px;width:calc(62px*var(--k));height:calc(62px*var(--k));border-radius:50%;background:none;color:#e0384a}.mgT #gPw svg{width:44px;height:44px;stroke-width:2.1;filter:drop-shadow(0 1px 1px #000)}
.mgT::after{content:"";justify-self:center;width:6px;height:6px;border-radius:50%;background:#000;box-shadow:0 1px 0 #ffffff30}
.br{position:absolute;width:4px;height:4px;border-radius:50%;background:#777b81;box-shadow:0 9px #777b81,0 18px #777b81;pointer-events:none}.br1{left:calc(33.3% + 48px);top:calc(50% - 11px);box-shadow:0 9px #777b81,0 18px #777b81,9px 0 #777b81}
.mgN{display:grid;grid-template-columns:repeat(3,1fr);gap:calc(11px*var(--k)) 0}.mgN small{grid-column:3;justify-self:center;font-size:11px;font-weight:600;color:#a3a7ad;margin:-5px 0 -2px;letter-spacing:.03em}
.mgV{display:grid;grid-template-columns:repeat(3,1fr);height:calc(178px*var(--k));margin-top:10px;position:relative;z-index:1}.mgV .col{width:calc(64px*var(--k));justify-self:center;border-radius:999px;background:linear-gradient(#484b50,#34363a 44%,#1f2023 50%,#3b3e42 56%,#2e3034);box-shadow:0 2px 3px #000c,0 0 0 2px #0b0b0c,inset 0 1px 1px #ffffff2e}.mgV .col button.ap,.mgV .col button:active{background:#0005}.mgV .col svg{width:34px;height:34px;stroke-width:2.2;color:#b6b9be}.mgV .col span{font-size:12px;font-weight:600;color:#d3d5d8;white-space:nowrap}
.mgV .meio2{position:relative}.mgV .meio2 .b{position:absolute;left:50%;margin-left:calc(var(--b)/-2);top:calc(50% - var(--b)*.62)}.mgV .meio2 #gMic{top:auto;bottom:calc(-30px*var(--k))}
.mgA{position:relative;height:calc(338px*var(--k));margin-top:calc(14px*var(--k))}.mgA>.b{position:absolute}.mgA .a1{left:calc(16.6% - var(--b)/2);top:0}.mgA .a2{right:calc(16.6% - var(--b)/2);top:0}.mgA .a3{left:calc(16.6% - var(--b)/2);bottom:0}.mgA .a4{right:calc(16.6% - var(--b)/2);bottom:0}.mgA .a3,.mgA .a4{background:radial-gradient(circle at 42% 24%,#4a4d52 0,#2c2e31 40%,#1c1d1f)}
.mg .anel{position:absolute;left:50%;top:calc(50% - 2px*var(--k));width:calc(236px*var(--k));height:calc(236px*var(--k));transform:translate(-50%,-50%);border-radius:50%;overflow:hidden;background:radial-gradient(circle,#0000 0 35%,#000 37%,#0c0c0d 41%,#0000 60%),conic-gradient(from 100deg,#7d8187 0,#c9ccd0 22deg,#3a3c40 62deg,#55585d 100deg,#161719 150deg,#0b0b0c 215deg,#3f4246 262deg,#101112 285deg,#0b0b0c 330deg,#7d8187);box-shadow:0 0 0 2px #050505,inset 0 2px 2px #ffffff40}
.mg .anel::before{content:"";position:absolute;inset:0;border-radius:50%;background:radial-gradient(circle,#0000 0 49%,#0a0a0b 51%,#141516 66%,#08080a)}
.mg .anel button{position:absolute;background:none;border-radius:0}.mg .anel button svg{color:#8f9399;fill:currentColor;width:20px;height:20px;position:relative}.mg .anel .dc{left:28%;right:28%;height:32%}.mg .anel .dl{top:28%;bottom:28%;width:32%}.mg .anel .dc svg,.mg .anel .dl svg{margin:0}.mg .anel .aci{top:0;padding-bottom:22px}.mg .anel .aba{bottom:0;padding-top:22px}.mg .anel .esq{left:0;padding-right:22px}.mg .anel .dir{right:0;padding-left:22px}
.mg .anel button.ap:not(#gRoda),.mg .anel button:active:not(#gRoda){background:#ffffff1f;transform:none}
.mg .anel #gRoda{left:34.5%;top:34.5%;width:31%;height:31%;border-radius:50%;touch-action:none;font-size:15px;font-weight:700;text-shadow:0 0 5px #000,0 0 5px #000,0 0 3px #000;background:radial-gradient(circle at 50% 42%,#0000 30%,#000000b0 92%),repeating-linear-gradient(#5a5d63 0 2px,#1a1b1d 4px 7px,#5a5d63 8px);box-shadow:0 0 0 3px #08080a}.mg .anel #gRoda:active{filter:brightness(1.35)}
.mgC{display:grid;grid-template-columns:repeat(4,1fr);margin:calc(14px*var(--k)) 2px 18px}.mgC button{justify-self:center;width:54px;height:calc(28px*var(--k));border-radius:999px;box-shadow:0 2px 3px #000c,inset 0 2px 2px #ffffff45,inset 0 -3px 4px #0005}.mgC button:nth-child(2),.mgC button:nth-child(3){transform:translateY(7px)}.mgC button.ap{filter:brightness(.72)}
.mgP{position:relative;display:grid;grid-template-columns:1fr 1fr;border-radius:50%/16px;border-bottom-left-radius:54px;border-bottom-right-radius:54px;border-top-left-radius:12px;border-top-right-radius:12px;overflow:hidden;background:#1d1e21;box-shadow:inset 0 0 0 1px #34363a,0 1px 0 #ffffff1a}.mg .mgP button{background:none;border-radius:0;height:calc(54px*var(--k));font-size:16px;font-weight:700;color:#f3f4f5;box-shadow:inset 0 1px 0 #ffffff12,inset 1px 0 0 #0009}.mg .mgP button.ap,.mg .mgP button:active{background:#ffffff1c;transform:none}.mgP svg{height:30px;max-width:92%}.mgP .ax{display:grid;justify-items:center;gap:2px;font-size:18px;font-weight:500}.mgP .ax svg{width:44px;height:9px;stroke-width:1.8}
.rem #oPw{background:#c93c3a;color:#fff}#rPw{color:var(--verm)}.cores4 svg{width:22px;height:22px;fill:#fff;stroke:none}
.rem .lig{background:#e8732c;color:#17191c}.rem .lig:active{background:#e8732c;filter:brightness(.85)}
.visor{background:#c6cfc3;color:#1c231d;border-radius:14px;padding:10px 14px;display:grid;gap:6px;font-variant-numeric:tabular-nums}
.visor div{display:flex;justify-content:space-between;align-items:center;gap:10px;font-size:14px;font-weight:600;min-height:20px}
.visor .vm{border:solid #1c231d55;border-width:1px 0;padding:4px 0;min-height:64px}.visor b{font-size:50px;line-height:1.05;font-weight:500;letter-spacing:-.02em;white-space:nowrap}
.visor .vm span{text-align:right;font-size:14px;line-height:1.3;white-space:pre-line}.visor p{font-size:14px;line-height:1.3;min-height:37px}
.visor.ed{background:#dfe6b8}.vErro{color:#ff9b94;font-size:14px}.vErro:empty{display:none}
.setup{border:1px solid var(--linha);border-radius:18px;padding:16px 8px 10px;position:relative;margin-top:6px}.setup>b{position:absolute;top:-10px;left:50%;transform:translateX(-50%);background:var(--poco);padding:0 10px;font-size:13px;font-weight:600;color:var(--txt2)}
.anelx{position:relative;height:calc(300px*var(--k));max-width:320px;width:100%;margin:0 auto}
.anelx>.q{position:absolute;width:calc(66px*var(--k));height:calc(66px*var(--k));min-height:0;border-radius:50%;font-size:13px}.q1{left:0;top:0}.q2{right:0;top:0}.q3{left:0;bottom:0}.q4{right:0;bottom:0}
.anelx .disco{position:absolute;inset:calc(35px*var(--k)) 0;height:auto;width:calc(230px*var(--k));aspect-ratio:1;background:var(--tecla);box-shadow:0 0 0 3px var(--linha)}
.disco .dc,.disco .dl{align-content:center;gap:3px;font-size:12px}.disco .miolo{left:29%;top:29%;width:42%;height:42%;border-radius:50%;background:var(--fundo);color:var(--verm)}.disco .miolo svg{width:44px;height:44px}.disco .aci{top:0}.disco .aba{bottom:0}.disco .esq{left:0}.disco .dir{right:0}
.cruz{display:grid;grid-template-columns:repeat(3,1fr);grid-template-rows:repeat(3,1fr);aspect-ratio:1;width:100%;max-width:calc(230px*var(--k));margin:auto}
.cruz button{background:#5a3fc0;color:#fff;border-radius:0;min-height:0;font-size:20px}.cruz button:active,.cruz button.ap{background:#7459dc;transform:none}
.cruz .cu{grid-area:1/2;border-radius:18px 18px 0 0}.cruz .ce{grid-area:2/1;border-radius:18px 0 0 18px}.cruz .co{grid-area:2/2;box-shadow:inset 0 0 0 2px #ffffff55;border-radius:50%}.cruz .cd{grid-area:2/3;border-radius:0 18px 18px 0}.cruz .cb{grid-area:3/2;border-radius:0 0 18px 18px}.cruz::before{content:"";grid-area:2/2;background:#5a3fc0}
nav.tres{grid-template-columns:repeat(3,1fr)}
#base{flex:none}#base button{border-radius:999px;background:var(--poco);box-shadow:inset 0 0 0 1px var(--tecla);min-height:calc(56px*var(--k));display:flex;align-items:center;justify-content:center;gap:10px}
#base button:active,#base button.ap{background:var(--tecla2)}
.disco button{position:absolute;background:none;border-radius:0;display:grid;place-items:center;padding:0;min-height:0}
.disco button:active,.disco button.ap{transform:none;background:var(--tecla2)}
.dc{left:28%;right:28%;height:29%}.dl{top:28%;bottom:28%;width:29%}
#u{top:0}#d{bottom:0}#e{left:0}#dd{right:0}
.disco #ok{left:30%;top:30%;width:40%;height:40%;border-radius:50%;background:var(--cor);color:#17191c;font-weight:700;font-size:20px}
.disco #ok:active{filter:brightness(.85)}
#area{height:100%;border-radius:28px;background:var(--poco);box-shadow:inset 0 0 0 1px var(--tecla);touch-action:none;display:grid;place-items:center;text-align:center;color:var(--txt2);font-size:15px;padding:20px}
.col{min-height:0;height:100%;background:var(--tecla);border-radius:28px;display:flex;flex-direction:column;align-items:center;justify-content:space-between;overflow:hidden}
.col button{width:100%;min-height:0;flex:1;border-radius:0;display:grid;place-items:center;background:none}
.col button:active,.col button.ap{background:var(--tecla2);transform:none}
.col span{font-size:14px;color:var(--txt2);font-variant-numeric:tabular-nums}
.pilha{display:flex;flex-direction:column;gap:10px}.pilha button{flex:1;min-height:0;border-radius:28px}
.at{display:flex;gap:10px;overflow-x:auto;margin:0 -16px;padding:0 16px;scrollbar-width:none}
.at::-webkit-scrollbar{display:none}
.at button{flex:none;font-size:15px;padding:0 18px}
#lCasas button[aria-pressed=true]{background:var(--cor);color:#17191c;font-weight:600}
.oculta{position:relative}.oculta input{padding-right:58px}.oculta button{position:absolute;right:1px;top:1px;bottom:1px;width:54px;min-height:0;padding:0;background:none;display:grid;place-items:center;color:var(--txt2)}.oculta button:active{transform:none}
.sug{display:flex;flex-wrap:wrap;gap:8px}.sug button{min-height:44px;font-size:15px;padding:0 16px}
.num button{font-size:24px;min-height:calc(58px*var(--k))}
.cor button{padding:0;display:grid;place-items:center}
.cor i{width:60%;height:12px;border-radius:6px;display:block}
.txt14 button{font-size:14px;padding:0}
.lista{display:grid;gap:8px}
.linha{display:flex;gap:8px;align-items:stretch}
.linha>button:first-child{flex:1;min-width:0}
.item{text-align:left;padding:8px 16px;display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:54px;width:100%}
.item span{min-width:0;overflow-wrap:anywhere}
.item small{color:var(--txt2);font-size:14px;display:block}
.item[aria-current]{box-shadow:inset 0 0 0 2px var(--cor)}
.ic{width:52px;min-height:54px;padding:0;display:grid;place-items:center;flex:none}
.ic[aria-pressed=true]{color:var(--cor)}.ic[aria-pressed=true] svg{fill:var(--cor)}
h1{font-size:24px;line-height:1.2;margin:0;font-weight:650}
h2{font-size:16px;font-weight:600;margin:14px 0 0}
.topo{display:flex;align-items:center;gap:6px;margin-left:-12px}
.topo button{background:none}.dentro #seta{display:none}
#v-apps .topo{position:sticky;top:-4px;z-index:2;background:var(--fundo);margin-right:-16px;padding:2px 0}#hApp{scroll-margin-top:60px}
input[type=text],input[type=password],select{width:100%;min-height:54px;border-radius:14px;border:1px solid var(--linha);background:var(--poco);padding:0 14px;font-size:17px;user-select:text;-webkit-user-select:text}
.botao{display:grid;place-items:center;min-height:54px;border-radius:14px;background:var(--cor);color:#17191c;font-weight:600;text-decoration:none}
p{margin:0}.dica{color:var(--txt2);font-size:15px}
a{color:#a9caff}
ol{margin:0;padding-left:22px;display:grid;gap:8px;font-size:16px}
.pri{background:var(--cor);color:#17191c;font-weight:600}.certeza{background:#ff6157;color:#17191c;font-weight:600}.pri:active{background:var(--cor);filter:brightness(.85)}
.chave{display:flex;align-items:center;justify-content:space-between;gap:12px;width:100%;text-align:left;padding:8px 16px;min-height:54px}
.chave::after{content:"";width:46px;height:28px;border-radius:14px;flex:none;background:radial-gradient(circle at 14px 50%,var(--txt2) 9.5px,transparent 10px) var(--poco);box-shadow:inset 0 0 0 1px var(--linha)}
.chave[aria-pressed=true]::after{background:radial-gradient(circle at 32px 50%,#17191c 9.5px,transparent 10px) var(--cor);box-shadow:none}
.chips{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
.chips button{font-size:15px;padding:0 4px}
.chips button[aria-pressed=true]{background:var(--cor);color:#17191c;font-weight:600}
#fala{width:112px;height:112px;border-radius:50%;padding:0;display:grid;place-items:center;margin:8px auto 0;background:var(--cor);color:#17191c}#fala svg{width:44px;height:44px}
#fala.ouve{background:var(--verm);animation:pulsa 1.2s ease-in-out infinite}@keyframes pulsa{50%{box-shadow:0 0 0 14px rgba(255,97,87,.22)}}
.ini #sit::before,.ini #seta{display:none}.ini #troca{cursor:default}#v-aparelhos #fTxt{min-height:0}#v-aparelhos #fTxt:empty{display:none}
#fSit{text-align:center;color:var(--txt2)}#fTxt{text-align:center;font-size:20px;min-height:54px;overflow-wrap:anywhere}
#semTV{display:flex;align-items:center;gap:12px;border:1px solid var(--linha);border-radius:14px;padding:4px 5px 4px 14px;margin:0 0 4px;font-size:14px;line-height:18px;flex:none}#semTV[hidden]{display:none}#semTV p{flex:1;min-width:0}#semTV b,#semTV span{display:block}#semTV b{font-size:15px}#semTV span{color:var(--txt2)}#semTV span:empty{display:none}#semTV button{flex:none;height:40px;min-height:0;padding:0 14px;font-size:14px}
#alerta{background:#3d2a1a;color:#ffd9b0;border-radius:14px;padding:12px 14px;font-size:15px;margin:0 0 10px}
#v-luz button svg{display:block;margin:auto}.tinta{padding:0;display:grid;place-items:center}.tinta i{display:block;width:30px;height:30px;border-radius:50%}
.bolas{display:flex;gap:10px}
.bolas button{width:52px;height:52px;min-height:0;border-radius:50%;padding:0;border:4px solid var(--fundo)}
.bolas button[aria-pressed=true]{box-shadow:0 0 0 3px var(--txt)}
.graus{display:flex;align-items:center;justify-content:space-between;padding:6px 0 2px}
.graus button{flex:none;width:76px;height:76px;border-radius:50%;padding:0;display:grid;place-items:center}
.graus button svg{width:32px;height:32px}
.graus div{text-align:center}
#alvo{font-size:84px;line-height:1;font-weight:300;font-variant-numeric:tabular-nums;letter-spacing:-.03em}#alvo.meio-grau{font-size:62px;line-height:84px}
select{color:var(--txt);font-family:inherit;color-scheme:dark}
#fHora{align-items:center}#fHora select{flex:1;min-width:0;padding:0 10px;font-size:20px}#fHora button{flex:1.3;min-height:54px}
#fHora input,#fV input{flex:1;min-width:0}#fHora button,#fV button{flex:none;padding:0 22px}
#hMarcas:empty{display:none}
#arPal h2{margin-bottom:14px}#palTxt{margin-top:12px}
#arPal button svg{display:block;margin:auto}
@media(max-width:270px){button{padding-left:4px;padding-right:4px}main{overflow-wrap:anywhere}}
.barras6{display:grid;grid-template-columns:repeat(6,1fr);grid-template-rows:1fr 1fr;gap:8px;height:100%}.barras6 button{min-height:0;padding:0}.pagina>.cor{height:100%;align-items:stretch}.pagina>.cor button{height:100%}
.fraco #alvo{color:var(--txt2)}
nav{display:grid;grid-template-columns:repeat(4,1fr);border-top:1px solid var(--tecla);padding:4px 8px calc(4px + env(safe-area-inset-bottom))}
nav button{background:none;min-height:54px;font-size:13px;color:var(--txt2);display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;padding:0}
nav button[aria-current=page]{color:var(--txt);font-weight:600}
#aviso{position:fixed;left:16px;right:16px;bottom:calc(80px + env(safe-area-inset-bottom));max-width:428px;margin:0 auto;background:var(--txt);color:#17191c;border-radius:14px;padding:13px 16px;opacity:0;transform:translateY(10px);transition:.18s;pointer-events:none;font-size:15px}
#aviso.v{opacity:1;transform:none}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
/* controles desenhados como os de verdade: cada um tem o corpo e as teclas da foto */
.rv{position:relative;width:100%;max-width:360px;margin:0 auto}
.rv button{background:var(--tk);color:var(--tt);box-shadow:var(--ts)}.rv button:active,.rv button.ap{transform:none;filter:brightness(.78)}
.rv .col{background:var(--tk);box-shadow:var(--ts)}.rv .col button{background:none;box-shadow:none}.rv .col button:active,.rv .col button.ap{background:#0006;filter:none}
.rv .marca{display:grid;justify-items:center;gap:4px;line-height:1}.rv .marca small{font-size:11px;letter-spacing:.06em}
/* LG de teclas */
.rLg{--tk:linear-gradient(#34373c 0,#22252a 22%,#1a1c20 80%,#131518);--tt:#eef1f4;--ts:0 0 0 1px #000,0 2px 3px 1px #000a,inset 0 1px 0 #ffffff2b,inset 0 -2px 2px #0006;
 padding:18px 16px 26px;border-radius:18px 18px 30px 30px;background:linear-gradient(90deg,#ffffff2e 0,#0000 3%,#0000 93%,#ffffff24 97.500%,#0000),repeating-linear-gradient(90deg,#ffffff05 0 1px,#0000 1px 3px,#0000000f 3px 4px),linear-gradient(#333437,#222326 30%,#1a1b1d 70%,#242528);box-shadow:inset 0 1px 1px #ffffff40,inset 0 0 0 1px #0b0b0c,0 10px 24px #0008}
.rLg button{border-radius:9px;font-weight:700}.rLg .col{border-radius:10px!important}.rLg .mini{font-size:12px;letter-spacing:-.03em}
.rLg .ponta{align-items:center}.rLg .ponta .br{position:static;margin:-18px auto 0 12px}
.rem.rLg #oPw{background:radial-gradient(circle at 40% 28%,#f0685c,#d5342d 48%,#a8211d);color:#fff;box-shadow:0 0 0 2px #17181a,0 2px 4px #000a}
.rem.rLg #oTv{width:calc(44px*var(--k));min-height:calc(44px*var(--k));background:radial-gradient(circle at 42% 26%,#5a5d63,#303338 60%,#1d1f22);font-size:14px}
.rLg .fina button{min-height:calc(44px*var(--k))}.rem.rLg .dig button{font-size:29px}.rLg .dig b{display:inline-block;transform:scaleX(1.220);font-weight:600}.rem.rLg .dig .pal{font-size:16px;letter-spacing:-.02em}
.lista1{display:grid;justify-items:center;gap:3px}.lista1::before{content:"";width:22px;height:3px;background:currentColor;border-radius:1px}
.ok1{display:grid;justify-items:center;gap:3px;font-size:18px;line-height:1}.ok1::before{content:"";width:7px;height:7px;border-radius:50%;background:currentColor;border:3px solid #212429;box-shadow:0 0 0 2px currentColor;box-sizing:content-box}
.rLg .col svg{width:32px;height:32px;stroke-width:2.600;color:#b9bdc3}.rem.rLg .col span{font-weight:700;font-size:15px;color:#eef1f4}.rLg .col big{font-size:21px;line-height:1}
.rem.rLg .mkL{background:linear-gradient(#ffffff,#eceef0);color:#d5302c}.rem.rLg .mkA{color:#17191c}.rem.rLg .mkC{background:linear-gradient(#ffffff,#e6e9ec);border:4px solid #1a1c20;color:#111315}
.rem.rLg .seta button,.rem.rLg .meia>button{font-size:15px}.rLg .seta svg{width:34px;height:34px}.rLg .seta{padding:2px 0}.rLg .cores4 button{background:linear-gradient(#ffffff38,#0000 30%,#0000 75%,#0003),var(--c)}.rLg .cores4 svg{fill:#fffc}
.rLg .marca{color:#a4a7ac;margin-top:16px}.rLg .marca svg{width:84px;height:38px}
/* Roku */
.rRk{--tk:linear-gradient(#3b3d42 0,#2c2e33 20%,#24262a);--tt:#f1f2f4;--ts:0 0 0 3px #0c0d0e,0 1px 0 4px #ffffff1c,inset 0 1px 1px #ffffff26;
 gap:16px;padding:24px 22px 24px;border-radius:46px 46px 34px 34px/34px 34px 34px 34px;background:radial-gradient(#ffffff0d .6px,#0000 1px) 0 0/3px 3px,radial-gradient(80% 26% at 50% 42%,#ffffff14,#0000),linear-gradient(#2c2d2f,#1f2022 40%,#18191a);box-shadow:inset 0 2px 2px #ffffff24,inset 0 0 0 1px #000,inset 9px 0 12px -8px #0009,inset -9px 0 12px -8px #0009,0 10px 24px #0008}
.rRk .l{gap:13px 16px}.rRk button{border-radius:13px}
.rem.rRk .ponta{padding:0 8px}.rem.rRk .ponta button{width:calc(78px*var(--k));min-height:calc(44px*var(--k));border-radius:12px}.rRk #rPw{color:#f0443c}
.rRk .lojas{padding:0 2px;gap:14px 26px}.rem.rRk .mk{min-height:calc(46px*var(--k));border:0;border-radius:15px;box-shadow:0 0 0 5px #17181a,0 1px 0 6px #ffffff24,inset 0 1px 1px #ffffff40}.rem.rRk .mkN{background:#fdfdfd;color:#d8232f}.rem.rRk .mkT{background:#2b2d31;color:#fff}.rem.rRk .mkP{background:#3e8ad8;color:#14305c}.rem.rRk .mkG{background:#e4302d;color:#fff}
.rRk .vai{margin-top:4px;gap:14px}.rRk .vai button{min-height:calc(48px*var(--k));border-radius:15px}.rRk .vai svg{width:28px;height:28px;stroke-width:2.300}
.asas{position:relative;height:calc(196px*var(--k));margin:2px -2px;--z:calc(176px*var(--k))}
.rem .asas .col{position:absolute;top:0;bottom:0;width:28%;height:auto}.asas .col:nth-child(1){left:0;border-radius:36px 15px 15px 36px/42px 15px 15px 42px}.asas .col:nth-child(2){right:0;border-radius:15px 36px 36px 15px/15px 42px 42px 15px}
.asas .col button{min-height:0;justify-items:center;padding:13px 0}.asas .col button:first-child{align-items:start}.asas .col button:last-child{align-items:end}
.asas .vao{position:absolute;left:50%;top:50%;width:calc(200px*var(--k));height:calc(110px*var(--k));transform:translate(-50%,-50%);border-radius:44px;background:#1f2022;box-shadow:0 0 0 1px #ffffff1f,0 0 0 4px #0c0d0e;pointer-events:none;clip-path:polygon(-6px -6px,calc(50% - 60px) -6px,calc(50% - 60px) calc(100% + 6px),calc(50% + 60px) calc(100% + 6px),calc(50% + 60px) -6px,calc(100% + 6px) -6px,calc(100% + 6px) calc(100% + 6px),-6px calc(100% + 6px))}
.rRk .cruz{position:absolute;left:50%;top:50%;width:var(--z);height:var(--z);max-width:none;pointer-events:none;grid-template-rows:1fr 1.300fr 1fr;grid-template-columns:1fr 1.300fr 1fr;transform:translate(-50%,-50%);filter:drop-shadow(0 0 1px #0a0615) drop-shadow(0 3px 3px #000a)}
.rRk .cruz::before{background:#4a2fb4}.rRk .cruz button{background:#4a2fb4;box-shadow:none;pointer-events:auto}.rRk .cruz svg{width:26px;height:26px}.rRk .cruz .cu{background:linear-gradient(#5c40cb,#4a2fb4 40%)}.rRk .cruz .cb{background:linear-gradient(#4a2fb4 60%,#40289f)}.rem.rRk .cruz .co{background:radial-gradient(circle at 50% 30%,#5539c4,#472cb0);box-shadow:inset 0 0 0 2px #3a2393,0 0 0 1px #6b51d6;font-size:20px;font-weight:700}.rRk .cruz button:active,.rRk .cruz button.ap{filter:brightness(1.300)}
.tr1{grid-template-columns:1.300fr 1fr 1.300fr}.tr2{grid-template-columns:1fr 1.700fr 1fr}.rRk .tr2 button{min-height:calc(58px*var(--k))}.rRk .tr2{margin-top:-2px}
.rRk .dig{gap:12px 20px;margin-top:4px}.rRk .dig button{min-height:calc(44px*var(--k));font-size:22px;border-radius:14px}
.rRk .marca{color:#b9bcc1;margin-top:10px;gap:3px}.rRk .marca b{font-size:22px;font-weight:700;letter-spacing:-.01em}.rRk .marca i{font-style:normal;font-size:12px}.rRk .marca span{display:flex;align-items:center;gap:6px;font-size:20px;font-weight:600}.rRk .marca svg{width:60px;height:22px}
/* Roku sem volume nem energia: some a peca inteira, nao so o desenho dela */
.asas:has(.col>[hidden]) .col,.asas:has(.col>[hidden]) .vao,.rRk .ponta:has(.vazio),.rRk:has(#rPw.vazio) .marca>*:not(span),.rRk:has(#rPw.vazio) .marca em{display:none}.tr1:has([hidden]){grid-template-columns:1fr 1fr}.rRk .marca em{font-style:normal}
/* ares: corpo claro */
.claroR{--tt:#3d444d;color:#3d444d}.claroR button{font-weight:600}.claroR .vErro{color:#a3221b;font-weight:600}.claroR .marca{color:#5b636d}
.rem.claroR button[aria-pressed=true]:not(.mudoB){box-shadow:var(--ts),inset 0 0 0 3px #17875a;color:#0c6642}
.claroR .visor{border-radius:4px;color:#151b16}.claroR .visor.ed{background:#dfe6b8}
/* ar LG */
.rAl{--tk:linear-gradient(#eef1f3,#dfe4e7 60%,#d3d9dd);--ts:0 0 0 1.500px #8b9097,0 0 0 3px #fff9,inset 0 1px 1px #fff,inset 0 -2px 3px #0000001f;
 gap:14px;padding:22px 20px 24px;border-radius:14px 14px 26px 26px;background:linear-gradient(90deg,#c9ccd6 0,#f0f1f4 4%,#f0f1f4 95%,#cfd2d8),#eef0f3;box-shadow:inset 0 0 0 1px #fff,inset 0 2px 2px #fff,inset 0 -3px 5px #0003,0 10px 24px #0008}
.rAl .lcd{padding:12px;border-radius:12px;background:#e9ebef;box-shadow:inset 0 2px 4px #0003,inset 0 0 0 1px #cfd3d9,0 1px 0 #fff}.rAl .visor{background:linear-gradient(160deg,#aebcb6,#c3d0ca 55%,#b6c3bd);box-shadow:inset 2px 3px 4px #0007}
.rAl .l{gap:14px 18px}.rem.rAl .dd button{min-height:calc(54px*var(--k));border-radius:7px;font-size:13px}.rem.rAl .dd .ladoE{border-radius:28px 7px 7px 28px}.rem.rAl .dd .ladoD{border-radius:7px 28px 28px 7px}
.rem.rAl .lig{background:linear-gradient(#f08a3c,#e66c20);color:#fff}.rAl .lig svg{width:38px;height:38px}.rem.rAl .bola{gap:6px 18px}.rem.rAl .bola button{width:min(100%,calc(80px*var(--k)));font-size:13px}.rAl .bola small{grid-column:1/-1;justify-self:center;font-size:14px;font-weight:700;letter-spacing:.03em}
.rAl .gr svg{width:38px;height:38px;stroke-width:1.800}.rem.rAl .sw button,.rem.rAl .setup button{gap:1px}.rAl .sw svg{width:36px;height:25px;stroke-width:1.500}
.rAl .setup{border:1.500px solid #6b727b;border-radius:3px;padding:20px 9px 12px;margin:4px -8px 0}.rAl .setup>b{background:#f0f1f4;color:#3d444d;font-size:15px;font-weight:700;top:-11px}.rAl .setup .l{gap:14px 12px}
.rAl .marca{margin-top:10px;color:#454c55}.rAl .marca svg{width:100px;height:46px}
/* ar Hisense */
.rHs{--tk:radial-gradient(circle at 40% 28%,#ffffff,#f2f3f5 70%,#e3e5e9);--ts:0 0 0 1.500px #adb1b8,0 1px 2px 1px #0002,inset 0 1px 1px #fff;
 gap:15px;padding:38px 22px 34px;border-radius:84px 84px 76px 76px/70px 70px 76px 76px;background:linear-gradient(90deg,#d6d5dc,#f6f6f9 5%,#f6f6f9 94%,#d9d8de),#f4f4f7;box-shadow:inset 0 0 0 3px #fff,inset 0 0 0 5px #dcdee3,inset 0 -6px 10px #0002,0 10px 24px #0008}
.rHs .lcd{margin:0 14px;padding:11px;border-radius:9px;background:linear-gradient(135deg,#8b93a2,#656d7c 45%,#7b8392)}.rHs .visor{background:linear-gradient(#93a08f,#a5b2a1);box-shadow:inset 0 2px 4px #0006;padding:8px 10px}
.rHs .visor b{font-size:42px}.rHs .visor div,.rHs .visor .vm span,.rHs .visor p{font-size:13px}
.rHs .disco{background:linear-gradient(45deg,#0000 calc(50% - .8px),#adb1b8 calc(50% - .8px) calc(50% + .8px),#0000 calc(50% + .8px)),linear-gradient(-45deg,#0000 calc(50% - .8px),#adb1b8 calc(50% - .8px) calc(50% + .8px),#0000 calc(50% + .8px)),radial-gradient(circle at 45% 35%,#ffffff,#f1f2f4)!important;box-shadow:0 0 0 2px #adb1b8,0 0 0 8px #b3b8c2,0 0 0 9px #e8eaee,0 2px 6px 9px #0003!important}
.rHs .disco button{background:none;box-shadow:none}.rHs .disco button:active,.rHs .disco button.ap{background:#00000014;filter:none}.rem.rHs .disco button[aria-pressed=true]{box-shadow:none;color:#0c7a4e}
.rem.rHs .disco .miolo{background:radial-gradient(circle at 45% 35%,#ffffff,#eff0f3);color:#ea4a31;box-shadow:0 0 0 2px #adb1b8,0 0 0 6px #f5f6f8,0 0 0 7px #c6c9cf}
.rHs .duplo{display:grid;grid-template-columns:1fr 1fr;width:62%;margin:-8px auto 2px;border-radius:999px;overflow:hidden;background:#f7f8f9;box-shadow:0 0 0 1.500px #adb1b8,0 0 0 4px #fff,0 0 0 5px #d6d9de}.rHs .duplo button{border-radius:0;background:none;box-shadow:none;min-height:calc(46px*var(--k))}.rHs .duplo button:active,.rHs .duplo button.ap{background:#00000014;filter:none}
.rem.rHs .duplo button[aria-pressed=true]{box-shadow:none;background:#cfe9dc;color:#0c6642}
.rHs .pil{gap:12px}.rHs .c2.pil{width:80%;margin:0 auto}.rem.rHs .pil button{border-radius:999px;font-size:13px;min-height:calc(44px*var(--k))}
.rHs .marca{margin-top:16px;color:#7d838d}.rHs .marca b{font-size:30px;font-weight:800;letter-spacing:-.03em;transform:scaleX(1.080)}
@media(max-width:300px){.rv{padding-left:10px;padding-right:10px}.rv .l{gap:10px 8px}}
</style>
</head>
<body>
<svg style="display:none" aria-hidden="true">
<symbol id="i-pw" viewBox="0 0 24 24"><path d="M12 3v9M6.5 7a8 8 0 1 0 11 0"/></symbol>
<symbol id="i-u" viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/></symbol>
<symbol id="i-d" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></symbol>
<symbol id="i-e" viewBox="0 0 24 24"><path d="m15 6-6 6 6 6"/></symbol>
<symbol id="i-r" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></symbol>
<symbol id="i-mais" viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></symbol>
<symbol id="i-menos" viewBox="0 0 24 24"><path d="M5 12h14"/></symbol>
<symbol id="i-volta" viewBox="0 0 24 24"><path d="m8 3-5 5 5 5M3 8h11a6 6 0 0 1 0 12h-3"/></symbol>
<symbol id="i-casa" viewBox="0 0 24 24"><path d="m4 11 8-7 8 7M6 10v10h12V10"/></symbol>
<symbol id="i-aj" viewBox="0 0 24 24"><path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/></symbol>
<symbol id="i-mudo" viewBox="0 0 24 24"><path d="M4 9v6h4l5 4V5L8 9zM17 9.5l5 5M22 9.5l-5 5"/></symbol>
<symbol id="i-ent" viewBox="0 0 24 24"><path d="M10 5h10v14H10M3 12h11M10 8l4 4-4 4"/></symbol>
<symbol id="i-ctl" viewBox="0 0 24 24"><rect x="7" y="2" width="10" height="20" rx="4"/><circle cx="12" cy="8" r="2"/><path d="M12 14v3"/></symbol>
<symbol id="i-num" viewBox="0 0 24 24"><path d="M6 6h.01M12 6h.01M18 6h.01M6 12h.01M12 12h.01M18 12h.01M6 18h.01M12 18h.01M18 18h.01" stroke-width="3.4"/></symbol>
<symbol id="i-app" viewBox="0 0 24 24"><rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/></symbol>
<symbol id="i-tec" viewBox="0 0 24 24"><rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"/></symbol>
<symbol id="i-mic" viewBox="0 0 24 24"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></symbol>
<symbol id="i-est" viewBox="0 0 24 24"><path d="m12 4 2.5 5.2 5.7.8-4.1 4 1 5.6-5.1-2.7-5.1 2.7 1-5.6-4.1-4 5.7-.8z"/></symbol>
<symbol id="i-toque" viewBox="0 0 24 24"><path d="M9 12V5.5a1.5 1.5 0 0 1 3 0V11l5 1.2a2 2 0 0 1 1.6 2.3L18 18a4 4 0 0 1-4 3h-1.5a4 4 0 0 1-3.2-1.6L5.5 14.5a1.4 1.4 0 0 1 2.1-1.8L9 14M5.5 8a5 5 0 1 1 10 0"/></symbol>
<symbol id="i-setas" viewBox="0 0 24 24"><path d="m9 6 3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3M12 12h.01"/></symbol>
<symbol id="i-guia" viewBox="0 0 24 24"><path d="M4 6h3M10 6h10M4 12h3M10 12h10M4 18h3M10 18h10"/></symbol>
<symbol id="i-pp" viewBox="0 0 24 24"><path d="M4 5v14l9-7zM16 5h1v14h-1zM20 5h1v14h-1z"/></symbol>
<symbol id="i-play" viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></symbol>
<symbol id="i-pausa" viewBox="0 0 24 24"><path d="M8 5h2v14H8zM14 5h2v14h-2z"/></symbol>
<symbol id="i-rec" viewBox="0 0 24 24"><path d="M12 6v12l-9-6zM21 6v12l-9-6z"/></symbol>
<symbol id="i-ava" viewBox="0 0 24 24"><path d="M3 6v12l9-6zM12 6v12l9-6z"/></symbol>
<symbol id="i-olho" viewBox="0 0 24 24"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></symbol>
<symbol id="i-olhox" viewBox="0 0 24 24"><path d="M2 12s3.5-6.5 10-6.5S22 12 22 12s-3.5 6.5-10 6.5S2 12 2 12zM4 4l16 16"/><circle cx="12" cy="12" r="3"/></symbol>
<symbol id="i-lupa" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5.5 5.5"/></symbol>
<symbol id="i-eng" viewBox="0 0 24 24"><circle cx="12" cy="12" r="6.4"/><circle cx="12" cy="12" r="2.2"/><path stroke-width="3.2" stroke-linecap="butt" d="M12 5.6V2.4M12 18.4v3.2M5.6 12H2.4M18.4 12h3.2M7.5 7.5 5.2 5.2M16.5 16.5l2.3 2.3M16.5 7.5l2.3-2.3M7.5 16.5l-2.3 2.3"/></symbol>
<symbol id="i-su" viewBox="0 0 24 24"><path d="m12 7 7 10H5z"/></symbol>
<symbol id="i-sd" viewBox="0 0 24 24"><path d="m12 17 7-10H5z"/></symbol>
<symbol id="i-se" viewBox="0 0 24 24"><path d="m7 12 10-7v14z"/></symbol>
<symbol id="i-sr" viewBox="0 0 24 24"><path d="m17 12-10-7v14z"/></symbol>
<symbol id="i-quad" viewBox="0 0 24 24"><path d="M7 7h10v10H7z"/></symbol>
<symbol id="i-teclas" viewBox="0 0 24 24"><rect x="5" y="1.5" width="14" height="21" rx="3"/><path d="M9.8 7h.01M14.2 7h.01M9.8 11h.01M14.2 11h.01M9.8 15h.01M14.2 15h.01" stroke-width="2.8"/></symbol>
<symbol id="i-roda" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="2"/><path d="m10.4 6.6 1.6-1.6 1.6 1.6M10.4 17.4l1.6 1.6 1.6-1.6M6.6 10.4 5 12l1.6 1.6M17.4 10.4 19 12l-1.6 1.6"/></symbol>
<symbol id="l-netflix" viewBox="0 0 76 28"><path fill="currentColor" stroke="none" d="M3.2 4L3.8 4L4.5 4L5.1 4L5.8 4L6.4 4L7 4L7.6 6L8.1 8L8.6 10L9.1 12L9.6 14L10.1 15.9L10.1 15.9L10.1 4L10.6 4L11 4L11.5 4L12 4L12.4 4L12.9 4L12.9 23.6L12.4 23.7L11.8 23.7L11.3 23.8L10.8 23.8L10.2 23.9L9.7 24L9.1 21.6L8.5 19.2L7.8 16.8L7.2 14.4L6.6 12L6 9.5L5.9 9.5L5.9 24.4L5.5 24.5L5 24.6L4.5 24.6L4.1 24.7L3.6 24.8L3.2 24.8ZM15.8 4L17.2 4L18.6 4L20 4L21.4 4L22.8 4L24.3 4L24.3 6.7L23.4 6.7L22.5 6.7L21.6 6.7L20.7 6.7L19.8 6.7L18.9 6.7L18.9 11.8L19.6 11.7L20.3 11.7L21 11.7L21.7 11.7L22.4 11.6L23.2 11.6L23.2 14.3L22.4 14.3L21.7 14.4L21 14.4L20.3 14.4L19.6 14.4L18.9 14.5L18.9 20.3L19.8 20.3L20.7 20.2L21.6 20.2L22.5 20.1L23.4 20.1L24.3 20L24.3 22.7L22.8 22.8L21.4 22.9L20 23L18.6 23.1L17.2 23.2L15.8 23.3ZM29.1 6.6L28.5 6.6L28 6.6L27.4 6.6L26.9 6.6L26.4 6.7L25.8 6.7L25.8 4L27.4 4L29 4L30.6 4L32.2 4L33.8 4L35.4 4L35.4 6.6L34.9 6.6L34.3 6.6L33.8 6.6L33.2 6.6L32.7 6.6L32.2 6.6L32.2 22.3L31.6 22.4L31.1 22.4L30.6 22.4L30.1 22.4L29.6 22.4L29.1 22.4ZM37.5 4L38.9 4L40.2 4L41.6 4L43 4L44.3 4L45.7 4L45.7 6.6L44.9 6.6L44 6.6L43.2 6.6L42.3 6.6L41.5 6.6L40.6 6.6L40.6 11.7L41.3 11.7L41.9 11.7L42.6 11.7L43.3 11.7L43.9 11.7L44.6 11.7L44.6 14.4L43.9 14.3L43.3 14.3L42.6 14.3L41.9 14.3L41.3 14.3L40.6 14.3L40.6 22.3L40.1 22.3L39.6 22.3L39 22.3L38.5 22.3L38 22.3L37.5 22.3ZM47.8 4L48.3 4L48.8 4L49.4 4L49.9 4L50.4 4L50.9 4L50.9 19.9L51.8 20L52.6 20L53.5 20.1L54.3 20.1L55.2 20.2L56 20.2L56 22.9L54.6 22.8L53.3 22.7L51.9 22.7L50.5 22.6L49.2 22.5L47.8 22.5ZM58.1 4L58.6 4L59.1 4L59.7 4L60.2 4L60.7 4L61.2 4L61.2 23.4L60.7 23.3L60.2 23.3L59.7 23.2L59.1 23.2L58.6 23.1L58.1 23.1ZM66.9 13.8L66.3 12.1L65.7 10.5L65.1 8.8L64.6 7.2L64 5.6L63.4 4L64 4L64.5 4L65.1 4L65.6 4L66.2 4L66.7 4L67.1 5.1L67.4 6.2L67.8 7.2L68.1 8.3L68.4 9.4L68.8 10.5L68.9 10.5L69.2 9.5L69.6 8.4L69.9 7.3L70.3 6.2L70.6 5.1L71 4L71.5 4L72 4L72.5 4L73 4L73.4 4L73.9 4L73.4 5.7L72.8 7.4L72.2 9.1L71.7 10.7L71.1 12.4L70.5 14L71.1 15.8L71.7 17.6L72.3 19.4L72.9 21.2L73.5 23.1L74.1 25L73.6 24.9L73 24.8L72.5 24.7L71.9 24.6L71.4 24.6L70.8 24.5L70.5 23.2L70.1 22L69.7 20.8L69.3 19.6L68.9 18.4L68.6 17.2L68.5 17.1L68.1 18.3L67.7 19.4L67.4 20.5L67 21.7L66.6 22.8L66.2 23.9L65.7 23.8L65.2 23.8L64.7 23.7L64.2 23.7L63.8 23.6L63.3 23.6Z"/></symbol>
<symbol id="l-prime" viewBox="0 0 123 30"><path fill="currentColor" stroke="none" d="M9 5Q10.9 5 12.1 6.4Q13.3 7.8 13.3 10.6Q13.3 12.4 12.7 13.7Q12.2 14.9 11.2 15.6Q10.2 16.2 8.9 16.2Q8.1 16.2 7.5 16Q6.8 15.8 6.4 15.4Q5.9 15 5.6 14.6L5.5 14.6Q5.6 15 5.6 15.5Q5.6 16 5.6 16.4L5.6 20.8L5.3 20.8L5 20.8L4.7 20.8L4.3 20.8L4 20.8L3.7 20.8L3.7 5.2L3.9 5.2L4.2 5.2L4.5 5.2L4.7 5.2L5 5.2L5.3 5.2L5.5 6.8L5.6 6.8Q5.9 6.3 6.4 5.9Q6.8 5.5 7.5 5.3Q8.1 5 9 5ZM8.5 6.7Q7.5 6.7 6.9 7.1Q6.2 7.5 6 8.3Q5.7 9.1 5.6 10.3L5.6 10.6Q5.6 11.9 5.9 12.8Q6.2 13.7 6.8 14.1Q7.5 14.6 8.5 14.6Q9.5 14.6 10.1 14.1Q10.7 13.6 11 12.7Q11.3 11.8 11.3 10.6Q11.3 8.7 10.6 7.7Q9.9 6.7 8.5 6.7ZM21.8 5Q22.1 5 22.4 5.1Q22.8 5.1 23 5.2L22.8 7Q22.6 6.9 22.3 6.9Q22 6.8 21.7 6.8Q21.1 6.8 20.5 7.1Q19.9 7.3 19.5 7.8Q19.1 8.2 18.8 8.8Q18.6 9.5 18.6 10.3L18.6 16L18.3 16L17.9 16L17.6 16L17.3 16L16.9 16L16.6 16L16.6 5.2L16.9 5.2L17.1 5.2L17.4 5.2L17.7 5.2L17.9 5.2L18.2 5.2L18.4 7.2L18.5 7.2Q18.9 6.6 19.3 6.1Q19.8 5.6 20.4 5.3Q21 5 21.8 5ZM27.6 5.2L27.6 16L27.2 16L26.9 16L26.6 16L26.3 16L25.9 16L25.6 16L25.6 5.2ZM26.6 1.2Q27.1 1.2 27.4 1.4Q27.8 1.7 27.8 2.3Q27.8 2.9 27.4 3.2Q27.1 3.5 26.6 3.5Q26.1 3.5 25.8 3.2Q25.5 2.9 25.5 2.3Q25.5 1.7 25.8 1.4Q26.1 1.2 26.6 1.2ZM43.4 5Q45.2 5 46.1 6Q47.1 6.9 47.1 9L47.1 16L46.7 16L46.4 16L46.1 16L45.8 16L45.4 16L45.1 16L45.1 9.2Q45.1 7.9 44.6 7.3Q44.1 6.7 43 6.7Q41.6 6.7 40.9 7.5Q40.3 8.4 40.3 10.1L40.3 16L39.9 16L39.6 16L39.3 16L39 16L38.6 16L38.3 16L38.3 9.2Q38.3 8.4 38.1 7.8Q37.9 7.2 37.4 6.9Q36.9 6.7 36.2 6.7Q35.2 6.7 34.6 7.1Q34 7.5 33.8 8.4Q33.5 9.2 33.5 10.5L33.5 16L33.2 16L32.8 16L32.5 16L32.2 16L31.9 16L31.5 16L31.5 5.2L31.8 5.2L32 5.2L32.3 5.2L32.6 5.2L32.8 5.2L33.1 5.2L33.4 6.7L33.5 6.7Q33.8 6.2 34.3 5.8Q34.8 5.4 35.4 5.2Q36 5 36.7 5Q37.9 5 38.7 5.5Q39.5 5.9 39.9 6.8L40 6.8Q40.6 5.9 41.5 5.5Q42.4 5 43.4 5ZM55.1 5Q56.5 5 57.6 5.6Q58.6 6.2 59.1 7.3Q59.6 8.4 59.6 9.9L59.6 11L58.4 11L57.2 11L56 11L54.8 11L53.5 11L52.3 11Q52.4 12.8 53.2 13.7Q54.1 14.6 55.6 14.6Q56.7 14.6 57.5 14.4Q58.3 14.2 59.1 13.8L59.1 15.5Q58.3 15.9 57.5 16Q56.7 16.2 55.5 16.2Q54 16.2 52.8 15.6Q51.6 14.9 51 13.7Q50.3 12.5 50.3 10.7Q50.3 8.9 50.9 7.7Q51.5 6.4 52.6 5.7Q53.7 5 55.1 5ZM55.1 6.6Q53.9 6.6 53.2 7.3Q52.5 8.1 52.4 9.6L53.3 9.6L54.1 9.6L55 9.6L55.9 9.6L56.8 9.6L57.7 9.6Q57.7 8.7 57.4 8Q57.1 7.3 56.6 6.9Q56 6.6 55.1 6.6ZM71.1 16L70.4 14.2L69.8 12.4L69.1 10.6L68.4 8.8L67.7 7L67 5.2L67.4 5.2L67.7 5.2L68.1 5.2L68.4 5.2L68.8 5.2L69.1 5.2L69.5 6.3L69.9 7.4L70.3 8.4L70.6 9.5L71 10.6L71.4 11.7Q71.6 12.3 71.8 13Q72.1 13.8 72.1 14.3L72.2 14.3Q72.3 13.8 72.5 13Q72.8 12.3 73 11.7L73.4 10.6L73.8 9.5L74.1 8.4L74.5 7.4L74.9 6.3L75.3 5.2L75.6 5.2L76 5.2L76.3 5.2L76.7 5.2L77 5.2L77.4 5.2L76.7 7L76 8.8L75.3 10.6L74.6 12.4L73.9 14.2L73.3 16ZM81.6 5.2L81.6 16L81.3 16L80.9 16L80.6 16L80.3 16L80 16L79.6 16L79.6 5.2ZM80.6 1.2Q81.1 1.2 81.4 1.4Q81.8 1.7 81.8 2.3Q81.8 2.9 81.4 3.2Q81.1 3.5 80.6 3.5Q80.2 3.5 79.8 3.2Q79.5 2.9 79.5 2.3Q79.5 1.7 79.8 1.4Q80.2 1.2 80.6 1.2ZM89.3 16.2Q87.3 16.2 86.1 14.8Q84.9 13.4 84.9 10.7Q84.9 7.9 86.1 6.5Q87.3 5 89.3 5Q90.1 5 90.8 5.3Q91.4 5.5 91.9 5.9Q92.3 6.2 92.6 6.7L92.7 6.7Q92.7 6.4 92.6 5.9Q92.6 5.3 92.6 4.9L92.6 0.8L92.9 0.8L93.2 0.8L93.6 0.8L93.9 0.8L94.2 0.8L94.5 0.8L94.5 16L94.3 16L94 16L93.8 16L93.5 16L93.3 16L93 16L92.7 14.5L92.6 14.5Q92.3 15 91.8 15.4Q91.4 15.7 90.8 16Q90.1 16.2 89.3 16.2ZM89.7 14.6Q91.3 14.6 92 13.7Q92.6 12.8 92.6 11L92.6 10.6Q92.6 8.7 92 7.7Q91.4 6.7 89.7 6.7Q88.3 6.7 87.6 7.7Q87 8.8 87 10.7Q87 12.6 87.6 13.6Q88.3 14.6 89.7 14.6ZM102.7 5Q104.1 5 105.1 5.6Q106.1 6.2 106.7 7.3Q107.2 8.4 107.2 9.9L107.2 11L106 11L104.8 11L103.6 11L102.3 11L101.1 11L99.9 11Q99.9 12.8 100.8 13.7Q101.6 14.6 103.2 14.6Q104.2 14.6 105 14.4Q105.8 14.2 106.7 13.8L106.7 15.5Q105.9 15.9 105.1 16Q104.2 16.2 103.1 16.2Q101.6 16.2 100.4 15.6Q99.2 14.9 98.5 13.7Q97.9 12.5 97.9 10.7Q97.9 8.9 98.5 7.7Q99.1 6.4 100.2 5.7Q101.2 5 102.7 5ZM102.7 6.6Q101.5 6.6 100.8 7.3Q100.1 8.1 99.9 9.6L100.8 9.6L101.7 9.6L102.6 9.6L103.5 9.6L104.3 9.6L105.2 9.6Q105.2 8.7 104.9 8Q104.7 7.3 104.1 6.9Q103.6 6.6 102.7 6.6ZM119.9 10.6Q119.9 11.9 119.5 13Q119.2 14 118.5 14.7Q117.9 15.4 116.9 15.8Q116 16.2 114.8 16.2Q113.7 16.2 112.8 15.8Q111.9 15.4 111.3 14.7Q110.6 14 110.2 13Q109.9 11.9 109.9 10.6Q109.9 8.8 110.5 7.6Q111.1 6.3 112.2 5.7Q113.3 5 114.9 5Q116.4 5 117.5 5.7Q118.6 6.4 119.2 7.6Q119.9 8.8 119.9 10.6ZM111.9 10.6Q111.9 11.8 112.2 12.7Q112.5 13.6 113.2 14.1Q113.8 14.6 114.9 14.6Q115.9 14.6 116.6 14.1Q117.2 13.6 117.5 12.7Q117.9 11.8 117.9 10.6Q117.9 9.4 117.5 8.5Q117.2 7.6 116.6 7.1Q115.9 6.7 114.9 6.7Q113.3 6.7 112.6 7.7Q111.9 8.7 111.9 10.6Z"/><path d="M37 21.500q23 9 44 1" stroke-width="1.800"/><path d="M74 20.500l8.500.5-3 6.500" stroke-width="1.600"/></symbol>
<symbol id="l-amazon" viewBox="0 0 85 30"><path fill="currentColor" stroke="none" d="M8 5.3Q10.2 5.3 11.4 6.3Q12.5 7.3 12.5 9.4L12.5 17L12.2 17L11.9 17L11.5 17L11.2 17L10.8 17L10.5 17L10.4 16.7L10.3 16.5L10.2 16.2L10.1 16L10 15.7L9.9 15.4L9.8 15.4Q9.4 16.1 8.9 16.4Q8.4 16.8 7.7 17Q7.1 17.2 6.2 17.2Q5.2 17.2 4.5 16.8Q3.7 16.4 3.3 15.6Q2.8 14.8 2.8 13.6Q2.8 11.8 4.1 10.9Q5.3 10 7.7 9.9L8 9.9L8.3 9.9L8.7 9.9L9 9.9L9.3 9.9L9.6 9.9L9.6 9.4Q9.6 8.5 9.2 8Q8.7 7.6 7.9 7.6Q7.1 7.6 6.4 7.9Q5.6 8.1 4.8 8.4L4.7 8.1L4.5 7.7L4.3 7.4L4.2 7L4 6.7L3.9 6.3Q4.7 5.9 5.8 5.6Q6.9 5.3 8 5.3ZM9.6 11.7L9.4 11.7L9.2 11.7L9 11.7L8.8 11.7L8.6 11.7L8.4 11.7Q7 11.8 6.4 12.3Q5.9 12.8 5.9 13.6Q5.9 14.3 6.3 14.6Q6.7 14.9 7.3 14.9Q8.3 14.9 8.9 14.3Q9.6 13.7 9.6 12.6ZM28.6 5.3Q30.4 5.3 31.4 6.3Q32.3 7.3 32.3 9.5L32.3 17L31.9 17L31.4 17L30.9 17L30.4 17L29.9 17L29.4 17L29.4 10.3Q29.4 9.1 29 8.4Q28.6 7.8 27.7 7.8Q26.6 7.8 26.1 8.7Q25.6 9.6 25.6 11.2L25.6 17L25.1 17L24.6 17L24.1 17L23.6 17L23.1 17L22.6 17L22.6 10.3Q22.6 9.5 22.4 8.9Q22.2 8.4 21.9 8.1Q21.5 7.8 21 7.8Q20.1 7.8 19.7 8.3Q19.2 8.7 19 9.5Q18.8 10.4 18.8 11.6L18.8 17L18.3 17L17.8 17L17.3 17L16.8 17L16.3 17L15.8 17L15.8 5.5L16.2 5.5L16.6 5.5L16.9 5.5L17.3 5.5L17.7 5.5L18.1 5.5L18.1 5.8L18.2 6L18.3 6.3L18.3 6.5L18.4 6.8L18.5 7L18.6 7Q19 6.4 19.5 6Q20 5.7 20.6 5.5Q21.2 5.3 21.8 5.3Q23 5.3 23.8 5.7Q24.7 6.1 25.1 7L25.4 7Q25.9 6.1 26.8 5.7Q27.7 5.3 28.6 5.3ZM40.1 5.3Q42.3 5.3 43.4 6.3Q44.6 7.3 44.6 9.4L44.6 17L44.2 17L43.9 17L43.6 17L43.2 17L42.9 17L42.5 17L42.4 16.7L42.3 16.5L42.2 16.2L42.1 16L42 15.7L41.9 15.4L41.9 15.4Q41.4 16.1 40.9 16.4Q40.4 16.8 39.8 17Q39.2 17.2 38.2 17.2Q37.3 17.2 36.5 16.8Q35.8 16.4 35.3 15.6Q34.9 14.8 34.9 13.6Q34.9 11.8 36.1 10.9Q37.3 10 39.7 9.9L40.1 9.9L40.4 9.9L40.7 9.9L41 9.9L41.3 9.9L41.6 9.9L41.6 9.4Q41.6 8.5 41.2 8Q40.7 7.6 39.9 7.6Q39.2 7.6 38.4 7.9Q37.6 8.1 36.9 8.4L36.7 8.1L36.5 7.7L36.4 7.4L36.2 7L36.1 6.7L35.9 6.3Q36.8 5.9 37.8 5.6Q38.9 5.3 40.1 5.3ZM41.6 11.7L41.4 11.7L41.3 11.7L41.1 11.7L40.9 11.7L40.7 11.7L40.5 11.7Q39 11.8 38.5 12.3Q37.9 12.8 37.9 13.6Q37.9 14.3 38.3 14.6Q38.7 14.9 39.4 14.9Q40.3 14.9 41 14.3Q41.6 13.7 41.6 12.6ZM55.4 17L54 17L52.6 17L51.1 17L49.7 17L48.3 17L46.8 17L46.8 15.2L47.7 13.9L48.5 12.7L49.3 11.5L50.2 10.3L51 9.1L51.9 7.9L51.1 7.9L50.3 7.9L49.5 7.9L48.7 7.9L47.9 7.9L47.1 7.9L47.1 5.5L48.5 5.5L49.8 5.5L51.2 5.5L52.5 5.5L53.9 5.5L55.3 5.5L55.3 7.6L54.4 8.7L53.6 9.9L52.8 11.1L52 12.3L51.2 13.4L50.3 14.6L51.2 14.6L52 14.6L52.9 14.6L53.7 14.6L54.6 14.6L55.4 14.6ZM78 5.3Q79.7 5.3 80.8 6.3Q81.8 7.3 81.8 9.5L81.8 17L81.3 17L80.8 17L80.3 17L79.9 17L79.4 17L78.9 17L78.9 10.3Q78.9 9.1 78.4 8.4Q78 7.8 77.1 7.8Q75.7 7.8 75.2 8.8Q74.8 9.8 74.8 11.6L74.8 17L74.3 17L73.8 17L73.3 17L72.8 17L72.3 17L71.8 17L71.8 5.5L72.2 5.5L72.5 5.5L72.9 5.5L73.3 5.5L73.7 5.5L74 5.5L74.1 5.8L74.2 6L74.2 6.3L74.3 6.5L74.4 6.8L74.4 7L74.6 7Q75 6.4 75.5 6Q76 5.7 76.6 5.5Q77.3 5.3 78 5.3Z"/><circle cx="63.0" cy="11.200" r="7" fill="#3f9b3a" stroke="none"/><path d="M61.0 7.800l6 3.400-6 3.400z" fill="#fff" stroke="none"/><path d="M21 21.500q21 9 41 1" stroke-width="2"/><path d="M55 20.500l8.500.5-3 6.500" stroke-width="1.800"/></symbol>
<symbol id="l-disney" viewBox="0 0 152 62"><path fill="currentColor" stroke="currentColor" stroke-width=".55" transform="translate(-4.5 -10.5) scale(2.550)" d="M2.96 7.303c-.44 0-.96-.058-.96-.319c0-1.839 3.238-1.918 4.618-1.918c1.799 0 4.097.558 6.055 1.258c2.979 1.08 9.016 4.678 9.016 8.795c0 3.638-3.918 5.377-7.556 5.377a20 20 0 0 1-2.918-.3c-.06.221-.1.38-.24.84a4 4 0 0 1-.7.079l-.459-.039c-.3-.36-.4-.939-.52-1.559c-1.818-1.059-2.999-1.959-3.538-2.579c-.46-.48-.98-1.12-.98-1.739c0-.319.2-.6.66-.918c.94-.7 2.139-1.08 4.098-1.421l.04-.818c.02-.2.22-2.339.68-2.739c.739.6.819 1.219.879 2.139c.02.4.04.819.1 1.259h.28c1.399 0 5.677.359 5.677 2.378c0 .48-.7 1.379-1.38 1.379a1.73 1.73 0 0 1-.879-.259c.299-.341.739-.64.859-.9c-.4-.48-2.558-1.039-4.137-1.039a4 4 0 0 0-.52.02l.02 4.378c.639.4 1.419.439 1.918.439c2.2 0 6.756-.379 6.756-3.938c0-3.518-4.497-6.236-7.855-7.515a19.5 19.5 0 0 0-7.216-1.36a6.6 6.6 0 0 0-1.639.18c-.339.08-.459.16-.459.24c0 .139.679.22.76.26a.2.2 0 0 1 .1.159a.24.24 0 0 1-.08.16c-.081 0-.26.02-.48.02m6.495 7.016c-1.978.161-4.178.361-4.178 1.06c0 .54.92 1.2 1.48 1.619a6.4 6.4 0 0 0 2.518 1.2Z"/><g stroke="currentColor" fill="none" stroke-linecap="round" stroke-linejoin="round"><path stroke-width="3.6" d="M52 17.8C51 12.5 56.5 7.2 62 8.2C67.5 9.6 65.5 16 60 17C56.8 17.5 55.3 15.800 56.8 14"/><path stroke-width="5.2" d="M56.5 24.5C55.800 30 55.800 35 56 40.5"/><path stroke-width="4.6" d="M76 25.800C69 23.300 62.800 25 63.300 28.600C64 32.300 76 30.800 76.200 36C76.200 41 67 41.800 62.300 39.300"/><path stroke-width="4.8" d="M82.300 41V26.200L93.5 40V24.5"/><path stroke-width="4.6" d="M108.5 25.400L100.300 25.800L100 39.800L109.5 39.5M100.300 32.400L107.5 32.200"/><path stroke-width="4.4" d="M114 25C111.300 33 114 37.300 119 35.800C126.5 33.300 129.5 24.5 125 23.600C120 22.800 119 33 116.800 41"/><path stroke-width="1" fill="currentColor" d="M115.5 39.5L119.3 40.5C117.800 46 117.200 51 116.300 57C114.6 59.800 110.400 59 110.200 56.300C111.5 50 113.5 45 115.5 39.5Z"/><path stroke-width="3.900" d="M141.800 21.5C140.800 29 140.800 36 141.300 43.5M132.5 32.800C138 31.800 144 31.800 149.5 32.200"/></g></symbol>
<symbol id="l-lg" viewBox="0 6.500 24 11"><path fill="currentColor" stroke="none" d="M14.522 14.078h3.27v1.33h-4.847v-6.83h1.577zm6.74-1.274h1.284v1.195c-.236.09-.698.18-1.137.18c-1.42 0-1.893-.721-1.893-2.186c0-1.398.45-2.221 1.869-2.221c.791 0 1.24.248 1.612.722l.982-.903c-.6-.855-1.646-1.114-2.629-1.114c-2.208 0-3.368 1.205-3.368 3.504c0 2.288 1.047 3.528 3.358 3.528c1.06 0 2.096-.27 2.66-.665V11.53h-2.739v1.274zM5.291 6.709a5.29 5.29 0 1 1 0 10.582a5.291 5.291 0 1 1 0-10.582m3.16 8.457a4.45 4.45 0 0 0 1.31-3.161v-.242l-.22.001H6.596v.494h2.662l-.001.015a3.985 3.985 0 0 1-3.965 3.708a3.95 3.95 0 0 1-2.811-1.165a3.95 3.95 0 0 1-1.164-2.811c0-1.061.414-2.059 1.164-2.81a3.95 3.95 0 0 1 2.81-1.164l.252.003v-.495l-.251-.003a4.475 4.475 0 0 0-4.47 4.469c0 1.194.465 2.316 1.309 3.161a4.44 4.44 0 0 0 3.16 1.31a4.44 4.44 0 0 0 3.162-1.31m-2.91-1.297V9.644H5.04v4.72h1.556v-.495zm-1.265-3.552a.676.676 0 1 0-.675.674a.676.676 0 0 0 .675-.674"/></symbol>
<symbol id="l-roku" viewBox="0 8 24 8"><path fill="currentColor" stroke="none" d="m16.34 9.853l-2.254 2.254v-2.26H12.13v5.744h1.957v-2.33l2.353 2.33h2.46l-2.988-2.99l2.477-2.476v3.411c0 1.133.679 2.177 2.393 2.177c.815 0 1.56-.462 1.922-.88l.88.759H24v-5.74h-1.951v3.718c-.22.384-.528.627-1.002.627c-.482 0-.703-.286-.703-1.198V9.853zm-4.591 2.869A3.004 3.004 0 1 1 8.738 9.73a2.997 2.997 0 0 1 3.011 2.99m-3.011-1.57c-.518 0-.956.704-.956 1.572c0 .867.438 1.57.956 1.57c.528 0 .968-.702.968-1.57s-.438-1.572-.968-1.572m-2.206 4.447H4.313L2.55 13.153h-.594v2.44H0V8.26h2.8c1.616 0 2.935 1.1 2.935 2.45c0 .826-.505 1.562-1.273 2.013l2.07 2.875m-2.75-4.888A1.226 1.226 0 0 0 2.56 9.478h-.604v2.453h.605a1.225 1.225 0 0 0 1.22-1.221Z"/></symbol>
<symbol id="i-seta" viewBox="0 0 24 24"><path d="M20 12H5M10.500 6.500 5 12l5.500 5.500"/></symbol>
<symbol id="i-casinha" viewBox="0 0 24 24"><path d="m3.500 11.500 8.500-7.500 8.500 7.500M6 10v9.500h4.500v-5h3v5H18V10"/></symbol>
<symbol id="i-vertlg" viewBox="0 0 34 24"><path d="M8 4h21v16M26 6.500 10 8M26 8 11 13M26.500 9.500 14 17M27 10.500 19 20M28 11.500 24.500 21"/></symbol>
<symbol id="i-ladoslg" viewBox="0 0 34 24"><path d="M9 3v6h16V3M12 9V6.500h10V9M10 13 4 17M13.500 14 10.500 20M17 14v7M20.500 14l3 6M24 13l6 4"/></symbol>
<symbol id="l-globoplay" viewBox="0 0 118 25"><path fill="currentColor" stroke-width=".9" d="M8.6 5.5Q9.6 5.5 10.4 5.8Q11.2 6.1 11.8 6.5Q12.3 7 12.7 7.5Q13 7.9 13 8.2L12.4 8.5L12.4 6.9Q12.4 6.3 12.8 5.9Q13.2 5.5 13.8 5.5Q14.4 5.5 14.8 5.9Q15.2 6.2 15.2 6.9L15.2 17.1Q15.2 19.1 14.3 20.3Q13.5 21.5 12.1 22.1Q10.6 22.6 9 22.6Q8.6 22.6 7.8 22.5Q7.1 22.4 6.4 22.2Q5.8 22 5.4 21.9Q4.7 21.6 4.5 21.2Q4.2 20.7 4.4 20.2Q4.6 19.5 5 19.3Q5.5 19.1 6 19.2Q6.2 19.3 6.8 19.5Q7.3 19.7 7.9 19.9Q8.6 20.1 9 20.1Q10.8 20.1 11.6 19.4Q12.4 18.7 12.4 17.5L12.4 15.5L12.7 15.7Q12.7 16 12.4 16.4Q12.1 16.8 11.5 17.2Q11 17.7 10.3 17.9Q9.5 18.2 8.7 18.2Q7.1 18.2 5.7 17.4Q4.4 16.6 3.7 15.2Q2.9 13.7 2.9 11.9Q2.9 10 3.7 8.5Q4.4 7.1 5.7 6.3Q7 5.5 8.6 5.5ZM9 8Q8 8 7.2 8.5Q6.4 9 6 9.9Q5.6 10.8 5.6 11.9Q5.6 12.9 6 13.8Q6.4 14.7 7.2 15.2Q8 15.7 9 15.7Q10.1 15.7 10.9 15.2Q11.7 14.7 12.1 13.8Q12.5 12.9 12.5 11.9Q12.5 10.8 12.1 9.9Q11.7 9 10.9 8.5Q10.1 8 9 8ZM21.4 16.6Q21.4 17.2 21 17.6Q20.6 18 20 18Q19.4 18 19 17.6Q18.6 17.2 18.6 16.6L18.6 2.4Q18.6 1.8 19 1.4Q19.4 1 20 1Q20.6 1 21 1.4Q21.4 1.8 21.4 2.4ZM36.7 11.9Q36.7 13.7 35.9 15.2Q35 16.6 33.6 17.4Q32.2 18.2 30.5 18.2Q28.7 18.2 27.3 17.4Q25.9 16.6 25 15.2Q24.2 13.7 24.2 11.9Q24.2 10 25 8.5Q25.9 7.1 27.3 6.3Q28.7 5.5 30.5 5.5Q32.2 5.5 33.6 6.3Q35 7.1 35.9 8.5Q36.7 10 36.7 11.9ZM34 11.9Q34 10.7 33.5 9.8Q33 9 32.2 8.5Q31.4 8 30.5 8Q29.5 8 28.7 8.5Q27.9 9 27.4 9.8Q27 10.7 27 11.9Q27 13 27.4 13.9Q27.9 14.7 28.7 15.2Q29.5 15.7 30.5 15.7Q31.4 15.7 32.2 15.2Q33 14.7 33.5 13.9Q34 13 34 11.9ZM45.7 5.5Q47.3 5.5 48.6 6.3Q49.9 7.1 50.6 8.5Q51.4 9.9 51.4 11.8Q51.4 13.7 50.6 15.2Q49.9 16.6 48.6 17.4Q47.4 18.2 45.8 18.2Q44.9 18.2 44.1 17.9Q43.3 17.6 42.7 17.2Q42 16.7 41.7 16.2Q41.4 15.8 41.4 15.4L42.1 15.1L42.1 16.8Q42.1 17.4 41.7 17.8Q41.3 18.2 40.7 18.2Q40.1 18.2 39.7 17.8Q39.3 17.4 39.3 16.8L39.3 2.4Q39.3 1.8 39.7 1.4Q40.1 1 40.7 1Q41.3 1 41.7 1.4Q42.1 1.8 42.1 2.4L42.1 8.2L41.7 8Q41.7 7.7 42 7.3Q42.3 6.9 42.9 6.4Q43.4 6 44.2 5.7Q44.9 5.5 45.7 5.5ZM45.4 8Q44.3 8 43.6 8.5Q42.8 9 42.4 9.9Q42 10.7 42 11.8Q42 12.9 42.4 13.8Q42.8 14.7 43.6 15.2Q44.3 15.7 45.4 15.7Q46.4 15.7 47.1 15.2Q47.9 14.7 48.3 13.8Q48.7 12.9 48.7 11.8Q48.7 10.7 48.3 9.9Q47.9 9 47.1 8.5Q46.4 8 45.4 8ZM65.9 11.9Q65.9 13.7 65.1 15.2Q64.2 16.6 62.8 17.4Q61.4 18.2 59.7 18.2Q57.9 18.2 56.5 17.4Q55.1 16.6 54.2 15.2Q53.4 13.7 53.4 11.9Q53.4 10 54.2 8.5Q55.1 7.1 56.5 6.3Q57.9 5.5 59.7 5.5Q61.4 5.5 62.8 6.3Q64.2 7.1 65.1 8.5Q65.9 10 65.9 11.9ZM63.2 11.9Q63.2 10.7 62.7 9.8Q62.2 9 61.4 8.5Q60.6 8 59.7 8Q58.7 8 57.9 8.5Q57.1 9 56.6 9.8Q56.2 10.7 56.2 11.9Q56.2 13 56.6 13.9Q57.1 14.7 57.9 15.2Q58.7 15.7 59.7 15.7Q60.6 15.7 61.4 15.2Q62.2 14.7 62.7 13.9Q63.2 13 63.2 11.9ZM74.9 5.5Q76.5 5.5 77.8 6.3Q79.1 7.1 79.8 8.5Q80.6 9.9 80.6 11.8Q80.6 13.7 79.8 15.2Q79.1 16.6 77.8 17.4Q76.6 18.2 75 18.2Q74.1 18.2 73.3 17.9Q72.5 17.6 71.9 17.2Q71.2 16.7 70.9 16.2Q70.6 15.8 70.6 15.4L71.3 15.1L71.3 21.2Q71.3 21.8 70.9 22.2Q70.5 22.6 69.9 22.6Q69.3 22.6 68.9 22.2Q68.5 21.8 68.5 21.2L68.5 7.1Q68.5 6.5 68.9 6.1Q69.3 5.7 69.9 5.7Q70.5 5.7 70.9 6.1Q71.3 6.5 71.3 7.1L71.3 8.2L70.9 8Q70.9 7.7 71.2 7.3Q71.5 6.9 72.1 6.4Q72.6 6 73.4 5.7Q74.1 5.5 74.9 5.5ZM74.6 8Q73.5 8 72.8 8.5Q72 9 71.6 9.9Q71.2 10.7 71.2 11.8Q71.2 12.9 71.6 13.8Q72 14.7 72.8 15.2Q73.5 15.7 74.6 15.7Q75.6 15.7 76.3 15.2Q77.1 14.7 77.5 13.8Q77.9 12.9 77.9 11.8Q77.9 10.7 77.5 9.9Q77.1 9 76.3 8.5Q75.6 8 74.6 8ZM86.2 16.6Q86.2 17.2 85.8 17.6Q85.4 18 84.8 18Q84.2 18 83.8 17.6Q83.4 17.2 83.4 16.6L83.4 2.4Q83.4 1.8 83.8 1.4Q84.2 1 84.8 1Q85.4 1 85.8 1.4Q86.2 1.8 86.2 2.4ZM99.7 5.5Q100.3 5.5 100.6 5.9Q101 6.2 101 6.9L101 16.6Q101 17.2 100.6 17.6Q100.3 18 99.7 18Q99.1 18 98.7 17.6Q98.3 17.2 98.3 16.6L98.3 15.5L98.8 15.7Q98.8 16 98.5 16.4Q98.1 16.8 97.6 17.2Q97 17.7 96.3 17.9Q95.5 18.2 94.7 18.2Q93.1 18.2 91.8 17.4Q90.5 16.6 89.8 15.2Q89 13.7 89 11.9Q89 10 89.8 8.5Q90.5 7.1 91.8 6.3Q93 5.5 94.6 5.5Q95.6 5.5 96.4 5.8Q97.2 6.1 97.8 6.5Q98.4 7 98.8 7.5Q99.1 7.9 99.1 8.2L98.3 8.5L98.3 6.9Q98.3 6.3 98.7 5.9Q99.1 5.5 99.7 5.5ZM95 15.7Q96 15.7 96.8 15.2Q97.5 14.7 98 13.8Q98.4 12.9 98.4 11.9Q98.4 10.8 98 9.9Q97.5 9 96.8 8.5Q96 8 95 8Q94 8 93.3 8.5Q92.5 9 92.1 9.9Q91.7 10.8 91.7 11.9Q91.7 12.9 92.1 13.8Q92.5 14.7 93.3 15.2Q94 15.7 95 15.7ZM113.4 5.7Q114 5.7 114.3 6.1Q114.7 6.5 114.7 7.1L114.7 16.9Q114.7 19 113.9 20.2Q113.1 21.5 111.8 22Q110.5 22.6 108.8 22.6Q108.1 22.6 107.3 22.5Q106.4 22.4 105.9 22.1Q105.2 21.8 104.9 21.4Q104.7 20.9 104.8 20.4Q105.1 19.8 105.5 19.5Q106 19.3 106.5 19.5Q106.8 19.6 107.4 19.8Q108 20.1 108.8 20.1Q109.9 20.1 110.6 19.8Q111.3 19.5 111.6 18.8Q112 18.1 112 17L112 15.4L112.5 16Q112.1 16.7 111.5 17.2Q110.9 17.7 110.1 18Q109.3 18.2 108.3 18.2Q107.1 18.2 106.1 17.7Q105.2 17.1 104.7 16.1Q104.2 15.1 104.2 13.8L104.2 7.1Q104.2 6.5 104.6 6.1Q105 5.7 105.6 5.7Q106.2 5.7 106.6 6.1Q107 6.5 107 7.1L107 13Q107 14.5 107.6 15.1Q108.3 15.7 109.5 15.7Q110.3 15.7 110.8 15.4Q111.4 15.1 111.7 14.5Q112 13.9 112 13L112 7.1Q112 6.5 112.4 6.1Q112.8 5.7 113.4 5.7Z"/></symbol>
<symbol id="l-appletv" viewBox="0 0 66 26"><path fill="currentColor" stroke="none" transform="translate(1 1.500) scale(.92)" d="M12.152 6.896c-.948 0-2.415-1.078-3.96-1.04-2.04.027-3.91 1.183-4.961 3.014-2.117 3.675-.546 9.103 1.519 12.09 1.013 1.454 2.208 3.09 3.792 3.039 1.52-.065 2.09-.987 3.935-.987 1.831 0 2.35.987 3.96.948 1.637-.026 2.676-1.48 3.676-2.948 1.156-1.688 1.636-3.325 1.662-3.415-.039-.013-3.182-1.221-3.22-4.857-.026-3.04 2.48-4.494 2.597-4.559-1.429-2.09-3.623-2.324-4.39-2.376-2-.156-3.675 1.09-4.61 1.09zM15.53 3.83c.843-1.012 1.4-2.427 1.245-3.83-1.207.052-2.662.805-3.532 1.818-.78.896-1.454 2.338-1.273 3.714 1.338.104 2.715-.688 3.559-1.701"/><path fill="currentColor" stroke="none" d="M32 7.9L32 10.3L30.7 10.3L29.4 10.3L28.1 10.3L26.8 10.3L25.5 10.3L24.2 10.3L24.2 7.9ZM26.2 4.6L26.7 4.6L27.2 4.6L27.8 4.6L28.3 4.6L28.8 4.6L29.4 4.6L29.4 17.7Q29.4 18.4 29.7 18.7Q30 19.1 30.7 19.1Q30.9 19.1 31.3 19Q31.7 19 31.9 18.9L32 19.3L32 19.8L32.1 20.2L32.2 20.6L32.3 21L32.4 21.4Q31.8 21.5 31.3 21.6Q30.8 21.7 30.2 21.7Q28.3 21.7 27.2 20.7Q26.2 19.7 26.2 17.9ZM38 21.5L37.1 19.2L36.3 17L35.4 14.7L34.6 12.4L33.7 10.1L32.9 7.9L33.5 7.9L34 7.9L34.6 7.9L35.2 7.9L35.7 7.9L36.3 7.9L36.7 9.1L37.1 10.3L37.5 11.6L38 12.8L38.4 14L38.8 15.3Q39.2 16.6 39.5 17.9Q39.9 19.2 40.2 20.6L40.1 20.6L39.9 20.6L39.8 20.6L39.7 20.6L39.5 20.6L39.4 20.6Q39.7 19.2 40 17.9Q40.4 16.6 40.8 15.3L41.2 14L41.6 12.8L42 11.6L42.4 10.3L42.9 9.1L43.3 7.9L43.8 7.9L44.4 7.9L45 7.9L45.5 7.9L46.1 7.9L46.6 7.9L45.8 10.1L44.9 12.4L44.1 14.7L43.2 17L42.4 19.2L41.5 21.5ZM53.7 20.4L53.7 8.1L54.2 8.1L54.6 8.1L55.1 8.1L55.6 8.1L56 8.1L56.5 8.1L56.5 20.4ZM49 15.6L49 13L51 13L53.1 13L55.1 13L57.2 13L59.2 13L61.2 13L61.2 15.6Z"/></symbol>
<symbol id="l-casa" viewBox="0 0 28 26"><path fill="currentColor" stroke="none" d="M14 1 27 12.500h-3.500V25h-19V12.500H1zM8.500 18.500V23h3v-4.500zm4.200 0V23h3v-4.500zm4.200 0V23h3v-4.500z" fill-rule="evenodd"/></symbol>
<symbol id="i-vert" viewBox="0 0 24 24"><path d="M5 4v16M2.5 6.5 5 4l2.5 2.5M2.5 17.5 5 20l2.5-2.5M10 12h11M10 8c4 0 7-1 10-3M10 16c4 0 7 1 10 3"/></symbol>
<symbol id="i-lat" viewBox="0 0 24 24"><path d="M4 19h16M6.5 16.5 4 19l2.5 2.5M17.5 16.5 20 19l-2.5 2.5M12 3v11M8 3c0 4-1 7-3 10M16 3c0 4 1 7 3 10"/></symbol>
<symbol id="i-helice" viewBox="0 0 24 24"><circle cx="12" cy="12" r="1.6"/><path d="M12 10.4c-3-2-3-7 .5-7.4 3 0 3 4.500-.5 7.400M13.600 12c2-3 7-3 7.400.5 0 3-4.500 3-7.400-.5M12 13.600c3 2 3 7-.5 7.400-3 0-3-4.500.5-7.400M10.400 12c-2 3-7 3-7.400-.5 0-3 4.500-3 7.400.5"/></symbol>
<symbol id="i-jato" viewBox="0 0 24 24"><path d="M12 12c0-3 3-4 5-3s3 5 0 8-9 3-12-1-2-10 3-12 9-1 11 1M12 12c0 2-2 3-3 2s-1-4 1-5"/></symbol>
<symbol id="i-relogio" viewBox="0 0 24 24"><circle cx="12" cy="13" r="7.500"/><path d="M12 9v4l2.500 2M4 5l2.500-2M20 5l-2.500-2"/></symbol>
<symbol id="i-vmais" viewBox="0 0 24 24"><path d="M3 9v6h4l5 4V5L7 9zM15.500 9a4 4 0 0 1 0 6M18 6.500a8 8 0 0 1 0 11"/></symbol>
<symbol id="i-vmenos" viewBox="0 0 24 24"><path d="M5 9v6h4l5 4V5L9 9zM17.500 9a4 4 0 0 1 0 6"/></symbol>
<symbol id="i-replay" viewBox="0 0 24 24"><path d="M5 12a7.500 7.500 0 1 0 2.500-5.500M4 4v5h5"/></symbol>
<symbol id="i-ast" viewBox="0 0 24 24"><path d="M12 4v16M5 8l14 8M19 8 5 16"/></symbol>
<symbol id="i-lapis" viewBox="0 0 24 24"><path d="M5 19l1-4L16 5l3 3L9 18z"/></symbol>
</svg>

<header>
<button id="troca"><b><svg id="seta" aria-hidden="true"><use href="#i-e"/></svg><span id="nome">Controle de Casa</span></b><span id="sit" role="status">Abrindo</span></button>
<button id="modelo" class="red" hidden><svg><use href="#i-teclas"/></svg></button>
<button id="mic" class="red" aria-label="Falar um comando"><svg><use href="#i-mic"/></svg></button>
<button id="engrenagem" class="red" aria-label="Ajustes do controle"><svg><use href="#i-aj"/></svg></button>
<button id="energia" class="red" aria-label="Ligar ou desligar"><svg><use href="#i-pw"/></svg></button>
</header>

<main>
<div id="semTV" role="status" hidden><p><b id="semT"></b><span id="semP"></span></p><button id="semTenta">Tentar</button></div>
<p id="alerta" role="alert" hidden></p>
<section id="v-espera" class="meio" hidden>
<h1 id="cT"></h1><p id="cP" class="dica"></p>
<button id="cTentar" class="pri">Tentar de novo</button>
<button data-ir="aparelhos">Escolher outro aparelho</button>
</section>

<section id="v-controle" class="meio" hidden>
<div id="paineis" role="group" aria-label="Painéis. Passe para o lado."></div>
<div id="pontos" aria-hidden="true"></div>
<div id="dir">
<div class="disco" id="disco">
<button id="u" class="dc" data-b="UP" data-rep aria-label="Para cima"><svg><use href="#i-u"/></svg></button>
<button id="e" class="dl" data-b="LEFT" data-rep aria-label="Para a esquerda"><svg><use href="#i-e"/></svg></button>
<button id="dd" class="dl" data-b="RIGHT" data-rep aria-label="Para a direita"><svg><use href="#i-r"/></svg></button>
<button id="d" class="dc" data-b="DOWN" data-rep aria-label="Para baixo"><svg><use href="#i-d"/></svg></button>
<button id="ok" data-b="ENTER">OK</button>
</div>
<div id="area" hidden>Arraste para mover<br>a setinha da TV.<br>Toque para clicar.<br>Dois dedos rolam.</div>
<button class="canto k1" id="bEntradas" data-aba="apps"><svg><use href="#i-ent"/></svg><span>Entradas</span></button>
<button class="canto k2" data-b="MENU"><svg><use href="#i-aj"/></svg><span>Menu</span></button>
<button class="canto k3" id="mToque" aria-pressed="false"><svg><use href="#i-toque"/></svg><span>Toque</span></button>
<button class="canto k4" id="mudo" data-b="MUTE" aria-pressed="false"><svg><use href="#i-mudo"/></svg><span>Mudo</span></button>
</div>
<div class="l c2" id="base">
<button data-b="BACK"><svg><use href="#i-volta"/></svg>Voltar</button>
<button data-b="HOME"><svg><use href="#i-casa"/></svg>Início</button>
</div>
</section>
<div id="pecas" hidden>
<div data-bloco="midia" class="pagina pm">
<div class="col cv"><button data-b="VOLUMEUP" data-rep aria-label="Aumentar volume"><svg><use href="#i-mais"/></svg></button><span class="vol">Volume</span><button data-b="VOLUMEDOWN" data-rep aria-label="Diminuir volume"><svg><use href="#i-menos"/></svg></button></div>
<div class="midia">
<div class="barra"><button data-b="PLAY" id="bPlay" aria-label="Tocar"><svg class="ch"><use href="#i-play"/></svg></button><button data-b="PAUSE" id="bPausa" aria-label="Pausar"><svg class="ch"><use href="#i-pausa"/></svg></button></div>
<div class="barra"><button data-b="REWIND" aria-label="Retroceder"><svg class="ch"><use href="#i-rec"/></svg></button><button data-b="FASTFORWARD" aria-label="Avançar"><svg class="ch"><use href="#i-ava"/></svg></button></div>
</div>
</div>
<div data-bloco="volume" class="pagina l c3">
<div class="col cv"><button data-b="VOLUMEUP" data-rep aria-label="Aumentar volume"><svg><use href="#i-mais"/></svg></button><span class="vol">Volume</span><button data-b="VOLUMEDOWN" data-rep aria-label="Diminuir volume"><svg><use href="#i-menos"/></svg></button></div>
<div class="pilha"><button class="r" id="bNum" data-aba="numeros"><svg><use href="#i-num"/></svg>Números</button><button class="r" data-b="GUIDE"><svg><use href="#i-guia"/></svg>Guia</button></div>
<div class="col"><button data-b="CHANNELUP" data-rep aria-label="Próximo canal"><svg><use href="#i-u"/></svg></button><span>Canal</span><button data-b="CHANNELDOWN" data-rep aria-label="Canal anterior"><svg><use href="#i-d"/></svg></button></div>
</div>
<div data-bloco="atalhos" id="atalhos"></div>
</div>

<section id="v-roku" class="igual" hidden><div class="rem rv rRk"><div class="ponta"><button id="rPw" aria-label="Ligar ou desligar"><svg><use href="#i-pw"/></svg></button><button id="rTv" aria-label="TV ao vivo">TV</button></div>
<div class="l c2 lojas"><button data-o="netflix" class="mk mkN" aria-label="Netflix"><svg style="width:80px"><use href="#l-netflix"/></svg></button><button data-o="apple tv" class="mk mkT" aria-label="Apple TV"><svg style="width:66px"><use href="#l-appletv"/></svg></button><button data-o="prime video" class="mk mkP" aria-label="Prime Video"><svg style="width:96px"><use href="#l-prime"/></svg></button><button data-o="globoplay" class="mk mkG" aria-label="Globoplay"><svg style="width:94px"><use href="#l-globoplay"/></svg></button></div>
<div class="l c2 vai"><button data-b="BACK" aria-label="Voltar"><svg><use href="#i-seta"/></svg></button><button data-b="HOME" aria-label="Início"><svg><use href="#i-casinha"/></svg></button></div>
<div class="asas"><div class="col"><button data-b="VOLUMEUP" data-rep aria-label="Aumentar volume"><svg><use href="#i-vmais"/></svg></button><button data-b="VOLUMEDOWN" data-rep aria-label="Diminuir volume"><svg><use href="#i-vmenos"/></svg></button></div><div class="col"><button data-b="CHANNELUP" data-rep aria-label="Próximo canal"><svg><use href="#i-mais"/></svg></button><button data-b="CHANNELDOWN" data-rep aria-label="Canal anterior"><svg><use href="#i-menos"/></svg></button></div><i class="vao"></i><div class="cruz"><button data-b="UP" data-rep class="cu" aria-label="Para cima"><svg><use href="#i-u"/></svg></button><button data-b="LEFT" data-rep class="ce" aria-label="Para a esquerda"><svg><use href="#i-e"/></svg></button><button data-b="ENTER" class="co" aria-label="OK">OK</button><button data-b="RIGHT" data-rep class="cd" aria-label="Para a direita"><svg><use href="#i-r"/></svg></button><button data-b="DOWN" data-rep class="cb" aria-label="Para baixo"><svg><use href="#i-d"/></svg></button></div></div>
<div class="l tr1"><button data-b="REPLAY" aria-label="Repetir os últimos segundos"><svg><use href="#i-replay"/></svg></button><button data-b="MUTE" aria-label="Sem som"><svg><use href="#i-mudo"/></svg></button><button data-b="INFO" aria-label="Opções"><svg><use href="#i-ast"/></svg></button></div>
<div class="l tr2 ps"><button data-b="REWIND" aria-label="Retroceder"><svg><use href="#i-rec"/></svg></button><button data-b="PLAY" aria-label="Tocar ou pausar"><svg><use href="#i-pp"/></svg></button><button data-b="FASTFORWARD" aria-label="Avançar"><svg><use href="#i-ava"/></svg></button></div>
<div class="l c3 dig" id="rDig"><button data-n="1">1</button><button data-n="2">2</button><button data-n="3">3</button><button data-n="4">4</button><button data-n="5">5</button><button data-n="6">6</button><button data-n="7">7</button><button data-n="8">8</button><button data-n="9">9</button><i></i><button data-n="0">0</button><button data-n="." aria-label="Ponto">•</button></div>
<div class="marca" aria-hidden="true"><b>Philco</b><i>•</i><span><svg><use href="#l-roku"/></svg><em>TV</em></span></div></div></section>
<section id="v-arlg" class="igual" hidden><div class="rem rv claroR rAl"><div class="lcd"><div class="visor" aria-live="polite"><div><span data-v="modo"></span><span data-v="vento"></span></div><div class="vm"><b data-v="alvo"></b><span data-v="lado"></span></div><p data-v="base"></p></div></div><p class="vErro" data-v="erro" role="alert"></p>
<div class="l c3 dd"><button data-r="sono" class="ladoE" aria-label="Desligar sozinho em horas">COMFORT<br>SLEEP</button><button data-r="pw" class="lig" aria-label="Ligar ou desligar"><svg><use href="#i-pw"/></svg></button><button data-r="luz" class="ladoD" aria-label="Luz do visor do ar">LIGHT<br>OFF</button></div>
<div class="l c3 bola"><button data-r="modo" aria-label="Trocar o modo">MODE</button><button data-r="mais" class="gr" aria-label="Aumentar temperatura"><svg><use href="#i-u"/></svg></button><button data-r="vento" aria-label="Trocar o vento">FAN<br>SPEED</button><small aria-hidden="true">TEMP</small><button data-r="economia" aria-label="Economia de energia">ENERGY<br>SAVING</button><button data-r="menos" class="gr" aria-label="Diminuir temperatura"><svg><use href="#i-d"/></svg></button><button data-r="jato" aria-label="Vento turbo">JET<br>MODE</button></div>
<div class="l c3 dd sw"><button data-r="vertical" class="ladoE" aria-label="Oscilar para cima e para baixo"><svg><use href="#i-vertlg"/></svg>SWING</button><button data-r="lados" aria-label="Oscilar para os lados"><svg><use href="#i-ladoslg"/></svg>SWING</button><button data-r="ambiente" class="ladoD" aria-label="Temperatura do ambiente">ROOM<br>TEMP</button></div>
<div class="setup"><b>SET UP</b><div class="l c3 dd"><i></i><button data-r="hmais" class="gr" aria-label="Mais tempo"><svg><use href="#i-u"/></svg></button><button data-r="set" class="ladoD" aria-label="Confirmar o horário">SET</button><button data-r="timer" class="ladoE" aria-label="Marcar horário"><svg><use href="#i-relogio"/></svg>TIMER</button><button data-r="hmenos" class="gr" aria-label="Menos tempo"><svg><use href="#i-d"/></svg></button><button data-r="cancela" class="ladoD" aria-label="Cancelar horário"><svg><use href="#i-relogio"/></svg>CANCEL</button></div></div>
<div class="marca" aria-hidden="true"><svg><use href="#l-lg"/></svg></div></div></section>
<section id="v-arhs" class="igual" hidden><div class="rem rv claroR rHs"><div class="lcd"><div class="visor" aria-live="polite"><div><span data-v="modo"></span><span data-v="vento"></span></div><div class="vm"><b data-v="alvo"></b><span data-v="lado"></span></div><p data-v="base"></p></div></div><p class="vErro" data-v="erro" role="alert"></p>
<div class="anelx"><button data-r="smart" class="q q1" aria-label="Modo automático">SMART</button><button data-r="modo" class="q q2" aria-label="Trocar o modo">MODE</button><div class="disco"><button data-r="mais" class="dc aci" aria-label="Aumentar"><svg><use href="#i-su"/></svg>TEMP.</button><button data-r="menos" class="dc aba" aria-label="Diminuir">TEMP.<svg><use href="#i-sd"/></svg></button><button data-r="rapido" class="dl esq" aria-label="Resfriamento rápido"><svg><use href="#i-jato"/></svg>SUPER</button><button data-r="vento" class="dl dir" aria-label="Trocar o vento"><svg><use href="#i-helice"/></svg><span>FAN<br>SPEED</span></button><button data-r="pw" class="miolo" aria-label="Ligar ou desligar"><svg><use href="#i-pw"/></svg></button></div><button data-r="dormir" class="q q4" aria-label="Dormir">SLEEP</button></div>
<div class="duplo"><button data-r="vertical" aria-label="Oscilar para cima e para baixo"><svg><use href="#i-vert"/></svg></button><button data-r="lados" aria-label="Oscilar para os lados"><svg><use href="#i-lat"/></svg></button></div>
<div class="l c2 pil"><button data-r="ton" aria-label="Horário para ligar">TIMER ON</button><button data-r="toff" aria-label="Horário para desligar">TIMER OFF</button></div>
<div class="l c3 pil"><button data-r="silencio" aria-label="Silencioso">QUIET</button><button data-r="luz" aria-label="Luz do visor do ar">DIMMER</button><button data-r="economia" aria-label="Economia de energia">ECONOMY</button></div>
<div class="marca" aria-hidden="true"><b>Hisense</b></div></div></section>
<section id="v-magic" class="igual" hidden><div class="mg">
<div class="mgT"><button id="gPw" aria-label="Ligar ou desligar"><svg><use href="#i-pw"/></svg></button><i class="br br1"></i></div>
<div class="mgN"><button class="b" data-b="1">1</button><button class="b" data-b="2">2</button><button class="b" data-b="3">3</button><button class="b" data-b="4">4</button><button class="b" data-b="5">5</button><button class="b" data-b="6">6</button><button class="b" data-b="7">7</button><button class="b" data-b="8">8</button><button class="b" data-b="9">9</button><button class="b pal" data-b="GUIDE" data-seg="LIST" aria-label="Guia. Segure para ver a lista de canais">GUIDE</button><button class="b" data-b="0">0</button><button class="b" data-b="SCREEN_REMOTE" data-seg="SAP" aria-label="Mais opções na tela da TV. Segure para o idioma do áudio">•••</button><small aria-hidden="true">AD/SAP</small></div>
<div class="mgV"><div class="col"><button data-b="VOLUMEUP" data-rep aria-label="Aumentar volume"><svg><use href="#i-mais"/></svg></button><span class="vol">Volume</span><button data-b="VOLUMEDOWN" data-rep aria-label="Diminuir volume"><svg><use href="#i-menos"/></svg></button></div>
<div class="meio2"><button class="b mudoB" data-b="MUTE" aria-pressed="false" aria-label="Sem som"><svg><use href="#i-mudo"/></svg></button><button class="b" id="gMic" aria-label="Falar um pedido"><svg><use href="#i-mic"/></svg></button></div>
<div class="col"><button data-b="CHANNELUP" data-rep aria-label="Próximo canal"><svg><use href="#i-u"/></svg></button><span>Canal</span><button data-b="CHANNELDOWN" data-rep aria-label="Canal anterior"><svg><use href="#i-d"/></svg></button></div></div>
<div class="mgA"><button class="b a1" data-b="HOME" aria-label="Início"><svg><use href="#i-casa"/></svg></button><button class="b a2" data-b="BACK" aria-label="Voltar"><svg><use href="#i-volta"/></svg></button><div class="anel"><button data-b="UP" data-rep class="dc aci" aria-label="Para cima"><svg><use href="#i-su"/></svg></button><button data-b="DOWN" data-rep class="dc aba" aria-label="Para baixo"><svg><use href="#i-sd"/></svg></button><button data-b="LEFT" data-rep class="dl esq" aria-label="Para a esquerda"><svg><use href="#i-se"/></svg></button><button data-b="RIGHT" data-rep class="dl dir" aria-label="Para a direita"><svg><use href="#i-sr"/></svg></button><button id="gRoda" aria-label="OK. Deslize para rolar a tela da TV">OK</button></div><button class="b a3" data-b="INPUT_HUB" aria-label="Entradas"><svg><use href="#i-ent"/></svg></button><button class="b a4" data-b="MENU" aria-label="Configurações"><svg><use href="#i-eng"/></svg></button></div>
<div class="mgC"><button data-b="RED" style="background:#d8434f" aria-label="Botão vermelho"></button><button data-b="GREEN" style="background:#35a862" aria-label="Botão verde"></button><button data-b="YELLOW" style="background:#e9c02b" aria-label="Botão amarelo"></button><button data-b="BLUE" style="background:#4a67ad" aria-label="Botão azul"></button></div>
<div class="mgP"><button data-o="netflix" aria-label="Netflix" style="color:#e5202b"><svg style="width:84px"><use href="#l-netflix"/></svg></button><button data-o="prime video" aria-label="Prime Video"><svg style="width:104px"><use href="#l-prime"/></svg></button><button data-o="disney" aria-label="Disney+"><svg style="width:92px;height:38px"><use href="#l-disney"/></svg></button><button data-o="globoplay" aria-label="Globoplay"><svg style="width:100px"><use href="#l-globoplay"/></svg></button><button data-o="lg channels">LG Channels</button><button data-b="ALEXA" aria-label="Alexa"><span class="ax">alexa<svg viewBox="0 0 44 9"><path d="M3 2q19 9 37 1M35.500 1.500l5.500 1-2.500 4.500"/></svg></span></button></div>
</div></section>
<section id="v-original" class="igual" hidden>
<div class="rem rv rLg">
<div class="ponta"><button id="oPw" aria-label="Ligar ou desligar"><svg><use href="#i-pw"/></svg></button><i class="br"></i><button id="oTv" aria-label="TV ao vivo">TV</button></div>
<div class="l c4 fina"><button data-b="CC" class="mini" aria-label="Legendas">CC/SUB</button><button data-b="MENU" aria-label="Configurações"><svg><use href="#i-eng"/></svg></button><button data-b="SEARCH" aria-label="Pesquisar"><svg><use href="#i-lupa"/></svg></button><button data-b="INPUT_HUB" aria-label="Entradas"><svg><use href="#i-ent"/></svg></button></div>
<div class="l c3 dig"><button data-b="1"><b>1</b></button><button data-b="2"><b>2</b></button><button data-b="3"><b>3</b></button><button data-b="4"><b>4</b></button><button data-b="5"><b>5</b></button><button data-b="6"><b>6</b></button><button data-b="7"><b>7</b></button><button data-b="8"><b>8</b></button><button data-b="9"><b>9</b></button><button data-b="LIST" class="pal" aria-label="Lista de canais"><span class="lista1">LIST</span></button><button data-b="0"><b>0</b></button><button data-b="FLASHBACK" class="pal" aria-label="Canal anterior visto">Q.VIEW</button></div>
<div class="l c3 meia">
<div class="col"><button data-b="VOLUMEUP" data-rep aria-label="Aumentar volume"><svg><use href="#i-mais"/></svg></button><span class="vol">Volume</span><button data-b="VOLUMEDOWN" data-rep aria-label="Diminuir volume"><svg><use href="#i-menos"/></svg></button></div>
<button data-b="FAVORITES" aria-label="Favoritos">FAV</button><button data-b="INFO" aria-label="Informações">ⓘINFO</button><button data-b="MUTE" aria-pressed="false" class="mudoB" aria-label="Sem som"><svg><use href="#i-mudo"/></svg></button>
<div class="col"><button data-b="CHANNELUP" data-rep aria-label="Próximo canal"><svg><use href="#i-u"/></svg></button><span><big>CH</big><br>PAGE</span><button data-b="CHANNELDOWN" data-rep aria-label="Canal anterior"><svg><use href="#i-d"/></svg></button></div>
</div>
<div class="l c3"><button data-o="netflix" class="mk mkL" aria-label="Netflix"><svg style="width:74px"><use href="#l-netflix"/></svg></button><button data-b="HOME" class="mk mkC" aria-label="Início"><svg style="width:38px"><use href="#l-casa"/></svg></button><button data-o="prime video" class="mk mkL mkA" aria-label="Prime Video"><svg style="width:76px"><use href="#l-amazon"/></svg></button></div>
<div class="l c3 seta ps"><button data-b="GUIDE" aria-label="Guia">GUIDE</button><button data-b="UP" data-rep aria-label="Para cima"><svg><use href="#i-su"/></svg></button><button data-b="LIVE_ZOOM">LIVE<br>ZOOM</button><button data-b="LEFT" data-rep aria-label="Para a esquerda"><svg><use href="#i-se"/></svg></button><button data-b="ENTER"><span class="ok1">OK</span></button><button data-b="RIGHT" data-rep aria-label="Para a direita"><svg><use href="#i-sr"/></svg></button><button data-b="BACK" aria-label="Voltar">BACK</button><button data-b="DOWN" data-rep aria-label="Para baixo"><svg><use href="#i-sd"/></svg></button><button data-b="EXIT" aria-label="Sair">EXIT</button></div>
<div class="l c3 ps"><button data-b="SAP" aria-label="Idioma do áudio">SAP/✱</button><button data-b="RECORD" aria-label="Gravar">REC/✱</button><button data-b="STOP" aria-label="Parar"><svg><use href="#i-quad"/></svg></button></div>
<div class="l c4 ps"><button data-b="REWIND" aria-label="Retroceder"><svg><use href="#i-rec"/></svg></button><button data-b="PLAY" aria-label="Tocar"><svg><use href="#i-play"/></svg></button><button data-b="PAUSE" aria-label="Pausar"><svg><use href="#i-pausa"/></svg></button><button data-b="FASTFORWARD" aria-label="Avançar"><svg><use href="#i-ava"/></svg></button></div>
<div class="l c4 cores4"><button data-b="RED" style="--c:#cf3a35" aria-label="Botão vermelho"><svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="1.800"/></svg></button><button data-b="GREEN" style="--c:#1f9e5c" aria-label="Botão verde"><svg viewBox="0 0 24 24"><circle cx="8" cy="12" r="1.800"/><circle cx="16" cy="12" r="1.800"/></svg></button><button data-b="YELLOW" style="--c:#f0c61f" aria-label="Botão amarelo"><svg viewBox="0 0 24 24"><circle cx="12" cy="8" r="1.800"/><circle cx="8" cy="15" r="1.800"/><circle cx="16" cy="15" r="1.800"/></svg></button><button data-b="BLUE" style="--c:#2f66bd" aria-label="Botão azul"><svg viewBox="0 0 24 24"><circle cx="8" cy="8" r="1.800"/><circle cx="16" cy="8" r="1.800"/><circle cx="8" cy="16" r="1.800"/><circle cx="16" cy="16" r="1.800"/></svg></button></div>
<div class="marca" aria-hidden="true"><svg><use href="#l-lg"/></svg><small>AKB75375604</small></div>
</div>
</section>
<section id="v-numeros" hidden></section>
<section id="v-apps" hidden>
<div class="topo"><button class="red volta" aria-label="Voltar ao controle"><svg><use href="#i-e"/></svg></button><h1>Apps</h1></div>
<h2 id="hEnt" style="margin-top:4px">Entradas</h2><div id="lEnt" class="lista"></div>
<h2 id="hApp">Aplicativos</h2><p class="dica">A estrela põe o app nos atalhos do controle.</p><div id="lApp" class="lista"></div>
</section>
<section id="v-texto" hidden>
<div class="topo"><button class="red volta" aria-label="Voltar ao controle"><svg><use href="#i-e"/></svg></button><h1>Teclado</h1></div>
<p class="dica" id="dicaTx">Na TV, selecione primeiro o campo de busca. Depois escreva aqui e envie.</p>
<form id="fT" class="lista"><label for="tx" class="dica">Texto para a TV</label><input type="text" id="tx" autocomplete="off" enterkeyhint="send"><button class="pri">Enviar para a TV</button></form>
<div class="l c2"><button id="apaga">Apagar uma letra</button><button id="conf">Confirmar busca</button></div>
</section>

<section id="v-ar" class="meio" hidden>
<div class="graus" id="graus"><button id="arMenos" aria-label="Diminuir temperatura"><svg><use href="#i-menos"/></svg></button><div><p id="alvo" aria-live="polite"></p><p id="amb" class="dica"></p></div><button id="arMais" aria-label="Aumentar temperatura"><svg><use href="#i-mais"/></svg></button></div>
<p id="arErro" class="dica" style="color:#ff9b94" role="alert"></p>
<h2 id="hModo">Modo</h2><div id="arModos" class="chips"></div>
<h2 id="hVento">Vento</h2><div id="arVentos" class="chips"></div>
<div id="arPal" hidden><h2>Direção do vento</h2><div class="l c2"><button data-p="cima" aria-label="Subir a paleta"><svg><use href="#i-u"/></svg></button><button data-p="baixo" aria-label="Descer a paleta"><svg><use href="#i-d"/></svg></button></div><div class="l c2" id="palMexe"><button data-m="1">Mexer um pouco</button><button data-m="3">Mexer mais</button></div><p class="dica" id="palTxt" aria-live="polite"></p></div>
<div id="arChaves" class="lista" style="margin-top:6px"></div>
<div id="arHora" class="lista" style="gap:10px"><h2>Horário</h2>
<div id="hMarcas" class="lista"></div>
<div id="hAcao" class="chips" style="grid-template-columns:1fr 1fr"><button data-h="desligar">Desligar</button><button data-h="ligar">Ligar</button></div>
<p id="hTit" class="dica"></p>
<div id="hEm" class="chips"></div>
<form id="fHora" class="linha"><select id="hh"></select><b aria-hidden="true">:</b><select id="hm"></select><button id="hBt">Marcar</button></form>
<p id="hRec" class="dica" role="status"></p><p id="hNota" class="dica"></p></div>
</section>

<section id="v-luz" hidden>
<p id="luzErro" class="dica" style="color:#ff9b94" role="alert"></p>
<div class="l c2"><button data-l="liga" class="pri">Acender</button><button data-l="desliga">Apagar</button></div>
<h2>Brilho</h2><div class="l c2"><button data-l="menos" aria-label="Diminuir o brilho"><svg><use href="#i-menos"/></svg></button><button data-l="mais" aria-label="Aumentar o brilho"><svg><use href="#i-mais"/></svg></button></div>
<h2>Cor</h2><div class="l c4" id="luzCores"></div>
<h2>Efeito</h2><div class="l c2"><button data-l="piscar">Piscar</button><button data-l="estrobo">Estrobo</button><button data-l="suave">Suave</button><button data-l="troca">Trocar cores</button></div>
<h2>Música</h2><div class="l c3"><button data-l="volta" aria-label="Música anterior"><svg class="ch"><use href="#i-rec"/></svg></button><button data-l="toca" aria-label="Tocar ou pausar"><svg class="ch"><use href="#i-pp"/></svg></button><button data-l="avanca" aria-label="Próxima música"><svg class="ch"><use href="#i-ava"/></svg></button></div>
<div class="l c2" style="margin-top:10px"><button data-l="volume_menos">Volume −</button><button data-l="volume_mais">Volume +</button></div>
<h2>Não obedece?</h2><p class="dica" id="luzCod"></p><button id="outroCod">Testar outros códigos</button>
</section>

<section id="v-emissor" hidden>
<div class="topo"><button class="red" data-ir="aparelhos" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Adicionar lâmpada</h1></div>
<div class="lista" style="gap:14px">
<p>A lâmpada obedece a infravermelho. Se este celular não tem, use um antigo que tenha, como um Xiaomi, parado no mesmo cômodo.</p>
<ol><li>No celular antigo, abra o Termux e digite <b>controle --emissor</b></li><li>Deixe os dois no mesmo Wi-Fi.</li><li>Digite aqui o código de 6 números que aparecer nele.</li></ol>
<form id="fEm" class="lista"><label for="emC" class="dica">Código</label><input type="text" id="emC" inputmode="numeric" autocomplete="off" maxlength="7" placeholder="000 000"><label for="emI" class="dica">Endereço (só se ele não for achado)</label><input type="text" id="emI" inputmode="decimal" autocomplete="off" placeholder="192.168.0.50"><button class="pri" id="bEm">Conectar</button></form>
</div>
</section>

<section id="v-aparelhos" hidden>
<div id="vozBox" class="lista" style="gap:14px">
<button id="fala" aria-label="Tocar para falar"><svg><use href="#i-mic"/></svg></button>
<p id="fSit" role="status">Toque e fale. Exemplo: “liga o ar da sala”</p><p id="fTxt"></p>
<form id="fV" class="linha"><input type="text" id="cv" aria-label="Escrever o pedido" autocomplete="off" enterkeyhint="send" placeholder="Ou escreva o pedido"><button class="pri">Fazer</button></form>
</div>
<div id="lCasas" class="at" role="group" aria-label="Casa"></div>
<div id="lDisp" class="lista"></div>
<button data-ir="adicionar">Adicionar TV ou Roku</button>
<button data-ir="conta" id="bConta">Adicionar ar-condicionado LG</button>
<button data-ir="hisense" class="bHs">Adicionar ar-condicionado Hisense</button>
<button data-ir="elgin" class="bEl">Adicionar ar-condicionado Elgin</button>
<button data-ir="emissor" id="bLuz">Adicionar lâmpada (infravermelho)</button>
</section>

<section id="v-editar" hidden>
<div class="topo"><button class="red" data-ir="aparelhos" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Editar aparelho</h1></div>
<form id="fNome" class="lista" style="gap:10px"><label for="nn">Nome</label><input type="text" id="nn" maxlength="40" autocomplete="off">
<label for="nc" style="margin-top:8px">Cômodo</label><input type="text" id="nc" maxlength="40" autocomplete="off" placeholder="Sala"><div id="sC" class="sug"></div>
<label for="nk" style="margin-top:8px">Casa</label><input type="text" id="nk" maxlength="40" autocomplete="off" placeholder="Minha casa"><div id="sK" class="sug"></div>
<p class="dica">Preencha a casa só se você usa o controle em mais de um lugar.</p>
<button class="pri">Salvar</button><button type="button" id="tira">Tirar da lista</button></form>
</section>

<section id="v-adicionar" hidden>
<div class="topo"><button class="red" data-ir="aparelhos" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Adicionar TV ou Roku</h1></div>
<p class="dica">Funciona com LG, Samsung de 2016 em diante e Roku. A marca é reconhecida sozinha.</p>
<p id="pBusca" class="dica" role="status"></p>
<button id="bAut" class="pri" hidden></button>
<div id="lAch" class="lista"></div>
<button id="busca">Procurar de novo</button>
<form id="cF" class="lista"><label for="ip" class="dica">Não apareceu? Digite o endereço IP, que fica nas configurações de rede da TV.</label>
<input type="text" id="ip" inputmode="decimal" placeholder="192.168.0.50" autocomplete="off"><button>Usar este endereço</button></form>
<button data-ir="conta" id="bConta2">Adicionar ar-condicionado LG</button>
<button data-ir="hisense" class="bHs">Adicionar ar-condicionado Hisense</button>
<button data-ir="elgin" class="bEl">Adicionar ar-condicionado Elgin</button>
</section>

<section id="v-hisense" hidden>
<div class="topo"><button class="red" data-ir="aparelhos" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Ar-condicionado Hisense</h1></div>
<div id="hsNova" class="lista" style="gap:14px">
<p>Entre com a mesma conta do app ConnectLife. O ar já precisa estar nele.</p>
<form id="fHs" class="lista"><label for="hsE" class="dica">E-mail</label><input type="text" id="hsE" inputmode="email" autocapitalize="none" autocomplete="username"><label for="hsS" class="dica">Senha do ConnectLife</label><input type="password" id="hsS" autocomplete="current-password"><button class="pri" id="bHs">Conectar</button></form>
<p class="dica">Se você entra nele pelo Google, crie antes uma senha: no app ConnectLife, saia da conta e toque em “Esqueceu a senha?”.</p>
<p class="dica">A senha vai direto para a Hisense e não fica guardada aqui.</p>
</div>
<div id="hsOk" class="lista" hidden><p>Sua conta Hisense está conectada.</p><button id="sairHs">Desconectar a conta Hisense</button></div>
</section>

<section id="v-elgin" hidden>
<div class="topo"><button class="red" data-ir="aparelhos" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Ar-condicionado Elgin</h1></div>
<div id="elNova" class="lista" style="gap:14px">
<p>O ar já precisa estar no app Smart Life. Copie aqui os dois códigos do seu projeto no site da Tuya.</p>
<form id="fEl" class="lista"><label for="elI" class="dica">Access ID</label><input type="text" id="elI" autocapitalize="none" autocomplete="off" autocorrect="off" spellcheck="false"><label for="elS" class="dica">Access Secret</label><input type="password" id="elS" autocomplete="off"><button class="pri" id="bEl">Conectar</button></form>
<p class="dica">Os códigos servem só para buscar a chave do ar e não ficam guardados. A chave fica só neste celular.</p>
<p class="dica">Depois disso, o controle fala direto com o ar. Ele só responde no Wi-Fi da casa onde está.</p>
</div>
<div id="elOk" class="lista" hidden><p>O ar Elgin está na lista. Ele só responde no Wi-Fi da casa onde está.</p><p class="dica">Se ele sair do Smart Life e entrar de novo, desconecte e conecte outra vez.</p><button id="sairEl">Desconectar o ar Elgin</button></div>
</section>

<section id="v-conta" hidden>
<div class="topo"><button class="red" data-ir="aparelhos" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Ar-condicionado LG</h1></div>
<div id="contaNova" class="lista" style="gap:14px">
<p>O ar já precisa estar no app ThinQ. A LG libera o acesso com um token, que é uma senha só para este controle.</p>
<ol><li>Abra <a href="https://connect-pat.lgthinq.com" target="_blank" rel="noopener noreferrer">connect-pat.lgthinq.com</a> e escolha o Brasil.</li><li>Entre com a mesma conta LG do app ThinQ.</li><li>Toque em <b>ADD NEW TOKEN</b>, dê um nome e marque as permissões de ver e controlar aparelhos.</li><li>Toque em <b>CREATE TOKEN</b>, copie e cole aqui.</li></ol>
<form id="fLG" class="lista"><label for="tk" class="dica">Token da LG</label><input type="password" id="tk" autocomplete="off"><button class="pri" id="bLG">Conectar</button></form>
<p class="dica">O token fica guardado só neste celular. Não mande para ninguém.</p>
</div>
<div id="contaOk" class="lista" hidden><p>Sua conta LG está conectada.</p><button id="sairLG">Desconectar a conta LG</button><p class="dica">Para cancelar o acesso de vez, apague também o token no site da LG.</p></div>
</section>

<section id="v-voz" hidden>
<div class="topo"><button class="red" data-ir="" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Falar um comando</h1></div>
<p class="dica">Exemplos: “liga o ar do quarto e coloca em 22 graus”, “abre a Netflix na sala”, “volume em 10”, “canal 4”, “desliga o ar às 3 da manhã”, “lâmpada azul”, “desliga tudo”.</p>
</section>

<section id="v-ajustes" hidden>
<div class="topo"><button class="red" id="voltaAj" aria-label="Voltar"><svg><use href="#i-e"/></svg></button><h1>Ajustes</h1></div>
<h2>Aparência</h2><div class="bolas" id="cores"></div>
<button id="cGrande" class="chave">Botões grandes</button><button id="cVibrar" class="chave">Vibrar ao tocar</button>
<div id="relB" class="lista"><h2>Relógio</h2><button id="cRel" class="chave">Fazer pedidos pelo relógio</button><p class="dica" id="pRel" role="status"></p>
<div id="relAr" class="lista" hidden><p class="dica">Botão de ligar e desligar no relógio, com um toque só:</p><div id="lRel" class="lista"></div></div></div>
<h2>Atualização</h2><p class="dica" id="pVer"></p><button id="atualiza" class="pri">Atualizar o controle</button>
<button id="arqB">Atualizar com um arquivo</button><input type="file" id="arq" hidden>
<div id="netB" class="lista" hidden><h2>Internet de Casa</h2><button id="abreNet">Abrir a Internet de Casa</button><button id="verFora">Ver de fora de casa</button><p id="pFora" class="dica" role="alert" hidden></p>
<form id="fFora" class="lista" hidden><label for="foraI" class="dica">Endereço que aparece na Internet de Casa do celular que fica em casa. Começa com 100.</label><input type="text" id="foraI" inputmode="url" autocapitalize="none" autocomplete="off" placeholder="100.64.0.10:8770"><button class="pri" id="bFora">Salvar e abrir</button></form>
<button id="trocaFora" hidden>Trocar o endereço</button></div>
<h2>Fechar</h2><button id="fecha">Fechar tudo</button><p class="dica" id="pFecha"></p>
</section>
</main>

<nav id="nav" aria-label="Telas do controle" hidden>
<button data-aba="controle"><svg><use href="#i-ctl"/></svg>Controle</button>
<button data-aba="numeros"><svg><use href="#i-num"/></svg><span id="nomeNum">Números</span></button>
<button data-aba="apps"><svg><use href="#i-app"/></svg>Apps</button>
<button data-aba="texto"><svg><use href="#i-tec"/></svg>Teclado</button>
</nav>
<div id="aviso" role="alert"></div>

<script>
const $=i=>document.getElementById(i),$$=s=>document.querySelectorAll(s);
let est=null,aba='controle',folha='aparelhos',antesAj='',tAv,parado=false,editando='';
const marcas={};
const mudou=(k,v)=>{const j=JSON.stringify(v);if(marcas[k]===j)return false;marcas[k]=j;return true};
function avisa(t){const a=$('aviso');a.textContent=t;a.classList.add('v');clearTimeout(tAv);tAv=setTimeout(()=>a.classList.remove('v'),3600)}
/* desligada, a TV mostra o controle do mesmo jeito; os botoes so avisam e nada sai para a rede */
const A_VISTA=['conectada','desligada','conectando'],SO_LIGADA=['botao','mover','rolar','clique','app','entrada','canal','texto','apagar','confirmar'];
async function manda(c,d){
  if(SO_LIGADA.includes(c)&&est&&est.tv&&est.tv.situacao!=='conectada'){avisa(est.tv.situacao==='conectando'?'Ainda conectando. Tente de novo em instantes.':est.tv.energia===false?'O Roku está desconectado.':'A TV está desconectada. Toque no botão vermelho para ligar.');return false}
  try{const r=await fetch('/api/'+c,{method:'POST',headers:{'Content-Type':'application/json','X-Controle':'1'},body:JSON.stringify(d||{})});
    const j=await r.json();if(!r.ok)avisa(j.erro);else if(j.aviso)avisa(j.aviso);return r.ok}
  catch(e){avisa('O programa parou. Abra o Termux e digite: controle');return false}}
const vibra=()=>{if(est&&est.ajustes.vibrar)try{navigator.vibrate&&navigator.vibrate(12)}catch(e){}};
const icone=n=>`<svg aria-hidden="true"><use href="#i-${n}"/></svg>`;

const NUM=()=>'<div class="l c3 num">'+['1','2','3','4','5','6','7','8','9','–','0'].map(n=>`<button data-b="${n==='–'?'DASH':n}"${n==='–'?' aria-label="Traço"':''}>${n}</button>`).join('')+'<button data-b="ENTER" style="font-size:18px">OK</button></div>';
const COR=()=>'<div class="l c4 cor">'+[['RED','vermelho','#ff6157'],['GREEN','verde','#3fb984'],['YELLOW','amarelo','#f3cc3a'],['BLUE','azul','#6fa0f0']].map(c=>`<button data-b="${c[0]}" aria-label="Botão ${c[1]}"><i style="background:${c[2]}"></i></button>`).join('')+'</div>';
const MID=()=>'<div class="l c4 txt14">'+[['REWIND','Recuar'],['PLAY','Tocar'],['PAUSE','Pausar'],['FASTFORWARD','Avançar']].map(c=>`<button data-b="${c[0]}">${c[1]}</button>`).join('')+'</div>';
$('v-numeros').innerHTML='<div class="topo"><button class="red volta" aria-label="Voltar ao controle"><svg><use href="#i-e"/></svg></button><h1 id="tNum">Números</h1></div>'+NUM()+COR()+MID()+'<div class="l c4 txt14"><button data-b="GUIDE">Guia</button><button data-b="LIST">Canais</button><button data-b="INFO">Info</button><button data-b="EXIT">Sair</button></div>';
const PECAS=Object.fromEntries([...$$('[data-bloco]')].map(p=>[p.dataset.bloco,p]));$('paineis').append(PECAS.midia,PECAS.volume,PECAS.atalhos);

/* botoes da TV: toque simples ou segurar para repetir */
let seg=null;
const solta=()=>{if(seg){clearTimeout(seg.t);seg.b.classList.remove('ap');seg=null}};
document.addEventListener('pointerdown',e=>{const b=e.target.closest('[data-b]');if(!b||e.button)return;solta();
  const s=seg={b,t:0,espera:!!b.closest('#paineis,.rem,.mg')};b.classList.add('ap');const nome=b.dataset.b;s.faz=()=>{s.espera=false;if(!s.foi){s.foi=true;vibra()}return manda('botao',{nome})};if(!s.espera)s.faz();
  /* segurar faz a segunda funcao, a que vem escrita embaixo do botao */
  if(b.dataset.seg)s.t=setTimeout(()=>{if(seg!==s)return;s.espera=false;vibra();manda('botao',{nome:b.dataset.seg})},600);
  if('rep' in b.dataset){const vai=async()=>{if(seg!==s)return;const ok=await s.faz();if(ok&&seg===s)s.t=setTimeout(vai,130)};s.t=setTimeout(vai,420)}});
window.addEventListener('pointerup',()=>{if(seg&&seg.espera)seg.faz()});
['pointerup','pointercancel','blur'].forEach(n=>window.addEventListener(n,solta));
document.addEventListener('pointerout',e=>{if(seg&&e.target.closest('[data-b]')===seg.b&&!seg.b.contains(e.relatedTarget))solta()});
document.addEventListener('contextmenu',e=>{if(e.target.closest('[data-b],#area'))e.preventDefault()});
document.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
  if(b.dataset.b){if(e.detail===0)manda('botao',{nome:b.dataset.b});return}
  if('aba' in b.dataset){vibra();aba=b.dataset.aba;folha='';pinta();topo()}
  if('ir' in b.dataset)ir(b.dataset.ir)});
function ir(f){if(f!==folha){para();escondeTudo()}folha=f;editando='';if(f==='adicionar')manda('procurar').then(le);pinta();topo()}

function modo(p){$('disco').hidden=p;$('area').hidden=!p;const b=$('mToque');b.setAttribute('aria-pressed',p);b.innerHTML=icone(p?'setas':'toque')+'<span>'+(p?'Setas':'Toque')+'</span>'}
$('mToque').onclick=()=>{vibra();modo($('area').hidden)};
/* paineis que passam para o lado */
const paginas=()=>[...$$('#paineis .pagina')].filter(p=>p.offsetWidth);
function pontos(){const P=paginas();if(!P.length){$('pontos').replaceChildren();return}const c=$('paineis'),k=Math.min(P.length-1,Math.max(0,Math.round(c.scrollLeft/(P[0].offsetWidth+16))));
  if(mudou('pag',[P.length,k]))$('pontos').replaceChildren(...(P.length>1?P:[]).map((_,i)=>{const d=document.createElement('i');if(i===k)d.className='a';return d}))}
let ondePainel=0;
$('paineis').addEventListener('scroll',()=>{if($('paineis').offsetWidth)ondePainel=$('paineis').scrollLeft;pontos()},{passive:true});
(()=>{const a=$('area'),d=new Map();let ax=0,ay=0,rol=0,andou=0,t0=0,dois=false,ocup=false;
  async function envia(){if(ocup)return;ocup=true;
    while(Math.abs(ax)>=1||Math.abs(ay)>=1||Math.abs(rol)>=12){
      if(Math.abs(rol)>=12){const r=rol;rol=0;if(!await manda('rolar',{dy:Math.sign(r)*Math.max(1,Math.round(Math.abs(r)/12))}))break}
      const x=Math.round(ax),y=Math.round(ay);
      if(x||y){ax-=x;ay-=y;if(!await manda('mover',{dx:x,dy:y})){ax=ay=0;break}}
    }ocup=false}
  a.addEventListener('pointerdown',e=>{a.setPointerCapture(e.pointerId);if(!d.size){andou=0;t0=Date.now();dois=false}d.set(e.pointerId,[e.clientX,e.clientY]);if(d.size>1)dois=true});
  a.addEventListener('pointermove',e=>{const p=d.get(e.pointerId);if(!p)return;
    const x=e.clientX-p[0],y=e.clientY-p[1];d.set(e.pointerId,[e.clientX,e.clientY]);andou+=Math.hypot(x,y);
    if(dois){rol+=y/d.size}else{const v=1.4+Math.min(2.2,Math.hypot(x,y)/9);ax+=x*v;ay+=y*v}envia()});
  const fim=e=>{if(!d.delete(e.pointerId)||d.size)return;
    if(e.type==='pointerup'&&!dois&&andou<8&&Date.now()-t0<350){vibra();manda('clique')}};
  a.addEventListener('pointerup',fim);a.addEventListener('pointercancel',fim)})();

function bt(txt,fn,sub,cls){const b=document.createElement('button');b.className=cls||'item';const s=document.createElement('span');s.textContent=txt;if(sub){const m=document.createElement('small');m.textContent=sub;s.append(m)}b.append(s);b.onclick=()=>{vibra();fn()};return b}
function bi(ic,rot,fn,pres){const b=document.createElement('button');b.type='button';b.className='ic';b.innerHTML=icone(ic);b.setAttribute('aria-label',rot);if(pres!==undefined)b.setAttribute('aria-pressed',pres);b.onclick=fn;return b}
function linha(...x){const d=document.createElement('div');d.className='linha';d.append(...x);return d}
const ajusta=d=>manda('ajustes',d).then(le);

/* voltar: um passo de cada vez, pela seta ou pelo botao do celular */
const emAba=()=>!folha&&aba!=='controle'&&!!est.tv&&A_VISTA.includes(est.tv.situacao);
const noInicio=()=>folha==='aparelhos'||!est||!est.aparelhos.length;
function volta(){if(noInicio())return;if(folha==='ajustes')ir(antesAj);else if(folha==='voz')ir('');else if(folha)ir('aparelhos');else if(emAba()){aba='controle';pinta();topo();$('paineis').scrollLeft=ondePainel}else ir('aparelhos')}
let ignora=false;
function guarda(){const g=!!(history.state&&history.state.g);if(!noInicio()&&!g)history.pushState({g:1},'');else if(noInicio()&&g&&!ignora){ignora=true;history.back()}}
if(history.state)history.replaceState(null,'');
window.addEventListener('popstate',()=>{if(ignora){ignora=false;return}volta();guarda()});
$$('.volta').forEach(b=>b.onclick=()=>{vibra();volta()});
$('troca').onclick=()=>{if(!noInicio()||folha!=='aparelhos'){vibra();volta()}};
const saiAj=()=>{vibra();ir(antesAj)};$('voltaAj').onclick=saiAj;
$('engrenagem').onclick=()=>{if(folha==='ajustes'){saiAj();return}vibra();antesAj=folha==='aparelhos'?folha:'';ir('ajustes')};
$('energia').onclick=()=>{vibra();est.tipo==='ar'?ar('ligado',!est.ar.ligado):manda('energia')};
/* modelos com os mesmos botoes do controle original de cada aparelho */
const REMS=['original','magic','roku','arlg','arhs'],este=()=>est&&est.aparelhos.find(x=>x.id===est.ativo);
const original=()=>{const d=este();return d&&d.modelo==='magic'?'magic':!d||d.modelo!=='original'?'':est.tipo==='ar'?(d.marca?'arhs':'arlg'):d.marca==='roku'?'roku':'original'};
const remNaTela=()=>REMS.find(x=>!$('v-'+x).hidden);
$('rPw').onclick=()=>$('energia').onclick();$('rTv').onclick=()=>{vibra();manda('app',{id:'tvinput.dtv'})};
/* no Roku o canal vai inteiro: junta os numeros e muda quando voce para de digitar */
let canal='',tCanal;
$$('[data-n]').forEach(b=>b.onclick=()=>{const n=b.dataset.n;if(n==='.'?!canal||canal.includes('.'):canal.replace(/^.*\./,'').length>2)return;vibra();canal+=n;avisa('Canal '+canal);clearTimeout(tCanal);const id=est.ativo;
  tCanal=setTimeout(()=>{const c=canal.replace(/\.$/,'');canal='';if(est.ativo===id)manda('canal',{numero:c})},1800)});
$('oPw').onclick=$('gPw').onclick=()=>$('energia').onclick();$('gMic').onclick=()=>$('mic').onclick();$('oTv').onclick=()=>{vibra();manda('app',{id:'com.webos.app.livetv'})};
$$('[data-o]').forEach(b=>b.onclick=()=>{vibra();const a=apps().find(x=>x.nome.trim().toLowerCase().includes(b.dataset.o));a?manda('app',{id:a.id}):avisa('Esse aplicativo não está nesta TV.')});
/* na TV LG sao tres desenhos: simples, controle de teclas e Smart Magic */
const proximo=()=>{const d=este(),o=original();return o==='original'&&est.tipo==='tv'&&!d.marca?'magic':o?'':'original'};
/* o desenho do botao mostra para qual modelo voce vai */
$('modelo').onclick=async()=>{vibra();const m=proximo(),id=est.ativo;if(await manda('modelo',{id,modelo:m})){avisa(!m?'Controle simples':m==='magic'?'Controle LG com a roda':est.tipo==='ar'?'Controle igual ao do ar':'Controle igual ao da TV');le()}};
/* a roda do Smart Magic: toque e OK, deslizar rola a tela da TV */
(()=>{const r=$('gRoda');let y=null,sobra=0,rolou=false,ocup=false;
  r.onpointerdown=e=>{if(e.button)return;y=e.clientY;sobra=0;rolou=false;try{r.setPointerCapture(e.pointerId)}catch(x){}};
  r.onpointermove=async e=>{if(y===null)return;sobra+=e.clientY-y;y=e.clientY;if(ocup)return;ocup=true;
    while(Math.abs(sobra)>=12){const d=sobra;sobra=0;rolou=true;if(!await manda('rolar',{dy:-Math.sign(d)*Math.round(Math.abs(d)/12)}))break}ocup=false};
  r.onpointerup=()=>{if(y===null)return;y=null;if(!rolou&&Math.abs(sobra)<12){vibra();manda('botao',{nome:'ENTER'})}};r.onpointercancel=()=>{y=null};
  r.onclick=e=>{if(e.detail===0)manda('botao',{nome:'ENTER'})}})();
/* ele e comprido: volta para a altura em que voce estava */
function topo(){document.querySelector('main').scrollTop=alturas[remNaTela()]||0}
let alturas={};try{alturas=JSON.parse(localStorage.getItem('alturas'))||{}}catch(e){}
document.querySelector('main').addEventListener('scroll',e=>{const r=remNaTela();if(!r)return;alturas[r]=e.target.scrollTop;try{localStorage.setItem('alturas',JSON.stringify(alturas))}catch(e){}},{passive:true});
$('cTentar').onclick=$('semTenta').onclick=()=>{const d=este();if(d&&d.marca==='elgin')avisa('Procurando o ar no Wi-Fi. Leva até 30 segundos.');manda('tentar').then(le)};
$('bAut').onclick=()=>{ir('');manda('tentar').then(le)};
$('busca').onclick=()=>manda('procurar',{completa:true}).then(le);
$('cF').onsubmit=async e=>{e.preventDefault();const v=$('ip').value.trim();if(!v){avisa('Digite o endereço IP da TV.');$('ip').focus();return}if(await manda('adicionar',{ip:v})){$('ip').value='';aba='controle';folha=''}le()};
$('fT').onsubmit=async e=>{e.preventDefault();const v=$('tx').value;if(!v){avisa('Escreva algo antes de enviar.');return}if(await manda('texto',{texto:v}))$('tx').value=''};
$('apaga').onclick=()=>manda('apagar',{n:1});$('conf').onclick=()=>manda('confirmar');
$('fNome').onsubmit=async e=>{e.preventDefault();if(await manda('editar',{id:editando,nome:$('nn').value,comodo:$('nc').value,casa:$('nk').value}))folha='aparelhos';le()};
$('tira').onclick=async()=>{if(await manda('remover',{id:editando}))folha='aparelhos';le()};
const unicos=l=>[...new Set(l.filter(Boolean))];
function sugere(el,campo,l){$(el).replaceChildren(...l.map(n=>{const b=document.createElement('button');b.type='button';b.textContent=n;b.onclick=()=>{vibra();$(campo).value=n};return b}))}
function edita(d){ir('editar');editando=d.id;$('nn').value=d.nome;$('nc').value=d.comodo;$('nk').value=d.casa;$('tira').hidden=d.id.startsWith('ar:');
  const a=est.aparelhos,usados=unicos(a.map(x=>x.comodo));sugere('sC','nc',[...usados,...['Sala','Quarto','Cozinha','Escritório'].filter(c=>!usados.some(u=>u.toLowerCase()===c.toLowerCase()))].slice(0,8));sugere('sK','nk',unicos(a.map(x=>x.casa)))}
$('fLG').onsubmit=async e=>{e.preventDefault();const v=$('tk').value.trim();if(!v){avisa('Cole o token da LG.');$('tk').focus();return}
  $('bLG').disabled=true;$('bLG').textContent='Conectando…';const ok=await manda('lg_conectar',{token:v});$('bLG').disabled=false;$('bLG').textContent='Conectar';if(ok){$('tk').value='';folha=''}le()};
/* senha: escondida, com um olho para conferir o que foi digitado */
const esconde=[...$$('input[type=password]')].map(i=>{const d=document.createElement('div'),b=document.createElement('button');d.className='oculta';b.type='button';i.replaceWith(d);d.append(i,b);
  i.autocapitalize='none';i.spellcheck=false;i.setAttribute('autocorrect','off');
  const mostra=v=>{i.type=v?'text':'password';b.innerHTML=icone(v?'olhox':'olho');b.setAttribute('aria-label',v?'Esconder':'Mostrar o que digitei');b.setAttribute('aria-pressed',v)};
  b.onpointerdown=e=>e.preventDefault();b.onclick=()=>{vibra();const p=i.selectionStart;mostra(i.type==='password');if(document.activeElement===i)i.setSelectionRange(p,p)};mostra(false);return()=>mostra(false)});
const escondeTudo=()=>esconde.forEach(f=>f());
document.addEventListener('visibilitychange',()=>{if(document.hidden)escondeTudo()});
$('fHs').onsubmit=async e=>{e.preventDefault();const m=$('hsE').value.trim(),v=$('hsS').value;if(!m||!v){avisa('Preencha o e-mail e a senha.');$(m?'hsS':'hsE').focus();return}
  escondeTudo();$('bHs').disabled=true;$('bHs').textContent='Conectando';const ok=await manda('hs_conectar',{email:m,senha:v});$('bHs').disabled=false;$('bHs').textContent='Conectar';if(ok){$('hsS').value='';folha=''}le()};
$('fEl').onsubmit=async e=>{e.preventDefault();const i=$('elI').value.trim(),v=$('elS').value.trim();if(!i||!v){avisa('Preencha os dois códigos.');$(i?'elS':'elI').focus();return}
  escondeTudo();$('bEl').disabled=true;$('bEl').textContent='Buscando a chave do ar';const ok=await manda('el_conectar',{id:i,segredo:v});$('bEl').disabled=false;$('bEl').textContent='Conectar';await le();
  if(ok){$('elI').value=$('elS').value='';edita(este());avisa('Ar adicionado. Escolha o nome e a casa.')}};
$('sairEl').onclick=()=>manda('el_sair').then(le);
/* lampada por infravermelho */
for(const[k,h,n]of[['vermelho','#ef4a3a','Vermelho'],['verde','#2f9e58','Verde'],['azul','#2a5be0','Azul'],['branco','#ffffff','Branco'],['laranja','#f59b2c','Laranja'],['celeste','#28a5ea','Azul-claro'],['anil','#4a5ba8','Anil'],['ambar','#edc62a','Âmbar'],['ciano','#1b93c4','Ciano'],['roxo','#8059c0','Roxo'],['amarelo','#eee62a','Amarelo'],['petroleo','#1a7a96','Verde-petróleo'],['rosa','#f3729f','Rosa']]){const b=document.createElement('button'),i=document.createElement('i');b.dataset.l=k;b.className='tinta';b.setAttribute('aria-label',n);i.style.background=h;b.append(i);$('luzCores').append(b)}
let luzFila=Promise.resolve(),luzN=0;
$$('[data-l]').forEach(b=>b.onclick=()=>{if(luzN>4)return;vibra();luzN++;luzFila=luzFila.then(()=>manda('luz',{tecla:b.dataset.l})).then(()=>{luzN--;if(!luzN)le()})});
$('outroCod').onclick=()=>{vibra();manda('luz_codigos').then(le)};
$('fEm').onsubmit=async e=>{e.preventDefault();const v=$('emC').value.trim();if(!v){avisa('Digite o código do outro celular.');$('emC').focus();return}
  $('bEm').disabled=true;$('bEm').textContent='Procurando o outro celular';const ok=await manda('ir_conectar',{codigo:v,ip:$('emI').value.trim()});$('bEm').disabled=false;$('bEm').textContent='Conectar';if(ok){$('emC').value=$('emI').value='';folha='';avisa('Conectado. Toque em uma cor para testar.')}le()};
function pintaLuz(){const l=est.ir;$('luzErro').textContent=l.erro||'';$('luzErro').hidden=!l.erro;$('luzCod').textContent='Existem '+l.total+' tipos de controle como esse. Está usando o '+(l.codigos+1)+'. Troque e toque em uma cor para ver se ela muda.'}
$('sairHs').onclick=()=>manda('hs_sair').then(le);
$('sairLG').onclick=()=>manda('lg_sair').then(le);
$('cGrande').onclick=()=>ajusta({grande:!est.ajustes.grande});$('cVibrar').onclick=()=>ajusta({vibrar:!est.ajustes.vibrar});
for(const[k,h,n]of[['areia','#f3f1ec','Areia'],['azul','#8ab8ff','Azul'],['verde','#7fd6a8','Verde'],['laranja','#ffb27a','Laranja'],['rosa','#ff9fc0','Rosa']]){const b=document.createElement('button');b.style.background=h;b.dataset.cor=k;b.setAttribute('aria-label','Cor '+n);b.onclick=()=>ajusta({cor:k});$('cores').append(b)}
$('atualiza').onclick=async()=>{$('atualiza').disabled=true;await manda('atualizar');$('atualiza').disabled=false};
$('arqB').onclick=()=>$('arq').click();
/* de fora de casa: confere antes, porque a pagina que nao abre nao explica nada */
async function abreFora(endereco){const B=[$('verFora'),$('bFora')],p=$('pFora');B.forEach(b=>b.disabled=true);$('trocaFora').hidden=true;p.hidden=false;p.textContent='Chamando o celular que fica em casa…';
  let erro='O programa parou. Abra o Termux e digite: controle';
  try{const r=await fetch('/api/fora',{method:'POST',headers:{'Content-Type':'application/json','X-Controle':'1'},body:JSON.stringify(endereco==null?{}:{endereco})});erro=r.ok?'':(await r.json()).erro}catch(e){}
  await le();B.forEach(b=>b.disabled=false);if(endereco!=null&&est.fora)$('fFora').hidden=true;
  p.textContent=erro;p.hidden=!erro;$('trocaFora').hidden=!erro||!est.fora||!$('fFora').hidden;if(erro)p.scrollIntoView({block:'nearest'});else location.href=est.fora}
const pedeFora=()=>{$('pFora').hidden=$('trocaFora').hidden=true;$('fFora').hidden=false;$('foraI').value=est.fora;$('fFora').scrollIntoView({block:'nearest'});$('foraI').focus()};
$('verFora').onclick=()=>{vibra();est.fora?abreFora():pedeFora()};$('trocaFora').onclick=()=>{vibra();pedeFora()};
$('fFora').onsubmit=e=>{e.preventDefault();const v=$('foraI').value.trim();if(!v){avisa('Digite o endereço.');$('foraI').focus();return}abreFora(v)};
$('abreNet').onclick=async()=>{$('abreNet').disabled=true;const ok=await manda('internet');$('abreNet').disabled=false;if(ok)location.href='http://127.0.0.1:'+est.internet+'/'};
let tFe,fechei=false;const naoFecha=()=>{clearTimeout(tFe);tFe=0;$('fecha').textContent='Fechar tudo';$('fecha').classList.remove('certeza')};
$('fecha').onclick=async()=>{if(!tFe){$('fecha').textContent='Toque de novo para fechar';$('fecha').classList.add('certeza');tFe=setTimeout(naoFecha,5000);return}
  naoFecha();fechei=await manda('fechar_tudo');if(fechei){setTimeout(le,1200);if(relQuer().length)relPede([]).catch(()=>{})}};
$('arq').onchange=async()=>{const f=$('arq').files[0];$('arq').value='';if(f)await manda('atualizar_arquivo',{codigo:await f.text()})};

const FAV=[/netflix/i,/globoplay/i,/youtube$/i,/prime video/i,/disney/i,/^(hbo )?max$/i,/spotify/i];
const apps=()=>est.tv?est.tv.apps:[];
const autoFav=()=>FAV.map(f=>apps().find(a=>f.test(a.nome.trim()))).filter(Boolean);
/* sem estrela nesta TV, vao os mais comuns; as estrelas de apps de outra TV sao mantidas */
const favs=()=>{const f=(est.ajustes.favoritos||[]).map(n=>apps().find(a=>a.nome===n)).filter(Boolean);return f.length?f:autoFav()};
const estrelas=F=>ajusta({favoritos:[...(est.ajustes.favoritos||[]).filter(n=>!apps().some(a=>a.nome===n)),...F].slice(-60)});
function pintaTV(){const t=est.tv,abre=a=>()=>manda('app',{id:a.id}),rk=t.marca==='roku',ss=t.marca==='samsung';
  if(mudou('botoes',[t.marca,t.botoes,!t.entradas.length])){const tem=n=>!t.botoes||t.botoes.includes(n);
    $$('[data-b]').forEach(b=>b.hidden=!tem(b.dataset.b));
    $$('.num,.cor,.txt14,[data-bloco=volume],[data-bloco=midia]').forEach(g=>{const bs=[...g.querySelectorAll('[data-b]')];g.classList.toggle('vazio',bs.length>0&&(g.dataset.bloco==='volume'||g.matches('.num')?!tem(g.dataset.bloco==='volume'?'VOLUMEUP':'1'):bs.every(b=>b.hidden)))});
    $('mToque').hidden=rk||ss;$('bNum').hidden=rk;if(rk||ss)modo(false);
    $$('.cv').forEach(e=>e.classList.toggle('vazio',!tem('VOLUMEUP')));PECAS.midia.classList.toggle('sv',!tem('VOLUMEUP'));
    /* no Roku a mesma tecla toca e pausa; na LG sao duas */
    if(rk)$('bPausa').hidden=true;$('bPlay').querySelector('use').setAttribute('href',rk?'#i-pp':'#i-play');$('bPlay').setAttribute('aria-label',rk?'Tocar ou pausar':'Tocar');$('nomeNum').textContent=$('tNum').textContent=rk?'Mídia':'Números';
    $('bEntradas').querySelector('span').textContent=rk&&!t.entradas.length?'Apps':'Entradas';$('hEnt').hidden=$('lEnt').hidden=rk&&!t.entradas.length;
    $('dicaTx').textContent=rk?'No Roku, abra primeiro a tela de busca. Depois escreva aqui e envie.':'Na TV, selecione primeiro o campo de busca. Depois escreva aqui e envie.'}
  $('alerta').textContent=t.alerta||'';$('alerta').hidden=!t.alerta;
  if(mudou('apps',[t.apps,t.entradas,est.ajustes.favoritos])){const F=favs().map(a=>a.nome);
    $('lApp').replaceChildren(...t.apps.map(a=>{const tem=F.includes(a.nome);return linha(bt(a.nome,abre(a)),bi('est',tem?'Tirar dos atalhos: '+a.nome:'Pôr nos atalhos: '+a.nome,()=>estrelas(tem?F.filter(n=>n!==a.nome):[...F,a.nome]),tem))}));
    if(!t.apps.length)$('lApp').textContent='A TV ainda não enviou a lista de apps. Ela aparece quando a TV conectar.';
    $('lEnt').replaceChildren(...(rk?[]:[bt('TV ao vivo',()=>manda('app',{id:'com.webos.app.livetv'}))]),...t.entradas.map(e=>bt(e.nome,()=>manda('entrada',{id:e.id}),e.ligada?'Conectado':'')));
    const T=[...favs().map(a=>{const b=bt(a.nome,abre(a),'',rk?'tile rk':'tile');b.setAttribute('aria-label',a.nome);if(a.cor)b.style.background=a.cor;
      if(a.icone){const g=new Image();g.alt='';g.draggable=false;g.onerror=()=>g.remove();g.src='/api/icone?tv='+encodeURIComponent(est.ativo.slice(3))+'&app='+encodeURIComponent(a.id);b.append(g)}return b}),bt('Todos',()=>{aba='apps';folha='';pinta();topo();if(!$('hEnt').hidden)$('hApp').scrollIntoView()},'','tile')];
    const pg=[];while(T.length){const d=document.createElement('div');d.className='pagina tiles';d.append(...T.splice(0,8));pg.push(d)}$('atalhos').replaceChildren(...pg);marcas.pag=''}
  if(mudou('dev',est.ativo))$('paineis').scrollLeft=ondePainel=0;pontos();
  const tv=t.externo?'Barra de som':t.volume==null||t.volume<0?'Volume':'Volume '+t.volume;$$('.vol').forEach(e=>e.textContent=tv);
  $$('#rPw,#rDig,#rTv').forEach(b=>b.classList.toggle('vazio',rk&&!t.energia));
  $('mudo').setAttribute('aria-pressed',!!t.mudo);$$('.mudoB').forEach(b=>b.setAttribute('aria-pressed',!!t.mudo))}
function pintaAjustes(){pintaRel();const a=est.ajustes;document.body.dataset.cor=a.cor;document.body.classList.toggle('grande',a.grande);
  $('cGrande').setAttribute('aria-pressed',a.grande);$('cVibrar').setAttribute('aria-pressed',a.vibrar);
  $$('#cores button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.cor===a.cor));$('pVer').textContent='Versão '+est.versao+'. Seus ajustes não se perdem.';
  $('netB').hidden=!est.internet;$('pFecha').textContent=(est.internet?'Fecha o Controle de Casa e a Internet de Casa neste celular.':'Fecha o Controle de Casa neste celular.')+(est.hs?' Horários marcados no ar Hisense não funcionam com tudo fechado.':'')}
function pintaLista(){
  if(mudou('disp',[est.aparelhos,est.ativo,est.casa])){const por=(x,y)=>(!x)-(!y)||x.localeCompare(y,'pt-BR'),casas=[...new Set(est.aparelhos.map(d=>d.casa))].sort(por);
    $('lCasas').hidden=casas.length<2;
    $('lCasas').replaceChildren(...casas.map(c=>{const b=document.createElement('button');b.textContent=c||'Sem casa';b.setAttribute('aria-pressed',c===est.casa);b.onclick=()=>{vibra();manda('casa',{nome:c}).then(le)};return b}));
    const L=est.aparelhos.filter(d=>d.casa===est.casa),cs=[...new Set(L.map(d=>d.comodo))].sort(por),nos=[];
    for(const c of cs){if(cs.length>1||c){const h=document.createElement('h2');h.textContent=c||'Sem cômodo';nos.push(h)}
      for(const d of L.filter(x=>x.comodo===c)){const b=bt(d.nome,async()=>{await manda('selecionar',{id:d.id});aba='controle';folha='';le()},d.info);
        nos.push(linha(b,bi('lapis','Editar: '+d.nome,()=>edita(d))))}}
    $('lDisp').replaceChildren(...nos)}
  $('bConta').textContent=$('bConta2').textContent=est.lg?'Conta LG do ar-condicionado':'Adicionar ar-condicionado LG';
  if(mudou('ach',est.achadas))$('lAch').replaceChildren(...est.achadas.map(a=>bt(a.nome,async()=>{if(await manda('adicionar',{ip:a.ip})){aba='controle';folha=''}le()},({roku:'Roku · ',samsung:'Samsung · '}[a.marca]||'TV LG · ')+a.ip)));
  const falta=est.tv&&est.tv.situacao==='negado';$('bAut').hidden=!falta;if(falta)$('bAut').textContent='Autorizar '+est.aparelhos.find(x=>x.id===est.ativo).nome;
  $('busca').disabled=est.procurando;
  $('pBusca').textContent=est.procurando?'Procurando no Wi-Fi. Deixe a TV ligada. Leva até 40 segundos.':est.achadas.length?'Toque na TV que você quer adicionar.':'Nenhuma TV nova apareceu. Confira se ela está ligada e se o celular está no mesmo Wi-Fi, sem VPN. Depois toque em “Procurar de novo”, que faz uma busca mais completa.';
  $('contaNova').hidden=est.lg;$('contaOk').hidden=!est.lg;
  $$('.bHs').forEach(b=>b.textContent=est.hs?'Conta Hisense':'Adicionar ar-condicionado Hisense');$('hsNova').hidden=est.hs;$('hsOk').hidden=!est.hs;
  $$('.bEl').forEach(b=>b.textContent=est.el?'Ar-condicionado Elgin':'Adicionar ar-condicionado Elgin');$('elNova').hidden=!!est.el;$('elOk').hidden=!est.el}

/* voz */
const Rec=window.SpeechRecognition||window.webkitSpeechRecognition;let rec=null,ouviu='';
const fs=t=>{$('fSit').textContent=t};
const semMic='Este navegador não escuta voz. Toque no campo abaixo e use o microfone do teclado, ou abra o controle no Chrome.';
async function pede(t){fs('Fazendo…');$('fTxt').textContent='“'+t+'”';
  try{const r=await fetch('/api/falar',{method:'POST',headers:{'Content-Type':'application/json','X-Controle':'1'},body:JSON.stringify({texto:t,agora:minutos(),central:folha==='aparelhos'})});const j=await r.json();
    fs(r.ok?'Feito':'Não deu');$('fTxt').textContent=r.ok?j.aviso:j.erro;if(r.ok){vibra();$('cv').value=''}}
  catch(e){fs('O programa parou. Abra o Termux e digite: controle')}le()}
function para(){if(rec){const r=rec;rec=null;r.onend=r.onerror=r.onresult=null;try{r.abort()}catch(e){}}$('fala').classList.remove('ouve')}
function escuta(){if(!Rec){fs(semMic);$('cv').focus();return}
  if(rec){rec.stop();return}
  ouviu='';let erro='';$('fTxt').textContent='';const r=rec=new Rec();r.lang='pt-BR';r.interimResults=true;r.maxAlternatives=1;
  r.onstart=()=>{fs('Pode falar');$('fala').classList.add('ouve')};
  r.onresult=e=>{ouviu=[...e.results].map(x=>x[0].transcript).join(' ').trim();$('fTxt').textContent=ouviu};
  r.onerror=e=>{erro=e.error};
  r.onend=()=>{rec=null;$('fala').classList.remove('ouve');
    if(ouviu&&erro!=='aborted'){pede(ouviu);return}
    fs({'not-allowed':'O microfone está bloqueado. Libere nas permissões do site, no cadeado do navegador.','service-not-allowed':semMic,'audio-capture':'Não achei o microfone.',network:'A voz precisa de internet.','language-not-supported':semMic}[erro]||'Não ouvi nada. Toque para falar de novo.')};
  try{r.start();fs('Abrindo o microfone')}catch(e){rec=null;fs(semMic)}}
$('mic').onclick=()=>{vibra();if(folha==='voz'){ir('');return}ir('voz');escuta()};
$('fala').onclick=()=>{vibra();escuta()};
$('fV').onsubmit=e=>{e.preventDefault();const v=$('cv').value.trim();if(!v){avisa('Escreva o pedido.');return}para();pede(v)};

/* relogio: um aviso com resposta. O relogio espelha o aviso, e a resposta chega ao /avisos.js mesmo com a pagina fechada */
const temAviso='serviceWorker' in navigator&&!!window.Notification&&Notification.maxActions>0;$('relB').hidden=!temAviso;
const relPode=()=>{try{return temAviso&&Notification.permission==='granted'}catch(e){return false}};
const relLigado=()=>relPode()&&localStorage.getItem('relogio')==='1';
const relAres=()=>{try{return relPode()?JSON.parse(localStorage.getItem('relogioAr'))||[]:[]}catch(e){return[]}};
const REL_SIM='O aviso fica no celular e no relógio. Nele, toque em Mensagem e fale: “liga o ar da sala”. Se você apagar o aviso, ele volta sozinho. Para tirar, desligue aqui.';
const relDiz=t=>{$('pRel').textContent=t||(relLigado()?REL_SIM:'Deixa um aviso no relógio para você responder falando, como em uma mensagem.')};
/* os avisos que devem existir; o /avisos.js poe os que faltam e tira os que sobram */
const relQuer=()=>[...(relLigado()?[{tag:'relogio'}]:[]),...est.aparelhos.filter(d=>relAres().includes(d.id)).map(d=>({tag:d.id,nome:d.nome}))];
let relPronto;const relPrepara=()=>relPronto=relPronto||(async()=>{const g=await navigator.serviceWorker.register('/avisos.js');await g.update();
  const n=g.installing||g.waiting;if(n)await new Promise(r=>{const v=()=>{if(n.state==='activated'||n.state==='redundant')r()};n.onstatechange=v;v()});return navigator.serviceWorker.ready})().catch(e=>{relPronto=null;throw e});
const relPede=async l=>(await relPrepara()).active.postMessage(l);
function pintaRel(){const ares=est.aparelhos.filter(d=>d.id.startsWith('ar:'));
  if(mudou('rel',[relLigado(),relAres(),ares.map(d=>[d.id,d.nome])])){$('cRel').setAttribute('aria-pressed',relLigado());relDiz();
    $('relAr').hidden=!ares.length;$('lRel').replaceChildren(...ares.map(d=>{const b=document.createElement('button');b.className='chave';b.textContent=d.nome;b.setAttribute('aria-pressed',relAres().includes(d.id));
      b.onclick=()=>relMuda(!relAres().includes(d.id),liga=>localStorage.setItem('relogioAr',JSON.stringify([...relAres().filter(x=>x!==d.id),...(liga?[d.id]:[])])));return b}))}}
async function relMuda(liga,guarda){vibra();try{
    if(liga&&await Notification.requestPermission()!=='granted'){relDiz('As notificações estão bloqueadas. Libere nas permissões do site, no cadeado do navegador.');return}
    await relPrepara();guarda(liga);await relPede(relQuer());pintaRel();if(liga){relDiz('Pronto, é só esta vez. Bloqueie a tela do celular: o aviso chega ao relógio em 8 segundos.');$('relB').scrollIntoView({block:'nearest'})}}
  catch(e){relDiz('Não consegui criar o aviso neste navegador. Abra o controle no Chrome.')}}
$('cRel').onclick=()=>relMuda(!relLigado(),liga=>localStorage.setItem('relogio',liga?'1':''));
document.addEventListener('visibilitychange',()=>{if(document.hidden&&!parado&&est){const l=relQuer();if(l.length)relPede(l).catch(()=>{})}});
if(relLigado()||relAres().length)relPrepara().catch(()=>{});

/* ar-condicionado */
const MODOS={COOL:'Frio',HEAT:'Quente',FAN:'Ventilar',AIR_DRY:'Secar',AUTO:'Automático',AIR_CLEAN:'Purificar',ENERGY_SAVING:'Econômico',AROMA:'Aroma'};
const VENTOS={SLOW:'Silencioso',LOW:'Baixo',LOW_MID:'Baixo a médio',MID:'Médio',MID_HIGH:'Médio a alto',HIGH:'Alto',POWER:'Turbo',AUTO:'Automático',NATURE:'Natural'};
let alvoLocal=null,tAlvo;
async function ar(acao,valor){const ok=await manda('ar',{acao,valor});await le();return ok}
function gira(d){const a=est.ar;if(!a.ligado){avisa('Ligue o ar primeiro.');return}vibra();
  const v=(alvoLocal??a.alvo??24)+d*a.passo;if(v<a.min||v>a.max){avisa(`O ar aceita de ${a.min} a ${a.max} graus.`);return}
  alvoLocal=v;pintaAr();pintaRem();clearTimeout(tAlvo);tAlvo=setTimeout(async()=>{const x=alvoLocal;await manda('ar',{acao:'alvo',valor:x});if(alvoLocal===x)alvoLocal=null;le()},700)}
$('arMenos').onclick=()=>gira(-1);$('arMais').onclick=()=>gira(1);
function chips(el,vals,nomes,atual,acao){if(mudou(el,[vals,atual]))$(el).replaceChildren(...vals.map(v=>{const b=document.createElement('button');b.textContent=nomes[v]||v.toLowerCase().replace(/_/g,' ');b.setAttribute('aria-pressed',v===atual);b.onclick=()=>{vibra();ar(acao,v)};return b}))}
function pintaAr(){const a=est.ar,g=v=>String(v).replace('.',',')+'°';
  $('v-ar').classList.toggle('fraco',!a.ligado);
  const t=alvoLocal??a.alvo;$('alvo').textContent=t==null?'–':g(t);$('alvo').classList.toggle('meio-grau',a.passo%1!==0||t%1!==0);
  $('amb').textContent=a.ambiente==null?'':'Ambiente '+g(a.ambiente);
  $('arMenos').disabled=$('arMais').disabled=a.ligado&&!a.muda_alvo;
  $('arErro').textContent=a.erro||'';$('arErro').hidden=!a.erro;
  pintaHora();
  chips('arModos',a.modos,MODOS,a.modo,'modo');chips('arVentos',a.ventos,VENTOS,a.vento,'vento');$('hModo').hidden=!a.modos.length;$('hVento').hidden=!a.ventos.length;
  {const p=a.paleta,o=a.vertical===true;$('arPal').hidden=!p&&(a.vertical==null||este().marca==='elgin');$$('[data-p]').forEach(b=>b.parentElement.hidden=!p);$('palMexe').hidden=!!p;
   const[x,y]=$$('[data-m]');x.textContent=mexendo?'Mexendo…':o?'Parar aqui':'Mexer um pouco';y.hidden=o&&!mexendo;x.disabled=y.disabled=mexendo;
   $('palTxt').textContent=p?(p.lugar?'Altura '+p.lugar+' de '+p.total+', contando de cima':'Oscilando. Toque em uma seta para parar e escolher a altura.'):o&&!mexendo?'Toque em Parar aqui um pouco antes do ponto que você quer.':'Toque até a paleta chegar onde você quer. Se passar, continue tocando que ela volta.'}
  if(mudou('chAr',[est.ativo,a.vertical,a.lados,a.economia,a.silencio,a.rapido,a.dormir,a.visor,a.ion,a.limpeza,a.mofo]))$('arChaves').replaceChildren(...[['vertical','Oscilar para cima e para baixo'],['lados','Oscilar para os lados'],['economia','Economia de energia'],['silencio','Silencioso'],['rapido','Resfriamento rápido'],['dormir','Dormir'],['visor','Visor do ar'],['ion','Ionizador'],['limpeza','Limpeza'],['mofo','Antimofo']].filter(c=>a[c[0]]!=null).map(([k,n])=>{const v=a[k],b=bt(n,()=>ar(k,!v),'','chave');b.setAttribute('aria-pressed',v);return b}))}

$$('[data-p]').forEach(b=>b.onclick=()=>ar('paleta',b.dataset.p));
let mexendo=false;
$$('[data-m]').forEach(b=>b.onclick=async()=>{if(mexendo)return;vibra();if(est.ar.vertical)return ar('vertical',false);mexendo=true;pintaAr();try{await manda('paleta',{mais:b.dataset.m==='3'})}finally{mexendo=false;await le();if(est.ar&&est.ar.pronto)pintaAr()}});

/* ar com os botoes do controle original: MODE e FAN passam pelas opcoes e so mandam quando voce para */
let pend={},tPend={},tEd=null,tEdT,verAmb=0,ultimoVento='';
const horas=m=>m<60?m+' min':Math.floor(m/60)+' h'+(m%60?' '+m%60:'');
function passa(k,L){const a=est.ar,id=est.ativo;if(!L.length)return;const v=pend[k]??a[k];pend[k]=L[(L.indexOf(v)+1)%L.length];pintaRem();clearTimeout(tPend[k]);
  tPend[k]=setTimeout(async()=>{const x=pend[k];if(est.ativo===id&&x!==est.ar[k])await manda('ar',{acao:k,valor:x});await le();if(pend[k]===x)delete pend[k];if(est.ar&&est.ar.pronto)pintaRem()},900)}
function edita_h(n){tEd=n;clearTimeout(tEdT);if(n)tEdT=setTimeout(()=>{tEd=null;if(est.ar&&est.ar.pronto)pintaRem()},15000);pintaRem()}
const soma_h=d=>edita_h({...tEd,em:Math.min(1440,Math.max(tEd.passo,tEd.em+d*tEd.passo))});
const confirma_h=()=>{const e=tEd;edita_h(null);marca({acao:e.acao,em:e.em,agora:minutos()},'Marcando no ar…')};
const REM={
 pw:()=>$('energia').onclick(),
 mais:()=>tEd&&est.ar.pelo_celular?soma_h(1):gira(1),menos:()=>tEd&&est.ar.pelo_celular?soma_h(-1):gira(-1),
 modo:()=>passa('modo',est.ar.modos),vento:()=>passa('vento',est.ar.ventos.filter(v=>v!=='POWER')),
 smart:()=>ar('modo','AUTO'),
 jato:()=>{const a=est.ar;if(a.vento!=='POWER')ultimoVento=a.vento;return ar('vento',a.vento!=='POWER'?'POWER':a.ventos.includes(ultimoVento)?ultimoVento:a.ventos.find(v=>v!=='POWER'))},
 ambiente:()=>{verAmb=Date.now()+5000;pintaRem();setTimeout(()=>est.ar&&est.ar.pronto&&pintaRem(),5100)},
 sono:()=>edita_h({acao:'desligar',passo:60,sono:1,em:tEd&&tEd.sono?tEd.em%420+60:60}),
 timer:()=>{const L=Object.keys(est.ar.horarios).sort(),i=tEd&&!tEd.sono?L.indexOf(tEd.acao)+1:0;edita_h(L[i]?{acao:L[i],passo:60,em:60}:null)},
 hmais:()=>tEd?soma_h(1):avisa('Toque primeiro em TIMER ou COMFORT SLEEP.'),hmenos:()=>tEd?soma_h(-1):REM.hmais(),
 set:()=>tEd?confirma_h():REM.hmais(),
 cancela:async()=>{if(tEd)return edita_h(null);const L=Object.keys(est.ar.horarios).filter(k=>est.ar.horarios[k]);if(!L.length)return avisa('Nenhum horário marcado.');for(const acao of L)await marca({acao,cancelar:true},'Cancelando…')},
 ton:()=>hs_h('ligar'),toff:()=>hs_h('desligar')};
/* como no Hisense: um toque comeca, as setas mudam, outro toque confirma. Se ja tem horario, o toque cancela */
function hs_h(acao){if(tEd&&tEd.acao===acao)return confirma_h();if(est.ar.horarios[acao])return marca({acao,cancelar:true},'Cancelando…');edita_h({acao,passo:30,em:60})}
const SEMPRE=['pw','ambiente','sono','timer','hmais','hmenos','set','cancela','ton','toff','mais','menos'];
$$('[data-r]').forEach(b=>b.onclick=()=>{const k=b.dataset.r;if(!est.ar||!est.ar.pronto)return;if(k!=='pw')vibra();if(!est.ar.ligado&&!SEMPRE.includes(k))return avisa('Ligue o ar primeiro.');(REM[k]||(()=>ar(k,!est.ar[k])))()});
function pintaRem(){const id=original();if(id!=='arlg'&&id!=='arhs')return;const a=est.ar,cx=$('v-'+id),g=v=>v==null?'–':String(v).replace('.',',')+'°',H=a.horarios||{};
  if(mudou('rem',est.ativo)){pend={};tEd=null;verAmb=0}
  const tem={sono:'desligar'in H,timer:Object.keys(H).length,set:Object.keys(H).length,hmais:Object.keys(H).length,hmenos:Object.keys(H).length,cancela:Object.keys(H).length,ton:'ligar'in H,toff:'desligar'in H,jato:a.ventos.includes('POWER'),smart:a.modos.includes('AUTO'),modo:a.modos.length,vento:a.ventos.length,ambiente:a.ambiente!=null};
  const liga={jato:a.vento==='POWER',smart:a.modo==='AUTO',ton:!!H.ligar,toff:!!H.desligar,timer:!!(H.ligar||H.desligar),luz:a.luz===false};
  cx.querySelectorAll('[data-r]').forEach(b=>{const k=b.dataset.r;b.classList.toggle('sem',!(k in tem?tem[k]:!['economia','silencio','rapido','dormir','vertical','lados','luz'].includes(k)||a[k]!=null));
    const v=k in liga?liga[k]:['economia','silencio','rapido','dormir','vertical','lados'].includes(k)?!!a[k]:null;if(v!=null)b.setAttribute('aria-pressed',(a.ligado||['ton','toff','timer'].includes(k))&&v)});
  const poe=(k,t)=>{const e=cx.querySelector(`[data-v=${k}]`);if(e.textContent!==t)e.textContent=t},m=pend.modo??a.modo,v=pend.vento??a.vento,amb=verAmb>Date.now(),d=new Date();
  cx.querySelector('.visor').classList.toggle('ed',!!tEd);poe('erro',a.erro||a.recado||'');
  if(tEd){const f=new Date(Date.now()+tEd.em*60000);poe('modo',tEd.acao==='ligar'?'LIGAR':'DESLIGAR');poe('vento','');poe('alvo',horas(tEd.em));poe('lado','às '+dois(f.getHours())+':'+dois(f.getMinutes()));
    poe('base',a.pelo_celular?'▲▼ mudam o tempo. Toque de novo em '+(tEd.acao==='ligar'?'TIMER ON':'TIMER OFF')+' para confirmar.':'▲▼ do SET UP mudam o tempo. SET confirma.');return}
  poe('modo',a.ligado?MODOS[m]||m||'':'Desligado');poe('vento',a.ligado&&v?'Vento '+(VENTOS[v]||v).toLowerCase():'');
  poe('alvo',amb?g(a.ambiente):a.ligado?g(alvoLocal??a.alvo):'– –');poe('lado',amb?'Ambiente':(id==='arhs'&&a.ambiente!=null?'Ambiente '+g(a.ambiente)+'\n':'')+dois(d.getHours())+':'+dois(d.getMinutes()));
  poe('base',[...(a.ligado?[['economia','Economia'],['silencio','Silencioso'],['rapido','Super'],['dormir','Dormir'],['vertical','Oscila ↕'],['lados','Oscila ↔']].filter(c=>a[c[0]]).map(c=>c[1]):[]),...['ligar','desligar'].filter(k=>H[k]).map(k=>(k==='ligar'?'Liga às ':'Desliga às ')+quando(H[k]))].join(' · '))}

/* horario do ar */
let hAcao='desligar',hOcup=false;
const minutos=()=>{const d=new Date();return d.getHours()*60+d.getMinutes()},dois=n=>String(n).padStart(2,'0');
function quando(h){if(h.relogio!=null)return dois(Math.floor(h.relogio/60))+':'+dois(h.relogio%60);
  const d=new Date(Math.round(h.fim/60)*60000);return dois(d.getHours())+':'+dois(d.getMinutes())+(d.toDateString()===new Date().toDateString()?'':' de amanhã')}
async function marca(d,txt){if(hOcup)return;hOcup=true;pintaHora();if(!est.ar.pelo_celular){avisa(txt);clearTimeout(tAv)}
  try{await manda('horario',d)}finally{hOcup=false;await le();pintaHora()}}
for(const h of[1,2,3,4,6,8]){const b=document.createElement('button');b.textContent=h+' h';b.onclick=()=>{vibra();marca({acao:hAcao,em:h*60,agora:minutos()},'Marcando no ar…')};$('hEm').append(b)}
$$('[data-h]').forEach(b=>b.onclick=()=>{vibra();hAcao=b.dataset.h;pintaHora()});
/* o relogio do Android ficava cortado na tela */
for(const[id,n,p]of[['hh',24,1],['hm',60,1]])for(let i=0;i<n;i+=p)$(id).append(new Option(dois(i),i));
{const n=(Math.floor(minutos()/30)+1)*30%1440;$('hh').value=Math.floor(n/60);$('hm').value=n%60}
$('fHora').onsubmit=e=>{e.preventDefault();vibra();const h=+$('hh').value,m=+$('hm').value;
  marca({acao:hAcao,relogio:h*60+m,agora:minutos()},'Marcando no ar…')};
function pintaHora(){const H=est&&est.ar&&est.ar.horarios||{},ac=['desligar','ligar'].filter(k=>k in H);
  $('arHora').hidden=!ac.length;if(!ac.length)return;if(!ac.includes(hAcao))hAcao=ac[0];
  $('hAcao').hidden=ac.length<2;$$('[data-h]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.h===hAcao));
  const pc=!!est.ar.pelo_celular;$('hRec').textContent=est.ar.recado||'';$('hRec').hidden=!est.ar.recado;
  $('hNota').textContent=pc?'Quem manda na hora é este celular: deixe-o ligado, com internet e com o Termux aberto. Vale uma vez.':'O horário fica gravado no ar e funciona mesmo com o celular desligado.';
  $('hTit').textContent=(hAcao==='ligar'?'Ligar':'Desligar')+' daqui a:';$('hh').setAttribute('aria-label','Hora para '+hAcao);$('hm').setAttribute('aria-label','Minutos para '+hAcao);
  $$('#hEm button,#hBt,#hMarcas button').forEach(b=>b.disabled=hOcup);
  const L=ac.filter(k=>H[k]).map(k=>[k,(k==='ligar'?'Liga às ':'Desliga às ')+quando(H[k])]);
  if(mudou('hMarcas',L))$('hMarcas').replaceChildren(...L.map(([k,t])=>bt(t,()=>marca({acao:k,cancelar:true},'Cancelando…'),'Toque para cancelar')))}

const recusa=m=>/too many/i.test(m)?'A TV bloqueou novos pedidos por enquanto. Tire a TV da tomada por 1 minuto, ligue e toque em “Tentar de novo”.':TX.negado[1]+(m?' Resposta da TV: '+m:'');
const TX={
 conectando:['Conectando','Falando com a TV.'],
 autorizar:['Autorize na TV','Apareceu um pedido de conexão na tela da TV. Aceite usando o controle dela. Isso só acontece na primeira vez.'],
 negado:['A TV recusou a conexão','Toque em “Tentar de novo” e aceite o pedido que aparecer na tela da TV.'],
 desligada:['TV desconectada','Ligue no botão vermelho.'],
 semRoku:['Roku desconectado','Confira a tomada e o Wi-Fi dele.'],
 ar:['Lendo o ar-condicionado','Leva alguns segundos.'],arErro:['Não consegui falar com o ar','']};
function mostra(v){const cx=$('vozBox'),lar=$(v==='voz'?'v-voz':'v-aparelhos');if(cx.parentNode!==lar)v==='voz'?lar.querySelector('.topo').after(cx):lar.prepend(cx);['espera','controle',...REMS,'numeros','apps','texto','ar','luz','emissor','aparelhos','editar','adicionar','conta','hisense','elgin','voz','ajustes'].forEach(x=>$('v-'+x).hidden=x!==v)}
function pinta(){if(!est||parado)return;
  const s=est.tipo==='tv'&&est.tv?est.tv.situacao:'',arOk=est.tipo==='ar'&&est.ar&&est.ar.pronto,luz=est.tipo==='ir'&&!!est.ir;
  const d=est.aparelhos.find(x=>x.id===est.ativo);
  $('nome').textContent=d?d.nome:'Controle de Casa';
  document.body.classList.toggle('on',s==='conectada'||(arOk&&est.ar.ligado&&!est.ar.erro));
  $('sit').textContent=luz?(est.ir.erro?'Sem resposta':'Pronta'):est.tipo==='ar'?(arOk?(est.ar.erro?'Sem resposta':est.ar.ligado?'Ligado':'Desligado'):est.ar&&est.ar.erro?'Sem resposta':'Conectando'):({conectando:'Conectando',autorizar:'Aguardando você aceitar',negado:'Recusada',conectada:'Conectada',desligada:'Sem conexão'}[s]||'Nenhum aparelho');
  $('energia').hidden=!((s==='conectada'||s==='desligada')&&est.tv.energia!==false||arOk);if(!est.tv)$('alerta').hidden=true;$('engrenagem').hidden=false;$('mic').hidden=!est.ativo;
  pintaAjustes();pintaLista();if(est.tv)pintaTV();if(arOk){pintaAr();pintaRem()}if(luz)pintaLuz();
  let v=folha;
  if((!v||v==='aparelhos')&&!est.aparelhos.length)v='adicionar';
  const ini=['aparelhos','adicionar','editar','conta','hisense','elgin','emissor'].includes(v)||(v==='ajustes'&&antesAj);document.body.classList.toggle('ini',!!ini);
  $('troca').setAttribute('aria-label',ini?'Início':'Voltar');document.body.classList.toggle('dentro',!ini&&(!!folha||emAba()));guarda();
  if(ini){$('nome').textContent='Controle de Casa';$('sit').textContent=est.casa||'Todos os aparelhos';$('energia').hidden=$('mic').hidden=true}
  if(!v){if(A_VISTA.includes(s))v=aba;else if(arOk)v='ar';else if(luz)v='luz';else{v='espera';const k=est.tipo==='ar'?(est.ar&&est.ar.erro?'arErro':'ar'):s;const t=TX[k]||TX.conectando;$('cT').textContent=t[0];$('cP').textContent=k==='arErro'?est.ar.erro:k==='negado'?est.tv.recado||recusa(est.tv.motivo):t[1];$('cTentar').hidden=!['negado','arErro'].includes(k)}}
  const sem=!folha&&s==='desligada',tx=est.tv&&est.tv.energia===false?TX.semRoku:TX.desligada;$('semTV').hidden=!sem;if(sem){$('semT').textContent=tx[0];$('semP').textContent=est.tv.alerta?'':tx[1]}
  const org=original(),era=remNaTela();if(org&&v==='numeros')v=aba='controle';if(org&&(v==='controle'||v==='ar'))v=org;
  const tem=!!d&&d.modelo!=null&&(v==='controle'||v==='ar'||REMS.includes(v));$('modelo').hidden=!tem;
  if(tem&&mudou('modelo',[est.ativo,org,est.tipo])){$('modelo').querySelector('use').setAttribute('href',proximo()?'#i-teclas':'#i-roda');$('modelo').setAttribute('aria-label',!proximo()?'Trocar para o controle simples':proximo()==='magic'?'Trocar para o controle com a roda':'Trocar para o controle igual ao '+(est.tipo==='ar'?'do ar':'da TV'))}
  if(mudou('largura',[$('nome').textContent,$('troca').offsetWidth,document.body.className])){const c=$('troca').classList;c.remove('longo');c.toggle('longo',$('nome').scrollWidth>$('nome').clientWidth)}
  if($('troca').classList.contains('longo'))$('nome').textContent=$('nome').textContent.replace(/^Ar[- ]condicionado (?=\S)/i,'Ar ');
  /* o comodo so aparece se couber e se o nome ja nao disser */
  if(d&&d.comodo&&!ini){const so=$('sit').textContent;if(!d.nome.toLowerCase().includes(d.comodo.toLowerCase())){$('sit').textContent=d.comodo+' · '+so;if($('sit').scrollWidth>$('sit').clientWidth)$('sit').textContent=so}}
  $('nav').querySelector('[data-aba=numeros]').hidden=!!org;$('nav').classList.toggle('tres',!!org);
  mostra(v);$('nav').hidden=!A_VISTA.includes(s)||!!folha;if(remNaTela()!==era)topo();
  $$('nav button').forEach(b=>b.dataset.aba===(REMS.includes(v)?'controle':v)?b.setAttribute('aria-current','page'):b.removeAttribute('aria-current'))}
/* o programa so conhece os apps com a TV ligada: guarda os ultimos para o controle aparecer completo sem ela */
function lembraApps(){const t=est.tv,k='apps:'+est.ativo;if(!t||!A_VISTA.includes(t.situacao))return;
  try{if(t.apps.length){if(mudou('lembra',[k,t.apps,t.entradas]))localStorage.setItem(k,JSON.stringify([t.apps,t.entradas]))}
    else{const g=JSON.parse(localStorage.getItem(k));if(g){t.apps=g[0];if(!t.entradas.length)t.entradas=g[1]}}}catch(e){}}
async function le(){try{const n=await(await fetch('/api/estado')).json();if(est&&n.versao!==est.versao){location.reload();return}
    est=n;lembraApps();if(parado){parado=fechei=false;$('v-espera').querySelector('[data-ir]').hidden=false}pinta()}
  catch(e){parado=true;document.body.classList.remove('on');$('sit').textContent='Programa parado';$('cT').textContent=fechei?'Tudo fechado':'O programa parou';$('cP').textContent=(fechei?'Para usar de novo, abra':'Abra')+' o Termux, digite controle e toque em Enter.';
    $('semTV').hidden=$('nav').hidden=$('energia').hidden=$('modelo').hidden=$('mic').hidden=$('engrenagem').hidden=$('cTentar').hidden=true;$('v-espera').querySelector('[data-ir]').hidden=true;mostra('espera')}}
let tm;(async function laco(){clearTimeout(tm);if(!document.hidden)await le();tm=setTimeout(laco,1000)})();
document.addEventListener('visibilitychange',()=>{if(!document.hidden)le()});
</script>
</body>
</html>
"""

ICONE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">'
         '<rect width="128" height="128" rx="28" fill="#17191c"/>'
         '<rect x="42" y="16" width="44" height="96" rx="20" fill="#383d44"/>'
         '<circle cx="64" cy="58" r="14" fill="#f3f1ec"/>'
         '<circle cx="64" cy="31" r="5" fill="#ff6157"/></svg>')

# Fica no navegador e cuida dos avisos do relogio. A resposta falada vira um pedido igual ao do microfone da tela
# inicial, e o aviso de cada ar tem um botao so, que liga e desliga.
AVISOS = """
const CONVITE='Responda falando. Exemplo: liga o ar da sala.';
const mostra=(d,body,silent)=>registration.showNotification(d.nome||'Controle de Casa',{body,data:d,tag:d.tag,silent:!!silent,renotify:!silent,
  icon:d.nome?'/energia.png':'/aviso.png',badge:'/marca.png',lang:'pt-BR',actions:[d.nome?{action:'alternar',title:'Ligar ou desligar',icon:'/botao.png'}
    :{action:'falar',type:'text',title:'Falar',placeholder:'Diga um pedido'}]});
const acha=tag=>registration.getNotifications(tag&&{tag});
const fazendo=new Set(),vez={};
async function pede(d,caminho,corpo,espera){
  /* o pedido pode demorar, como ligar a TV: mostra que chegou */
  const demora=setTimeout(()=>mostra(d,espera,true),1200);let diz;
  try{const r=await fetch('/api/'+caminho,{method:'POST',headers:{'Content-Type':'application/json','X-Controle':'1'},body:JSON.stringify(corpo)});
    const j=await r.json();diz=r.ok?j.aviso||'Feito':j.erro||'Não deu. Tente de novo.'}
  catch(e){diz='O programa parou. No celular, abra o Termux e digite: controle'}
  clearTimeout(demora);await mostra(d,diz)}
function fala(d,t){const h=new Date();return pede(d,'falar',{texto:t,agora:h.getHours()*60+h.getMinutes(),central:true},'Fazendo: '+t)}
/* dois toques seguidos valem por um: senao o segundo desfaria o primeiro */
async function alterna(d){if(fazendo.has(d.tag))return;fazendo.add(d.tag);
  try{await pede(d,'alternar',{id:d.tag},'Fazendo…')}finally{fazendo.delete(d.tag)}}
async function abre(){const c=(await clients.matchAll({type:'window'}))[0];if(c)await c.focus();else await clients.openWindow('/')}
self.oninstall=()=>self.skipWaiting();
/* espera a tela ser bloqueada: com o celular em uso, o aviso pode nao ir para o relogio */
async function volta(d){const eu=vez[d.tag]=(vez[d.tag]||0)+1;await new Promise(r=>setTimeout(r,8000));
  if(eu===vez[d.tag]&&!(await acha(d.tag)).length)await mostra(d,d.nome?'Toque para ligar ou desligar.':CONVITE)}
/* chega a lista dos avisos que devem existir */
async function acerta(l){for(const t in vez)vez[t]++;
  for(const n of await acha())if(!l.some(d=>d.tag===n.tag&&(d.nome||'Controle de Casa')===n.title))n.close();
  await Promise.all(l.map(volta))}
self.onmessage=e=>{if(Array.isArray(e.data))e.waitUntil(acerta(e.data))};
/* so acontece quando a pessoa apaga o aviso. Ele volta sozinho, para nao precisar do celular; quem tira e a chave dos ajustes */
self.onnotificationclose=e=>e.waitUntil(volta(e.notification.data||{tag:'relogio'}));
self.onnotificationclick=e=>{const d=e.notification.data||{tag:'relogio'},t=(e.reply||'').trim().slice(0,300);
  e.waitUntil(e.action==='alternar'?alterna(d):e.action!=='falar'?abre():t?fala(d,t):mostra(d,'Não ouvi nada. '+CONVITE))};
"""


@functools.lru_cache(None)
def figura(qual):
    """Os icones dos avisos em PNG, porque avisos nao aceitam SVG.

    aviso: o controle. marca: so o contorno dele, em branco. energia: o botao vermelho. botao: o mesmo, sem fundo.
    """
    n = 96 if qual in ("marca", "botao") else 144
    beira = lambda q: max(0, min(1, q * n / 128 + .5))

    def dentro(x, y, a, b, c, d, r):        # 0 a 1: quanto o ponto esta dentro do retangulo redondo
        dx, dy = max(a + r - x, x - c + r, 0), max(b + r - y, y - d + r, 0)
        return beira(r - (dx * dx + dy * dy) ** .5)

    def simbolo(x, y):                      # o circulo aberto em cima e o traco
        anel = beira(6 - abs(((x - 64) ** 2 + (y - 68) ** 2) ** .5 - 34))
        if y < 68:
            anel = min(anel, beira(abs(x - 64) - 16))
        return max(anel, dentro(x, y, 58, 24, 70, 66, 6))
    formas = [((42, 16, 86, 112, 20), (56, 61, 68)), ((50, 44, 78, 72, 14), (243, 241, 236)), ((59, 26, 69, 36, 5), (255, 97, 87))]
    linhas = bytearray()
    for j in range(n):
        linhas.append(0)
        for i in range(n):
            x, y = (i + .5) * 128 / n, (j + .5) * 128 / n
            if qual in ("marca", "botao"):  # sem fundo, e um pouco maior
                x, y = 64 + (x - 64) * .8, 64 + (y - 64) * .8
                cor, q = ((255, 97, 87), simbolo(x, y)) if qual == "botao" else \
                    ((255, 255, 255), dentro(x, y, *formas[0][0]) * (1 - dentro(x, y, *formas[1][0])))
                linhas += bytes(cor + (int(255 * q),))
                continue
            cor = (23, 25, 28)
            for q, c in [(simbolo(x, y), (255, 97, 87))] if qual == "energia" else [(dentro(x, y, *f), c) for f, c in formas]:
                cor = tuple(round(v + (w - v) * q) for v, w in zip(cor, c))
            linhas += bytes(cor + (int(255 * dentro(x, y, 0, 0, 128, 128, 28)),))

    def parte(tipo, dados):
        return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))
    return (b"\x89PNG\r\n\x1a\n" + parte(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + parte(b"IDAT", zlib.compress(bytes(linhas), 9)) + parte(b"IEND", b""))


WEBMANIFESTO = json.dumps({
    "name": "Controle de Casa", "short_name": "Controle de Casa", "start_url": "/",
    "display": "standalone", "background_color": "#17191c", "theme_color": "#17191c",
    "icons": [{"src": "/icone.svg", "sizes": "any", "type": "image/svg+xml"}],
})


# --------------------------------------------------------------- Servidor

def numero(d, chave, limite):
    v = d.get(chave, 0)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        raise Falha("Pedido inválido.")
    return int(max(-limite, min(limite, v)))


def texto_de(d, chave):
    v = d.get(chave)
    if not isinstance(v, str) or not v or len(v) > 2000:
        raise Falha("Pedido inválido.")
    return v


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    gerente = None
    fechando_tudo = False

    def handle_error(self, request, client_address):
        # A pagina fechou no meio de uma resposta: nada a fazer.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class Pedido(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, *a):
        pass

    def _responder(self, codigo, corpo, tipo="application/json; charset=utf-8"):
        dados = corpo if isinstance(corpo, bytes) else corpo.encode("utf-8") if isinstance(corpo, str) else json.dumps(corpo).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(dados)

    def _de_casa(self):
        """So aceita a propria pagina, para nenhum site mandar comandos a TV."""
        porta = self.server.server_address[1]
        return self.headers.get("Host") in ("127.0.0.1:%d" % porta, "localhost:%d" % porta)

    def do_GET(self):
        if not self._de_casa():
            return self._responder(403, {"erro": "Acesso negado."})
        rota = self.path.split("?")[0]
        if rota == "/":
            self._responder(200, PAGINA, "text/html; charset=utf-8")
        elif rota == "/icone.svg":
            self._responder(200, ICONE, "image/svg+xml")
        elif rota == "/avisos.js":
            self._responder(200, AVISOS, "text/javascript; charset=utf-8")
        elif rota in ("/aviso.png", "/marca.png", "/energia.png", "/botao.png"):
            self._responder(200, figura(rota[1:-4]), "image/png")
        elif rota == "/manifesto.json":
            self._responder(200, WEBMANIFESTO, "application/manifest+json")
        elif rota == "/api/icone":
            q = urllib.parse.parse_qs(self.path.partition("?")[2])
            tv = self.server.gerente.tvs.get(q.get("tv", [""])[0])
            r = tv.icone(q.get("app", [""])[0]) if tv else None
            if not r:
                return self._responder(404, {"erro": "Sem ícone."})
            self.send_response(200)
            for k, v in (("Content-Type", r[1]), ("Content-Length", str(len(r[0]))),
                         ("Cache-Control", "private, max-age=86400"), ("X-Content-Type-Options", "nosniff")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(r[0])
        elif rota == "/api/estado":
            self._responder(200, self.server.gerente.estado())
        else:
            self._responder(404, {"erro": "Não encontrado."})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > 2 * 1024 * 1024 or not self._de_casa() or self.headers.get("X-Controle") != "1":
            self.close_connection = True
            return self._responder(403, {"erro": "Acesso negado."})
        bruto = self.rfile.read(n)
        g, aviso = self.server.gerente, None
        USO.marcar()
        try:
            d = json.loads(bruto or b"{}")
            if not isinstance(d, dict):
                raise Falha("Pedido inválido.")
            c = self.path[5:] if self.path.startswith("/api/") else ""
            if c == "botao":
                g.tv().botao(d.get("nome"))
            elif c == "mover":
                g.tv().mover(numero(d, "dx", 2000), numero(d, "dy", 2000))
            elif c == "rolar":
                g.tv().rolar(numero(d, "dy", 100))
            elif c == "clique":
                g.tv().clicar()
            elif c == "app":
                g.tv().abrir(texto_de(d, "id"))
            elif c == "canal":
                g.tv().canal(texto_de(d, "numero"))
            elif c == "entrada":
                g.tv().trocar_entrada(texto_de(d, "id"))
            elif c == "texto":
                g.tv().texto(texto_de(d, "texto"))
            elif c == "apagar":
                g.tv().apagar(max(1, numero(d, "n", 100)))
            elif c == "confirmar":
                g.tv().confirmar_texto()
            elif c == "energia":
                aviso = g.tv().energia()
            elif c == "tentar":
                if (g.cfg.ativo or "").startswith("ir:"):
                    pass
                elif (g.cfg.ativo or "").startswith("ar:"):
                    conta = g.conta(g.ar())     # a busca completa na rede so acontece a pedido
                    conta.atualizar(g.ar(), 0, completa=True) if conta is g.el else conta.atualizar(g.ar(), 5)
                else:
                    g.tv().tentar()
            elif c == "paleta":
                g.mexer_paleta(g.ar(), 3 if d.get("mais") is True else 1)
            elif c == "ar":
                g.conta(g.ar()).comandar(g.ar(), d.get("acao"), d.get("valor"))
            elif c == "luz":
                g.ir.luz(g.luz(), d.get("tecla"))
            elif c == "luz_codigos":
                g.outro_codigo()
            elif c == "ir_conectar":
                g.conectar_emissor(texto_de(d, "codigo"), str(d.get("ip") or ""))
            elif c == "lg_conectar":
                g.conectar_lg(texto_de(d, "token"))
            elif c == "hs_conectar":
                g.conectar_hisense(texto_de(d, "email"), texto_de(d, "senha"))
            elif c == "el_conectar":
                g.conectar_elgin(texto_de(d, "id"), texto_de(d, "segredo"))
            elif c == "el_sair":
                g.sair_elgin()
            elif c == "hs_sair":
                g.sair_hisense()
            elif c == "lg_sair":
                g.sair_lg()
            elif c == "procurar":
                g.procurar(completa=d.get("completa") is True)
            elif c == "adicionar":
                g.adicionar(texto_de(d, "ip"))
            elif c == "selecionar":
                g.selecionar(texto_de(d, "id"))
            elif c == "falar":
                aviso = g.voz.fazer(texto_de(d, "texto"), d.get("agora"), d.get("central") is True)
            elif c == "alternar":
                aviso = g.alternar(texto_de(d, "id"))
            elif c == "horario":
                acao = d.get("acao")
                if acao not in ("ligar", "desligar"):
                    raise Falha("Escolha ligar ou desligar.")
                if d.get("cancelar"):
                    g.conta(g.ar()).desmarcar(g.ar(), acao)
                    aviso = "Horário cancelado"
                else:
                    fim = g.conta(g.ar()).marcar(g.ar(), acao, d.get("em"), d.get("relogio"), d.get("agora"))
                    aviso = "O ar %s às %s" % ("liga" if acao == "ligar" else "desliga", relogio(fim))
            elif c == "editar":
                g.editar(texto_de(d, "id"), *(str(d.get(k) or "") for k in ("nome", "comodo", "casa")))
            elif c == "modelo":
                g.mudar_modelo(texto_de(d, "id"), str(d.get("modelo") or ""))
            elif c == "casa":
                g.ver_casa(str(d.get("nome") or ""))
            elif c == "remover":
                g.remover(texto_de(d, "id"))
            elif c == "ajustes":
                g.cfg.mudar_ajustes(d)
            elif c in ("atualizar", "atualizar_arquivo"):
                codigo = baixar_atualizacao() if c == "atualizar" else str(d.get("codigo") or "")
                aviso, trocou = aplicar_atualizacao(codigo)
                if trocou:
                    threading.Thread(target=reiniciar, daemon=True).start()
            elif c == "internet":
                if not abrir_internet() or not esperar(internet_aberta, 8):
                    raise Falha("Não consegui abrir a Internet de Casa.")
            elif c == "fora":
                if d.get("endereco") is not None:
                    g.cfg.fora = endereco_de_fora(texto_de(d, "endereco"))
                    g.cfg.salvar()
                chamar_de_fora(g.cfg.fora)
            elif c == "fechar_tudo":
                fechar_internet()
                self.server.fechando_tudo = True
                threading.Timer(0.5, self.server.shutdown).start()
            elif c == "sair":
                threading.Thread(target=self.server.shutdown, daemon=True).start()
            else:
                return self._responder(404, {"erro": "Comando desconhecido."})
        except Falha as e:
            return self._responder(409, {"erro": str(e)})
        except ValueError:
            return self._responder(400, {"erro": "Pedido inválido."})
        self._responder(200, {"ok": True, "aviso": aviso})


# ------------------------------------------------------------------ Termux

def instalar_no_termux():
    """Guarda o programa na pasta do Termux e cria o comando curto 'controle'."""
    casa, eu = arquivo_instalado(), os.path.abspath(__file__)
    atalho = os.path.join(os.environ["PREFIX"], "bin", "controle")
    try:
        if eu != casa:
            try:
                with open(casa, encoding="utf-8") as f:
                    instalada = numero_versao(f.read())
            except OSError:
                instalada = None
            if instalada and instalada > numero_versao('VERSAO = "%s"' % VERSAO):
                # Um download antigo nunca desfaz uma atualizacao.
                os.execv(sys.executable, [sys.executable, casa] + sys.argv[1:])
            shutil.copyfile(eu, casa)
        with open(atalho, "w") as f:
            f.write('#!%s/bin/sh\nexec python "$HOME/controle-lg.py" "$@"\n' % os.environ["PREFIX"])
        os.chmod(atalho, 0o755)
        return True
    except OSError:
        return False


def rodar_comando(*cmd):
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError:
        pass


def abrir_pagina(url):
    if NO_TERMUX:
        rodar_comando("termux-open-url", url)
    elif not os.environ.get("CONTROLE_SEM_NAVEGADOR"):
        import webbrowser
        webbrowser.open(url)


def arquivo_internet():
    """Onde esta a ferramenta Internet de Casa neste celular, ou None."""
    lugares = [os.path.expanduser(os.environ.get("CONTROLE_INTERNET", "~/internet-de-casa.py"))]
    if NO_TERMUX:
        # O comando 'internet' guarda o lugar certo, se o arquivo estiver em outra pasta.
        try:
            with open(os.path.join(os.environ["PREFIX"], "bin", "internet")) as f:
                lugares = re.findall(r'"(/[^"]+\.py)"', f.read()) + lugares
        except OSError:
            pass
    return next((a for a in lugares if os.path.isfile(a)), None)


def internet_aberta():
    try:
        socket.create_connection(("127.0.0.1", PORTA_INTERNET), timeout=1).close()
        return True
    except OSError:
        return False


def esperar(condicao, segundos):
    fim = time.time() + segundos
    while not condicao():
        if time.time() > fim:
            return False
        time.sleep(0.2)
    return True


def abrir_internet():
    """Liga a Internet de Casa junto, se ela existir e ainda estiver fechada."""
    arquivo = arquivo_internet()
    if not arquivo:
        return False
    if not internet_aberta():
        rodar_comando(sys.executable, arquivo, "--sem-abrir")
    return True


def tailscale_ligado():
    """Este celular esta na rede privada do Tailscale? So olha o tunel: o 4G tambem usa a faixa 100.64."""
    try:
        import fcntl                # nao existe no Windows
    except ImportError:
        return None
    for n in range(5):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                r = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", b"tun%d" % n))
            except OSError:
                continue
        if ipaddress.ip_address(r[20:24]) in REDE_TAILSCALE:
            return True
    return False


def endereco_de_fora(texto):
    """Aceita o endereco colado inteiro, como aparece no celular que vigia."""
    m = re.fullmatch(r"(?:http://)?(\d+\.\d+\.\d+\.\d+)(?::(\d{1,5}))?/?", texto.strip())
    try:
        if m and ipaddress.ip_address(m.group(1)) in REDE_TAILSCALE and 0 < int(m.group(2) or PORTA_FORA) < 65536:
            return "http://%s:%s/" % (m.group(1), m.group(2) or PORTA_FORA)
    except ValueError:
        pass
    raise Falha("Esse endereço não parece certo. Ele começa com 100 e aparece na Internet de Casa do celular que fica em casa.")


OUTRA_COISA = "Nesse endereço não está a Internet de Casa. Confira o endereço."
FORA_DESLIGADO = "O Tailscale está desligado neste celular. Abra o aplicativo dele, ligue e tente de novo."
FORA_FECHADA = ("O celular que fica em casa está conectado, mas a Internet de Casa está fechada nele. "
                "Nele, abra o Termux e digite: internet")
FORA_MUDO = ("O celular que fica em casa não respondeu. Confira se ele está ligado, carregando, no Wi-Fi e com o "
             "Tailscale conectado. Se ele reiniciou, abra de novo nele o Tailscale e o Termux.")


def chamar_de_fora(url):
    """Ve se o celular que fica em casa atende. Se nao, diz de que lado esta o problema."""
    if not url:
        raise Falha("Falta o endereço do celular que fica em casa.")
    ligado = tailscale_ligado()
    recusou = False
    try:
        # O primeiro contato pelo Tailscale pode demorar; sem ele, nao adianta esperar.
        with urllib.request.urlopen(url, timeout=4 if ligado is False else 10) as r:
            if "Internet de Casa" in r.read(500000).decode("utf-8", "replace"):
                return
        raise Falha(OUTRA_COISA)
    except urllib.error.HTTPError:
        raise Falha(OUTRA_COISA)
    except (OSError, ValueError) as e:
        recusou = isinstance(getattr(e, "reason", e), ConnectionRefusedError)
    raise Falha(FORA_DESLIGADO if ligado is False else FORA_FECHADA if recusou else FORA_MUDO)


def fechar_internet():
    try:
        urllib.request.urlopen(urllib.request.Request(
            "http://127.0.0.1:%d/api/sair" % PORTA_INTERNET, b"{}", {"X-Internet": "1"}), timeout=3).close()
    except (OSError, ValueError):
        pass


def ja_aberto(url):
    """True se este programa ja esta rodando. Fecha uma versao diferente."""
    try:
        with urllib.request.urlopen(url + "api/estado", timeout=2) as r:
            versao = json.load(r)["versao"]
    except Exception:
        return False
    if versao == VERSAO:
        return True
    try:
        urllib.request.urlopen(urllib.request.Request(
            url + "api/sair", b"{}", {"X-Controle": "1"}), timeout=2).close()
    except OSError:
        pass
    time.sleep(1)
    return False


def main():
    args = sys.argv[1:]
    if "--testar" in args:
        return
    if "--voltar" in args:
        destino = arquivo_instalado()
        if not os.path.exists(destino + ".anterior"):
            sys.exit("Nao ha versao anterior guardada.")
        os.replace(destino + ".anterior", destino)
        os.execv(sys.executable, [sys.executable, destino])
    if "--esquecer" in args:
        try:
            os.remove(ARQ_CONFIG)
        except OSError:
            pass
        print("Tudo apagado.")
    ip = next((a for a in args if re.fullmatch(r"\d+(\.\d+){3}", a)), None)
    url = "http://127.0.0.1:%d/" % PORTA
    comando = instalar_no_termux() if NO_TERMUX else False
    if "--controle" in args:
        try:
            os.remove(ARQ_EMISSOR)
        except OSError:
            pass
    elif "--emissor" in args or os.path.exists(ARQ_EMISSOR):
        return ser_emissor()
    internet = abrir_internet()
    if ja_aberto(url):
        print("O controle ja esta aberto em " + url)
        return abrir_pagina(url)
    try:
        servidor = Servidor(("127.0.0.1", PORTA), Pedido)
    except OSError:
        sys.exit("A porta %d esta ocupada por outro programa." % PORTA)
    try:
        servidor.gerente = Gerente(ip)
    except Falha as e:
        sys.exit(str(e))
    print("\n  Controle de Casa aberto em  %s\n" % url)
    if internet:
        print("  Internet de Casa aberta em  http://127.0.0.1:%d/\n" % PORTA_INTERNET)
    print("  Deixe esta janela aberta enquanto usa.")
    print("  Para fechar: Ajustes > Fechar tudo")
    if comando:
        print("  Da proxima vez, digite so:  controle\n")
    if NO_TERMUX:
        rodar_comando("termux-wake-lock")
    if "--sem-abrir" not in args:
        abrir_pagina(url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        servidor.fechando_tudo = True
        fechar_internet()
    finally:
        servidor.server_close()
        if servidor.fechando_tudo:
            print("\n  Tudo fechado. Para abrir de novo, digite:  controle\n")
            esperar(lambda: not internet_aberta(), 5)
        # O celular so pode voltar a dormir se a Internet de Casa tambem fechou.
        if NO_TERMUX and not internet_aberta():
            rodar_comando("termux-wake-unlock")


if __name__ == "__main__":
    main()
