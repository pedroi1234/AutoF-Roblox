import threading
import time
import tkinter as tk
from tkinter import ttk
import os
import sys
import glob
import subprocess
import fcntl

import nanoautof


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Auto F - Roblox")
        self.root.geometry("420x260")
        self.root.resizable(False, False)

        self.running = False
        self.thread = None
        self.running_global = True
        self.last_hotkey = 0.0

        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Title.TLabel", font=("Noto Sans", 18, "bold"))
        style.configure("Status.TLabel", font=("Noto Sans", 11))
        style.configure("On.TButton", font=("Noto Sans", 12, "bold"))

        frame = ttk.Frame(root, padding=24)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Auto F", style="Title.TLabel").pack(pady=(0, 4))
        ttk.Label(frame, text="Pressione F continuamente", style="Status.TLabel").pack()

        settings = ttk.Frame(frame)
        settings.pack(fill="x", pady=(20, 12))

        ttk.Label(settings, text="Intervalo (segundos):").pack(side="left")
        self.frequencia = tk.StringVar(value="0.05")
        ttk.Entry(settings, textvariable=self.frequencia, width=8).pack(side="right")

        self.status = ttk.Label(frame, text="DESATIVADO", foreground="#9aa0a6", style="Status.TLabel")
        self.status.pack(pady=(4, 10))

        self.button = ttk.Button(frame, text="ATIVAR", command=self.toggle, style="On.TButton")
        self.button.pack(ipadx=28, ipady=10)

        ttk.Label(frame, text="Atalho: Ctrl + *", foreground="#777777").pack(pady=(8, 0))

        ttk.Label(frame, text="Feche esta janela para sair.", foreground="#777777").pack(pady=(4, 0))
        root.protocol("WM_DELETE_WINDOW", self.fechar)

        self.control_file = "/tmp/autof-roblox-toggle"
        try:
            with open(self.control_file, "r", encoding="utf-8") as arquivo:
                self.last_control = arquivo.read().strip()
        except OSError:
            self.last_control = ""
        self.check_control()

        self.iniciar_listener_global()

        ttk.Button(frame, text="CONFIGURAR ATALHO GLOBAL Ctrl+*", command=self.configurar_global).pack(pady=(6, 0))

        root.bind_all("<Key>", self.on_key)

        self.running = False
        try:
            open('/tmp/autof-roblox-state', 'w', encoding='utf-8').write('DESATIVADO')
        except Exception:
            pass

    def loop(self, intervalo):
        while self.running:
            nanoautof.pressionar_f()
            time.sleep(intervalo)

    def toggle(self):
        if self.running:
            self.running = False
            self.button.configure(text="ATIVAR")
            self.status.configure(text="DESATIVADO", foreground="#9aa0a6")
            try:
                open('/tmp/autof-roblox-state', 'w', encoding='utf-8').write('DESATIVADO')
            except Exception:
                pass
            return

        try:
            intervalo = float(self.frequencia.get().replace(",", "."))
            if intervalo < 0.01:
                raise ValueError
        except ValueError:
            self.status.configure(text="Use intervalo maior ou igual a 0.01", foreground="#d35400")
            return

        self.running = True
        self.button.configure(text="DESATIVAR")
        self.status.configure(text="ATIVO", foreground="#21a64a")
        try:
            open('/tmp/autof-roblox-state', 'w', encoding='utf-8').write('ATIVO')
        except Exception:
            pass
        self.thread = threading.Thread(target=self.loop, args=(intervalo,), daemon=True)
        self.thread.start()

    def fechar(self):
        self.running = False
        self.running_global = False
        self.root.destroy()

    def on_key(self, event):
        com_ctrl = bool(event.state & 0x4)
        tecla_asterisco = event.char == "*" or event.keysym in ("asterisk", "KP_Multiply")
        if not com_ctrl or not tecla_asterisco:
            return

        agora = time.monotonic()
        if agora - self.last_hotkey < 0.35:
            return
        self.last_hotkey = agora
        self.toggle()

    def check_control(self):
        try:
            if os.path.exists(self.control_file):
                with open(self.control_file, "r", encoding="utf-8") as arquivo:
                    valor = arquivo.read().strip()
                if valor and valor != self.last_control:
                    self.last_control = valor
                    if valor == "SHOW":
                        self.root.deiconify()
                        self.root.lift()
                    else:
                        self.toggle()
        except Exception:
            pass
        self.root.after(50, self.check_control)

    def iniciar_listener_global(self):
        try:
            from evdev import InputDevice, ecodes, list_devices
        except Exception as erro:
            self.status.configure(text=f"Listener indisponível: {erro}", foreground="#d35400")
            return

        ctrl_codes = {ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL}
        shift_codes = {ecodes.KEY_LEFTSHIFT, ecodes.KEY_RIGHTSHIFT}
        keypad_star = getattr(ecodes, "KEY_KPASTERISK", -1)

        dispositivos = []
        for caminho in list_devices():
            try:
                dispositivo = InputDevice(caminho)
                capacidades = set(dispositivo.capabilities().get(ecodes.EV_KEY, []))
                tem_ctrl = bool(capacidades & ctrl_codes)
                tem_shift = bool(capacidades & shift_codes)
                if ecodes.KEY_8 in capacidades and tem_ctrl and tem_shift:
                    dispositivos.append(dispositivo)
                else:
                    dispositivo.close()
            except (OSError, PermissionError):
                continue

        if not dispositivos:
            self.status.configure(text="Teclado global sem acesso", foreground="#d35400")
            return

        def ouvir():
            import selectors

            seletor = selectors.DefaultSelector()
            for dispositivo in dispositivos:
                seletor.register(dispositivo, selectors.EVENT_READ)

            pressionadas = set()
            while self.running_global:
                for chave, _ in seletor.select(timeout=0.2):
                    dispositivo = chave.fileobj
                    try:
                        eventos = dispositivo.read()
                    except (OSError, BlockingIOError):
                        continue

                    for evento in eventos:
                        if evento.type != ecodes.EV_KEY:
                            continue
                        tecla = (dispositivo.path, evento.code)
                        if evento.value == 0:
                            pressionadas.discard(tecla)
                            continue
                        if evento.value not in (1, 2):
                            continue
                        if evento.value == 1:
                            ctrl_ativo = any((dispositivo.path, codigo) in pressionadas
                                             for codigo in ctrl_codes)
                            shift_ativo = any((dispositivo.path, codigo) in pressionadas
                                              for codigo in shift_codes)
                            asterisco = (
                                evento.code == ecodes.KEY_8 and shift_ativo
                            ) or evento.code == keypad_star
                            if ctrl_ativo and asterisco:
                                agora = time.monotonic()
                                if agora - self.last_hotkey >= 0.35:
                                    self.last_hotkey = agora
                                    self.root.after(0, self.toggle)
                        pressionadas.add(tecla)

            for dispositivo in dispositivos:
                dispositivo.close()

        threading.Thread(target=ouvir, daemon=True).start()
        self.status.configure(text="ATALHO GLOBAL PRONTO: Ctrl+Shift+8", foreground="#218838")

    def configurar_global(self):
        home = os.path.expanduser("~")
        downloads = os.path.join(home, "Downloads")
        executavel = os.path.join(downloads, "AutoF-Roblox-Global")

        autostart = os.path.join(home, ".config", "autostart")
        os.makedirs(autostart, exist_ok=True)
        desktop = os.path.join(autostart, "autof-roblox.desktop")
        with open(desktop, "w", encoding="utf-8") as arquivo:
            arquivo.write("[Desktop Entry]\n")
            arquivo.write("Type=Application\n")
            arquivo.write("Name=Auto F Roblox\n")
            arquivo.write("Exec=" + executavel + " --background\n")
            arquivo.write("Terminal=false\n")
            arquivo.write("X-GNOME-Autostart-enabled=true\n")
            arquivo.write("Actions=toggle;\n")
            arquivo.write("\n[Desktop Action toggle]\n")
            arquivo.write("Name=Alternar Auto F Roblox\n")
            arquivo.write("Exec=" + executavel + " --toggle\n")
            arquivo.write("OnlyShowIn=KDE;\n")

        script = os.path.join(home, "Downloads", "setup-global-hotkey.sh")
        if not os.path.exists(script):
            script = os.path.join(home, "AutoF-Roblox", "setup-global-hotkey.sh")

        try:
            subprocess.Popen(["konsole", "-e", script])
            self.status.configure(text="CONCLUA A CONFIGURAÇÃO NO TERMINAL", foreground="#d35400")
        except Exception as erro:
            self.status.configure(text=f"Erro ao abrir configuração: {erro}", foreground="#d35400")


if __name__ == "__main__":
    if "--toggle" in sys.argv:
        with open("/tmp/autof-roblox-toggle", "w", encoding="utf-8") as arquivo:
            arquivo.write(str(time.time_ns()))
        raise SystemExit(0)

    instance_lock = open("/tmp/autof-roblox-instance.lock", "w", encoding="utf-8")
    try:
        fcntl.flock(instance_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if "--background" not in sys.argv:
            with open("/tmp/autof-roblox-toggle", "w", encoding="utf-8") as arquivo:
                arquivo.write("SHOW")
        raise SystemExit(0)

    root = tk.Tk()
    root.attributes("-topmost", True)
    app = App(root)
    if "--background" in sys.argv:
        root.withdraw()
    root.mainloop()
