import os
import sys
import traceback
from connection import user_home


def show_startup_error():
    log = user_home() / 'desktop-error.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text(traceback.format_exc(), encoding='utf-8')
    message = 'LocalCinema could not open. Repair its desktop runtimes using Setup. Details: ' + str(log)
    if os.name == 'nt':
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, 'LocalCinema', 0x10)
    else:
        print(message, file=sys.stderr)
    raise SystemExit(1)
