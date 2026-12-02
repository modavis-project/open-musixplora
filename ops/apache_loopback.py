"""Run an isolated Apache instance on loopback for resolver qualification."""
from contextlib import contextmanager
import grp
import os
import pwd
import shutil
import socket
import subprocess
import time
from pathlib import Path


@contextmanager
def apache(base):
    httpd = shutil.which("httpd") or shutil.which("apache2")
    if not httpd:
        raise SystemExit("Apache 2.4 is required for the local resolver test.")
    modules = next(p for p in (Path("/usr/libexec/apache2"), Path("/usr/lib/apache2/modules"),
                               Path("/usr/lib64/httpd/modules")) if p.exists())
    user = pwd.getpwuid(os.getuid()) if os.getuid() else pwd.getpwnam("www-data")
    group = grp.getgrgid(user.pw_gid)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    modules_needed = ["mpm_event", "authz_core", "unixd", "rewrite", "headers", "dir"]
    built_in = subprocess.check_output([httpd, "-l"], text=True)
    lines = [f'LoadModule {name}_module "{modules}/mod_{name}.so"' for name in modules_needed
             if f"{name}.c" not in built_in and (modules / f"mod_{name}.so").exists()]
    cfg = base / "httpd.conf"
    cfg.write_text("\n".join([
        f'ServerRoot "{base}"', *lines, "ServerName localhost", f"Listen 127.0.0.1:{port}",
        f"User {user.pw_name}", f"Group {group.gr_name}", f'PidFile "{base}/httpd.pid"',
        f'ErrorLog "{base}/errors.log"', f'DocumentRoot "{base}/www"', f'<Directory "{base}/www">',
        "Options FollowSymLinks", "AllowOverride FileInfo", "Require all granted", "</Directory>",
    ]) + "\n")
    subprocess.run([httpd, "-t", "-f", str(cfg)], check=True)
    process = subprocess.Popen([httpd, "-X", "-f", str(cfg)])
    try:
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError((base / "errors.log").read_text())
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        yield port
    finally:
        process.terminate()
        process.wait(timeout=6)
