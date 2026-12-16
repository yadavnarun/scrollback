# Third-party notices

Scrollback itself is MIT licensed (see [LICENSE](LICENSE)). It bundles or downloads the following, each under its own
licence.

## Fonts (bundled in the web app, the extension and the Docker image)

Installed from npm through [Fontsource](https://fontsource.org); all under the
[SIL Open Font License 1.1](https://openfontlicense.org):

- Funnel Display and Funnel Sans
- Instrument Sans
- Literata
- Source Serif 4

## Models (downloaded on first use, not distributed with Scrollback)

| Model | Used for | Licence |
|---|---|---|
| Whisper large-v3-turbo (OpenAI; MLX and faster-whisper conversions) | transcription | MIT |
| intfloat/multilingual-e5-large (int8 ONNX export by Xenova; full precision on installs from 0.4 and earlier) | search embeddings | MIT |
| BAAI/bge-reranker-v2-m3 (int8 ONNX export by onnx-community; full precision on installs from 0.4 and earlier) | search reranking | Apache-2.0 |
| TransNetV2 | shot detection | MIT |
| Demucs (Meta) | separating voice from music | MIT |
| Silero VAD | finding speech | MIT |
| RapidOCR / EasyOCR models | on-screen text | Apache-2.0 |

Python and JavaScript dependencies are listed in `backend/uv.lock`, `frontend/package-lock.json` and
`extension/package-lock.json`, with their licences in each package's metadata.
