import argparse
import os
import socket
import subprocess
import sys
from urllib.parse import quote

ENV_FORMAT = "{{range .Config.Env}}{{println .}}{{end}}"


def _wsl_output(raw: bytes) -> str:
    """O wsl.exe escreve os próprios erros em UTF-16LE; o podman, em UTF-8."""
    encoding = "utf-16-le" if b"\x00" in raw else "utf-8"
    return raw.decode(encoding, errors="replace").strip()


def container_env(distro: str, container: str) -> dict[str, str]:
    command = ["podman", "container", "inspect", container, "--format", ENV_FORMAT]
    done = subprocess.run(
        ["wsl.exe", "-d", distro, "-e", "sudo", "-n", *command],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        cause = _wsl_output(done.stderr) or _wsl_output(done.stdout)
        sys.exit(f"podman inspect {container} na distro {distro} falhou: {cause}")
    lines = done.stdout.decode("utf-8").split("\n")
    return dict(line.partition("=")[::2] for line in lines if "=" in line)


def database_env(env: dict[str, str], container: str, port: int) -> dict[str, str]:
    if "POSTGRES_PASSWORD" not in env:
        sys.exit(f"o contêiner {container} não define POSTGRES_PASSWORD")
    user = env.get("POSTGRES_USER", "postgres")
    database = env.get("POSTGRES_DB", user)
    url = f"postgresql://{quote(user, safe='')}@127.0.0.1:{port}/{quote(database, safe='')}"
    return {"TEST_DATABASE_URL": url, "PGPASSWORD": env["POSTGRES_PASSWORD"]}


SSL_REQUEST = b"\x00\x00\x00\x08\x04\xd2\x16\x2f"


def require_postgres(port: int) -> None:
    """A porta publicada pelo Podman aceita TCP mesmo sem Postgres atrás; só o SSLRequest,
    respondido com N ou S, prova que ele atende."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=3) as connection:
            connection.sendall(SSL_REQUEST)
            answer = connection.recv(1)
    except OSError as exc:
        sys.exit(f"o Postgres em 127.0.0.1:{port} não responde: {exc}")
    if answer not in (b"N", b"S"):
        sys.exit(f"o Postgres em 127.0.0.1:{port} não responde: a porta aceita, mas nada atende")


def main() -> int:
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--distro", default="podman-machine-default")
    parser.add_argument("--container", default="plataforma-linha-de-base")
    parser.add_argument("--port", type=int, default=55432)
    ours, pytest_args = parser.parse_known_args()
    database = database_env(container_env(ours.distro, ours.container), ours.container, ours.port)
    require_postgres(ours.port)
    child = {**os.environ, **database}
    pytest = subprocess.Popen([sys.executable, "-m", "pytest", *pytest_args], env=child)
    try:
        return pytest.wait()
    except KeyboardInterrupt:
        return pytest.wait()


if __name__ == "__main__":
    sys.exit(main())
