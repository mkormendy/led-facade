document.body.insertAdjacentHTML("beforeend", `
<dialog class="history-viewer" aria-labelledby="history-viewer-title">
  <div class="history-viewer-toolbar">
    <h2 id="history-viewer-title">Diagram</h2>
    <div class="history-zoom">
      <button type="button" data-zoom-out aria-label="Zoom out">−</button>
      <button type="button" data-zoom-reset>Fit</button>
      <button type="button" data-zoom-in aria-label="Zoom in">+</button>
      <output aria-live="polite" data-zoom-level>Fit</output>
      <button type="button" data-close autofocus>Close</button>
    </div>
  </div>
  <div class="history-viewer-stage" tabindex="0" aria-label="Diagram viewport">
    <div class="history-viewer-canvas"><img alt=""></div>
  </div>
</dialog>
`);

const viewer = document.querySelector(".history-viewer");
const stage = viewer.querySelector(".history-viewer-stage");
const image = viewer.querySelector("img");
const title = viewer.querySelector("h2");
const zoomIn = viewer.querySelector("[data-zoom-in]");
const zoomOut = viewer.querySelector("[data-zoom-out]");
const zoomReset = viewer.querySelector("[data-zoom-reset]");
const zoomLevel = viewer.querySelector("[data-zoom-level]");
const closeButton = viewer.querySelector("[data-close]");
const scales = [1, 1.5, 2, 3, 4, 6];
let zoomIndex = 0;

function fitImage() {
  if (!viewer.open || !image.naturalWidth) return;
  const padding = 20;
  const fit = Math.min(
    (stage.offsetWidth - padding) / image.naturalWidth,
    (stage.offsetHeight - padding) / image.naturalHeight,
  );
  const scale = fit * scales[zoomIndex];
  image.style.width = Math.max(1, Math.floor(image.naturalWidth * scale)) + "px";
  image.style.height = Math.max(1, Math.floor(image.naturalHeight * scale)) + "px";
  image.style.visibility = "visible";
}

function setZoom(index) {
  const previous = scales[zoomIndex];
  const centerX = stage.scrollLeft + stage.clientWidth / 2;
  const centerY = stage.scrollTop + stage.clientHeight / 2;
  zoomIndex = index;
  const scale = scales[index];
  zoomOut.disabled = index === 0;
  zoomIn.disabled = index === scales.length - 1;
  zoomLevel.value = index === 0 ? "Fit" : Math.round(scale * 100) + "%";
  fitImage();

  if (index === 0) {
    stage.scrollTo(0, 0);
  } else {
    stage.scrollTo(
      centerX * scale / previous - stage.clientWidth / 2,
      centerY * scale / previous - stage.clientHeight / 2,
    );
  }
}

document.querySelectorAll(".history-image, [data-zoom-image]").forEach(link => {
  if (typeof viewer.showModal === "function") link.setAttribute("aria-haspopup", "dialog");
  link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (typeof viewer.showModal !== "function") return;
    event.preventDefault();
    title.textContent = link.querySelector("img").alt;
    image.alt = title.textContent;
    image.style.visibility = "hidden";
    image.src = link.href;
    viewer.showModal();
    setZoom(0);
  });
});

image.addEventListener("load", fitImage);
closeButton.addEventListener("click", () => viewer.close());
zoomOut.addEventListener("click", () => setZoom(zoomIndex - 1));
zoomIn.addEventListener("click", () => setZoom(zoomIndex + 1));
zoomReset.addEventListener("click", () => setZoom(0));
window.addEventListener("resize", fitImage);
