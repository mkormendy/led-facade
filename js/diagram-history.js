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
    (stage.clientWidth - padding) / image.naturalWidth,
    (stage.clientHeight - padding) / image.naturalHeight,
  );
  const scale = fit * scales[zoomIndex];
  image.style.width = Math.max(1, Math.floor(image.naturalWidth * scale)) + "px";
  image.style.height = Math.max(1, Math.floor(image.naturalHeight * scale)) + "px";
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

document.querySelectorAll(".history-image").forEach(link => {
  link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (typeof viewer.showModal !== "function") return;
    event.preventDefault();
    title.textContent = link.querySelector("img").alt;
    image.alt = title.textContent;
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
