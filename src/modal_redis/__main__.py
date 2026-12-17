import argparse
import asyncio

from .server import Server
from .store import MemoryStore, ModalDictStore

p = argparse.ArgumentParser(prog="modal-redis")
p.add_argument("--port", type=int, default=6379)
p.add_argument("--store", choices=["memory", "modal-dict"], default="memory")
p.add_argument("--dict-name", default="modal-redis")
a = p.parse_args()
store = ModalDictStore(a.dict_name) if a.store == "modal-dict" else MemoryStore()
asyncio.run(Server(store).serve(port=a.port))
