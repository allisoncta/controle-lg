#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Lista os aparelhos do seu Wi-Fi e mostra quais aceitam conexao.

So pergunta "quem esta ai?". Nao muda nada em nenhum aparelho e nao envia o
resultado para lugar nenhum. Use apenas na rede da sua casa.
"""

import ipaddress
import re
import socket
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

PORTAS = {
    80: "pagina web", 443: "pagina web", 5000: "servico de midia", 6466: "controle Android TV",
    6467: "controle Android TV", 7000: "AirPlay", 8008: "Chromecast", 8009: "Chromecast",
    8060: "controle Roku", 8080: "pagina web", 8443: "pagina web", 9080: "DIAL/Netflix",
    3000: "controle TV LG", 3001: "controle TV LG", 8001: "controle TV Samsung",
    49152: "UPnP",
}
CONTROLE = {6466, 6467, 8060, 3000, 3001, 8001}
DECODER = re.compile(r"claro|embratel|\bnet\b|sagemcom|technicolor|arris|humax|kaon|\bpace\b|"
                     r"cisco|zinwell|skyworth|vantiva|commscope|decoder|set.?top|\bstb\b", re.I)


def meu_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 53))
        return s.getsockname()[0]
    finally:
        s.close()


def aberta(alvo):
    ip, porta = alvo
    try:
        socket.create_connection((ip, porta), 0.8).close()
        return ip, porta
    except OSError:
        return None


def anuncios(espera=5):
    """Aparelhos que se apresentam sozinhos na rede (UPnP/SSDP)."""
    achados = {}
    msg = ('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\n'
           "MX: 3\r\nST: ssdp:all\r\n\r\n").encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for _ in range(3):
            s.sendto(msg, ("239.255.255.250", 1900))
        fim = time.time() + espera
        while time.time() < fim:
            s.settimeout(max(0.1, fim - time.time()))
            dados, (ip, _) = s.recvfrom(8192)
            d = achados.setdefault(ip, {"onde": set(), "textos": set()})
            t = dados.decode("utf-8", "replace")
            for m in re.finditer(r"(?im)^(location|server):\s*(.+?)\s*$", t):
                d["onde" if m.group(1).lower() == "location" else "textos"].add(m.group(2))
    except OSError:
        pass
    finally:
        s.close()
    return achados


def descrever(ip, url):
    # So abre a descricao se ela estiver no proprio aparelho que respondeu.
    p = urlsplit(url)
    if p.scheme != "http" or p.hostname != ip:
        return []
    try:
        x = urllib.request.urlopen(url, timeout=3).read(100000).decode("utf-8", "replace")
    except (OSError, ValueError):
        return []
    achou = []
    for campo in ("friendlyName", "manufacturer", "modelName", "modelDescription"):
        m = re.search("<%s>([^<]{1,80})</%s>" % (campo, campo), x)
        if m and m.group(1).strip() not in achou:
            achou.append(m.group(1).strip())
    return achou


def nome_na_rede(ip):
    try:
        return ip, socket.gethostbyaddr(ip)[0]
    except OSError:
        return ip, ""


def limpo(t):
    return re.sub(r"[^\x20-\x7e\u00a0-\u024f]", "", t)[:70]


def detalhar(ip):
    """Olha um aparelho so: todas as portas e o que ele diz sobre si."""
    if not ipaddress.ip_address(ip).is_private:
        sys.exit("Use o IP de um aparelho da sua casa, como 192.168.1.5")
    print("\nCelular em %s. Olhando %s, leva ate 5 minutos...\n" % (meu_ip(), ip))
    with ThreadPoolExecutor(200) as g:
        portas = [r[1] for r in g.map(aberta, [(ip, p) for p in range(1, 65536)]) if r]
    print("Portas abertas: " + (", ".join(map(str, portas)) or "nenhuma"))
    info = anuncios().get(ip)
    for t in sorted(info["textos"]) if info else []:
        print("Sistema: " + limpo(t))
    for u in sorted(info["onde"]) if info else []:
        print("Descricao: " + limpo(u))
        for d in descrever(ip, u):
            print("    " + limpo(d))
    for p in portas[:25]:
        try:
            with urllib.request.urlopen("http://%s:%d/" % (ip, p), timeout=3) as r:
                x = r.read(20000).decode("utf-8", "replace")
                m = re.search(r"<title>([^<]{1,80})", x, re.I)
                print("Porta %d: pagina '%s' %s" % (p, limpo(m.group(1)) if m else "sem titulo",
                                                   limpo(r.headers.get("Server") or "")))
        except urllib.error.HTTPError as e:
            print("Porta %d: responde (codigo %d) %s" % (p, e.code, limpo(e.headers.get("Server") or "")))
        except Exception:
            pass
    print("\nTire um print desta tela.\n")


def main():
    if len(sys.argv) > 1:
        try:
            return detalhar(sys.argv[1])
        except ValueError:
            sys.exit("Escreva o IP assim: python procurar-aparelhos.py 192.168.1.5")
    try:
        eu = meu_ip()
    except OSError:
        sys.exit("O celular esta sem rede. Ligue o Wi-Fi e tente de novo.")
    end = ipaddress.ip_address(eu)
    if not end.is_private or not eu.startswith(("192.168.", "172.", "10.")):
        sys.exit("O celular nao esta num Wi-Fi de casa (IP %s). Desligue os dados moveis." % eu)
    if eu.startswith("10."):
        sys.exit("Esta rede (IP %s) pode ser a de dados moveis. Desligue os dados moveis e a VPN." % eu)
    base = eu.rsplit(".", 1)[0]
    print("\nRede %s.x - procurando, leva uns 40 segundos...\n" % base)
    ssdp = anuncios()
    alvos = [("%s.%d" % (base, i), p) for p in PORTAS for i in range(1, 255) if "%s.%d" % (base, i) != eu]
    portas = {}
    with ThreadPoolExecutor(120) as g:
        for r in g.map(aberta, alvos):
            if r:
                portas.setdefault(r[0], []).append(r[1])
        ips = {i for i in set(portas) | set(ssdp) if i.startswith(base + ".") and i != eu}
        nomes = dict(g.map(nome_na_rede, ips))
    suspeitos = []
    for ip in sorted(ips, key=lambda x: int(x.rsplit(".", 1)[1])):
        info = ssdp.get(ip, {"onde": set(), "textos": set()})
        desc = []
        for u in sorted(info["onde"])[:4]:
            desc += [d for d in descrever(ip, u) if d not in desc]
        nome = nomes.get(ip) if nomes.get(ip) != ip else ""
        print("* %s  %s" % (ip, limpo(nome or "")))
        if desc:
            print("    " + limpo(" / ".join(desc)))
        elif info["textos"]:
            print("    " + limpo(sorted(info["textos"])[0]))
        ab = sorted(portas.get(ip, []))
        if ab:
            print("    portas: " + ", ".join("%d (%s)" % (p, PORTAS[p]) for p in ab))
        if DECODER.search(" ".join([nome or ""] + desc + list(info["textos"]))):
            suspeitos.append(ip)
    if not ips:
        print("Nenhum aparelho respondeu. O roteador pode estar isolando os aparelhos.")
    print("\nPode ser o decodificador: " + (", ".join(suspeitos) if suspeitos else "nenhum com nome conhecido"))
    com = sorted(i for i in ips if CONTROLE & set(portas.get(i, [])))
    print("Aceitam controle pela rede: " + (", ".join(com) if com else "nenhum"))
    print("\nTire um print desta tela.\n")


if __name__ == "__main__":
    main()
