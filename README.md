# Piecework Studio

A local computer vision workspace for matching photographs of loose jigsaw pieces to reference artwork. The solver uses continuous image coordinates and transparent foreground masks, so irregular random cuts work without a rectangular grid. A fresh installation opens **Alpine Lake**, an original illustrated example with six photographed-style pieces. The backend runs the matcher to populate its tray.

## Run locally

Use Python 3.12 and Node.js 22 or later. Run these commands from the repository root. On Windows, activate the environment with `.venv\Scripts\Activate.ps1`. On macOS or Linux, use `source .venv/bin/activate`.

```sh
python -m venv .venv
# Activate the environment before continuing.
python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open [the studio](http://127.0.0.1:8000) or [interactive API documentation](http://127.0.0.1:8000/docs). During frontend development, run `npm --prefix frontend run dev` in a second terminal. Vite proxies API and image requests to port 8000. All matching runs on the CPU. The installed app requires no network services or API keys.

### Run over Wi-Fi

1. On the computer hosting the app, follow the setup above through `npm --prefix frontend run build`. Keep the virtual environment active.
2. Find the host computer's Wi-Fi IPv4 address. On Windows, run `ipconfig` and look for **IPv4 Address** under the connected **Wireless LAN adapter Wi-Fi**. On macOS or Linux, check the connected Wi-Fi network's details in system settings.
3. From the repository root, start Uvicorn with that address in place of the loopback address. Replace `192.168.2.53` in this example with your host's Wi-Fi IPv4 address.

   ```sh
   python -m uvicorn backend.main:app --host 192.168.2.53 --port 8000
   ```

4. Keep the server running and open `http://192.168.2.53:8000` on a phone or computer connected to the same Wi-Fi. Use the address and port from your server command.

If the page opens on the host but another device cannot connect, check that the host firewall allows inbound TCP traffic on the chosen port for your private network. Guest Wi-Fi networks may isolate devices from each other.

### Docker

```sh
docker compose up --build
```

Open the same studio URL. Compose persists projects in the `puzzle-data` volume. The native installation stores SQLite metadata and images under `data/`. Set `PUZZLE_DATA` to choose a different location. Back up that whole directory with the server stopped. Use one Uvicorn worker because job scheduling and descriptor caches are process-local.

## Use with a physical puzzle

1. Open **Projects → New project**. Enter the physical dimensions in centimeters and the manufacturer's piece count. For a 1,000-piece Cobble Hill puzzle, enter **1000**. Upload a clear image of the complete artwork, avoiding box lettering and glare where possible.
2. Review the detected crop. Before adding photographs, use **Project tools → Adjust reference corners** to mark the artwork's top-left, top-right, bottom-right and bottom-left corners. The solver preserves the rectified image at the resolution implied by these edges. The upload limit is 25 megapixels.
3. Photograph up to 50 separated pieces against a plain, contrasting surface. Keep the surface visible around the image boundary. In **Source Image**, select **Take photo** to open the rear camera on supported mobile browsers, or upload an existing photo.
   To trim the loaded photo, select **Crop source image**, drag around the area to keep, and select **Apply crop**. Leave room around each piece. Cropping clears segments and matches from that photo so you can segment it again.
4. Select a numbered thumbnail. The inspector shows the rotated extraction, corresponding reference crop, similarity scores and up to five distinct locations. Select a rank to see its transformed contour on the canvas. Zoom, use the hand to pan, or switch to the **Pieces** layer.
5. **Confirm** saves a placement. **Reject** removes the selected hypothesis. **Adjust placement** accepts coordinates and rotation, or click the canvas to choose a center, then confirm. Completion counts confirmed placements against the configured total.
6. Use the tray filters for status, dominant color, texture, approximate straight edges and artwork half. Under **Project tools → Correct segmentation**, paint missing foreground or erase background and gaps. Applying a correction regenerates that photograph's pieces and clears its previous placements. Other photographs retain their piece IDs.
7. To use a partially assembled puzzle, choose **Align board photograph**. Include a sufficiently detailed assembled region. The **Board** view displays the aligned photograph, and **Unfilled** dims pixels estimated to contain matching artwork. Board occupancy reduces the rank of covered candidate centers. Confirmed pieces appear as contours.

Scores are heuristic similarities. A close runner-up or little texture marks a result uncertain. A uniform piece may have a plausible center and a poorly determined angle. The overlap warning uses area and solidity and can miss touching pieces of similar size. Printed box graphics, patterned backgrounds, perspective differences and repeated imagery can all reduce reliability.

## Implementation

With OpenCV, you can enter the expected number of pieces in the source photo (1–50) before selecting **Segment pieces**. This prioritizes complete shapes inside the frame. Review the outlines before matching, especially if fewer pieces were found than expected.

