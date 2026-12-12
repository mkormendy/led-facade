# Stone façade LED matrix

Static project documentation published with GitHub Pages.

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
