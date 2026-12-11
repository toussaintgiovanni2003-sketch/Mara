# Local photo classification

MaRa can evaluate one local photo with Qwen3-VL 2B through Ollama. The result is a single advisory category for a reviewer: `flooding`, `road_blockage`, `drainage`, or `uncertain`.

With the existing requirements installed, add the optional image decoder and pull the model:

```sh
python -m pip install -r requirements-vision.txt
ollama pull qwen3-vl:2b-instruct
python -m mara.hub.vision /path/to/exercise-photo.jpg
```

Start Ollama on loopback as described in [LOCAL_QWEN.md](LOCAL_QWEN.md). The same command accepts `--model` for another local model tested against the same output contract. Use JPEG, PNG, or WebP up to 8 MiB and 12 megapixels. The decoder scales to a longest edge of at most 448 pixels and re-encodes without source metadata. Image pixels can still contain faces, plates and other identifying details. Use fictional test images for this prototype.

The command returns only a structured suggestion to the caller. It does not write to the report database. The input image is not sent to a hosted model. Treat a model failure or an `uncertain` result as a manual classification case. The model does not provide location, capture time, or any determination that a road is safe. A future uploader can collect a resident-confirmed place and observation time separately. The WhatsApp webhook still accepts text only.

See the [Ollama model card](https://ollama.com/library/qwen3-vl:2b-instruct) and [upstream model and license](https://huggingface.co/Qwen/Qwen3-VL-2B-Instruct).

## Run the prototype on a personal computer

Install Git, Python 3.11, and [Ollama](https://ollama.com/download). Use an isolated Python environment in the checkout. A machine with 8 GB RAM is a reasonable starting point for testing the vision model alone. Prefer 16 GB for running alongside the dashboard and other apps. Allow roughly 8 GB of free space for the checkout, dependencies and both model downloads. The live vision smoke used CPU and took 53–64 seconds per image on the test host. No GPU is required for that smoke test.

```sh
git clone --branch infrastructure/local-vision https://github.com/toussaintgiovanni2003-sketch/Mara.git
cd Mara
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-vision.txt
ollama pull qwen3-vl:2b-instruct
python -m mara.hub.vision /path/to/fictional-photo.jpg
```

On Windows PowerShell, use `py -3.11 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` in place of the corresponding commands. Have the Ollama app running, or start `ollama serve` in a separate terminal if a local service is unavailable. After the model download, the classifier can run offline against Ollama on loopback.

For the dashboard, follow the [private hub startup instructions](COORDINATION_HUB.md#start-a-private-hub). Pull `qwen3:4b` separately if you want local planning drafts. The photo command and dashboard can run on the same computer. Photo upload, caption extraction, place matching and the training queue are planned features. A future Google Maps lookup requires internet access and a Maps Platform project with billing and the relevant API enabled. A local place list can supply offline matches in the pilot area.
