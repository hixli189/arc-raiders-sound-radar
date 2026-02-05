"""
Giriş penceresi: masaüstü yakalansa bile sıradan görünsün.
"Ses Özellikleri" görünümü; içerik oyun/radar adı içermez.
Eksik paketler varsa otomatik kurulur.
"""
from __future__ import annotations

import os
import subprocess
import sys

import tkinter as tk
from tkinter import messagebox


def _paketler_tam_mi() -> bool:
    try:
        import sounddevice  # noqa: F401
        import numpy  # noqa: F401
        return True
    except ImportError:
        return False


def _paketleri_kur(base: str) -> tuple[bool, str]:
    """requirements.txt ile paketleri kurar. (başarılı mı, hata mesajı)"""
    req = os.path.join(base, "requirements.txt")
    if not os.path.isfile(req):
        return False, "requirements.txt bulunamadı."
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", req, "-q"],
            cwd=base,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if r.returncode != 0:
            return False, (r.stderr or r.stdout or "pip hatası")[:500]
        return True, ""
    except subprocess.TimeoutExpired:
        return False, "Kurulum zaman aşımına uğradı."
    except Exception as e:
        return False, str(e)


def main() -> None:
    root = tk.Tk()
    root.title("Ses Özellikleri")
    root.geometry("380x200")
    root.resizable(False, False)
    root.configure(bg="#f0f0f0")

    base = os.path.dirname(os.path.abspath(__file__))
    if base not in sys.path:
        sys.path.insert(0, base)
    os.chdir(base)

    main_frame = tk.Frame(root, bg="#f0f0f0", padx=16, pady=16)
    main_frame.pack(fill=tk.BOTH, expand=True)

    tk.Label(
        main_frame,
        text="Ses cihazı ve dinleme",
        font=("Segoe UI", 10, "bold"),
        fg="#000000",
        bg="#f0f0f0",
    ).pack(anchor=tk.W, pady=(0, 8))

    tk.Label(
        main_frame,
        text="Varsayılan giriş cihazından ses dinlenebilir.\nGörselleştiriciyi başlatmak için aşağıdaki düğmeyi kullanın.",
        font=("Segoe UI", 9),
        fg="#333333",
        bg="#f0f0f0",
        justify=tk.LEFT,
    ).pack(anchor=tk.W, pady=(0, 16))

    def open_app() -> None:
        if not _paketler_tam_mi():
            root.config(cursor="wait")
            root.update()
            ok, err = _paketleri_kur(base)
            root.config(cursor="")
            if not ok:
                messagebox.showerror(
                    "Kurulum hatası",
                    f"Paketler kurulamadı:\n{err}",
                    parent=root,
                )
                return
            messagebox.showinfo("Bilgi", "Paketler kuruldu. Görselleştiriciyi açıyorum.", parent=root)
        try:
            from app import RadarApp
            root.destroy()
            app = RadarApp()
            app.run()
        except Exception as e:
            messagebox.showerror(
                "Açılamadı",
                f"Görselleştirici başlatılamadı:\n{e}",
                parent=root,
            )

    btn = tk.Button(
        main_frame,
        text="Görselleştiriciyi Başlat",
        font=("Segoe UI", 9),
        width=22,
        command=open_app,
        bg="#e5e5e5",
        fg="#000000",
        relief=tk.FLAT,
        padx=12,
        pady=6,
        cursor="hand2",
    )
    btn.pack(anchor=tk.W, pady=(0, 8))

    tk.Label(
        main_frame,
        text="Pencere başlığı: Ses Görselleştirici",
        font=("Segoe UI", 8),
        fg="#666666",
        bg="#f0f0f0",
    ).pack(anchor=tk.W)

    root.mainloop()


if __name__ == "__main__":
    main()
