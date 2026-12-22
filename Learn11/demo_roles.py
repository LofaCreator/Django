"""Запуск трёх кабинетов для локальной защиты. Команда из Learn11: python demo_roles.py."""

import os
import subprocess
import sys
import time
from pathlib import Path

PORTS = {"student": 8015, "admin": 8016, "teacher": 8017}


def serve(role):
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    from django.conf import settings
    from django.core.management import execute_from_command_line

    # Браузер разделяет cookie по домену, но не по портам. У каждого окна свои имена.
    # Порт не даёт прав: войти нужно обычным способом. База у трёх процессов общая.
    settings.SESSION_COOKIE_NAME = "learn11_session_" + role
    settings.CSRF_COOKIE_NAME = "learn11_csrf_" + role
    execute_from_command_line(
        ["manage.py", "runserver", f"127.0.0.1:{PORTS[role]}", "--noreload"]
    )


def main():
    processes = []
    try:
        for role, port in PORTS.items():
            print(f"{role} — http://127.0.0.1:{port}/desk/", flush=True)
            processes.append(
                subprocess.Popen([sys.executable, str(Path(__file__).resolve()), role])
            )
        while all(child.poll() is None for child in processes):
            time.sleep(0.5)
        raise SystemExit("Один из серверов остановлен. Проверьте порты 8015–8017.")
    except KeyboardInterrupt:
        pass
    finally:
        for child in processes:
            if child.poll() is None:
                child.terminate()
        for child in processes:
            child.wait()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    elif sys.argv[1] in PORTS:
        serve(sys.argv[1])
    else:
        raise SystemExit("Запуск всех трёх кабинетов: python demo_roles.py")
