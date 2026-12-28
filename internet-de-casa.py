#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Internet de Casa - mede a internet de casa, mostra quem esta na rede e bloqueia aparelhos.

Roda no Termux (Android) com Python 3.8 ou mais novo, sem instalar mais nada.
So mede quando o celular esta no Wi-Fi de casa. A pagina so abre neste aparelho
e as medicoes e o acesso ao modem ficam guardados so nele. Se a pessoa ligar o modo vigia, a pagina
abre tambem na rede privada do Tailscale, com senha. Nunca abre para o Wi-Fi nem para a internet.

Uso:
  python internet-de-casa.py              abre a ferramenta
  python internet-de-casa.py --voltar     volta para a versao anterior
  python internet-de-casa.py --esquecer   apaga as medicoes, a casa salva e o acesso ao modem
"""

import hashlib
import hmac
import http.client
import ipaddress
import json
import os
import random
import re
import secrets
import shutil
import socket
import sqlite3
import ssl
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSAO = "0.5"
PORTA = int(os.environ.get("INTERNET_PORTA", "8770"))
PASTA = os.path.expanduser(os.environ.get("INTERNET_PASTA", "~/.internet-de-casa"))
MODEM = "192.168.0.1"
PORTA_MODEM = 443
ALVOS = (("1.1.1.1", 443), ("8.8.8.8", 443))
INTERFACE = "wlan0"
SERVIDOR_TESTE = "https://speed.cloudflare.com"
URL_ATUALIZACAO = os.environ.get(
    "INTERNET_ATUALIZAR", "https://raw.githubusercontent.com/allisoncta/controle-lg/main/internet-de-casa.py")
NO_TERMUX = "com.termux" in os.environ.get("PREFIX", "")

INTERVALO = 5            # segundos entre medicoes, em casa
INTERVALO_FORA = 30      # fora de casa so confere se voltou, para poupar bateria
FALHAS_PARA_QUEDA = 3    # uma falha isolada nao conta como queda
SEM_MEDIR = 60           # depois desse intervalo, considera que parou de medir
GUARDAR_DIAS = 90
ENTRE_TESTES = 6 * 3600  # intervalo minimo entre testes automaticos de velocidade
LIMITE_BAIXAR = 150e6    # bytes por teste, para nao gastar a franquia
LIMITE_ENVIAR = 60e6
OSCILA_MS = 30           # variacao media que ja atrapalha chamada de video e jogo
OSCILA_FALHAS = 0.03
SAIDA_CURTA = 2 * 3600   # sair do Wi-Fi por menos que isso pode ter sido queda dele
LISTAR_ABERTA = 30       # segundos entre consultas ao modem com a pagina aberta
LISTAR_FECHADA = 600     # o painel do modem e fraco: consultar pouco para nao atrapalhar
ESPERA_TRAVADO = (60, 180, 600)  # quando ele nao responde, espera cada vez mais
LISTAR_VIGIA = 1800      # celular que fica em casa: mais espacado ainda
TESTE_VIGIA = 86400      # e um teste de velocidade por dia
NOVO_POR = 7 * 86400     # tempo em que um aparelho desconhecido leva o aviso "Novo"


class Falha(Exception):
    """Falha ja explicada em portugues, pronta para aparecer na tela."""


# ---------------------------------------------------------------- rede

def ip_de(interface):
    try:
        import fcntl
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            r = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", interface.encode()))
        return socket.inet_ntoa(r[20:24])
    except (ImportError, OSError):
        return None


def ip_wifi():
    """Endereco do celular no Wi-Fi, ou None. Vale mesmo se o Android estiver usando o 4G/5G."""
    return ip_de(INTERFACE)


def ip_privado():
    """Endereco na rede privada do Tailscale, ou None. So olha o tunel: o 4G tambem usa a faixa 100.64."""
    for n in range(5):
        ip = ip_de("tun%d" % n)
        if ip and ipaddress.ip_address(ip) in ipaddress.ip_network("100.64.0.0/10"):
            return ip
    return None


def ip_em_uso():
    """Endereco pelo qual o celular sai para a internet neste momento."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((ALVOS[0][0], 53))
            return s.getsockname()[0]
    except OSError:
        return None


def tempo_de_resposta(endereco, espera=2.0):
    """Milissegundos para o endereco responder, ou None."""
    inicio = time.monotonic()
    try:
        socket.create_connection(endereco, espera).close()
    except ConnectionRefusedError:
        pass  # recusou, mas respondeu
    except OSError:
        return None
    return (time.monotonic() - inicio) * 1000


def contexto_do_modem():
    """O modem usa certificado proprio, entao a conferencia e pela impressao digital salva."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.options |= 0x4  # aceita o TLS antigo de alguns modems (OP_LEGACY_SERVER_CONNECT)
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:
        pass
    return ctx


def identidade_do_modem():
    """Impressao digital do certificado do modem, para nao confundir com outra casa."""
    ctx = contexto_do_modem()
    try:
        with socket.create_connection((MODEM, PORTA_MODEM), 4) as s:
            with ctx.wrap_socket(s) as t:
                return hashlib.sha256(t.getpeercert(True)).hexdigest()
    except (OSError, ValueError):
        return ""


def _pedido(rota, dados=None):
    return urllib.request.Request(SERVIDOR_TESTE + rota, dados, {
        "User-Agent": "Mozilla/5.0 (Android) InternetDeCasa", "Content-Type": "application/octet-stream"})


def _medir_fluxo(tarefa, segundos, limite, linhas=4):
    """Roda a tarefa em paralelo e devolve megabits por segundo, sem contar a arrancada."""
    total, trava, fim = [0], threading.Lock(), threading.Event()
    marcas, erros = [], []

    def somar(n):
        with trava:
            total[0] += n
            marcas.append((time.monotonic(), total[0]))
            if total[0] >= limite:
                fim.set()

    def rodar():
        while not fim.is_set():
            try:
                tarefa(somar, fim)
            except Exception as e:  # uma linha que falha nao derruba o teste
                erros.append(e)
                return

    linhas = [threading.Thread(target=rodar, daemon=True) for _ in range(linhas)]
    inicio = time.monotonic()
    for t in linhas:
        t.start()
    while time.monotonic() - inicio < segundos and not fim.is_set() and any(t.is_alive() for t in linhas):
        time.sleep(0.05)
    fim.set()
    with trava:
        m = list(marcas)
    if len(m) < 2:
        raise OSError("sem resposta do servidor de teste")
    arrancada = inicio + (m[-1][0] - inicio) * 0.25
    base = next(x for x in m if x[0] >= arrancada)
    if m[-1][0] - base[0] < 0.05:
        base = (inicio, 0)
    return (m[-1][1] - base[1]) * 8 / 1e6 / (m[-1][0] - base[0])


def testar_velocidade():
    def baixar(somar, fim):
        with urllib.request.urlopen(_pedido("/__down?bytes=25000000"), timeout=8) as r:
            while not fim.is_set():
                p = r.read(65536)
                if not p:
                    return
                somar(len(p))

    bloco = os.urandom(1000000)

    def enviar(somar, fim):
        urllib.request.urlopen(_pedido("/__up", bloco), timeout=8).close()
        somar(len(bloco))

    return _medir_fluxo(baixar, 8, LIMITE_BAIXAR), _medir_fluxo(enviar, 8, LIMITE_ENVIAR)


# ---------------------------------------------------------------- medicoes guardadas

class Historico:
    def __init__(self):
        os.makedirs(PASTA, mode=0o700, exist_ok=True)
        self.trava = threading.RLock()
        self.db = sqlite3.connect(os.path.join(PASTA, "medicoes.db"), check_same_thread=False)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS minutos(t INTEGER PRIMARY KEY, media REAL, variacao REAL, n INT, falhas INT);
            CREATE TABLE IF NOT EXISTS quedas(id INTEGER PRIMARY KEY, inicio REAL, visto REAL, fim REAL, causa TEXT);
            CREATE TABLE IF NOT EXISTS velocidade(t REAL, baixar REAL, enviar REAL, sozinho INT);
            CREATE TABLE IF NOT EXISTS aparelhos(mac TEXT PRIMARY KEY, nome TEXT, desde REAL, novo INT);
            CREATE TABLE IF NOT EXISTS reinicios(t REAL);
            CREATE TABLE IF NOT EXISTS ajustes(nome TEXT PRIMARY KEY, valor TEXT);
        """)
        self.db.commit()

    def rodar(self, sql, *v):
        with self.trava:
            c = self.db.execute(sql, v)
            linhas = c.fetchall()
            self.db.commit()
            return linhas

    def ajuste(self, nome, padrao=None):
        r = self.rodar("SELECT valor FROM ajustes WHERE nome=?", nome)
        return json.loads(r[0][0]) if r else padrao

    def ajustar(self, nome, valor):
        self.rodar("REPLACE INTO ajustes VALUES(?,?)", nome, json.dumps(valor))

    def limpar_antigas(self):
        antes = time.time() - GUARDAR_DIAS * 86400
        for tabela, coluna in (("minutos", "t"), ("quedas", "inicio"), ("velocidade", "t"), ("reinicios", "t")):
            self.rodar("DELETE FROM %s WHERE %s<?" % (tabela, coluna), antes)


