// Fixed comparison camera positions in scene coordinates: X east, Y up, Z south.
// Match the ground positions and aim points in the independent comparison.
globalThis.CAMPUS_COMPARISON_CAMERAS = {
  // A small south offset keeps north at the top in the interactive orbit camera.
  overview: { position: [1.5, 240, -2.19], target: [1.5, 0, -2.2] },
  gate: { position: [21.2, 2.45, 104.65], target: [21, -.65, 72], fov: 63 },
  "atrium-track": { position: [21, 1.6, 64], target: [21, 1.6, 4] },
  "track-buildings": { position: [-10, 1.6, 14], target: [-79, 5, 16] }
};

for (const button of document.querySelectorAll("[data-comparison-view]")) {
  button.addEventListener("click", () => {
    const available = globalThis.CAMPUS_SET_COMPARISON_VIEW?.(button.dataset.comparisonView);
    if (!available) {
      const status = document.querySelector("#loading");
      status.hidden = false;
      status.classList.add("flat");
      status.textContent = "3D 視角尚未載入，請稍候再試。";
      setTimeout(() => { status.classList.remove("flat"); status.hidden = true; }, 1800);
    }
  });
}
