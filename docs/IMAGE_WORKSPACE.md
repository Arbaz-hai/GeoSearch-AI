# Image chat and workspace integrations

## Satellite map and spoken guidance

Open **Satellite map** and enter a landmark, place, or latitude and longitude. Image chat can open place matches when you ask “Show me a map of Kolkata” or choose **World map**. Place searches use Photon with OpenStreetMap data and a GeoNames city fallback via Open-Meteo. Coordinates resolve locally. NASA GIBS supplies the published time for each layer. The global NOAA-20 true-color mosaic updates daily. GOES East, GOES West and Himawari provide more frequent regional observations within their coverage. The app checks the catalog every five minutes while the map is open. Clouds, darkness, orbital gaps and publication delay can affect the image at a particular point. The street layer provides street-level detail. [NASA GIBS imagery](https://nasa-gibs.github.io/gibs-api-docs/access-basics/) · [Photon place search](https://github.com/komoot/photon) · [Open-Meteo geocoding](https://open-meteo.com/en/docs/geocoding-api).

In image chat, “What is visible around Mumbai?” looks up the place and reads its latest daily image. The reply includes the observation date and a link to the source tile. On the map, **Ask about this view** sends the satellite tile beneath the crosshair to local Qwen vision and shows the exact tile and date with the reply. Place searches and map tiles need internet access. The working library and the local voice are independent of the map providers.

On the street layer, **Ask about the street map** reads named roads and places from the OpenMapTiles vector tile at the crosshair. Records and coverage vary by zoom and location. The street-level imagery link opens Google Maps. [OpenFreeMap](https://openfreemap.org/) · [OpenMapTiles](https://openmaptiles.org/).

Open **Spoken language** in Image chat or Ask Pip to choose Hindi, Indian English, or Match the reply. Hindi is selected on first use. **Preview voice** plays an example. Voice questions receive spoken answers after recording stops. For Hindi, the chat can generate its answer directly in Devanagari. Speech from other screens is translated into the selected language when needed. **Mute**, **Stop** and **Listen** control playback.

Start GeoSearch with `.\start.cmd` from the project directory. After updating a running installation, press Ctrl+C in its terminal and start it again. The library is shared by accounts using this local workspace.

## Models and retrieval

For a fresh setup, install the core requirements and Ollama, then run these commands before starting the API. The existing installation already has the models and EuroSAT region index.

```powershell
.\.venv\Scripts\python.exe scripts/stage_assistant.py
ollama pull qwen3:0.6b
ollama pull qwen3-vl:2b-instruct
.\.venv\Scripts\python.exe scripts/index_regions.py
```

In **Image chat**, ask for a visible subject. Qwen3 rewrites the request and uses the previous search subject to resolve short follow-ups. CLIP compares the text with the 512-dimensional vectors of whole images and overlapping crops. Search returns up to five distinct images above a configurable-in-code similarity floor. A highlighted crop identifies the region that matched. These broad rectangles approximate location. Object outlines would require an object segmentation model. For an image-specific answer, choose **Ask about image** or open a library card. Metadata answers use the stored catalog, and Qwen3-VL receives only the selected image for visual questions. Model interpretations can be wrong, particularly with tiny satellite samples. The interface gives access to the image for inspection.

The pinned quantized [CLIP export](https://huggingface.co/Xenova/clip-vit-base-patch32) uses native 224-pixel model inputs. We preserve aspect ratio and compute vectors from a working image up to 512 pixels on the long edge. Small EuroSAT samples use one vector. Larger images with both sides at least 112 pixels use four additional overlapping regions. Embeddings go into a versioned cosine collection. The default embedded Qdrant supports a single server process. For larger collections set `GEOSEARCH_QDRANT_URL` to your Qdrant server in the server environment and re-run the backfill against the same server. Size server deployments for up to five points per image. Existing legacy index data remains available for the original search tools. [Qdrant ingestion](https://qdrant.tech/documentation/manage-data/points/) · [Qwen3](https://github.com/QwenLM/Qwen3) · [Qwen3-VL](https://ollama.com/library/qwen3-vl).

## Imports and image comparison

Use **Import imagery → Local path** for a 20–30 GB collection on the same computer. Enter the full folder or ZIP path. A file upload supports up to 32 GiB. The browser upload requires spool space on the system drive and a managed copy in the workspace. ZIP extraction also requires space for its uncompressed contents. A single background worker processes files individually while the UI remains available. Reopen the import dialog for counts, failures and retry. Duplicate records and partially written vectors are checked on retry. Source files remain available for original downloads. Keep the source folder in place when importing by path. For compatible dated scenes, run the existing temporal review explicitly after a large import.

For a manual comparison, choose two images with the same viewpoint and framing. The app resizes them to a common grid, calculates the per-pixel root-mean-square RGB difference, then highlights pixels exceeding the selected threshold. Fine, balanced and strong settings use 12, 24 and 48 RGB levels respectively (0–255). Visible green cover is the share of pixels with green greater than 1.12 times both red and blue and excess green above 15. A change from 50% to 80% is **+30 percentage points**. Lighting, season, framing, green-painted objects and compression affect these measurements. The method cannot establish ecological change or identify individual rooms inside a building from overhead imagery.

## Voice and Google

Recordings are limited to 29 seconds. With Sarvam enabled, the backend sends recordings for transcription and reply text for translation when needed and synthesis. **Keep speech on this device** uses local Whisper, local translation when needed and the staged Priyamvada Hindi voice or an installed system voice. The offline Hindi model card credits PravalX and the AI4Bharat corpus and lists the dataset under CC BY-NC-SA 4.0. The staging script downloads the model card with the weights. [Hindi voice model card](https://huggingface.co/rhasspy/piper-voices/blob/main/hi/hi_IN/priyamvada/medium/MODEL_CARD) · [Sarvam speech](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/bulbul-v3-best-practices).

For Google, copy `.env.example` to `.env`, fill the three Google fields and restart. In Google Cloud enable the Drive and Picker APIs, configure the consent screen and test users, and create a **Web application** OAuth client. Register the exact origin you open, for example `http://localhost:7860` and `http://127.0.0.1:7860`. Use the numeric project number and a browser API key restricted to your origins and the Picker API. The sign-in button verifies Google's ID token on the backend. Workspace settings requests separate Drive permission for a chosen file or export. Use the same Google account for both. [Google sign-in verification](https://developers.google.com/identity/gsi/web/guides/verify-google-id-token) · [Drive Picker](https://developers.google.com/workspace/drive/picker/guides/overview).

Drive supports images, ZIP files and Google Drawings exported as PNG. Google Sheets, CSV or Excel (.xlsx) can supply a manifest with the header `drive_file_id` and one accessible image file ID per row (up to 500). The `drive.file` scope requires the account to grant access to each referenced file, for example by selecting it in Picker. Exports create a Google Sheet from the catalog or copy one selected original to Drive. Google Sheets can download the exported catalog as Excel. OAuth access tokens are used for the current operation. [Drive export formats](https://developers.google.com/workspace/drive/api/guides/ref-export-formats).

## Measuring image area

In Change analysis choose **Try a library pair**, or upload two images of the same view. Select **Overhead imagery** for aerial scenes and **Street or ground photo** for ordinary photographs. **Class masks** shows the pixels behind each estimate. A library scene also has **Measure area coverage** in its detail panel. Its perspective setting carries over to image chat.

GeoSearch measures visible image pixels. Each pixel gets one class. COCO YOLOv8n-seg person masks take priority over terrain classes. The aerial DeepLabV3+ model identifies buildings, woodland, water and roads. SegFormer-B0 uses ADE20K classes for ground photos. A zero person share means the detector returned no visible mask. Distant people may be smaller than a pixel. The aerial vegetation category covers woodland and can omit grass and crops. [YOLO segmentation](https://docs.ultralytics.com/tasks/segment/) · [Aerial model and class definitions](https://qgis-plugin-deepness.readthedocs.io/en/latest/example/example_segmentation_landcover.html) · [Street model](https://huggingface.co/Xenova/segformer-b0-finetuned-ade-512-512)

The before and after columns use the full frame as denominator. Net change subtracts the two percentages. The class-change overlay measures locations where both predictions are sufficiently confident and the class switched. Building-footprint change includes both gains and losses. The published LEVIR-CD+ reference measures building change only. Colour sensitivity controls the independent RGB comparison. Camera motion, illumination and seasonal appearance can affect predictions.

The bundled sample uses eight official LEVIR-CD+ test pairs (sites 638–645), stored at 1024 × 1024 with their source change masks. Run `.\.venv\Scripts\python.exe scripts\stage_area.py --index` from the project with the server running to reproduce the import. The script verifies the downloads and the library importer skips duplicates. Near-native 512-pixel tiles preserve aerial detail up to a 1024-pixel longest edge. The app reuses masks across questions and caches completed sample comparisons. No models download during a query. [Dataset source](https://github.com/S2Looking/Dataset)

At zoom 14 or closer, Street map can measure the fraction of the source tile covered by mapped building, vegetation and water polygons. Polygons are clipped to the tile and merged within each class. Completeness depends on local mapping, and separate map layers can overlap.

The area breakdown is saved in the scene’s SQLite metadata on first measurement for each perspective. On the eight included pairs, full-resolution tiled inference yielded a pooled building-change intersection-over-union of 0.395 and a mean absolute error of 2.64 percentage points in changed building area. Resizing the full image to 512 pixels gave 0.231 IoU in the same comparison. These figures describe this small sample. They do not establish accuracy for other images or for people detection.

## Connecting an MCP client

Run the app, then configure a stdio MCP client to launch the absolute project path to `.venv\Scripts\python.exe` with arguments `-m app.workspace_mcp` and the project directory as its working directory (alternatively set `PYTHONPATH` to the project). Tools are `find_images`, `import_progress`, `import_drive_file` and `export_to_drive`. The adapter calls the local API on port 7860 or `GEOSEARCH_PORT`. For Google tools, supply the signed Google GeoSearch session as `GEOSEARCH_SESSION_TOKEN` and a short-lived `GOOGLE_DRIVE_ACCESS_TOKEN` for that same account with openid, email and drive.file scopes via the client's secret environment. The web UI obtains these credentials interactively. [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk).