class Medidor:
    """Confere a rede de tempos em tempos e anota o que acontece."""

    def __init__(self, historico):
        self.h = historico
        self.situacao = "iniciando"
        self.testando = False
        self.erro_teste = ""
        self.trava_teste = threading.Lock()
        self.falhas = []          # horarios das falhas seguidas
        self.queda = None         # id da queda em andamento
        self.ultima = 0           # horario da ultima medicao em casa
        self.amostras = []        # do minuto atual
        self.minuto = 0
        self.conferida = None     # ip do Wi-Fi em que a identidade do modem ja foi conferida
        self.outra_casa = False
        self.saiu = 0             # ultima medicao antes de o celular sair do Wi-Fi
        # O programa pode ter sido fechado no meio de uma queda.
        self.h.rodar("UPDATE quedas SET fim=-visto WHERE fim IS NULL")

    @property
    def vigia(self):
        """Este celular fica em casa e pode ser visto de fora."""
        return bool(self.h.ajuste("vigia"))

    def rodar(self):
        proxima_limpeza = 0
        while True:
            if time.time() > proxima_limpeza:
                self.h.limpar_antigas()
                proxima_limpeza = time.time() + 86400
            try:
                self.passo()
            except Exception as e:  # o medidor nunca pode parar
                print("Falha ao medir:", e)
            time.sleep(INTERVALO_FORA if self.situacao in ("fora", "outra") and not self.vigia else INTERVALO)

    def passo(self):
        if self.testando:
            return  # o teste enche a rede e estragaria a medicao de oscilacao
        agora, wifi = time.time(), ip_wifi()
        if self.ultima and agora - self.ultima > SEM_MEDIR:
            self._parou()
        if not wifi or wifi.rsplit(".", 1)[0] != MODEM.rsplit(".", 1)[0]:
            if self.em_casa() and self.ultima:
                self.saiu = self.ultima
            self._parou()
            self.conferida, self.situacao = None, "fora"
            return
        casa = self.h.ajuste("casa")
        if casa is None:
            self.situacao = "perguntar"
            return
        modem = None
        if self.conferida != wifi:
            modem = tempo_de_resposta((MODEM, PORTA_MODEM))
        if self.conferida != wifi and modem is not None:
            identidade = identidade_do_modem()
            self.outra_casa = bool(casa and identidade and identidade != casa)
            self.conferida = wifi
            if not self.outra_casa:
                if self.saiu and (self.vigia or agora - self.saiu < SAIDA_CURTA):
                    self.h.rodar("INSERT INTO quedas(inicio,visto,fim,causa) VALUES(?,?,?,'saida')",
                                 self.saiu, agora, agora)
                self.saiu = 0
                self._chegou(agora)
        if self.outra_casa:
            self.situacao = "outra"
            return
        # Quando o Wi-Fi fica sem internet, o Android passa sozinho para o 4G/5G.
        # Nesse caso a resposta viria pela rede do celular e esconderia a queda.
        em_uso = ip_em_uso()
        pelo_wifi = em_uso == wifi or bool(em_uso) and em_uso == ip_privado()
        internet = None
        if pelo_wifi:
            for alvo in ALVOS:
                internet = tempo_de_resposta(alvo)
                if internet is not None:
                    break
        if internet is None and modem is None:  # so incomoda o modem quando ha duvida
            modem = tempo_de_resposta((MODEM, PORTA_MODEM))
        self.anotar(agora, internet, modem is not None or not pelo_wifi)

    def anotar(self, agora, internet, modem_ok):
        self.ultima = agora
        minuto = int(agora // 60 * 60)
        if minuto != self.minuto:
            self._fechar_minuto()
            self.minuto = minuto
            if self.situacao == "casa" and self.vigia:
                self._chegou(agora)
        self.amostras.append(internet)
        if internet is None:
            self.falhas.append(agora)
            if self.queda:
                self.h.rodar("UPDATE quedas SET visto=? WHERE id=?", agora, self.queda)
            elif len(self.falhas) >= FALHAS_PARA_QUEDA:
                causa = "operadora" if modem_ok else "wifi"
                with self.h.trava:
                    self.h.rodar("INSERT INTO quedas(inicio,visto,causa) VALUES(?,?,?)",
                                 self.falhas[0], agora, causa)
                    self.queda = self.h.rodar("SELECT max(id) FROM quedas")[0][0]
            self.situacao = "queda" if self.queda else "conferindo"
        else:
            if self.queda:
                self.h.rodar("UPDATE quedas SET visto=?, fim=? WHERE id=?", agora, agora, self.queda)
            self.queda, self.falhas, self.situacao = None, [], "casa"

    def _parou(self):
        """Saiu de casa ou o celular dormiu: fecha o que estava aberto sem inventar o fim."""
        if self.queda:
            self.h.rodar("UPDATE quedas SET fim=-visto WHERE id=?", self.queda)
        self.queda, self.falhas, self.ultima = None, [], 0
        self._fechar_minuto()

    def _fechar_minuto(self):
        a, self.amostras = self.amostras, []
        if not a:
            return
        bons = [x for x in a if x is not None]
        media = sum(bons) / len(bons) if bons else None
        saltos = [abs(x - y) for x, y in zip(bons, bons[1:])]
        self.h.rodar("REPLACE INTO minutos VALUES(?,?,?,?,?)", self.minuto, media,
                     sum(saltos) / len(saltos) if saltos else None, len(a), len(a) - len(bons))

    def _chegou(self, agora):
        ultimo = self.h.rodar("SELECT max(t) FROM velocidade")[0][0] or 0
        if self.h.ajuste("automatico", True) and agora - ultimo > (TESTE_VIGIA if self.vigia else ENTRE_TESTES):
            self.testar(sozinho=True)

    def testar(self, sozinho=False):
        if not self.trava_teste.acquire(blocking=False):
            return False
        self.testando, self.erro_teste = True, ""

        def fazer():
            try:
                baixar, enviar = testar_velocidade()
                self.h.rodar("INSERT INTO velocidade VALUES(?,?,?,?)", time.time(), baixar, enviar, int(sozinho))
            except Exception:
                self.erro_teste = "O teste não terminou. Confira a internet e tente de novo."
            finally:
                self.testando = False
                self.trava_teste.release()
        threading.Thread(target=fazer, daemon=True).start()
        return True

    def em_casa(self):
        return self.situacao in ("casa", "conferindo", "queda")

    def e_minha_casa(self):
        self.h.ajustar("casa", identidade_do_modem())
        self.conferida, self.outra_casa = None, False

    def estado(self):
        agora = time.time()
        minutos = self.h.rodar("SELECT t,media,variacao,n,falhas FROM minutos WHERE t>? ORDER BY t", agora - 86400)
        recentes = [m for m in minutos if m[0] > agora - 900]
        n = sum(m[3] for m in recentes)
        variacoes = [m[2] for m in recentes if m[2] is not None]
        oscila = None
        if n >= 12 and variacoes:
            oscila = (sum(variacoes) / len(variacoes) > OSCILA_MS
                      or sum(m[4] for m in recentes) / n > OSCILA_FALHAS)
        return {
            "versao": VERSAO, "agora": agora, "situacao": self.situacao, "oscila": oscila,
            "testando": self.testando, "erro_teste": self.erro_teste,
            "automatico": self.h.ajuste("automatico", True), "vigia": self.vigia,
            "minutos": [[m[0], m[1], m[4]] for m in minutos],
            "medidos7": self.h.rodar("SELECT count(*) FROM minutos WHERE t>?", agora - 7 * 86400)[0][0],
            "quedas": [{"inicio": q[0], "visto": q[1], "fim": q[2], "causa": q[3]} for q in self.h.rodar(
                "SELECT inicio,visto,fim,causa FROM quedas WHERE inicio>? ORDER BY inicio DESC", agora - 7 * 86400)],
            "reinicios": [r[0] for r in self.h.rodar("SELECT t FROM reinicios WHERE t>?", agora - 7 * 86400)],
            "velocidades": [{"t": v[0], "baixar": v[1], "enviar": v[2]} for v in self.h.rodar(
                "SELECT t,baixar,enviar FROM velocidade ORDER BY t DESC LIMIT 8")],
        }


# ---------------------------------------------------------------- modem (Sagemcom F@ST da Claro)

def arrumar_mac(mac):
    m = re.sub(r"[^0-9A-F]", "", str(mac or "").upper())
    return ":".join(m[i:i + 2] for i in range(0, 12, 2)) if len(m) == 12 else ""


def _resumo(*partes):
    return hashlib.sha512(":".join(map(str, partes)).encode("utf-8")).hexdigest()


def _sim(v):
    return v is True or str(v).lower() in ("true", "1")


def _itens(v):
    """O modem as vezes embrulha a lista no nome dela."""
    while isinstance(v, dict) and len(v) == 1:
        v = next(iter(v.values()))
    return v


def _lista(v):
    v = _itens(v)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


# O modem guarda cada faixa em segundos do dia, sem passar da meia-noite, e os dias como 1 e 0
# de domingo a sabado, sem os zeros da frente (segunda = 100000).

FIM_DO_DIA = 86399


def faixas_do_modem(inicio, fim, dias):
    """Minutos do dia e dias (0 = domingo) no formato do modem. Quem passa da meia-noite vira duas faixas."""
    def faixa(quais, a, b):
        return {"WeekDays": "".join("01"[d in quais] for d in range(7)).lstrip("0"), "StartTime": a, "EndTime": b}
    if inicio < fim or fim == 0:
        return [faixa(dias, inicio * 60, fim * 60 or FIM_DO_DIA)]
    return [faixa(dias, inicio * 60, FIM_DO_DIA), faixa([(d + 1) % 7 for d in dias], 0, fim * 60)]


def ler_faixas(faixas):
    """O contrario de faixas_do_modem. Devolve None se for um horario que esta tela nao sabe mostrar."""
    try:
        partes = []
        for f in faixas:
            bits = str(f["WeekDays"]).zfill(7)
            if not re.fullmatch("[01]{7}", bits):
                return None
            partes.append(([d for d in range(7) if bits[d] == "1"], int(f["StartTime"]), int(f["EndTime"])))
    except (KeyError, TypeError, ValueError):
        return None
    ate_o_fim = lambda b: b >= FIM_DO_DIA - 59
    if len(partes) == 1:
        (dias, a, b), = partes
        return {"inicio": a // 60, "fim": 0 if ate_o_fim(b) else b // 60, "dias": dias}
    if len(partes) == 2:
        (cedo, a, b), (dias, c, d) = sorted(partes, key=lambda x: x[1])
        if a == 0 and ate_o_fim(d) and b < c and cedo == sorted((x + 1) % 7 for x in dias):
            return {"inicio": c // 60, "fim": b // 60, "dias": dias}
    return None


MUDO = "O modem não respondeu. Tente de novo."


class Modem:
    """Conversa com o modem pela mesma porta que a pagina dele usa (/cgi/json-req)."""

    HOSTS = "Device/Hosts/Hosts"
    FILTRO = "Device/WebAccesses/MACFiltering/MACAddresses"
    HORARIOS = "Device/Services/ParentalControl"
    PARTES = (("TimeSlots", "TimeSlotLists", "TimeSlotList"), ("MACAddresses", "MACAddressLists", "MACAddressList"),
              ("Restrictions", "RestrictionLists", "RestrictionList"))
    RELOGIO = "Device/Time/CurrentLocalTime"
    LIGADO = "Device/DeviceInfo/UpTime"
    SINAL = tuple("Device/WiFi/AccessPoints/AccessPoint[@uid='%d']/AssociatedDevices" % n for n in (1, 2))
    SESSAO_VENCIDA = ("XMO_INVALID_SESSION_ERR", "XMO_AUTHENTICATION_ERR", "XMO_UNKNOWN_SESSION_ERR")

    def __init__(self, historico, endereco=(MODEM, PORTA_MODEM)):
        self.h = historico
        self.endereco = endereco
        self.trava = threading.RLock()
        self.sessao, self.senha_do_servidor, self.ficha, self.pedido = 0, "", None, 0
        self.lista, self.erro, self.lida = None, "", 0
        self.pagina_vista = 0
        self.falhas, self.travou = 0, None
        self.filtro = {}          # endereco bloqueado -> numeros dele na lista do modem
        self.controle, self.regras = None, []     # como veio do modem; e o que o app entende dele
        self.relogio = ""         # hora do modem, so quando ela esta errada
        self.acordar = threading.Event()

    # --- conversa

    def _enviar(self, acoes, acesso, prioridade=False):
        numero, sorteio = self.pedido, random.randrange(1, 0xFFFFFFFF)
        self.pedido += 1
        chave = self.ficha or _resumo(_resumo(acesso["usuario"], self.senha_do_servidor, acesso["chave"]),
                                      numero, sorteio, "JSON:/cgi/json-req")
        corpo = {"request": {
            "id": numero, "session-id": self.sessao, "priority": prioridade,
            "actions": [dict(a, id=i) for i, a in enumerate(acoes)], "cnonce": sorteio, "auth-key": chave}}
        con = http.client.HTTPSConnection(*self.endereco, timeout=8, context=contexto_do_modem())
        try:
            con.connect()
            casa = self.h.ajuste("casa")
            if casa and hashlib.sha256(con.sock.getpeercert(True)).hexdigest() != casa:
                raise Falha("Este modem não é o da sua casa. Nada foi enviado a ele.")
            con.request("POST", "/cgi/json-req",
                        urllib.parse.urlencode({"req": json.dumps(corpo, separators=(",", ":"))}),
                        {"Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"})
            r = con.getresponse()
            dados = r.read(4000000)
            if r.status != 200:
                raise Falha("O modem respondeu com um erro (%d). Tente de novo." % r.status)
            resposta = json.loads(dados.decode("utf-8", "replace"))["reply"]
            erro = resposta["error"]["description"]
        except (OSError, http.client.HTTPException):
            raise Falha(MUDO)
        except (ValueError, KeyError, TypeError):
            raise Falha("O modem respondeu de um jeito que eu não conheço.")
        finally:
            con.close()
        return erro, resposta

    def _entrar(self, acesso):
        self.sessao, self.senha_do_servidor, self.ficha, self.pedido = 0, "", None, 0
        erro, r = self._enviar([{"method": "logIn", "parameters": {
            "user": acesso["usuario"], "persistent": "true", "session-options": {
                "nss": [{"name": "gtw", "uri": "http://sagemcom.com/gateway-data"}], "language": "ident",
                "context-flags": {"get-content-name": True, "local-time": True}, "capability-depth": 2,
                "capability-flags": {"name": True, "default-value": False, "restriction": True,
                                     "description": False},
                "time-format": "ISO_8601"}}}], acesso, True)
        try:
            p = r["actions"][0]["callbacks"][0]["parameters"]
            self.sessao, self.senha_do_servidor = p["id"], p.get("nonce", "")
            self.ficha = (r.get("auth") or {}).get("token")
        except (KeyError, IndexError, TypeError):
            nomes = [erro] + [(a.get("error") or {}).get("description", "") for a in r.get("actions") or []]
            if any("LOGIN_RETRY" in n for n in nomes):
                raise Falha("O modem travou o login por excesso de tentativas. Espere 5 minutos.")
            if any("MAX_SESSION" in n for n in nomes):
                raise Falha("Há acessos demais abertos no modem. Feche a página dele e espere alguns minutos.")
            if any("AUTHENTICATION" in n or "INVALID_SESSION" in n for n in nomes):
                # Nao tenta de novo sozinho: poucas senhas erradas ja travam o modem.
                self.h.ajustar("modem", dict(acesso, recusado=True))
                raise Falha("O modem recusou o usuário ou a senha. Confira e digite de novo.")
            raise Falha("O modem não deixou entrar (%s)." % (nomes[-1] or erro))

    def pedir(self, acoes):
        """Devolve, para cada acao, o texto do erro ('' se deu certo) e o valor."""
        with self.trava:
            acesso = self.h.ajuste("modem")
            if not acesso or acesso.get("recusado"):
                raise Falha("Entre no modem primeiro.")
            nova = not self.sessao
            if nova:
                self._entrar(acesso)
            erro, r = self._enviar(acoes, acesso)
            if erro in self.SESSAO_VENCIDA and not nova:
                self._entrar(acesso)
                erro, r = self._enviar(acoes, acesso)
            if erro in self.SESSAO_VENCIDA:
                self.sessao = 0
                raise Falha("O modem encerrou o acesso. Tente de novo daqui a pouco.")
            saida = [(erro, None)] * len(acoes)
            for a in r.get("actions") or []:
                volta = (a.get("callbacks") or [{}])[0]
                nomes = [(x or {}).get("description", "") for x in (a.get("error"), volta.get("result"))]
                ruim = next((n for n in nomes if n and n not in ("Ok", "XMO_NO_ERR", "XMO_REQUEST_NO_ERR")), "")
                if isinstance(a.get("id"), int) and 0 <= a["id"] < len(saida):
                    saida[a["id"]] = (ruim, (volta.get("parameters") or {}).get("value"))
            return saida

    def _ler(self, *caminhos):
        r = self.pedir([{"method": "getValue", "xpath": c, "options": {"capability-flags": {"interface": False}}}
                        for c in caminhos])
        return [(e, _itens(v)) for e, v in r]

    # --- acesso

    def entrar(self, usuario, senha):
        acesso = {"usuario": usuario, "chave": _resumo(senha)}  # a senha em si nao e guardada
        with self.trava:
            self.h.ajustar("modem", acesso)
            try:
                self._entrar(acesso)
            except Falha:
                self.h.rodar("DELETE FROM ajustes WHERE nome='modem'")
                raise
            self.atualizar()

    def sair(self, esquecer=False):
        with self.trava:
            acesso = self.h.ajuste("modem")
            if self.sessao and acesso:
                try:
                    self._enviar([{"method": "logOut"}], acesso)
                except Falha:
                    pass
            self.sessao = 0
            if esquecer:
                self.h.rodar("DELETE FROM ajustes WHERE nome='modem'")
                self.lista, self.erro = None, ""

    # --- aparelhos

    @staticmethod
    def _por_mac(itens):
        saida = {}
        for x in itens if isinstance(itens, list) else []:
            if isinstance(x, dict) and arrumar_mac(x.get("MACAddress")):
                saida.setdefault(arrumar_mac(x["MACAddress"]), []).append(x.get("uid"))
        return saida

    def atualizar(self):
        with self.trava:
            try:
                (eh, hosts), (ef, filtro), (_, ligado), *sinais, (ec, controle), (_, relogio) = self._ler(
                    self.HOSTS, self.FILTRO, self.LIGADO, *self.SINAL, self.HORARIOS, self.RELOGIO)
                if eh or ef or not isinstance(hosts, list):
                    raise Falha("O modem não mostrou os aparelhos (%s)." % (eh or ef or "lista vazia"))
            except Falha as e:
                self.erro = str(e)
                raise
            agora = time.time()
            self._ver_reinicio(agora, ligado)
            self._ver_horarios(None if ec else controle)
            self._limpar_vencidas(agora)
            self._ver_relogio(agora, relogio)
            sinal = {}
            for _, lista in sinais:
                for x in lista if isinstance(lista, list) else []:
                    if isinstance(x, dict) and _sim(x.get("Active", True)):
                        sinal[arrumar_mac(x.get("MACAddress"))] = x.get("SignalStrength")
            barrados, eu, lista = self._por_mac(filtro), ip_wifi(), []
            for x in hosts:
                mac = arrumar_mac(x.get("PhysAddress")) if isinstance(x, dict) else ""
                if not mac or any(a["mac"] == mac for a in lista):
                    continue
                nome = next((str(x[k]) for k in ("UserFriendlyName", "UserHostName", "HostName")
                             if x.get(k) and not arrumar_mac(x[k])), "")
                camada, s = str(x.get("Layer1Interface") or ""), sinal.get(mac)
                lista.append({
                    "mac": mac, "do_modem": nome[:60], "ip": str(x.get("IPAddress") or ""),
                    "ativo": _sim(x.get("Active")), "bloqueado": mac in barrados,
                    "eu": bool(eu) and x.get("IPAddress") == eu and _sim(x.get("Active")),
                    "por": "Wi-Fi 5\u00a0GHz" if "5G" in camada else "Wi-Fi 2,4\u00a0GHz" if "2G4" in camada
                           else "Cabo" if "PHY" in camada or x.get("InterfaceType") == "Ethernet" else "Wi-Fi",
                    "sinal": None if not isinstance(s, (int, float)) or not -100 <= s < 0
                             else "bom" if s >= -60 else "médio" if s >= -72 else "fraco"})
            for mac in [*barrados, *(r["mac"] for r in self.regras)]:
                if not any(a["mac"] == mac for a in lista):
                    lista.append({"mac": mac, "do_modem": "", "ip": "", "ativo": False, "bloqueado": mac in barrados,
                                  "eu": False, "por": "", "sinal": None})
            # Na primeira leitura todo mundo ja estava em casa; depois disso, quem aparece e novo.
            primeira = not self.h.rodar("SELECT 1 FROM aparelhos LIMIT 1")
            for a in lista:
                self.h.rodar("INSERT OR IGNORE INTO aparelhos VALUES(?,'',?,?)", a["mac"], agora, int(not primeira))
            self.lista, self.filtro, self.erro, self.lida = lista, barrados, "", agora

    def _ver_reinicio(self, agora, ligado):
        try:
            desde = agora - float(ligado)
        except (TypeError, ValueError):
            return
        antes = self.h.ajuste("modem_desde")
        if antes is None or desde > antes + 180:
            if antes is not None:
                self.h.rodar("INSERT INTO reinicios VALUES(?)", desde)
            self.h.ajustar("modem_desde", desde)

    def bloquear(self, mac, sim):
        mac = arrumar_mac(mac)
        with self.trava:
            self.atualizar()
            alvo = next((a for a in self.lista if a["mac"] == mac), None)
            if not alvo:
                raise Falha("Esse aparelho não está mais na lista do modem.")
            if sim and alvo["eu"]:
                raise Falha(self._sou_eu())
            uids = self.filtro.get(mac, [])
            if sim and not uids:
                r = self.pedir([{"method": "addChild", "xpath": self.FILTRO,
                                 "parameters": {"value": {"MACAddress": {"MACAddress": mac}}}}])
            elif not sim and uids:
                # Do ultimo para o primeiro, para um numero nao mudar enquanto se apaga outro.
                r = [self.pedir([{"method": "deleteChild",
                                  "xpath": "%s/MACAddress[@uid='%s']" % (self.FILTRO, int(u))}])[0]
                     for u in sorted(uids, reverse=True)]
            else:
                r = [("", None)]
            self.atualizar()
            # So vale o que o modem mostra depois: a resposta do comando sozinha nao prova nada.
            if (mac in self.filtro) != bool(sim):
                motivo = next((e for e, _ in r if e), "")
                raise Falha("O modem não aceitou %s. %s" % (
                    "bloquear" if sim else "liberar", ("Motivo: " + motivo) if motivo else "Nada mudou."))

    def _sou_eu(self):
        return "Este é o celular que vigia a internet. Não bloqueei." if self.h.ajuste("vigia") \
            else "Este é o seu celular. Não bloqueei."

    # --- bloqueio por horario, na funcao "Tempo de acesso" do modem

    @staticmethod
    def _numero(caminho):
        m = re.search(r"\[@uid='?(\d+)'?\]$", str(caminho or ""))
        return int(m.group(1)) if m else None

    def _ver_horarios(self, controle):
        """Guarda as regras que cortam a internet de um aparelho. As de outro tipo ficam de fora."""
        self.controle, self.regras = controle if isinstance(controle, dict) and "Rules" in controle else None, []
        if self.controle is None:
            return
        faixas = {x.get("uid"): x for x in _lista(controle.get("TimeSlotLists"))}
        donos = {x.get("uid"): x for x in _lista(controle.get("MACAddressLists"))}
        for regra in _lista(controle.get("Rules")):
            dono = donos.get(self._numero(regra.get("MACAddresses"))) or {}
            mac = arrumar_mac(dono.get("MACAddresses"))
            if not mac or _sim(dono.get("AllDevices")) or not _sim(regra.get("Enable")) \
                    or regra.get("WANAccess") not in ("DROP", "REJECT"):
                continue
            f = faixas.get(self._numero(regra.get("TimeSlots"))) or {}
            ate = re.match(r"ate-(\d+)-", str(regra.get("Alias") or ""))
            self.regras.append({
                "uid": regra.get("uid"), "mac": mac, "agora": regra.get("Status") == "ACTIVE",
                "ate": int(ate.group(1)) if ate else None,   # so nos bloqueios por um tempo
                "quando": {"inicio": 0, "fim": 0, "dias": list(range(7))} if _sim(f.get("Always"))
                else ler_faixas(_lista(f.get("TimeSlots")))})

    def _regras_de(self, mac, por_tempo):
        return [r for r in self.regras if r["mac"] == mac and bool(r["ate"]) == por_tempo]

    def _limpar_vencidas(self, agora):
        """O modem libera sozinho na hora marcada, mas repetiria o bloqueio na outra semana: por isso apaga."""
        uids = [r["uid"] for r in self.regras if r["ate"] and r["ate"] + 60 < agora]
        if uids:
            try:
                self._apagar_regras(uids)
                self._reler_horarios()
            except Falha:
                pass  # tenta de novo na proxima consulta

    def _ver_relogio(self, agora, texto):
        """Com o relogio do modem errado, o bloqueio comeca na hora errada: melhor avisar."""
        self.relogio = ""
        m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d)", str(texto or ""))
        if m and not str(texto).endswith("Z"):
            ano, mes, dia, hora, minuto = map(int, m.groups())
            try:
                certo = abs(time.mktime((ano, mes, dia, hora, minuto, 0, 0, 0, -1)) - agora) < 600
            except (OverflowError, ValueError):
                certo = False
            if not certo:
                self.relogio = "%02d:%02d de %02d/%02d" % (hora, minuto, dia, mes)

    def _numeros(self):
        """Numeros de tudo o que existe agora na funcao de horario."""
        return {nome: {x.get("uid") for x in _lista(self.controle.get(nome))}
                for nome in ("Rules", *(p[1] for p in self.PARTES))}

    def _reler_horarios(self):
        (erro, v), = self._ler(self.HORARIOS)
        self._ver_horarios(None if erro else v)
        if self.controle is None:
            raise Falha("O modem não mostrou os horários. Tente de novo.")

    def _apagar_partes(self, numeros):
        acoes = [{"method": "deleteChild", "xpath": "%s/%s/%s[@uid='%d']" % (self.HORARIOS, lista, item, u)}
                 for lista, item in (("Rules", "Rule"), *(p[1:] for p in self.PARTES))
                 for u in sorted(numeros.get(lista, ()), reverse=True)]
        return self.pedir(acoes) if acoes else []

    def _apagar_regras(self, uids):
        """Apaga as regras e as listas que so elas usavam."""
        regras = _lista(self.controle.get("Rules"))
        numeros = {"Rules": set(uids)}
        for campo, lista, _ in self.PARTES:
            usa = lambda sai: {self._numero(r.get(campo)) for r in regras if (r.get("uid") in uids) == sai}
            numeros[lista] = (usa(True) - usa(False)) & self._numeros()[lista]
        return self._apagar_partes(numeros)

    def _criar_regra(self, mac, quando, nome):
        """Cria na mesma ordem que a pagina do modem. Se algo falhar, apaga o que criou."""
        antes = self._numeros()
        def novos():
            return {nome: uids - antes[nome] for nome, uids in self._numeros().items()}
        def conferir(respostas):
            motivo = next((e for e, _ in respostas if e), "")
            if motivo:
                raise Falha("O modem não aceitou o horário. Motivo: " + motivo)
        try:
            conteudo = {"TimeSlotList": {"Always": False}, "RestrictionList": {},
                        "MACAddressList": {"AllDevices": False, "MACAddresses": mac}}
            conferir(self.pedir([{"method": "addChild", "xpath": "%s/%s" % (self.HORARIOS, lista),
                                  "parameters": {"value": {item: conteudo[item]}}} for _, lista, item in self.PARTES]))
            self._reler_horarios()
            criados, onde = novos(), {}
            for campo, lista, item in self.PARTES:
                if len(criados[lista]) != 1:
                    raise Falha("O modem não aceitou o horário. Nada mudou.")
                onde[campo] = "%s/%s/%s[@uid='%d']" % (self.HORARIOS, lista, item, *criados[lista])
            conferir(self.pedir(
                [{"method": "addChild", "xpath": onde["TimeSlots"] + "/TimeSlots", "parameters": {"value": {"TimeSlot": f}}}
                 for f in faixas_do_modem(**quando)] +
                [{"method": "addChild", "xpath": self.HORARIOS + "/Rules", "parameters": {"value": {"Rule": dict(
                    onde, Enable=True, Alias=nome, WANAccess="DROP",
                    RestrictionAccess="NONE")}}}]))
            self._reler_horarios()
            if [(r["mac"], r["quando"]) for r in self.regras if r["uid"] not in antes["Rules"]] != [(mac, quando)]:
                raise Falha("O modem gravou o horário de outro jeito. Apaguei para não bloquear na hora errada.")
        except Falha:
            try:
                self._reler_horarios()
                self._apagar_partes(novos())
            except Falha:
                pass
            raise

    def programar(self, mac, inicio=None, fim=None, dias=(), tirar=False):
        """Troca o horario de um aparelho. Primeiro grava o novo e so depois apaga o antigo."""
        mac = arrumar_mac(mac)
        dias = sorted({d for d in dias if type(d) is int and 0 <= d < 7}) if isinstance(dias, (list, tuple)) else []
        if not tirar:
            if not all(type(x) is int and 0 <= x < 1440 for x in (inicio, fim)):
                raise Falha("Escolha a hora de começar e a de terminar.")
            if inicio == fim:
                raise Falha("A hora de começar e a de terminar estão iguais.")
            if not dias:
                raise Falha("Escolha pelo menos um dia.")
        self._trocar(mac, None if tirar else {"inicio": inicio, "fim": fim, "dias": dias})

    def temporizar(self, mac, minutos):
        """Bloqueia agora por alguns minutos (0 libera). Quem libera na hora e o modem, nao o celular."""
        if type(minutos) is not int or not (minutos == 0 or 5 <= minutos <= 720):
            raise Falha("Escolha por quanto tempo bloquear.")
        if not minutos:
            return self._trocar(arrumar_mac(mac), None, por_tempo=True)
        # Comeca 10 minutos antes, para cortar ja mesmo se o relogio do modem estiver um pouco atrasado.
        ate = int(-(-(time.time() + minutos * 60) // 60) * 60)
        a, b = time.localtime(time.time() - 600), time.localtime(ate)
        self._trocar(arrumar_mac(mac), {"inicio": a.tm_hour * 60 + a.tm_min, "fim": b.tm_hour * 60 + b.tm_min,
                                        "dias": [(a.tm_wday + 1) % 7]}, por_tempo=True, ate=ate)

    def _trocar(self, mac, quando, por_tempo=False, ate=None):
        """Grava a regra nova, confere, e so depois apaga a antiga do mesmo tipo."""
        with self.trava:
            self.atualizar()
            if self.controle is None:
                raise Falha("O modem não mostrou a função de horário.")
            alvo = next((a for a in self.lista if a["mac"] == mac), None)
            if not alvo:
                raise Falha("Esse aparelho não está mais na lista do modem.")
            antigas = self._regras_de(mac, por_tempo)
            if [(r["quando"], r["ate"]) for r in antigas] == ([(quando, ate)] if quando else []):
                return
            if quando:
                if alvo["eu"]:
                    raise Falha(self._sou_eu())
                if not _sim(self.controle.get("Enable", True)):
                    raise Falha("O controle dos pais está desligado no modem. Ligue na página dele e tente de novo.")
                if por_tempo and self.relogio:
                    raise Falha("O relógio do modem marca %s. Com a hora errada, ele não saberia quando liberar." % self.relogio)
                # O nome leva um numero sorteado porque o modem pode nao aceitar dois iguais.
                self._criar_regra(mac, quando, "%s-%s-%06d" % (
                    "ate-%d" % ate if por_tempo else "app", mac.replace(":", ""), random.randrange(10 ** 6)))
            if antigas:
                self._apagar_regras([r["uid"] for r in antigas])
            self.atualizar()
            # So vale o que o modem mostra depois.
            if [(r["quando"], r["ate"]) for r in self._regras_de(mac, por_tempo)] != ([(quando, ate)] if quando else []):
                raise Falha("O modem não tirou o bloqueio antigo. Tente de novo." if antigas
                            else "O modem não guardou o horário. Tente de novo.")

    def nomear(self, mac, nome):
        mac = arrumar_mac(mac)
        if mac:
            self.h.rodar("INSERT OR IGNORE INTO aparelhos VALUES(?,'',?,0)", mac, time.time())
            self.h.rodar("UPDATE aparelhos SET nome=? WHERE mac=?", " ".join(str(nome).split())[:40], mac)

    def rodar(self, medidor):
        while True:
            espera = self.passo(medidor)
            self.acordar.clear()
            self.acordar.wait(espera)

    def passo(self, medidor):
        """Consulta o modem se for hora e devolve quantos segundos esperar ate a proxima vez."""
        aberta = time.time() - self.pagina_vista < 15
        acesso = self.h.ajuste("modem")
        if acesso and not acesso.get("recusado") and medidor.em_casa() and not medidor.testando:
            try:
                self.atualizar()
                self._destravou()
            except Falha:
                return self._nao_respondeu(medidor.situacao == "casa")
            except Exception as e:  # a lista nunca pode derrubar o resto
                self.erro = "Não consegui ler a lista do modem."
                print("Falha ao listar:", e)
        elif self.travou and not medidor.em_casa():
            # Longe do modem nao da para saber se ele voltou: fecha sem inventar o fim.
            self.h.rodar("UPDATE quedas SET fim=-visto WHERE id=?", self.travou)
            self.falhas, self.travou, self.erro = 0, None, ""
        return LISTAR_ABERTA if aberta else LISTAR_VIGIA if medidor.vigia else LISTAR_FECHADA

    def _nao_respondeu(self, com_internet):
        """Anota quando a internet funciona mas o painel do modem nao responde: serve de prova para a Claro."""
        agora = time.time()
        self.falhas += 1
        if self.erro == MUDO and com_internet:
            if self.falhas == 1:
                self.desde_falha = agora
            elif not self.travou:
                with self.h.trava:
                    self.h.rodar("INSERT INTO quedas(inicio,visto,causa) VALUES(?,?,'painel')", self.desde_falha, agora)
                    self.travou = self.h.rodar("SELECT max(id) FROM quedas")[0][0]
            if self.travou:
                self.h.rodar("UPDATE quedas SET visto=? WHERE id=?", agora, self.travou)
                self.erro = ("O painel do modem travou. Se o Wi-Fi também sumir, "
                             "tire o modem da tomada por 10 segundos. Não aperte o Reset.")
        return ESPERA_TRAVADO[min(self.falhas, len(ESPERA_TRAVADO)) - 1]

    def _destravou(self):
        if self.travou:
            agora = time.time()
            self.h.rodar("UPDATE quedas SET visto=?, fim=? WHERE id=?", agora, agora, self.travou)
        self.falhas, self.travou = 0, None

    def estado(self):
        agora = time.time()
        if agora - self.pagina_vista > 15 and agora - self.lida > LISTAR_ABERTA and not self.falhas:
            self.acordar.set()  # a pagina acabou de abrir: atualiza ja
        self.pagina_vista = agora
        acesso, lista = self.h.ajuste("modem"), None
        if self.lista is not None:
            salvos = {l[0]: l[1:] for l in self.h.rodar("SELECT mac,nome,desde,novo FROM aparelhos")}
            lista = []
            for a in self.lista:
                nome, desde, novo = salvos.get(a["mac"], ("", 0, 0))
                fixas, tempo = self._regras_de(a["mac"], False), self._regras_de(a["mac"], True)
                lista.append(dict(a, nome=nome or a["do_modem"] or "Sem nome", meu_nome=nome,
                                  horario={"quando": [r["quando"] for r in fixas], "agora": any(r["agora"] for r in fixas)}
                                  if fixas else None,
                                  ate=max([r["ate"] for r in tempo if r["ate"] > agora], default=None),
                                  novo=bool(novo and not nome and agora - desde < NOVO_POR)))
            lista.sort(key=lambda a: (not a["bloqueado"], not a["ate"], not a["horario"], not a["ativo"], not a["eu"], not a["novo"],
                                      a["nome"] == "Sem nome", a["nome"].lower(), a["mac"]))
        return {"entrou": bool(acesso and not acesso.get("recusado")), "usuario": (acesso or {}).get("usuario", ""),
                "erro": self.erro, "lista": lista, "tem_horario": self.controle is not None, "relogio": self.relogio,
                "desde": self.h.ajuste("modem_desde")}


# ---------------------------------------------------------------- ver de fora de casa

class Porteiro:
    """Abre a pagina so na rede privada (Tailscale) e so para quem tem a senha."""

    ERROS, CASTIGO = 5, 300

    def __init__(self, historico):
        self.h = historico
        self.trava = threading.Lock()
        self.erros, self.preso_ate = 0, 0
        self.servidor, self.endereco = None, ""
        self.mexeu = threading.Event()

    @staticmethod
    def _chave(senha, sal):
        return hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), bytes.fromhex(sal), 200000).hex()

    def ligar(self, senha):
        senha = str(senha)
        if len(senha) < 8:
            raise Falha("Crie uma senha com pelo menos 8 letras ou números.")
        sal = secrets.token_hex(16)
        self.h.ajustar("entradas", [])
        self.h.ajustar("vigia", {"sal": sal, "chave": self._chave(senha, sal)})  # a senha em si nao e guardada
        self.mexeu.set()

    def desligar(self):
        self.h.ajustar("vigia", None)
        self.h.ajustar("entradas", [])
        self.mexeu.set()

    def entrar(self, senha):
        """Confere a senha e devolve a ficha que fica guardada no navegador."""
        with self.trava:
            if time.time() < self.preso_ate:
                raise Falha("Muitas tentativas. Espere 5 minutos.")
            v = self.h.ajuste("vigia")
            if not v or not hmac.compare_digest(self._chave(str(senha)[:200], v["sal"]), v["chave"]):
                self.erros += 1
                if self.erros >= self.ERROS:
                    self.erros, self.preso_ate = 0, time.time() + self.CASTIGO
                raise Falha("Senha errada.")
            self.erros = 0
            ficha = secrets.token_urlsafe(32)
            self.h.ajustar("entradas", (self.h.ajuste("entradas", []) + [self._marca(ficha)])[-10:])
            return ficha

    @staticmethod
    def _marca(ficha):
        return hashlib.sha256(ficha.encode("utf-8")).hexdigest()

    def conhece(self, ficha):
        return bool(ficha and self.h.ajuste("vigia") and self._marca(ficha) in self.h.ajuste("entradas", []))

    def passo(self, medidor, modem):
        """Acompanha o Tailscale: ele pode ligar depois, cair ou trocar de endereco."""
        ip = ip_privado() if self.h.ajuste("vigia") else None
        if self.servidor and self.endereco != ip:
            self.servidor.shutdown()
            self.servidor.server_close()
            self.servidor, self.endereco = None, ""
        if ip and not self.servidor:
            try:
                s = ThreadingHTTPServer((ip, PORTA), Pedido)
            except OSError:
                return
            s.daemon_threads, s.medidor, s.modem, s.porteiro, s.remoto = True, medidor, modem, self, True
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.servidor, self.endereco = s, ip

    def rodar(self, medidor, modem):
        while True:
            try:
                self.passo(medidor, modem)
            except Exception as e:  # a medicao nao pode parar por causa disso
                print("Falha ao abrir para fora:", e)
            self.mexeu.wait(15)
            self.mexeu.clear()

    def estado(self):
        return "http://%s:%d" % (self.endereco, PORTA) if self.endereco else ""


# ---------------------------------------------------------------- atualizacao

def numero_versao(codigo):
    m = re.search(r'(?m)^VERSAO = "(\d+(?:\.\d+)*)"', codigo)
    return tuple(int(x) for x in m.group(1).split(".")) if m else None


def atualizar_programa():
    """Baixa a versao nova, confere, guarda a atual e troca. Devolve True se trocou."""
    try:
        with urllib.request.urlopen(urllib.request.Request(
                URL_ATUALIZACAO, headers={"Cache-Control": "no-cache"}), timeout=20) as r:
            codigo = r.read(2000000).decode("utf-8")
    except (OSError, ValueError):
        raise Falha("Não consegui baixar a versão nova. Tente mais tarde.")
    nova = numero_versao(codigo)
    if not nova or "class Medidor" not in codigo:
        raise Falha("O arquivo baixado não é o Internet de Casa. Mantive a versão atual.")
    if nova <= numero_versao('VERSAO = "%s"' % VERSAO):
        return False
    destino = os.path.abspath(__file__)
    tmp = destino + ".novo"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(codigo)
        teste = subprocess.run([sys.executable, tmp, "--testar"], stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        if teste.returncode:
            raise Falha("A versão nova veio com defeito. Mantive a atual.")
        shutil.copyfile(destino, destino + ".anterior")
        os.replace(tmp, destino)
    except (OSError, subprocess.TimeoutExpired):
        raise Falha("Não consegui gravar a versão nova. Mantive a atual.")
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return True


def reiniciar(modem):
    time.sleep(0.7)
    modem.sair()
    os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), "--sem-abrir"])


