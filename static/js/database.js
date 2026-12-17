document.addEventListener("DOMContentLoaded", function () {
  // Handle filter panel toggle on mobile
  const filterToggle = document.getElementById("mobile-filter-toggle");
  const filterContent = document.getElementById("filter-content");

  if (filterToggle && filterContent) {
    // On mobile, hide the filter content by default
    if (window.innerWidth < 1024) {
      filterContent.classList.add("hidden");
    }

    filterToggle.addEventListener("click", function () {
      filterContent.classList.toggle("hidden");
      filterToggle.setAttribute(
        "aria-expanded",
        filterContent.classList.contains("hidden") ? "false" : "true",
      );
      // Rotate the toggle icon
      const icon = filterToggle.querySelector("svg");
      if (icon) {
        icon.classList.toggle("rotate-180");
      }
    });

    // Update visibility when window is resized
    window.addEventListener("resize", function () {
      if (window.innerWidth >= 1024) {
        filterContent.classList.remove("hidden");
      } else if (
        !filterContent.classList.contains("hidden") &&
        !filterToggle.classList.contains("active")
      ) {
        filterContent.classList.add("hidden");
      }
    });
  }
});

function resetForm() {
  const form = document.querySelector("form");

  // Reset the form
  form.reset();

  // Also reset the range input values which might not be covered by form.reset()
  if (typeof Alpine !== "undefined") {
    // Get any elements with x-data that contain slider state
    document.querySelectorAll("[x-data]").forEach((el) => {
      const data = el.getAttribute("x-data");
      if (data && (data.includes("minVal") || data.includes("maxVal"))) {
        // Try to get Alpine component data
        const alpineData = Alpine.$data(el);
        if (alpineData) {
          // Reset the slider values to min/max
          if (alpineData.minVal !== undefined)
            alpineData.minVal = alpineData.min;
          if (alpineData.maxVal !== undefined)
            alpineData.maxVal = alpineData.max;
        }
      }
    });
  }

  // Submit the form
  form.submit();
}

// Records-over-time brush: a year range dragged on the chart (or typed beside it)
// sets the sidebar's Year range slider and submits the filter form, so the URL,
// the table and the sidebar stay in step. The chart is swapped in by htmx, hence
// the delegated listeners.
function filterYears(lo, hi) {
  const slider = [...document.querySelectorAll("[x-data]")].find((el) =>
    el.getAttribute("x-data").includes("minVal"),
  );
  if (!slider || typeof Alpine === "undefined") return;
  const s = Alpine.$data(slider);
  if (lo == null) {
    s.minVal = s.min;
    s.maxVal = s.max;
  } else {
    s.minVal = Math.max(s.min, Math.min(lo, hi));
    s.maxVal = Math.min(s.max, Math.max(lo, hi));
  }
  // The chart is re-rendered, so put keyboard focus back on the same control.
  const focused = document.activeElement.closest("[data-brush-controls]")
    ? document.activeElement.id
    : null;
  if (focused)
    document.addEventListener(
      "htmx:afterSettle",
      () =>
        (
          document.getElementById(focused) ||
          document.getElementById("brush-from")
        ).focus(),
      { once: true },
    );
  // Wait for Alpine to rename the hidden year_range input before submitting.
  Alpine.nextTick(() =>
    document.querySelector("#filter-content form").requestSubmit(),
  );
}

document.addEventListener("pointerdown", (e) => {
  const svg = e.target.closest("svg[data-brush]");
  if (!svg || e.button !== 0) return;
  e.preventDefault();
  const d = svg.dataset;
  const rect = svg.querySelector("[data-brush-rect]");
  const before = [rect.getAttribute("x"), rect.getAttribute("width")];
  const toX = (ev) => {
    const p = svg.createSVGPoint();
    p.x = ev.clientX;
    p.y = ev.clientY;
    const x = p.matrixTransform(svg.getScreenCTM().inverse()).x;
    return Math.min(Math.max(x, +d.x0), +d.x1);
  };
  const toYear = (x) =>
    Math.round(+d.lo + ((x - d.x0) / (d.x1 - d.x0)) * (d.hi - d.lo));
  const start = toX(e);
  svg.setPointerCapture(e.pointerId);
  const move = (ev) => {
    const x = toX(ev);
    rect.setAttribute("x", Math.min(start, x));
    rect.setAttribute("width", Math.abs(x - start));
  };
  const up = (ev) => {
    svg.removeEventListener("pointermove", move);
    svg.removeEventListener("pointerup", up);
    svg.removeEventListener("pointercancel", up);
    const x = toX(ev);
    const lo = toYear(Math.min(start, x));
    const hi = toYear(Math.max(start, x)) - 1; // the right edge is the start of the next year
    if (ev.type === "pointercancel" || hi < lo) {
      rect.setAttribute("x", before[0]);
      rect.setAttribute("width", before[1]);
      return;
    }
    filterYears(lo, hi);
  };
  svg.addEventListener("pointermove", move);
  svg.addEventListener("pointerup", up);
  svg.addEventListener("pointercancel", up);
});

function applyTypedYears(controls) {
  const from = controls.querySelector("[data-brush-from]");
  const to = controls.querySelector("[data-brush-to]");
  if (!from.value && !to.value) return filterYears(null);
  const lo = parseInt(from.value || from.placeholder, 10);
  const hi = parseInt(to.value || to.placeholder, 10);
  if (!Number.isNaN(lo) && !Number.isNaN(hi)) filterYears(lo, hi);
}

document.addEventListener("click", (e) => {
  const controls = e.target.closest("[data-brush-controls]");
  if (!controls) return;
  if (e.target.closest("[data-brush-apply]")) applyTypedYears(controls);
  if (e.target.closest("[data-brush-clear]")) filterYears(null);
});

document.addEventListener("keydown", (e) => {
  const controls = e.target.closest("[data-brush-controls]");
  if (controls && e.key === "Enter" && e.target.matches("input")) {
    e.preventDefault();
    applyTypedYears(controls);
  }
});

// Clicking anywhere in a results row opens the record (cmd/ctrl-click: new tab).
// Delegated, so rows swapped in by htmx work too; real links keep their own behaviour.
document.addEventListener("click", function (e) {
  const row = e.target.closest("tr[data-href]");
  if (!row || e.target.closest("a, button") || window.getSelection().toString()) return;
  if (e.metaKey || e.ctrlKey) window.open(row.dataset.href, "_blank");
  else window.location = row.dataset.href;
});
