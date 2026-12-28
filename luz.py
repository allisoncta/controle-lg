#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Teste da lampada, parte 2 - acha a posicao e confere o pedido que vem do outro celular.

Roda no Termux do celular que tem infravermelho:
  python luz.py
Nao muda nada no Controle de Casa. No fim mostra um resultado para fotografar.
"""
import contextlib
import importlib.util
import io
import os
import select
import subprocess
import sys
import threading
import time

COMANDOS = {"VERMELHA": 0x04, "VERDE": 0x05, "AZUL": 0x06, "BRANCA": 0x07}
PASSO = float(os.environ.get("LUZ_PASSO", "3"))
falhas = []


def sinal(comando):
    """Um aperto do controle (padrao NEC, endereco 00 EF), sem silencio no fim."""
    p = [9000, 4500]
    for byte in (0x00, 0xEF, comando, comando ^ 0xFF):
        for i in range(8):
            p += [560, 1690 if byte >> i & 1 else 560]
    return p + [560]


def mandar(cor):
    try:
        r = subprocess.run(["termux-infrared-transmit", "-f", "38000", ",".join(map(str, sinal(COMANDOS[cor])))],
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
        erro = r.stdout.decode("utf-8", "replace").strip()
    except FileNotFoundError:
        sys.exit("Falta o termux-api. Digite: pkg install termux-api")
    except subprocess.TimeoutExpired:
        erro = "o Termux:API demorou demais"
    if erro:
        falhas.append(erro[:80])
        print("   erro:", erro[:80])


def tocou_enter(espera):
    """Espera ate 'espera' segundos. True se a pessoa tocou em Enter."""
    if select.select([sys.stdin], [], [], espera)[0]:
        sys.stdin.readline()
        return True
    return False


def limpar_teclado():
    """Esquece toques de Enter dados antes da pergunta."""
    while select.select([sys.stdin], [], [], 0)[0] and sys.stdin.readline():
        pass


def quantas(texto, maximo):
    limpar_teclado()
    while True:
        r = input(texto).strip()
        if r.isdigit() and int(r) <= maximo:
            return int(r)
        print("   Digite um número de 0 a %d e toque em Enter." % maximo)


def parte1():
    print("\nPARTE 1: ACHAR A POSIÇÃO\n"
          "O celular vai mandar vermelho e verde sem parar.\n"
          "Mexa nele devagar, com a ponta de cima para a lâmpada,\n"
          "até ela acompanhar. Aí apoie o celular e toque em Enter.")
    input("Toque em Enter para começar. ")
    for n in range(40):
        cor = ("VERMELHA", "VERDE")[n % 2]
        print("  %2d  agora tem que ficar %s" % (n + 1, cor), flush=True)
        mandar(cor)
        if tocou_enter(PASSO):
            return "Enter no envio %d" % (n + 1)
    return "40 envios, sem Enter"


def parte2():
    print("\nPARTE 2: CONTAR\nTire a mão do celular. Vou mandar 8 cores, uma por vez.\n"
          "Conte quantas vezes a lâmpada muda.", flush=True)
    time.sleep(PASSO + 1)
    for n, cor in enumerate(("AZUL", "BRANCA", "VERMELHA", "VERDE") * 2, 1):
        print("  %d de 8: %s" % (n, cor), flush=True)
        mandar(cor)
        time.sleep(PASSO)
    return quantas("Quantas vezes ela mudou? (0 a 8): ", 8)


def parte3():
    arquivo = os.path.expanduser(os.environ.get("LUZ_CONTROLE", "~/controle-lg.py"))
    try:
        sp = importlib.util.spec_from_file_location("controle", arquivo)
        c = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(c)
        with contextlib.redirect_stdout(io.StringIO()):
            servidor = c.ServidorEmissor(("0.0.0.0", c.PORTA_EMISSOR))
    except Exception as e:
        return ["parte 3: não abriu (%s)" % str(e)[:60]]
    certos = {",".join(map(str, sinal(x))): cor for cor, x in COMANDOS.items()}
    pedidos = []
    original = c.comando_ir

    def comando_ir(*cmd):
        pedidos.append(certos.get(cmd[-1], "outro sinal, %d tempos" % len(cmd[-1].split(","))))
        print("  chegou do S23: %s" % pedidos[-1], flush=True)
        return original(*cmd)
    c.comando_ir = comando_ir
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    limpar_teclado()
    print("\nPARTE 3: PELO S23\nNão mexa no celular. No S23, abra a lâmpada e toque no\n"
          "vermelho, no verde e no azul, esperando 3 segundos entre eles.\n"
          "Depois volte aqui e toque em Enter.", flush=True)
    input()
    servidor.shutdown()
    servidor.server_close()
    return ["app deste celular: " + c.VERSAO,
            "chegaram do S23: %d (%s)" % (len(pedidos), ", ".join(pedidos[:6]) or "nada"),
            "obedeceu ao S23: %d de 3" % quantas("Quantas vezes a lâmpada mudou pelo S23? (0 a 3): ", 3)]


def main():
    print("\nTESTE DA LÂMPADA 2\nDeixe a lâmpada acesa.")
    linhas = ["posição: " + parte1()]
    linhas.append("contagem: %d de 8" % parte2())
    linhas += parte3()
    linhas.append("erros: %d%s" % (len(falhas), " (" + falhas[0] + ")" if falhas else ""))
    print("\n========= RESULTADO =========")
    for x in linhas:
        print(" " + x)
    print("=============================\nMande uma foto desta tela.\nPara abrir o emissor de novo, digite:  controle")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nTeste fechado.")