# ---------------------------------------------------------------- pagina

ICONE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><rect width="512" height="512" rx="112" fill="#1a1b1f"/>
<g fill="none" stroke="#f3f1ea" stroke-width="34" stroke-linecap="round"><path d="M112 224a204 204 0 0 1 288 0"/>
<path d="M170 290a122 122 0 0 1 172 0"/></g><circle cx="256" cy="366" r="30" fill="#4fc98f"/></svg>"""

WEBMANIFESTO = json.dumps({
    "name": "Internet de Casa", "short_name": "Internet", "start_url": "/", "display": "standalone",
    "background_color": "#1a1b1f", "theme_color": "#1a1b1f",
    "icons": [{"src": "/icone.svg", "sizes": "any", "type": "image/svg+xml"}]})

PAGINA = r"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#1a1b1f"><title>Internet de Casa</title>
<link rel="manifest" href="/manifesto.json"><link rel="icon" href="/icone.svg">
<style>
:root{color-scheme:dark;--fundo:#1a1b1f;--cartao:#24262b;--botao:#33363d;--texto:#f3f1ea;--fraco:#b3b5bb;--linha:#3a3d44;
--serie:#5b9bf5;--bom:#4fc98f;--ruim:#ff6156;--meio:#f0b64a}
*{box-sizing:border-box;margin:0}
body{background:var(--fundo);color:var(--texto);font:400 1rem/1.4 Inter,Roboto,system-ui,sans-serif;
padding:calc(16px + env(safe-area-inset-top)) 16px calc(24px + env(safe-area-inset-bottom));max-width:560px;margin:auto}
h1{font-size:1.35rem;font-weight:600}h2{font-size:1rem;font-weight:600}
.sit{display:flex;gap:8px;align-items:baseline;margin:4px 0 16px;color:var(--fraco)}
.sit i{flex:none;width:10px;height:10px;border-radius:50%;background:var(--fraco)}
.sit.bom i{background:var(--bom)}.sit.ruim i{background:var(--ruim)}.sit.meio i{background:var(--meio)}
section{background:var(--cartao);border-radius:20px;padding:16px;margin-bottom:12px}
.fraco{color:var(--fraco);font-size:.875rem}
.vel{display:flex;flex-wrap:wrap;gap:4px 24px;margin:8px 0 2px}
.vel b{display:block;font-size:2.5rem;line-height:1.1;font-weight:600;font-variant-numeric:tabular-nums}
.vel small{font-size:.875rem;font-weight:400;color:var(--fraco)}
.vel div+div b{font-size:1.6rem;line-height:1.72}
button{font:inherit;font-weight:600;color:var(--texto);background:var(--botao);border:0;border-radius:24px;
min-height:48px;padding:10px 18px;width:100%;cursor:pointer}
button.pri{background:var(--texto);color:#1a1b1f;margin-top:14px}button:disabled{opacity:.6}
button:focus-visible,summary:focus-visible{outline:3px solid var(--serie);outline-offset:2px}
svg{display:block;width:100%;margin-top:12px;touch-action:pan-y;overflow:visible}
svg text{fill:var(--fraco);font-size:12px}
#dica{min-height:1.4em;margin-top:6px}
.topo{display:flex;justify-content:space-between;gap:8px;align-items:baseline;flex-wrap:wrap}
ul{list-style:none;padding:0;margin-top:8px}
li{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 12px;padding:10px 0;border-top:1px solid var(--linha)}
li>span:last-child{margin-left:auto;text-align:right}
summary::after{content:'';width:8px;height:8px;margin:-4px 0 0 10px;border:solid;border-width:0 2px 2px 0;transform:rotate(45deg)}
details[open] summary::after{transform:rotate(225deg);margin-top:4px}
summary{min-height:44px;display:flex;align-items:center;color:var(--fraco);cursor:pointer}
label{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:48px;margin-top:6px}
input[type=checkbox]{width:24px;height:24px;accent-color:var(--bom);flex:none}
input:not([type=checkbox]){font:inherit;color:var(--texto);background:var(--fundo);border:1px solid #7b7f88;border-radius:12px;
min-height:48px;padding:10px 14px;width:100%;margin-top:4px}
input:focus-visible{outline:3px solid var(--serie);outline-offset:1px}
.campo{display:block;margin-top:12px}
.ap{align-items:center;flex-wrap:nowrap}.ap>button.nome{all:unset;box-sizing:border-box;flex:1;min-width:0;min-height:48px;cursor:pointer;overflow-wrap:anywhere}
.ap>button.nome:focus-visible{outline:3px solid var(--serie);border-radius:8px}
.ap .fraco{display:block}.ap>button:not(.nome){flex:none;width:auto;min-width:112px;padding:10px 14px}
.ap>.eu{flex:none;text-align:right;color:var(--fraco);font-size:.875rem;max-width:35%}
.ap.edita{display:block}.dupla{display:flex;gap:8px;margin-top:8px}
button.perigo{background:var(--ruim);color:#1a1b1f}
.ap.abre{flex-wrap:wrap}.esc{flex:1 0 100%;flex-wrap:wrap;margin:2px 0 6px}.esc button{flex:1 1 130px;width:auto}
.hr{display:flex;align-items:center;gap:4px;margin-top:8px}.hr>span{flex:1}.hr b{min-width:2.9em;text-align:center;font-size:1.35rem;font-variant-numeric:tabular-nums}
.hr button{flex:none;width:52px;min-height:52px;padding:0;font-size:1.5rem;line-height:1;touch-action:manipulation;user-select:none;-webkit-user-select:none}
.dias{display:flex;gap:4px;margin-top:14px}.dias button{flex:1;min-width:0;width:auto;padding:0;border-radius:12px;font-size:min(.8125rem,15px);color:var(--fraco)}
.dias button[aria-pressed=true]{background:var(--serie);color:#1a1b1f}.resumo{margin:12px 0}button.salva{background:var(--texto);color:#1a1b1f}
.tempos{flex:1 0 100%;display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:6px 0}.tempos p{grid-column:1/-1}
.ap .tempos button{min-width:0;padding:0;border-radius:14px;font-size:min(.9375rem,17px)}
#evig{font-size:1.15rem;font-weight:600;margin-top:4px;overflow-wrap:anywhere;user-select:all}
.novo{color:var(--meio);font-weight:600}.barrado{color:var(--ruim);font-weight:600}
.erro{border-left:4px solid var(--ruim);padding:2px 0 2px 10px;margin-top:10px}
[hidden]{display:none!important}
</style></head><body>
<h1>Internet de casa</h1>
<p class="sit" id="sit" role="status"><i></i><span></span></p>
<section id="perguntar" hidden><h2 id="tper"></h2>
<p class="fraco" id="pper"></p>
<button class="pri" id="sim">Sim, é a minha casa</button></section>
<section id="ap"><div class="topo"><h2>Quem está na rede</h2><span class="fraco" id="conta"></span></div>
<p class="erro" id="eap" role="alert" hidden></p>
<form id="fmodem" hidden><p class="fraco">Entre no modem uma vez para ver os aparelhos e poder bloquear. O acesso fica guardado só neste celular.</p>
<label class="campo">Usuário do modem<input id="usu" autocapitalize="characters" autocomplete="off" spellcheck="false" placeholder="CLARO_XXXXXX"></label>
<label class="campo">Senha do modem<input id="sen" type="password" autocomplete="off"></label>
<label>Mostrar a senha<input type="checkbox" id="mos"></label>
<button class="pri" id="ent">Entrar no modem</button></form>
<p class="fraco" id="aviso"></p><ul id="lap"></ul>
<details id="dfora"><summary id="sfora"></summary><ul id="lfora"></ul></details>
<details id="dsobre"><summary>Como funciona o bloqueio</summary><p class="fraco">O aparelho bloqueado continua no Wi-Fi, mas fica sem internet até você liberar. Fica gravado no modem: vale mesmo com este celular desligado.</p>
<p class="fraco" style="margin-top:8px">Por horário, o próprio modem corta e devolve a internet nos dias e horas que você escolher, ou depois do tempo que você marcar.</p>
<p class="fraco" style="margin-top:8px">Alguns celulares conseguem trocar de endereço e voltar como um aparelho novo. Se isso acontecer, troque a senha do Wi-Fi.</p>
<button id="esq" style="margin-top:12px">Esquecer o acesso ao modem</button></details></section>
<section><h2>Velocidade</h2><div id="vel"></div>
<button class="pri" id="medir">Medir agora</button>
<details id="dvel"><summary>Medições anteriores</summary><ul id="lvel"></ul></details>
<label><span id="taut"></span><input type="checkbox" id="auto"></label></section>
<section><div class="topo"><h2>Oscilação</h2><span id="osc"></span></div>
<p class="fraco">Tempo de resposta, em ms. Quanto mais baixo e reto, melhor.</p>
<div id="graf"></div><p class="fraco" id="dica"></p>
<details id="dosc"><summary>Ver em números, por hora</summary><ul id="losc"></ul></details></section>
<section><h2>Quedas e falhas em 7 dias</h2><p class="fraco" id="cob"></p><ul id="lq"></ul></section>
<section id="vig"><h2>Ver de fora de casa</h2>
<form id="fvig"><p class="fraco">Use só no celular que fica sempre em casa, na tomada. Ele mede o dia todo, e você vê esta tela de qualquer lugar pelo Tailscale.</p>
<label class="campo">Crie uma senha para entrar de fora<input id="svig" type="password" autocomplete="new-password" minlength="8"></label>
<label>Mostrar a senha<input type="checkbox" id="mvig"></label>
<button class="pri" id="bvig">Deixar este celular de vigia</button></form>
<div id="ovig" hidden><p id="pvig"></p><p id="evig"></p><button id="dvig" style="margin-top:12px">Parar de vigiar</button></div>
<p class="erro" id="xvig" role="alert" hidden></p></section>
<section><div class="topo"><h2>Atualização</h2><span class="fraco" id="ver"></span></div>
<p id="pat" class="fraco" role="status">Suas medições, nomes e o acesso ao modem continuam salvos.</p>
<button id="atu" style="margin-top:12px">Procurar versão nova</button></section>
<script>
const $=i=>document.getElementById(i),SVG='http://www.w3.org/2000/svg';let est;
const el=(t,x,c)=>{const e=document.createElement(t);if(x!=null)e.textContent=x;if(c)e.className=c;return e};
const nu=v=>v>=100?String(Math.round(v)):v.toFixed(v>=10?0:1).replace('.',',');
const hora=t=>new Date(t*1000).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'});
function dia(t){const d=new Date(t*1000),h=new Date();const x=Math.round((new Date(h.getFullYear(),h.getMonth(),h.getDate())-new Date(d.getFullYear(),d.getMonth(),d.getDate()))/864e5);
return x==0?'Hoje':x==1?'Ontem':d.toLocaleDateString('pt-BR',{day:'2-digit',month:'2-digit'})}
function dura(s){s=Math.max(1,Math.round(s));if(s<60)return s+' s';const m=Math.round(s/60);if(m<60)return m+' min';return Math.floor(m/60)+' h'+(m%60?' '+m%60+' min':'')}
const SIT={iniciando:['','Começando a medir'],fora:['','Fora do Wi-Fi de casa. Medição parada.'],outra:['','Este Wi-Fi não é o da sua casa. Medição parada.'],
perguntar:['meio','Falta confirmar o Wi-Fi'],conferindo:['meio','Conferindo uma falha'],queda:['ruim','Sem internet agora'],casa:['bom','Internet funcionando']};
const CAUSA={operadora:'Internet da Claro',wifi:'Wi-Fi ou modem',saida:'Celular fora do Wi-Fi. Caiu ou você saiu',painel:'Painel do modem travado, com internet'};
function linha(a,b){const l=el('li');l.append(el('span',a),el('span',b));return l}
function mostra(){
 $('ver').textContent='Versão '+est.versao;const s=SIT[est.situacao];$('sit').className='sit '+s[0];$('sit').lastChild.textContent=est.vigia&&s==SIT.fora?'O celular que vigia está sem o Wi-Fi':s[1];vigia();
 const outra=est.situacao=='outra';$('perguntar').hidden=est.remoto||est.situacao!='perguntar'&&!outra;
 $('tper').textContent=outra?'O modem mudou?':'Este Wi-Fi é o da sua casa?';
 $('pper').textContent=outra?'Este modem não é o que eu conhecia. Só confirme se você estiver em casa e tiver trocado ou resetado o modem.':'A ferramenta só mede aqui. Em outras redes, ela fica parada.';
 aparelhos();
 const v=est.velocidades,box=$('vel');box.textContent='';
 if(v.length){const d=el('div',null,'vel');for(const[k,n]of[['baixar','Baixar'],['enviar','Enviar']]){const c=el('div',n,'fraco');const b=el('b',nu(v[0][k]));b.style.color='var(--texto)';b.append(el('small',' Mb/s'));c.append(b);d.append(c)}
  box.append(d,el('p',dia(v[0].t)+', '+hora(v[0].t),'fraco'))}
 else box.append(el('p','Nenhuma medição ainda.','fraco'));
 if(est.erro_teste)box.append(el('p',est.erro_teste));
 const emcasa=['casa','conferindo','queda'].includes(est.situacao);
 $('medir').disabled=est.testando||!emcasa;$('medir').textContent=est.testando?'Medindo…':emcasa?'Medir agora':'Só mede no Wi-Fi de casa';
 $('dvel').hidden=v.length<2;$('lvel').replaceChildren(...v.slice(1).map(x=>linha(dia(x.t)+', '+hora(x.t),nu(x.baixar)+' / '+nu(x.enviar)+' Mb/s')));
 $('auto').checked=est.automatico;
 $('osc').textContent=est.oscila==null||!emcasa?'':est.oscila?'▲ Oscilando':'✓ Estável';$('osc').style.color=est.oscila?'var(--meio)':'var(--bom)';
 grafico();
 const h={};for(const[t,m,f]of est.minutos){const k=Math.floor(t/3600)*3600;(h[k]=h[k]||[]).push([m,f])}
 $('losc').replaceChildren(...Object.keys(h).sort((a,b)=>b-a).map(k=>{const ms=h[k].map(x=>x[0]).filter(x=>x!=null);
  return linha(dia(+k)+', '+hora(+k),ms.length?'média '+Math.round(ms.reduce((a,b)=>a+b)/ms.length)+' ms, pior '+Math.round(Math.max(...ms))+' ms':'sem internet')}));
 $('dosc').hidden=!est.minutos.length;
 const q=est.quedas;$('cob').textContent=est.medidos7?'Medi '+dura(est.medidos7*60)+' nesses dias. Fora desse tempo, uma queda não aparece aqui.':'As quedas aparecem aqui quando a medição começar.';
 const mo=est.modem.desde;if(mo&&emcasa&&est.modem.entrou)$('cob').textContent+=' O modem está ligado desde '+dia(mo).toLowerCase()+', '+hora(mo)+'.';
 const tudo=[...q,...est.reinicios.map(t=>({inicio:t,re:1}))].sort((a,b)=>b.inicio-a.inicio);
 $('lq').replaceChildren(...tudo.map(x=>{if(x.re)return linha(dia(x.inicio)+', '+hora(x.inicio),'O modem religou');const l=el('li'),a=el('span',dia(x.inicio)+', '+hora(x.inicio));a.append(el('br'),el('span',est.vigia&&x.causa=='saida'?'Wi-Fi fora do ar':CAUSA[x.causa],'fraco'));
  l.append(a,el('span',x.fim==null?'agora, há '+dura(est.agora-x.inicio):x.fim<0?'pelo menos '+dura(-x.fim-x.inicio):dura(x.fim-x.inicio)));return l}));
 if(!tudo.length&&est.medidos7)$('lq').append(linha('Nenhuma queda enquanto eu media',''));
}
function s(t,a,x){const e=document.createElementNS(SVG,t);for(const k in a)e.setAttribute(k,a[k]);if(x!=null)e.textContent=x;return e}
let toque=null,edita=null,abre=null,prog=null,ocupado=null,erroAp='',entrando=false;
const bt=(x,f,c)=>{const b=el('button',x,c);b.type='button';b.onclick=f;return b};
const DIAS=['Dom','Seg','Ter','Qua','Qui','Sex','Sáb'],hm=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0');
function quais(d){const k=d.join('');return k=='0123456'?'todos os dias':k=='12345'?'seg a sex':k=='06'?'sáb e dom':d.map(x=>DIAS[x].toLowerCase()).join(', ')}
function quando(q){return!q?'feito na página do modem':(q.inicio==q.fim?'dia inteiro':hm(q.inicio)+' às '+hm(q.fim))+', '+quais(q.dias)}
function programa(a){
 const l=el('li',null,'ap edita'),f=el('form'),res=el('p',null,'resumo'),er=el('p',null,'erro'),d=el('div',null,'dupla'),ok=el('button','Salvar','salva'),dd=el('div',null,'dias');er.hidden=true;er.setAttribute('role','alert');
 const pinta=()=>{const n=prog.dias.length;res.textContent=!n?'Escolha pelo menos um dia.':prog.inicio==prog.fim?'Escolha horas diferentes.':
   'Fica sem internet das '+hm(prog.inicio)+' às '+hm(prog.fim)+(prog.fim&&prog.fim<prog.inicio?' do dia seguinte':'')+', '+quais(prog.dias)+'.';ok.disabled=!n||prog.inicio==prog.fim};
 f.append(el('span',a.nome));
 for(const[k,t]of[['inicio','Bloqueia'],['fim','Libera']]){const r=el('div',null,'hr'),b=el('b',hm(prog[k]));
  const muda=s=>{prog[k]=((Math.floor(prog[k]/30)+(s>0?1:prog[k]%30?0:-1))*30+1440)%1440;b.textContent=hm(prog[k]);pinta()};
  // Segurar o botao anda sozinho, para nao precisar de muitos toques.
  const passo=(x,s,nome)=>{let t1=0,t2=0,longo=false;const c=bt(x,()=>{if(!longo)muda(s);longo=false}),para=()=>{clearTimeout(t1);clearInterval(t2)};c.setAttribute('aria-label',nome+' para '+(k=='inicio'?'bloquear':'liberar'));
   c.onpointerdown=()=>{para();longo=false;t1=setTimeout(()=>{longo=true;muda(s);t2=setInterval(()=>c.isConnected?muda(s):para(),130)},450)};
   c.onpointerup=c.onpointerleave=c.onpointercancel=para;c.oncontextmenu=e=>e.preventDefault();return c};
  b.setAttribute('aria-live','polite');r.append(el('span',t),passo('−',-1,'Mais cedo'),b,passo('+',1,'Mais tarde'));f.append(r)}
 DIAS.forEach((n,i)=>{const b=bt(n,()=>{prog.dias=prog.dias.includes(i)?prog.dias.filter(x=>x!=i):[...prog.dias,i].sort();b.setAttribute('aria-pressed',prog.dias.includes(i));pinta()});b.setAttribute('aria-pressed',prog.dias.includes(i));dd.append(b)});
 const sai=bt('Cancelar',()=>{prog=null;lista()});d.append(sai,ok);f.append(dd,res);
 if(est.modem.relogio)f.append(el('p','O relógio do modem marca '+est.modem.relogio+'. O bloqueio segue a hora dele.','erro'));
 f.append(er,d);pinta();
 f.onsubmit=async e=>{e.preventDefault();f.querySelectorAll('button').forEach(b=>b.disabled=true);ok.textContent='Gravando…';er.hidden=true;
  if(await acao('horario',prog)){prog=null;return lista()}
  er.textContent=erroAp;er.hidden=false;erroAp='';$('eap').hidden=true;f.querySelectorAll('button').forEach(b=>b.disabled=false);ok.textContent='Salvar'};
 l.append(f);return l}
function aparelho(a){
 if(prog&&prog.mac==a.mac)return programa(a);
 const l=el('li',null,'ap');
 if(edita==a.mac){l.className='ap edita';const f=el('form'),i=el('input');i.value=a.meu_nome;i.maxLength=40;i.placeholder='Exemplo: Celular da Ana';i.setAttribute('aria-label','Nome do aparelho');
  const d=el('div',null,'dupla'),ok=el('button','Salvar');d.append(bt('Cancelar',()=>{edita=null;lista()}),ok);
  f.append(el('span',(a.do_modem?a.do_modem+', ':'')+'endereço '+a.mac,'fraco'),i,d);
  f.onsubmit=async e=>{e.preventDefault();ok.disabled=true;await acao('nome',{mac:a.mac,nome:i.value});edita=null;lista()};l.append(f);setTimeout(()=>i.focus());return l}
 const n=bt('',()=>{edita=a.mac;abre=null;lista()},'nome'),d=el('span',null,'fraco');n.append(el('span',a.nome));n.setAttribute('aria-label',a.nome+', mudar o nome');
 const p=[];const H=a.horario;if(a.bloqueado)d.append(el('span','Bloqueado','barrado'));else if(a.ate)d.append(el('span','Bloqueado até '+(dia(a.ate)=='Hoje'?'':'amanhã, ')+hora(a.ate),'barrado'));else if(H&&H.agora)d.append(el('span','Sem internet agora','barrado'));else if(a.novo)d.append(el('span','Novo','novo'));
 if(a.ativo){p.push(a.por);if(a.sinal&&a.por!='Cabo')p.push('sinal '+a.sinal)}else p.push('desconectado');if(a.nome=='Sem nome')p.push('final '+a.mac.slice(-5));
 d.append((d.firstChild?', ':'')+p.join(', '));n.append(d);if(H)n.append(el('span','Bloqueio: '+H.quando.map(quando).join('; '),'fraco'));l.append(n);
 if(a.eu)l.append(el('span',est.vigia?'Celular que vigia':'Este celular','eu'));
 else{const c=abre==a.mac,faz=(r,x)=>{abre=null;ocupado=a.mac;lista();acao(r,Object.assign({mac:a.mac},x)).then(()=>{ocupado=null;lista()})},
   b=bt(ocupado==a.mac?'Aguarde…':a.bloqueado||a.ate?'Liberar':c?'Fechar':H?'Horário':'Bloquear',()=>{if(a.bloqueado)return faz('bloquear',{sim:false});if(a.ate)return faz('tempo',{minutos:0});abre=c?null:a.mac;lista()});
  b.disabled=!!ocupado;b.setAttribute('aria-label',b.textContent+' '+a.nome);l.append(b);
  if(c&&!a.bloqueado&&!a.ate){l.className='ap abre';b.setAttribute('aria-expanded','true');
   if(est.modem.tem_horario){const g=el('div',null,'tempos');g.append(el('p','Bloquear agora e voltar sozinho em:','fraco'));for(const[x,m]of[['15 min',15],['30 min',30],['45 min',45],['1 h',60],['2 h',120],['3 h',180],['4 h',240],['8 h',480]])g.append(bt(x,()=>faz('tempo',{minutos:m})));l.append(g)}
   const e=el('div',null,'dupla esc');
   e.append(bt('Até eu liberar',()=>faz('bloquear',{sim:true}),'perigo'));
   if(est.modem.tem_horario)e.append(bt(H?'Mudar horário':'Por horário',()=>{const q=H&&H.quando[0]||{inicio:1320,fim:360,dias:[0,1,2,3,4,5,6]};abre=null;prog={mac:a.mac,inicio:q.inicio,fim:q.fim,dias:[...q.dias]};lista()}));
   if(H)e.append(bt('Tirar horário',()=>faz('horario',{tirar:true})));l.append(e)}}
 return l}
function lista(){
 const t=est.modem.lista||[],em=t.filter(a=>a.ativo||a.bloqueado||a.horario||a.ate),fo=t.filter(a=>!em.includes(a));
 $('lap').replaceChildren(...em.map(aparelho));$('lfora').replaceChildren(...fo.map(aparelho));
 $('dfora').hidden=!fo.length;$('sfora').textContent='Já passaram por aqui ('+fo.length+')'}
function aparelhos(){
 const m=est.modem,casa=['casa','conferindo','queda'].includes(est.situacao),ver=casa&&m.entrou&&m.lista;
 $('fmodem').hidden=!casa||m.entrou||est.remoto;$('esq').hidden=est.remoto;$('lap').hidden=!ver;$('dsobre').hidden=!m.entrou;
 const e=erroAp||(casa&&m.erro);$('eap').hidden=!e;$('eap').textContent=e||'';
 $('aviso').textContent=!casa?est.vigia?'Aparece quando o Wi-Fi de casa voltar.':'Aparece quando você estiver no Wi-Fi de casa.':est.remoto&&!m.entrou?'Para ver os aparelhos, entre no modem pelo celular que fica em casa.':m.entrou&&!m.lista&&!e?'Buscando os aparelhos…':ver?'Toque no nome para mudar.':'';
 const n=(m.lista||[]).filter(a=>a.ativo).length;$('conta').textContent=ver?n+(n==1?' conectado':' conectados'):'';
 $('ent').disabled=entrando;$('ent').textContent=entrando?'Entrando…':'Entrar no modem';
 if(ver){if(!edita&&!prog)lista()}else{edita=prog=null;$('dfora').hidden=true}}
function vigia(){
 $('taut').textContent=est.vigia?'Medir a velocidade sozinho uma vez por dia':'Medir sozinho quando eu chegar em casa';
 $('vig').hidden=est.remoto;$('fvig').hidden=est.vigia;$('ovig').hidden=!est.vigia;
 $('pvig').textContent=est.endereco?'Ligado. No seu celular, com o Tailscale ligado, abra este endereço no Chrome:':'Falta ligar o Tailscale neste celular. Abra o aplicativo dele e deixe conectado.';$('evig').textContent=est.endereco}
async function mudaVigia(d){const b=$('bvig');b.disabled=true;$('xvig').hidden=true;const ok=await acao('vigia',d);b.disabled=false;
 if(ok)$('svig').value='';else{$('xvig').textContent=erroAp;$('xvig').hidden=false;erroAp='';aparelhos()}}
async function acao(r,d){erroAp='';try{const x=await fetch('/api/'+r,{method:'POST',headers:{'X-Internet':'1'},body:JSON.stringify(d||{})});if(!x.ok)erroAp=(await x.json()).erro}
 catch(e){erroAp='Não deu certo. Tente de novo.'}await busca();return!erroAp}
function grafico(){
 const g=$('graf'),W=g.clientWidth,H=150,B=20,T=8,L=30;const m=est.minutos;g.textContent='';
 if(!m.length){$('dica').textContent='O gráfico aparece depois de alguns minutos de medição.';return}
 const fim=est.agora,ini=Math.max(m[0][0]-60,fim-86400),x=t=>L+(t-ini)/(fim-ini)*(W-L);
 const vs=m.map(p=>p[1]).filter(v=>v!=null),pico=Math.max(40,...vs),passo=[20,50,100,250,500,1000,2500].find(k=>k*2>=pico)||5000,mx=passo*2,y=v=>T+(1-v/mx)*(H-B-T);
 const c=s('svg',{viewBox:`0 0 ${W} ${H}`,height:H,role:'img','aria-label':'Tempo de resposta nas últimas 24 horas'});
 for(const v of[0,passo,mx])c.append(s('line',{x1:L,x2:W,y1:y(v),y2:y(v),stroke:'var(--linha)','stroke-width':1}),s('text',{x:L-6,y:y(v)+4,'text-anchor':'end'},v));
 c.append(s('text',{x:L,y:H-3},hora(ini)),s('text',{x:W,y:H-3,'text-anchor':'end'},'agora'));
 const semnet=est.quedas.filter(q=>q.causa=='operadora'||q.causa=='wifi');
 for(const q of semnet){const a=q.inicio,b=q.fim==null?fim:Math.abs(q.fim);if(b<ini)continue;const xa=x(Math.max(a,ini));
  c.append(s('rect',{x:xa,y:T,width:Math.max(3,x(b)-xa),height:H-B-T,fill:'var(--ruim)',opacity:.55}))}
 // Junta os minutos em blocos de pelo menos 2 px e corta a linha onde nao houve medicao.
 const bloco=Math.max(60,Math.ceil((fim-ini)/((W-L)/2)/60)*60);let d='',ult=null,ac=null;const pts=[];
 for(const[t,v]of m){if(v==null||t<ini)continue;const k=Math.floor(t/bloco)*bloco;if(ac&&ac.k==k){ac.s+=v;ac.n++}else pts.push(ac={k,t,s:v,n:1})}
 for(const p of pts){p.v=p.s/p.n;const novo=!ult||p.k-ult.k>Math.max(300,bloco*2);p.so=novo;if(ult&&novo)ult.fimt=1;d+=(novo?'M':'L')+x(p.t).toFixed(1)+' '+y(p.v).toFixed(1);ult=p}
 c.append(s('path',{d,fill:'none',stroke:'var(--serie)','stroke-width':2,'stroke-linejoin':'round','stroke-linecap':'round'}));
 const mira=s('g',{});c.append(mira);
 const marca=px=>{toque=px;const p=pts.reduce((a,b)=>Math.abs(x(b.t)-px)<Math.abs(x(a.t)-px)?b:a,pts[0]);if(!p)return;
  mira.replaceChildren(s('line',{x1:x(p.t),x2:x(p.t),y1:T,y2:H-B,stroke:'var(--fraco)'}),s('circle',{cx:x(p.t),cy:y(p.v),r:5,fill:'var(--serie)',stroke:'var(--cartao)','stroke-width':2}));
  $('dica').textContent=dia(p.t)+', '+hora(p.t)+': '+Math.round(p.v)+' ms'};
 for(const e of['pointerdown','pointermove'])c.addEventListener(e,v=>marca(v.clientX-c.getBoundingClientRect().left));
 g.append(c);if(toque!=null)marca(toque);else $('dica').textContent=semnet.some(q=>Math.abs(q.fim??fim)>=ini)?'Faixa vermelha: sem internet. Toque para ver a hora.':'Toque no gráfico para ver a hora.';
}
async function busca(){try{const r=await fetch('/api/estado');if(r.status==401)return location.reload();est=await r.json();mostra()}catch(e){$('sit').className='sit ruim';$('sit').lastChild.textContent=est&&est.remoto?'Sem contato com a sua casa. A internet de lá pode ter caído. Os dados abaixo são da última vez.':'Ferramenta fechada. Abra o Termux e digite: internet'}}
async function manda(r,d){await fetch('/api/'+r,{method:'POST',headers:{'X-Internet':'1'},body:JSON.stringify(d||{})}).catch(()=>{});busca()}
$('fmodem').onsubmit=async e=>{e.preventDefault();entrando=true;aparelhos();const ok=await acao('entrar',{usuario:$('usu').value,senha:$('sen').value});entrando=false;if(ok)$('sen').value='';aparelhos()};
$('fvig').onsubmit=e=>{e.preventDefault();mudaVigia({ligar:true,senha:$('svig').value})};$('dvig').onclick=()=>mudaVigia({ligar:false});$('mvig').onchange=e=>$('svig').type=e.target.checked?'text':'password';
$('mos').onchange=e=>$('sen').type=e.target.checked?'text':'password';$('esq').onclick=()=>acao('esquecer');
$('atu').onclick=async()=>{const b=$('atu'),p=$('pat');b.disabled=true;b.textContent='Procurando…';let x=null;
 try{x=await(await fetch('/api/atualizar',{method:'POST',headers:{'X-Internet':'1'},body:'{}'})).json()}catch(e){}
 if(x&&x.trocou){p.textContent='Versão nova instalada. Reabrindo…';return setTimeout(()=>location.reload(),4000)}
 p.textContent=!x?'Não deu certo. Tente de novo.':x.erro||'Você já está na versão mais nova.';b.disabled=false;b.textContent='Procurar versão nova'};
$('medir').onclick=()=>manda('medir');$('sim').onclick=()=>manda('casa');$('auto').onchange=e=>manda('automatico',{ligado:e.target.checked});
addEventListener('resize',()=>est&&grafico());busca();setInterval(()=>document.hidden||busca(),3000);
document.addEventListener('visibilitychange',()=>document.hidden||busca());
</script></body></html>"""


