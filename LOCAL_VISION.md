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
