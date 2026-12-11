/* Profile avatar: client-side checks and crop dialog before a normal form POST.
 * Without this script the plain file picker and "Upload photo" button still work. */
(function () {
    "use strict";

    var MAX_BYTES = 2 * 1024 * 1024;
    var ALLOWED_TYPES = ["image/png", "image/jpeg", "image/webp"];
    var VIEW_SIZE = 320;   // CSS size of the crop canvas (canvas units match)
    var OUTPUT_SIZE = 512;
    var MAX_ZOOM = 3;

    var form = document.getElementById("avatar-form");
    var picker = document.getElementById("avatar-picker");
    var avatarInput = document.getElementById("avatar-input");
    var errorEl = document.getElementById("avatar-error");
    var dialog = document.getElementById("crop-dialog");
    var canvas = document.getElementById("crop-canvas");
    var zoomInput = document.getElementById("crop-zoom");
    var cancelBtn = document.getElementById("crop-cancel");
    var saveBtn = document.getElementById("crop-save");

    if (!form || !picker || !avatarInput || !errorEl || !dialog || !canvas ||
        !zoomInput || !cancelBtn || !saveBtn ||
        typeof dialog.showModal !== "function" || !canvas.getContext) {
        return;
    }

    var ctx = canvas.getContext("2d");
    var image = null;
    var objectUrl = null;
    var minScale = 1;
    var scale = 1;
    var zoom = 1;
    var offsetX = 0;
    var offsetY = 0;
    var drag = null;

    // JS is running: the picker only feeds the crop dialog, so it must not
    // submit on its own, and the no-JS submit button is no longer needed.
    picker.removeAttribute("name");
    var fallbackSubmit = form.querySelector(".avatar-fallback-submit");
    if (fallbackSubmit) {
        fallbackSubmit.parentNode.removeChild(fallbackSubmit);
    }

    function showError(message) {
        errorEl.textContent = message;
        errorEl.hidden = !message;
    }

    function validateFile(file) {
        if (ALLOWED_TYPES.indexOf(file.type) === -1) {
            return "Please upload a PNG, JPEG or WebP image.";
        }
        if (file.size > MAX_BYTES) {
            return "Image must be 2 MB or smaller.";
        }
        return "";
    }

    function paperColour() {
        var value = getComputedStyle(document.documentElement)
            .getPropertyValue("--paper-card").trim();
        return value || "rgb(255, 255, 255)";
    }

    function releaseObjectUrl() {
        if (objectUrl) {
            URL.revokeObjectURL(objectUrl);
            objectUrl = null;
        }
    }

    function clampOffsets() {
        var w = image.naturalWidth * scale;
        var h = image.naturalHeight * scale;
        offsetX = Math.min(0, Math.max(VIEW_SIZE - w, offsetX));
        offsetY = Math.min(0, Math.max(VIEW_SIZE - h, offsetY));
    }

    function draw() {
        ctx.fillStyle = paperColour();
        ctx.fillRect(0, 0, VIEW_SIZE, VIEW_SIZE);
        ctx.drawImage(
            image,
            offsetX,
            offsetY,
            image.naturalWidth * scale,
            image.naturalHeight * scale
        );
    }

    // Change zoom while keeping the view point (ax, ay) fixed on the picture.
    function setZoom(nextZoom, ax, ay) {
        var previousScale = scale;
        zoom = Math.min(MAX_ZOOM, Math.max(1, nextZoom));
        scale = minScale * zoom;
        var imageX = (ax - offsetX) / previousScale;
        var imageY = (ay - offsetY) / previousScale;
        offsetX = ax - imageX * scale;
        offsetY = ay - imageY * scale;
        clampOffsets();
        zoomInput.value = String(zoom);
        draw();
    }

    function setupCrop() {
        // Cover-fit: the smallest scale at which the image still fills the square.
        minScale = Math.max(
            VIEW_SIZE / image.naturalWidth,
            VIEW_SIZE / image.naturalHeight
        );
        zoom = 1;
        scale = minScale;
        zoomInput.value = "1";
        offsetX = (VIEW_SIZE - image.naturalWidth * scale) / 2;
        offsetY = (VIEW_SIZE - image.naturalHeight * scale) / 2;
        clampOffsets();
    }

    // Convert a client point to canvas (view) coordinates.
    function toViewPoint(clientX, clientY) {
        var rect = canvas.getBoundingClientRect();
        return {
            x: (clientX - rect.left) * (VIEW_SIZE / rect.width),
            y: (clientY - rect.top) * (VIEW_SIZE / rect.height)
        };
    }

    function closeDialog() {
        if (dialog.open) {
            dialog.close();
        }
    }

    function resetAfterClose() {
        releaseObjectUrl();
        image = null;
        drag = null;
        picker.value = "";
        saveBtn.disabled = false;
    }

    picker.addEventListener("change", function () {
        var file = picker.files && picker.files[0];
        if (!file) {
            return;
        }
        showError("");
        var problem = validateFile(file);
        if (problem) {
            showError(problem);
            picker.value = "";
            return;
        }

        var url = URL.createObjectURL(file);
        var img = new Image();
        img.onload = function () {
            releaseObjectUrl();
            image = img;
            objectUrl = url;
            setupCrop();
            draw();
            dialog.showModal();
        };
        img.onerror = function () {
            URL.revokeObjectURL(url);
            showError("That file could not be read as an image.");
            picker.value = "";
        };
        img.src = url;
    });

    zoomInput.addEventListener("input", function () {
        if (!image) {
            return;
        }
        setZoom(parseFloat(zoomInput.value), VIEW_SIZE / 2, VIEW_SIZE / 2);
    });

    canvas.addEventListener("wheel", function (event) {
        if (!image) {
            return;
        }
        event.preventDefault();
        var point = toViewPoint(event.clientX, event.clientY);
        var factor = event.deltaY < 0 ? 1.1 : 1 / 1.1;
        setZoom(zoom * factor, point.x, point.y);
    }, { passive: false });

    canvas.addEventListener("pointerdown", function (event) {
        if (!image) {
            return;
        }
        canvas.setPointerCapture(event.pointerId);
        var point = toViewPoint(event.clientX, event.clientY);
        drag = { x: point.x, y: point.y, startX: offsetX, startY: offsetY };
    });

    canvas.addEventListener("pointermove", function (event) {
        if (!drag) {
            return;
        }
        var point = toViewPoint(event.clientX, event.clientY);
        offsetX = drag.startX + (point.x - drag.x);
        offsetY = drag.startY + (point.y - drag.y);
        clampOffsets();
        draw();
    });

    function endDrag(event) {
        if (drag) {
            drag = null;
            if (canvas.hasPointerCapture(event.pointerId)) {
                canvas.releasePointerCapture(event.pointerId);
            }
        }
    }
    canvas.addEventListener("pointerup", endDrag);
    canvas.addEventListener("pointercancel", endDrag);

    cancelBtn.addEventListener("click", closeDialog);

    dialog.addEventListener("close", resetAfterClose);
    dialog.addEventListener("cancel", function () {
        // Esc: the browser closes the dialog; cleanup runs in the close handler.
        drag = null;
    });

    saveBtn.addEventListener("click", function () {
        if (!image) {
            return;
        }
        saveBtn.disabled = true;

        // Visible square of the view, drawn onto a background-filled 512px canvas.
        var output = document.createElement("canvas");
        output.width = OUTPUT_SIZE;
        output.height = OUTPUT_SIZE;
        var outCtx = output.getContext("2d");
        outCtx.fillStyle = paperColour();
        outCtx.fillRect(0, 0, OUTPUT_SIZE, OUTPUT_SIZE);
        var sourceSize = VIEW_SIZE / scale;
        outCtx.drawImage(
            image,
            -offsetX / scale,
            -offsetY / scale,
            sourceSize,
            sourceSize,
            0,
            0,
            OUTPUT_SIZE,
            OUTPUT_SIZE
        );

        output.toBlob(function (blob) {
            if (!blob) {
                saveBtn.disabled = false;
                showError("Could not prepare the image. Please try again.");
                return;
            }
            var dt = new DataTransfer();
            dt.items.add(new File([blob], "avatar.jpg", { type: "image/jpeg" }));
            avatarInput.files = dt.files;
            form.submit();
        }, "image/jpeg", 0.9);
    });
})();