PAGINA_SENHA = """<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#1a1b1f"><title>Internet de Casa</title><link rel="icon" href="/icone.svg">
%s</head><body><h1>Internet de casa</h1><p class="sit"><i></i><span>Você está vendo de fora de casa</span></p>
<section><form id="f"><label class="campo">Senha que você criou no celular que vigia
<input id="s" type="password" autocomplete="current-password"></label>
<label>Mostrar a senha<input type="checkbox" id="m"></label><button class="pri" id="b">Entrar</button>
<p class="erro" id="e" role="alert" hidden></p></form></section><script>
const $=i=>document.getElementById(i);$('m').onchange=e=>$('s').type=e.target.checked?'text':'password';
$('f').onsubmit=async v=>{v.preventDefault();$('b').disabled=true;$('e').hidden=true;let x='Não deu certo. Tente de novo.';
 try{const r=await fetch('/api/abrir',{method:'POST',headers:{'X-Internet':'1'},body:JSON.stringify({senha:$('s').value})});if(r.ok)return location.reload();x=(await r.json()).erro}catch(e){}
 $('e').textContent=x;$('e').hidden=false;$('b').disabled=false}
</script></body></html>""" % PAGINA[PAGINA.index("<style>"):PAGINA.index("</head>")]


class Pedido(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    SO_EM_CASA = ("/api/casa", "/api/entrar", "/api/esquecer", "/api/vigia", "/api/sair")

    def log_message(self, *a):
        pass

    def _responder(self, codigo, corpo, tipo="application/json; charset=utf-8", ficha=None):
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else json.dumps(corpo).encode()
        self.send_response(codigo)
        for k, v in (("Content-Type", tipo), ("Content-Length", str(len(dados))),
                     ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY")):
            self.send_header(k, v)
        if ficha:
            self.send_header("Set-Cookie", "vigia=%s; Max-Age=31536000; Path=/; HttpOnly; SameSite=Strict" % ficha)
        self.end_headers()
        self.wfile.write(dados)

    def _daqui(self):
        """So aceita a propria pagina, para nenhum site mandar comandos."""
        ip, porta = self.server.server_address[:2]
        nomes = (ip,) if self._remoto() else ("127.0.0.1", "localhost")
        return self.headers.get("Host") in ["%s:%d" % (n, porta) for n in nomes]

    def _remoto(self):
        return getattr(self.server, "remoto", False)

    def _pode(self):
        """De fora, so com a ficha que a senha libera."""
        if not self._remoto():
            return True
        m = re.search(r"(?:^|;\s*)vigia=([\w-]+)", self.headers.get("Cookie") or "")
        return self.server.porteiro.conhece(m and m.group(1))

    def do_GET(self):
        if not self._daqui():
            return self._responder(403, {"erro": "Acesso negado."})
        paginas = {"/": (PAGINA, "text/html; charset=utf-8"), "/icone.svg": (ICONE, "image/svg+xml"),
                   "/manifesto.json": (WEBMANIFESTO, "application/manifest+json")}
        rota = self.path.split("?")[0]
        if rota == "/" and not self._pode():
            self._responder(200, PAGINA_SENHA, "text/html; charset=utf-8")
        elif rota in paginas:
            self._responder(200, *paginas[rota])
        elif not self._pode():
            self._responder(401, {"erro": "Digite a senha."})
        elif rota == "/api/estado":
            self._responder(200, dict(self.server.medidor.estado(), modem=self.server.modem.estado(),
                                      remoto=self._remoto(), endereco=self.server.porteiro.estado()))
        else:
            self._responder(404, {"erro": "Não encontrado."})

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= 10000 or not self._daqui() or self.headers.get("X-Internet") != "1":
            self.close_connection = True
            return self._responder(403, {"erro": "Acesso negado."})
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._responder(400, {"erro": "Pedido inválido."})
        m, porteiro = self.server.medidor, self.server.porteiro
        d = d if isinstance(d, dict) else {}
        if self._remoto():
            if self.path == "/api/abrir":
                try:
                    return self._responder(200, {}, ficha=porteiro.entrar(d.get("senha", "")))
                except Falha as e:
                    return self._responder(409, {"erro": str(e)})
            if not self._pode():
                return self._responder(401, {"erro": "Digite a senha."})
            if self.path in self.SO_EM_CASA:
                return self._responder(409, {"erro": "Isso só dá para fazer no celular que fica em casa."})
        if self.path == "/api/vigia":
            try:
                porteiro.ligar(d.get("senha", "")) if d.get("ligar") is True else porteiro.desligar()
            except Falha as e:
                return self._responder(409, {"erro": str(e)})
        elif self.path == "/api/medir":
            if not m.em_casa():
                return self._responder(409, {"erro": "Só mede no Wi-Fi de casa."})
            m.testar()
        elif self.path == "/api/casa":
            m.e_minha_casa()
        elif self.path == "/api/automatico":
            m.h.ajustar("automatico", bool(d.get("ligado")))
        elif self.path in ("/api/entrar", "/api/bloquear", "/api/horario", "/api/tempo", "/api/nome", "/api/esquecer"):
            try:
                self._modem(self.server.modem, m, d)
            except Falha as e:
                return self._responder(409, {"erro": str(e)})
        elif self.path == "/api/atualizar":
            try:
                trocou = atualizar_programa()
            except Falha as e:
                return self._responder(409, {"erro": str(e)})
            if trocou:
                threading.Thread(target=reiniciar, args=(self.server.modem,), daemon=True).start()
            return self._responder(200, {"trocou": trocou})
        elif self.path == "/api/sair":
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        else:
            return self._responder(404, {"erro": "Não encontrado."})
        self._responder(200, {})


    def _modem(self, modem, medidor, d):
        if self.path == "/api/nome":
            return modem.nomear(d.get("mac"), d.get("nome", ""))
        if self.path == "/api/esquecer":
            return modem.sair(esquecer=True)
        if not medidor.em_casa():
            raise Falha("Isso só funciona no Wi-Fi de casa.")
        if self.path == "/api/bloquear":
            return modem.bloquear(d.get("mac"), d.get("sim") is True)
        if self.path == "/api/horario":
            return modem.programar(d.get("mac"), d.get("inicio"), d.get("fim"), d.get("dias"), d.get("tirar") is True)
        if self.path == "/api/tempo":
            return modem.temporizar(d.get("mac"), d.get("minutos"))
        usuario, senha = str(d.get("usuario", "")).strip(), str(d.get("senha", ""))
        if not usuario or not senha:
            raise Falha("Preencha o usuário e a senha do modem.")
        modem.entrar(usuario, senha)


# ---------------------------------------------------------------- inicio

def rodar_comando(*cmd):
    try:
        subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def criar_atalho():
    """Cria o comando curto 'internet' no Termux."""
    atalho = os.path.join(os.environ["PREFIX"], "bin", "internet")
    try:
        with open(atalho, "w") as f:
            f.write('#!%s/bin/sh\nexec python "%s" "$@"\n' % (os.environ["PREFIX"], os.path.abspath(__file__)))
        os.chmod(atalho, 0o755)
    except OSError:
        pass


def main():
    if "--testar" in sys.argv:
        return  # chegou ate aqui: o arquivo abre sem erro
    if "--voltar" in sys.argv:
        eu = os.path.abspath(__file__)
        if not os.path.exists(eu + ".anterior"):
            return print("Nao ha versao anterior guardada.")
        os.replace(eu + ".anterior", eu)
        os.execv(sys.executable, [sys.executable, eu])
    if "--esquecer" in sys.argv:
        for sufixo in ("", "-wal", "-shm"):
            try:
                os.remove(os.path.join(PASTA, "medicoes.db" + sufixo))
            except OSError:
                pass
        return print("Tudo apagado.")
    url = "http://127.0.0.1:%d/" % PORTA
    if NO_TERMUX:
        criar_atalho()
    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", PORTA), Pedido)
    except OSError:
        print("A ferramenta ja esta aberta em " + url)
        if NO_TERMUX:
            rodar_comando("termux-open-url", url)
        return
    servidor.daemon_threads = True
    servidor.medidor = Medidor(Historico())
    servidor.modem = Modem(servidor.medidor.h)
    servidor.porteiro = Porteiro(servidor.medidor.h)
    threading.Thread(target=servidor.porteiro.rodar, args=(servidor.medidor, servidor.modem), daemon=True).start()
    threading.Thread(target=servidor.medidor.rodar, daemon=True).start()
    threading.Thread(target=servidor.modem.rodar, args=(servidor.medidor,), daemon=True).start()
    print("\n  Internet de Casa aberta em  %s\n  Deixe o Termux aberto para continuar medindo.\n" % url)
    if NO_TERMUX:
        rodar_comando("termux-wake-lock")
        if "--sem-abrir" not in sys.argv:
            rodar_comando("termux-open-url", url)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\n  Fechada.")
    if servidor.medidor.em_casa():
        servidor.modem.sair()


if __name__ == "__main__":
    main()
