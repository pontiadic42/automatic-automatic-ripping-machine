/*
 * Home > Scan a case (C47). The barcode is read here, from a photo (the phone's camera app, which also
 * works on plain http) or typed digits; only the digits go to A2RM, which looks them up and keeps the
 * result for the next disc. Reading uses the browser's BarcodeDetector when there is one, else ZXing
 * (static/js/zxing-0.21.3.min.js, Apache 2.0, loaded only when a photo is taken).
 */
(function () {
    "use strict";

    const ZXING_URL = "static/js/zxing-0.21.3.min.js";
    let zxingLoading = null;
    let lastResult = null;

    function esc(value) {
        return $("<div>").text(value === null || value === undefined ? "" : String(value)).html();
    }

    function status(text, bad) {
        $("#armScanStatus").text(text || "").toggleClass("bad", !!bad);
    }

    function post(body) {
        const token = document.querySelector('meta[name="csrf-token"]');
        return fetch("/automation/barcode", {
            method: "POST", body: new URLSearchParams(body), credentials: "same-origin",
            headers: token ? {"X-CSRFToken": token.content} : {}
        }).then(function (response) {
            return response.json().catch(function () { return {success: false, message: `HTTP ${response.status}`}; });
        });
    }

    // ------------------------------------------------------------ reading the photo

    function loadZxing() {
        if (window.ZXing) {
            return Promise.resolve();
        }
        if (!zxingLoading) {
            zxingLoading = new Promise(function (resolve, reject) {
                const script = document.createElement("script");
                script.src = ZXING_URL;
                script.onload = resolve;
                script.onerror = function () { zxingLoading = null; reject(new Error("couldn't load the reader")); };
                document.head.appendChild(script);
            });
        }
        return zxingLoading;
    }

    function loadImage(file) {
        return new Promise(function (resolve, reject) {
            const url = URL.createObjectURL(file);
            const img = new Image();
            img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
            img.onerror = function () { URL.revokeObjectURL(url); reject(new Error("not a picture")); };
            img.src = url;
        });
    }

    // The photo scaled so its long side is `size` pixels, turned by `turn` degrees
    function canvasOf(img, size, turn) {
        const scale = Math.min(1, size / Math.max(img.naturalWidth, img.naturalHeight));
        const w = Math.round(img.naturalWidth * scale), h = Math.round(img.naturalHeight * scale);
        const canvas = document.createElement("canvas");
        const sideways = turn % 180 !== 0;
        canvas.width = sideways ? h : w;
        canvas.height = sideways ? w : h;
        const ctx = canvas.getContext("2d");
        ctx.translate(canvas.width / 2, canvas.height / 2);
        ctx.rotate(turn * Math.PI / 180);
        ctx.drawImage(img, -w / 2, -h / 2, w, h);
        return canvas;
    }

    async function withDetector(img) {
        if (!("BarcodeDetector" in window)) {
            return null;
        }
        try {
            const detector = new window.BarcodeDetector({formats: ["ean_13", "upc_a", "ean_8"]});
            const found = await detector.detect(canvasOf(img, 2000, 0));
            return found.length ? found[0].rawValue : null;
        } catch (error) {
            return null;
        }
    }

    async function withZxing(img) {
        await loadZxing();
        const Z = window.ZXing;
        const hints = new Map();
        hints.set(Z.DecodeHintType.POSSIBLE_FORMATS, [Z.BarcodeFormat.EAN_13, Z.BarcodeFormat.UPC_A, Z.BarcodeFormat.EAN_8]);
        hints.set(Z.DecodeHintType.TRY_HARDER, true);
        const reader = new Z.MultiFormatReader();
        reader.setHints(hints);
        // Phone photos are big and barcodes can be any size or way round: try a few
        for (const size of [1600, 1000, 2400]) {
            for (const turn of [0, 90]) {
                try {
                    const source = new Z.HTMLCanvasElementLuminanceSource(canvasOf(img, size, turn));
                    return reader.decode(new Z.BinaryBitmap(new Z.HybridBinarizer(source))).getText();
                } catch (error) {
                    // not found at this size; try the next
                }
            }
        }
        return null;
    }

    async function readPhoto(file) {
        status("Reading the barcode…");
        $("#armScanResult").empty();
        let img;
        try {
            img = await loadImage(file);
        } catch (error) {
            status("That isn't a picture A2RM can read.", true);
            return;
        }
        let code = await withDetector(img);
        try {
            code = code || await withZxing(img);
        } catch (error) {
            status("Couldn't load the barcode reader. Type the numbers instead.", true);
            return;
        }
        if (!code) {
            status("No barcode found in that photo. Hold the phone closer, keep the barcode flat and in focus, or type the numbers.", true);
            return;
        }
        $("#armScanCode").val(code);
        lookup(code);
    }

    // ------------------------------------------------------------ lookup and result

    function lookup(code) {
        status("Looking it up…");
        $("#armScanResult").empty();
        post({action: "lookup", code: code}).then(function (data) {
            if (!data.success) {
                status(data.message || "Nothing found.", true);
                return;
            }
            status("");
            lastResult = data.result;
            showResult(data.result);
        }).catch(function () { status("A2RM didn't answer. Try again.", true); });
    }

    function poster(url, title) {
        return url ? `<img class="arm-scan-poster" src="${esc(url)}" alt="">`
            : `<div class="arm-scan-poster arm-scan-noposter">${esc(title)}</div>`;
    }

    function showResult(r) {
        const meta = [r.type === "series" ? "TV show" : "Movie", r.format, r.edition].filter(Boolean).join(" · ");
        const others = (r.others || []).map(function (o, i) {
            return `<button type="button" class="arm-btn arm-btn-small" data-scan-pick="${i + 1}">${esc(o.title)}${o.year ? " (" + esc(o.year) + ")" : ""}</button>`;
        }).join("");
        $("#armScanResult").html(`
            <div class="arm-scan-card">
                ${poster(r.poster_url, r.title)}
                <div>
                    <p class="arm-scan-name">${esc(r.title)}${r.year ? ` <span class="arm-faint">(${esc(r.year)})</span>` : ""}</p>
                    <p class="arm-faint arm-scan-meta">${esc(meta)}</p>
                    ${r.release ? `<p class="arm-faint arm-scan-meta">${esc(r.release)}</p>` : ""}
                    <p class="arm-faint arm-scan-meta">Barcode ${esc(r.code)} · from ${esc(r.source)}</p>
                    ${(r.discs || []).length > 1 ? `<p class="arm-faint arm-scan-meta">${r.discs.length} discs in this case</p>` : ""}
                    <div class="arm-actions">
                        <button type="button" class="arm-btn arm-btn-primary" data-scan-pick="0">Use for the next disc</button>
                        <button type="button" class="arm-btn" data-dismiss="modal">Cancel</button>
                    </div>
                </div>
            </div>
            ${others ? `<p class="arm-faint arm-scan-or">Not this one? It might be:</p><div class="arm-scan-others">${others}</div>` : ""}`);
    }

    function use(pick) {
        if (!lastResult) {
            return;
        }
        status("Saving…");
        post({action: "use", code: lastResult.code, pick: pick, drive: $("#armScanDrive").val()}).then(function (data) {
            if (!data.success) {
                status(data.message || "Couldn't save it.", true);
                return;
            }
            $("#armScanSheet").modal("hide");
            $("#message1 .alert-heading").text(data.message);
            $("#message1").addClass("alert-success").removeClass("alert-danger d-none");
            setTimeout(function () { $("#message1").addClass("d-none"); }, 8000);
            $(document).trigger("arm:refresh");
        });
    }

    function cancelScan(button) {
        button.disabled = true;
        post({action: "cancel", id: button.dataset.scanCancel}).then(function () {
            $(document).trigger("arm:refresh");
        });
    }

    function openSheet(drive) {
        const select = $("#armScanDrive");
        select.find("option:not([value=any])").remove();
        (window.ARM_DRIVES || []).forEach(function (d) {
            select.append($("<option>").val(d.mount).text(`the next disc in ${d.mount.replace("/dev/", "")}`));
        });
        select.val(drive && select.find(`option[value="${drive}"]`).length ? drive : "any");
        $("#armScanCode").val("");
        $("#armScanPhoto").val("");
        $("#armScanResult").empty();
        status("");
        lastResult = null;
        $("#armScanSheet").modal("show");
    }

    $(function () {
        $(document).on("click", "[data-scan-drive]", function () { openSheet(this.dataset.scanDrive); });
        $(document).on("click", "[data-scan-pick]", function () { use(parseInt(this.dataset.scanPick, 10)); });
        $(document).on("click", "[data-scan-cancel]", function () { cancelScan(this); });
        $("#armScanPhoto").on("change", function () {
            if (this.files && this.files[0]) {
                readPhoto(this.files[0]);
            }
        });
        $("#armScanForm").on("submit", function (event) {
            event.preventDefault();
            const code = ($("#armScanCode").val() || "").replace(/\D/g, "");
            if (code) {
                lookup(code);
            } else {
                status("Type the 12 or 13 numbers under the barcode.", true);
            }
        });
    });
})();
