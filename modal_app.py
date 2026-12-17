"""Deploy: `modal deploy modal_app.py`. Clients connect to the TCP tunnel
address printed by `modal run modal_app.py::address`."""
import asyncio

import modal

app = modal.App("modal-redis")
image = modal.Image.debian_slim(python_version="3.12").add_local_python_source("modal_redis")
PORT = 6379


@app.function(image=image, min_containers=1, max_containers=1, timeout=24 * 3600)
async def serve():
    from modal_redis import ModalDictStore, Server

    with modal.forward(PORT, unencrypted=True) as tunnel:
        host, port = tunnel.tcp_socket
        modal.Dict.from_name("modal-redis-meta", create_if_missing=True)["address"] = f"{host}:{port}"
        await Server(ModalDictStore("modal-redis")).serve(port=PORT)


@app.local_entrypoint()
def address():
    print(modal.Dict.from_name("modal-redis-meta", create_if_missing=True).get("address"))
