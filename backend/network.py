import json
from ipaddress import ip_network
from pathlib import Path
from threading import Lock

from pydantic import BaseModel, StrictBool

RADMIN = ip_network("26.0.0.0/8")
settings = Path(__file__).resolve().parents[1] / "data/network.json"
lock = Lock()


class NetworkOptions(BaseModel):
    lan: StrictBool
    radmin: StrictBool


def read_options():
    try:
        return NetworkOptions(**json.loads(settings.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return NetworkOptions(lan=True, radmin=True)
    except (OSError, ValueError, TypeError):
        print("Cannot read network.json; using loopback only.", flush=True)
        return NetworkOptions(lan=False, radmin=False)


def save_options(options):
    with lock:
        tmp = settings.with_suffix(".tmp")
        tmp.write_text(json.dumps(vars(options)), encoding="utf-8")
        tmp.replace(settings)
