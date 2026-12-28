#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Teste da lampada - descobre qual codigo e qual jeito de enviar a lampada entende.

Roda no Termux do celular que tem infravermelho, apontado para a lampada:
  python luz.py
Nao muda nada no Controle de Casa. No fim mostra um resultado para fotografar.
"""
import subprocess
import sys
import time

# Comandos de cada tipo de controle: vermelho, verde, azul, branco, desliga, liga
TIPOS = {
    1: (0x00, 0xEF, (0x04, 0x05, 0x06, 0x07, 0x02, 0x03)),
    2: (0x00, 0xFF, (0x09, 0x08, 0x0A, 0x0B, 0x06, 0x07)),
    3: (0x00, 0xFF, (0x19, 0x1B, 0x11, 0x15, 0x1F, 0x0D)),
    4: (0x00, 0xFF, (0x58, 0x59, 0x45, 0x44, 0x41, 0x40)),
}
VERMELHO, VERDE, AZUL, BRANCO, DESLIGA, LIGA = range(6)


def sinal(tipo, tecla):
    """Um aperto do controle (padrao NEC), sem silencio no fim."""
    a, b, comandos = TIPOS[tipo]
    c = comandos[tecla]
    p = [9000, 4500]
    for byte in (a, b, c, c ^ 0xFF):
        for i in range(8):
            p += [560, 1690 if byte >> i & 1 else 560]
    return p + [560]


def curto(p):
    return [p]


def tres_curtos(p):
    return [p, p, p]


def longo(p):
    """Como o Controle de Casa manda hoje: tudo em um envio so."""
    return [(p + [108000 - sum(p)]) * 3 + [9000, 2250, 560, 96190]]


JEITOS = (("A", curto), ("B", tres_curtos), ("C", longo))
falhas = []


def mandar(tipo, tecla, jeito):
    for p in jeito(sinal(tipo, tecla)):
        try:
            r = subprocess.run(["termux-infrared-transmit", "-f", "38000", ",".join(map(str, p))],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10)
            erro = r.stdout.decode("utf-8", "replace").strip()
        except FileNotFoundError:
            sys.exit("Falta o termux-api. Digite: pkg install termux-api")
        except subprocess.TimeoutExpired:
            erro = "o Termux:API demorou demais"
        if erro:
            falhas.append(erro[:80])
            print("   erro:", erro[:80])


def perguntar(texto, aceitas):
    while True:
        r = input(texto).strip().lower()
        if r in aceitas:
            return r
        print("   Responda com um destes: " + ", ".join(aceitas))


def achar_tipo(jeito):
    outras = []
    for n, tipo in enumerate((3, 2, 1, 4), 1):
        while True:
            print("\nTeste %d de 4: olhe para a lâmpada..." % n)
            time.sleep(1.5)
            for tecla in (VERDE, VERMELHO, AZUL):
                mandar(tipo, tecla, jeito)
                time.sleep(2)
            r = perguntar(" 1 = ficou verde, vermelha e azul\n 2 = mudou, mas foi diferente\n"
                          " 3 = não mudou\n 0 = repetir\n Resposta: ", ("0", "1", "2", "3"))
            if r != "0":
                break
        if r == "1":
            return tipo, outras
        if r == "2":
            outras.append(tipo)
    return None, outras


def main():
    print("\nTESTE DA LÂMPADA\nDeixe a lâmpada acesa e a ponta de cima deste celular virada para ela.")
    input("Toque em Enter para começar. ")
    tipo, outras = achar_tipo(curto)
    usado = "curto"
    if tipo is None:
        print("\nAgora de outro jeito, com os mesmos 4 testes.")
        tipo, mais = achar_tipo(longo)
        outras += mais
        usado = "longo"
    linhas = ["código: " + (str(tipo) if tipo else "nenhum") + " (" + usado + ")"]
    if outras:
        linhas.append("mudou diferente: " + ", ".join(map(str, outras)))
    if tipo:
        print("\nAchei o código. Agora conte quantas vezes a cor muda.")
        for letra, jeito in JEITOS:
            input("\nParte %s. Toque em Enter e olhe para a lâmpada. " % letra)
            for tecla in (VERDE, VERMELHO, AZUL, BRANCO):
                mandar(tipo, tecla, jeito)
                time.sleep(2)
            linhas.append("parte %s: %s de 4" % (letra, perguntar(
                " Quantas trocas de cor você viu? (0 a 4): ", tuple("01234"))))
        input("\nÚltimo: ela deve apagar e acender. Toque em Enter e olhe. ")
        for tecla in (DESLIGA, LIGA):
            mandar(tipo, tecla, curto)
            time.sleep(3)
        linhas.append("apaga e acende: " + perguntar(" Apagou e acendeu? (s/n): ", ("s", "n")))
    linhas.append("erros: %d%s" % (len(falhas), " (" + falhas[0] + ")" if falhas else ""))
    print("\n========= RESULTADO =========")
    for x in linhas:
        print(" " + x)
    print("=============================\nMande uma foto desta tela.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nTeste fechado.")