Upload a photo under **Source Image**, choose **OpenCV** or **Ideogram 4.6 (local ComfyUI)**, then click **Segment pieces**. ComfyUI must be running on `127.0.0.1:8188` with the models and nodes used by `AcademiaSD_Ideogram-4.6_Edit_Masked.json`. Set `PUZZLE_COMFY_ROOT` if your installation is outside `C:\ComfyUI_windows_portable\ComfyUI`. Review the outlines, correct the mask if needed, then click **Match pieces**. Matching uses the original photo pixels.

| Module | Responsibility |
| --- | --- |
| `backend/vision.py` | Reference quadrilateral detection, homography, segmentation, extraction, descriptor pyramid and candidate scoring |
| `backend/main.py` | Upload validation, white balance, SQLite persistence, background jobs, board registration, global assignment and review endpoints |
| `backend/example.py` | Seeded original artwork, irregular masks, transformed photographs and location labels |
| `frontend/src.tsx` | React workspace, project creation, canvas, tray, mask editor, filters and match inspector |
| `benchmark.py` | Independent measurement against synthetic ground truth |

Mask extraction combines border-color estimation in LAB, morphological cleanup and connected components. The alpha channel preserves holes. Outer contours supply placement outlines. The initial scale estimate uses reference area per piece and measured foreground area. Physical dimensions are project metadata.

A cached reference contains a coarse search image, a feature level and the full-resolution refinement image. SIFT correspondences on contrast-normalized images undergo RANSAC verification to propose similarity transforms. Masked normalized correlation and color differences search a 360° sweep at three initial scales. A nonmaximum distance filter keeps distinct centers. Local searches refine angle, position and scale, then combine correlation with LAB differences and multi-scale gradient agreement. Rotated template reuse is scoped to each piece. A binary assignment optimizer considers contour intersection conflicts, including confirmed placements. An ambiguous or conflicting suggestion remains available for review.

Board registration estimates a projective transform from verified SIFT correspondences. Artwork differences after registration supply an approximate occupancy mask. Changes in lighting or similarly colored backgrounds can affect this mask.

### API

FastAPI serves the complete schema at `/openapi.json` and Swagger UI at `/docs`. Paths below are relative to `/api/projects`.

| Method and path | Input and result |
| --- | --- |
| GET `/` | Project IDs and names |
| POST `/` | Multipart name, count, width, height and reference file. Returns the new ID |
| GET `/{id}` | Project snapshot, piece IDs, mask image URLs, candidate lists and current job progress |
| PUT `/{id}/corners` | JSON `points` containing four source-image pixel coordinates in clockwise order |
| POST `/{id}/photos` | Multipart image `file`. Returns HTTP 202 while segmentation and matching run |
| PUT `/{id}/photos/{photo}/mask` | Multipart binary mask image `file` of the original photo dimensions. White denotes foreground |
| POST `/{id}/board` | Multipart board image `file`. Registers the board and updates occupancy-based ranks |
| PATCH `/{id}/pieces/{number}` | JSON `action` (confirm or reject), zero-based `index`, optional `x`, `y` and `angle` for confirmation |

Candidate centers and contours use rectified-reference pixels, with the origin at the top left. Positive angles rotate the extraction counterclockwise. Scale measures reference pixels per source pixel. Poll the project snapshot for `job.active`, `done`, `total` and error messages. A completed batch commits as a unit. An interrupted batch can be uploaded again.

## Validation

```sh
python -m pip install pytest httpx
python -m pytest -q
python benchmark.py --output examples/benchmark.json
```

The benchmark recreates the example images from a deterministic seed, applies random rotations and scale, a small projective warp, lighting changes, blur, noise and background specks, then segments the photo and runs the matcher. Label overlap associates each extraction with its ground truth. A candidate center within 20 reference pixels counts as a localization hit. Rotation error is measured separately using circular angular distance. Mask intersection-over-union (IoU), first-choice position error, rotation error and matching time are recorded for every extraction. Timings exclude reference preparation, segmentation, assignment and browser operations.

The checked-in CPU run on a 1200 × 760 reference image recovered **4/6** centers at rank one and **5/6** within five candidates, averaging **0.52 seconds per piece**. Mask IoU ranged from **0.919 to 0.944**. One first-choice center passed the position tolerance with a **118.44°** orientation error. The per-piece report includes the large misses. These six samples provide a regression fixture; physical Cobble Hill accuracy and full-batch throughput still require measurement with real photographs.

The tests cover irregular cutouts, low-texture ambiguity, an incorrect reference, touching pieces, mask splitting, perspective correction, upload errors, job completion, board registration and persisted placement decisions. Run `python -m backend.example` to generate the reference, batch photo, pixel labels, and ground truth in `examples/`.
