# Stone façade LED matrix

Static project documentation published with GitHub Pages.

## Installed display
[Setup and commissioning](https://mkormendy.github.io/led-facade/#mapping) · [Pixel inspector](https://mkormendy.github.io/led-facade/wled/preview.html) · [Download](wled/Rockface-display.zip)

Five panels, 70 columns, 2,269 visible and 94 concealed pixels. The installed log supersedes the planning worksheet. Each folder in `wled/` contains a partial cfg.json for reference, original presets, a verified map and a CSV address lookup. Private network settings and credentials are excluded. Keep controller backups before replacing presets or maps.

From `wled/`, run `python3 generate.py` to rebuild from the corrected measurements. Replace quad1.local and quad2.local in the counter with local addresses before running `python3 wled_pixel_counter.py --local-only`. Use physical testing only before mapping. The native animation needs no computer.

## Open locally and sync
Open `index.html` from the checkout, or serve the repository root with `python3 -m http.server`. Run `git pull --ff-only` from the checkout on `main` to get updates. GitHub Pages publishes the root of `main`.

Site: https://mkormendy.github.io/led-facade/

## Maintain
- `index.html`: wiki sections, revision log and browser-local project data controls.
- `diagram-history.html`: captioned diagram comparisons ordered newest first by topic.
- `css/styles.css` and `css/wiki.css`: project and wiki layout styles.
- `js/app.js`: worksheet, calculator, local storage and import/export.
- `js/wiki.js`: section navigation and the mobile contents menu.
- `images/`: site references and the source assets for the diagram history.

Worksheet state is browser-local. Export JSON before changing browser or device and import it on the hosted site. No server or build step is required. Electrical specifications marked provisional require verification. The repository and images may be public; review images for identifying details before uploading.
