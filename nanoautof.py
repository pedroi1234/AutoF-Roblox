import argparse
import os
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import cv2
import numpy as np
import pytesseract

if os.getenv("WAYLAND_DISPLAY"):
    from PIL import Image
else:
    import mss


def normalizar(texto):
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(ch for ch in texto if unicodedata.category(ch) != "Mn")
    texto = unicodedata.normalize("NFKC", texto)
    return texto.lower().strip()


def processar_para_ocr(imagem, preciso=False):
    cinza = cv2.cvtColor(imagem, cv2.COLOR_BGR2GRAY)

    if preciso:
        cinza = cv2.resize(cinza, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        cinza = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(cinza)
        _, texto_binario = cv2.threshold(cinza, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        variantes = (cinza, texto_binario)
        modos = ("7", "11")
    else:
        cinza = cv2.resize(cinza, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        cinza = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(cinza)
        _, texto_binario = cv2.threshold(cinza, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        variantes = (cinza, texto_binario)
        modos = ("7", "11")

    textos = []
    for variante in variantes:
        for modo in modos:
            texto = pytesseract.image_to_string(
                variante,
                lang="por+eng",
                config=f"--psm {modo} --oem 1",
            )
            textos.append(normalizar(texto))
    return " ".join(textos)


def encontrar_pegar(texto):
    texto = texto.replace("_", " ").replace("-", " ").replace(".", " ")
    palavras = texto.split()

    for palavra in palavras:
        if len(palavra) < 4:
            continue

        if "pega" in palavra or "pegar" in palavra:
            return True

        correspondencias = (
            "pegar", "pagar", "pegur", "pogar", "legar",
            "regar", "pegat", "pegor", "pegarf", "pagar",
        )
        if palavra[:2] in ("pe", "pa", "le", "re", "po"):
            iguais = max(
                sum(a == b for a, b in zip(palavra, referencia))
                for referencia in correspondencias
            )
            if iguais >= 3:
                return True

    texto_limpo = "".join(ch for ch in texto if ch.isalpha())
    return "pega" in texto_limpo or "pegar" in texto_limpo


def recortar_regiao(imagem, monitor, args):
    if not args.regiao:
        altura = int(monitor["height"] * args.altura_tela)
        topo = monitor["top"] + monitor["height"] - altura

        largura = min(int(monitor["width"] * 0.42), 520)
        esq = monitor["left"]
        return imagem[
            topo - monitor["top"]:monitor["height"],
            esq - monitor["left"]:esq - monitor["left"] + largura,
        ]

    x, y, largura, altura = args.regiao
    esquerda = monitor["left"] + x
    topo = monitor["top"] + y
    return imagem[topo - monitor["top"]:topo - monitor["top"] + altura,
                  esquerda - monitor["left"]:esquerda - monitor["left"] + largura]


def capturar_mss():
    with mss.MSS() as captura:
        monitor = captura.monitors[1]
        frame = np.array(captura.grab(monitor))
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        return frame, monitor


def capturar_wayland(arquivo):
    spectacle = subprocess.run(["which", "spectacle"], capture_output=True).stdout
    if spectacle:
        arquivo.unlink(missing_ok=True)
        resultado = subprocess.run(
            ["spectacle", "-b", "-n", "-m", "-o", str(arquivo)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=10,
        )
        if resultado.returncode == 0 and arquivo.exists():
            imagem = np.array(Image.open(arquivo).convert("RGB"))
            imagem = cv2.cvtColor(imagem, cv2.COLOR_RGB2BGR)
            return imagem, {"left": 0, "top": 0,
                            "width": imagem.shape[1], "height": imagem.shape[0]}

    grim = subprocess.run(["which", "grim"], capture_output=True).stdout
    if grim:
        try:
            return capturar_grim(arquivo)
        except RuntimeError:
            pass

    raise RuntimeError("Nenhum método de captura compatível ficou disponível. Use Spectacle no KDE ou reinicie em sessão X11.")


def dimensoes_monitor_wayland():
    try:
        import json
        resultado = subprocess.run(
            ["kscreen-doctor", "-j"],
            capture_output=True,
            text=True,
            timeout=3,
        )
        dados = json.loads(resultado.stdout)
        for saida in dados.get("outputs", []):
            if saida.get("enabled"):
                tamanho = saida.get("size")
                if tamanho:
                    return int(tamanho["width"]), int(tamanho["height"])
    except Exception:
        pass

    return 1920, 1080


def capturar_grim(arquivo):
    largura_tela, altura_tela = dimensoes_monitor_wayland()
    largura = 520
    altura = int(altura_tela * 0.30)
    x = 0
    y = altura_tela - altura

    resultado = subprocess.run(
        ["grim", "-g", f"{x},{y} {largura}x{altura}", str(arquivo)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=2,
    )
    if resultado.returncode != 0 or not arquivo.exists():
        raise RuntimeError(resultado.stderr.decode("utf-8", "replace").strip())

    imagem = np.array(Image.open(arquivo).convert("RGB"))
    imagem = cv2.cvtColor(imagem, cv2.COLOR_RGB2BGR)
    return imagem, {"left": 0, "top": y,
                    "width": largura, "height": altura}


def pressionar_f():
    try:
        import pyautogui
        pyautogui.FAILSAFE = False
        pyautogui.keyDown("f")
        pyautogui.keyUp("f")
        return True
    except Exception:
        pass

    if os.getenv("WAYLAND_DISPLAY"):
        wtype = subprocess.run(["which", "wtype"], capture_output=True).stdout
        if wtype:
            resultado = subprocess.run(["wtype", "-k", "f"],
                                       stdout=subprocess.DEVNULL,
                                       stderr=subprocess.PIPE,
                                       timeout=1)
            if resultado.returncode == 0:
                return True

    print("[ERRO] Não foi possível enviar F.", file=sys.stderr)
    return False


def argumentos():
    parser = argparse.ArgumentParser(description="Detecta o texto PEGAR no Roblox e pressiona F.")
    parser.add_argument("--auto", action="store_true", help="pressiona F automaticamente")
    parser.add_argument("--intervalo", type=float, default=0.01)
    parser.add_argument("--cooldown", type=float, default=0.12,
                        help="tempo mínimo entre duas teclas F")
    parser.add_argument("--altura-tela", type=float, default=0.45,
                        help="fração inferior da tela usada no modo padrão")
    parser.add_argument("--regiao", type=int, nargs=4, metavar=("X", "Y", "LARGURA", "ALTURA"),
                        help="região manual relativa ao monitor")
    parser.add_argument("--diagnostico", action="store_true",
                        help="mostra o OCR sem pressionar F")
    parser.add_argument("--coordenadas", action="store_true",
                        help="mede a região do mouse em dois passos")
    parser.add_argument("--preciso", action="store_true",
                        help="usa três variantes OCR; mais lento, mas mais tolerante")
    parser.add_argument("--spam-f", action="store_true",
                        help="pressiona F continuamente, sem usar OCR")
    parser.add_argument("--frequencia", type=float, default=0.05,
                        help="intervalo em segundos entre pressionamentos no modo --spam-f")
    return parser.parse_args()


def mostrar_coordenadas():
    try:
        import pyautogui
    except ImportError:
        print("[ERRO] pyautogui não está instalado no ambiente virtual.", file=sys.stderr)
        return 1

    print("Modo de coordenadas")
    print("Posicione o mouse no canto SUPERIOR ESQUERDO da área do PEGAR.")
    for segundos in range(5, 0, -1):
        print(f"Capturando posição em {segundos}...", end="\r", flush=True)
        time.sleep(1)

    x1, y1 = pyautogui.position()
    print(f"\nCanto superior esquerdo: X={x1}, Y={y1}")

    print("Agora posicione o mouse no canto INFERIOR DIREITO da área do PEGAR.")
    for segundos in range(5, 0, -1):
        print(f"Capturando posição em {segundos}...", end="\r", flush=True)
        time.sleep(1)

    x2, y2 = pyautogui.position()
    largura = abs(x2 - x1)
    altura = abs(y2 - y1)
    print(f"Canto inferior direito: X={x2}, Y={y2}")
    print(f"\nComando recomendado:")
    print(f"./.venv/bin/python nanoautof.py --auto --regiao {x1} {y1} {largura} {altura}")
    return 0


def iniciar():
    args = argumentos()
    if args.coordenadas:
        return mostrar_coordenadas()

    if args.spam_f:
        print("=" * 44)
        print("           AUTO F - MODO CONTINUO")
        print("=" * 44)
        print(f"Pressionando F a cada {args.frequencia:.3f}s")
        print("Pressione CTRL+C para sair.")
        try:
            while True:
                pressionar_f()
                time.sleep(args.frequencia)
        except KeyboardInterrupt:
            print("\nAuto F encerrado.")
            return 0

    if args.auto:
        modo = "AUTOMATICO"
    elif args.diagnostico:
        modo = "DIAGNOSTICO"
    else:
        modo = "DIAGNOSTICO (use --auto para pressionar F)"

    print("=" * 44)
    print("           AUTO F - ROBLOX")
    print("=" * 44)
    print(f"Modo: {modo}")
    print("Pressione CTRL+C para sair.")

    ultima_saida = 0.0
    ultimo_press = 0.0
    arquivo_wayland = Path("/tmp/autof-roblox-screen.png")

    try:
        while True:
            agora = time.monotonic()

            if os.getenv("WAYLAND_DISPLAY"):
                frame, monitor = capturar_wayland(arquivo_wayland)
            else:
                frame, monitor = capturar_mss()

            recorte = recortar_regiao(frame, monitor, args)
            if recorte.size == 0:
                raise RuntimeError("A região informada ficou fora da tela.")

            texto = processar_para_ocr(recorte, args.preciso)

            if agora - ultima_saida >= 2:
                print("\n[OCR] Texto identificado:")
                print(repr(texto[:500]))
                ultima_saida = agora

            if encontrar_pegar(texto):
                if agora - ultimo_press >= args.cooldown:
                    print("[DETECTADO] Palavra PEGAR encontrada.")
                    if args.auto:
                        if pressionar_f():
                            print("[SUCESSO] Tecla F pressionada.")
                        ultimo_press = time.monotonic()

            time.sleep(args.intervalo)

    except KeyboardInterrupt:
        print("\nAuto F encerrado.")
    except Exception as erro:
        print(f"\n[ERRO] {erro}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    args = argumentos()
    if args.coordenadas:
        mostrar_coordenadas()
    else:
        raise SystemExit(iniciar())