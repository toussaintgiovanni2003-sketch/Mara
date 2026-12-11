# Dependencies and licensing

The dependency manifests list the directly installed tools. Compatible transitive versions are resolved by pip. Consult installed distribution metadata and bundled license files for the resolved versions.

| Dependency | Use | License |
| --- | --- | --- |
| [CPython](https://docs.python.org/3/license.html) | Python runtime and standard library | PSF License |
| [SQLite](https://sqlite.org/copyright.html) | Embedded database accessed through `sqlite3` | Public domain |
| [FastAPI](https://github.com/fastapi/fastapi) | API routing and validation integration | MIT |
| [Pydantic](https://github.com/pydantic/pydantic) | Data models and request validation | MIT |
| [Starlette](https://github.com/Kludex/starlette) | ASGI and static-file support via FastAPI | BSD-3-Clause |
| [Uvicorn](https://github.com/Kludex/uvicorn) | ASGI server | BSD-3-Clause |
| [HTTPX2](https://github.com/pydantic/httpx2) | Test client dependency | BSD-3-Clause |
| [pytest](https://github.com/pytest-dev/pytest) | Test runner | MIT |
| [actions/checkout](https://github.com/actions/checkout) and [actions/setup-python](https://github.com/actions/setup-python) | GitHub Actions setup | MIT |

The UI uses system fonts and repository-owned assets.

Stage 2 classification uses Python standard-library modules and synthetic examples included with MaRa. It introduces no external model, inference service or third-party model license.

The signed peer prototype uses [cryptography](https://github.com/pyca/cryptography) for Ed25519. The upstream project offers Apache-2.0 or BSD-3-Clause licensing. Android compilation uses the [Android SDK Build Tools](https://developer.android.com/tools/releases/build-tools) and a JDK. The practice APK uses Android platform APIs and MaRa’s exported model counts without bundling the Python runtime.

The optional USB bench tooling uses the [Meshtastic Python SDK](https://github.com/meshtastic/python) under GPL-3.0 and [PyPubSub](https://github.com/schollii/pypubsub) under BSD-2-Clause. Review the SDK's distribution obligations before combining or packaging it with MaRa.

The coordination map's local coastline is derived from the [Natural Earth 1:10m Admin 0 Countries dataset](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-admin-0-countries/), distributed in the [public domain](https://www.naturalearthdata.com/about/terms-of-use/).

The optional local photo classifier uses [Pillow](https://github.com/python-pillow/Pillow) under the HPND license and [Qwen3-VL-2B-Instruct](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct) under Apache 2.0. The model is downloaded separately through Ollama.
