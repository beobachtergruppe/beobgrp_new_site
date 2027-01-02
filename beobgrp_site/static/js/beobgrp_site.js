document.addEventListener("DOMContentLoaded", function () {
    const burger = document.querySelector(".navbar-burger");
    const menu = document.querySelector("#navMenu");

    if (burger && menu) {
        burger.addEventListener("click", function () {
            burger.classList.toggle("is-active");
            menu.classList.toggle("is-active");
        });
    }

    document.querySelectorAll(".nav-submenu-toggle").forEach((toggle) => {
        toggle.addEventListener("click", () => {
            const group = toggle.closest(".nav-menu-group");
            if (!group) {
                return;
            }
            const willOpen = !group.classList.contains("is-open");
            document.querySelectorAll(".nav-menu-group.is-open").forEach((openGroup) => {
                openGroup.classList.remove("is-open");
                openGroup.querySelector(".nav-submenu-toggle")?.setAttribute("aria-expanded", "false");
            });
            if (willOpen) {
                group.classList.add("is-open");
                toggle.setAttribute("aria-expanded", "true");
            }
        });
    });
    const controls = document.querySelector(".photo-page__zoom-controls");
    const viewport = document.querySelector(".photo-page__viewport");
    const image = viewport
        ? viewport.querySelector(".photo-page__image")
        : null;

    if (!controls || !viewport || !image) {
        return;
    }

    const zoomOut = controls.querySelector('[data-photo-zoom="out"]');
    const zoomIn = controls.querySelector('[data-photo-zoom="in"]');
    const reset = controls.querySelector('[data-photo-zoom="reset"]');
    const levelText = controls.querySelector("[data-photo-zoom-level]");
    const zoomLevels = [1, 1.25, 1.5, 2, 2.5, 3, 4];
    let levelIndex = 0;
    let fittedWidth = 0;

    if (!zoomOut || !zoomIn || !reset || !levelText) {
        return;
    }

    function renderZoom() {
        const zoom = zoomLevels[levelIndex];
        const isZoomed = zoom > 1;

        image.classList.toggle("is-zoomed", isZoomed);
        image.style.width = isZoomed ? `${fittedWidth * zoom}px` : "";
        levelText.textContent = `${Math.round(zoom * 100)} %`;
        zoomOut.disabled = levelIndex === 0;
        zoomIn.disabled = levelIndex === zoomLevels.length - 1;
        reset.disabled = levelIndex === 0;

        if (!isZoomed) {
            viewport.scrollTo({ left: 0, top: 0 });
        }
    }

    function measureFitAndRender() {
        if (!image.complete || image.naturalWidth === 0) {
            return;
        }

        image.classList.remove("is-zoomed");
        image.style.width = "";
        fittedWidth = image.getBoundingClientRect().width;
        renderZoom();
    }

    zoomOut.addEventListener("click", function () {
        levelIndex = Math.max(0, levelIndex - 1);
        renderZoom();
    });

    zoomIn.addEventListener("click", function () {
        levelIndex = Math.min(zoomLevels.length - 1, levelIndex + 1);
        renderZoom();
    });

    reset.addEventListener("click", function () {
        levelIndex = 0;
        renderZoom();
    });

    image.addEventListener("load", measureFitAndRender);
    window.addEventListener("resize", measureFitAndRender);

    zoomOut.disabled = true;
    zoomIn.disabled = true;
    reset.disabled = true;
    measureFitAndRender();
});