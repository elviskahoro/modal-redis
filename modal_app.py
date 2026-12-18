"""Deploy: `modal deploy modal_app.py`. Clients connect to the TCP tunnel
address printed by `modal run modal_app.py::address`."""
import asyncio

import modal

app = modal.App("modal-redis")
image = modal.Image.debian_slim(python_version="3.12").pip_install("lupa>=2.2").add_local_dir("src/modal_redis", "/root/modal_redis")
PORT = 6379


@app.cls(image=image, min_containers=1, max_containers=1, scaledown_window=3600, timeout=24 * 3600)
class Redis:
    """A warm container starts the server on enter (a plain function with min_containers is never called)."""

    @modal.enter()
    def start(self):
        # Modal's enter loop is not kept alive, so the server gets its own thread and event loop.
        import threading

        from modal_redis import ModalDictStore, Server

        self.forward = modal.forward(PORT, unencrypted=True)
        tunnel = self.forward.__enter__()
        host, port = tunnel.tcp_socket
        modal.Dict.from_name("modal-redis-meta", create_if_missing=True)["address"] = f"{host}:{port}"
        threading.Thread(
            target=lambda: asyncio.run(Server(ModalDictStore("modal-redis")).serve(port=PORT)), daemon=True
        ).start()
        print(f"modal-redis listening via {host}:{port}", flush=True)

    @modal.method()
    def ping(self) -> str:
        return "ok"


@app.local_entrypoint()
def address():
    print(modal.Dict.from_name("modal-redis-meta", create_if_missing=True).get("address"))
