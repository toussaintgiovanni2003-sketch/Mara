# Run the coordination hub with local Qwen3-4B

The coordination hub uses Qwen to draft verification tasks from current, human-verified evidence and selected procedure excerpts. It can separately return a fixed set of possible privacy-risk labels for an incoming community report if raw-text inspection is explicitly enabled. The example keeps that setting off. Evidence minimization, source freshness, feasibility checks, human approval, and the rules fallback do not require Qwen. The model gets no publishing or dispatch tools.

## Start the model

Install Ollama using its [official instructions](https://ollama.com/download). In one terminal, or in the environment of the installed service, run:

```sh
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_NUM_PARALLEL=1 ollama serve
```

If the installer already started a service, apply these settings to that service instead of starting a second listener. In another terminal:

```sh
ollama pull qwen3:4b
ollama list
```

The tested quantized model is about 2.5 GB. Download and startup storage, RAM and CPU latency depend on the host. Start with one model request at a time. The hub serializes its local model calls. Its bounded prompt uses short reference aliases for evidence and procedures, then resolves them back to the real audit IDs. The Ollama API stays on loopback. Run the hub on the same machine.

## Start the hub

Follow [COORDINATION_HUB.md](COORDINATION_HUB.md) to configure the reviewer and source credentials and start FastAPI. The example file `examples/coordination/config.json` selects `qwen3:4b`. The dashboard status shows whether the model is installed, missing or unreachable. The draft records its method and labels each task by origin. Rules-based follow-ups remain visible even when Qwen drafts only a subset. An installed model is not a health guarantee. Review the actual draft and citations.

## Verify with synthetic inputs

From the repository root, with test dependencies installed and the local Ollama service running:

```sh
MARA_RUN_QWEN_SMOKE=1 python -m pytest -q -s tests/test_local_qwen.py
```

The smoke test uses a temporary SQLite database, fictional source records and generated test credentials. It checks a real local draft with audit IDs, verifies that a blocked staging option stays blocked, records human approval, and separately exercises the privacy-risk classifier on a fictional message. The default CI suite skips the model tests because it has no model service. No inference fees are required for local use. [Qwen3-4B model card](https://huggingface.co/Qwen/Qwen3-4B)
