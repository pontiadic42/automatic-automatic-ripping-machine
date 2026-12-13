/*
 * Library file editor (C35/C37): Library > Files > one item, and the job page's Files section.
 * Event delegation, so it keeps working after the job page swaps in a preview.
 */
(function () {
    "use strict";

    function showTv(editor) {
        const kind = editor.querySelector(".lib-kind");
        if (!kind) { return; }
        editor.querySelectorAll(".lib-tv").forEach(function (el) {
            el.style.display = kind.value === "series" ? "" : "none";
        });
        // C40: edition labels are for movies only
        editor.querySelectorAll(".lib-movie").forEach(function (el) {
            el.style.display = kind.value === "series" ? "none" : "";
        });
    }

    function showEditionText(choice) {
        const text = choice.parentNode.querySelector(".lib-edition-text");
        if (!text) { return; }
        text.style.display = choice.value === "other" ? "" : "none";
        if (choice.value === "other") { text.focus(); }
    }

    // C67: every row has a name box. Typing a name of your own makes the row "Type a name"; Reset or picking
    // another role puts A2RM's name back.
    function rowParts(el) {
        const row = el.closest("tr");
        return row ? {box: row.querySelector(".lib-typed"), role: row.querySelector(".lib-role"),
                      reset: row.querySelector(".lib-reset")} : null;
    }

    function markOwn(parts, own) {
        parts.box.classList.toggle("lib-own", own);
        if (parts.reset) { parts.reset.style.display = own ? "" : "none"; }
    }

    function typedInput(box) {
        const parts = rowParts(box);
        if (!parts || !parts.role) { return; }
        const own = box.value.trim() !== (box.dataset.built || "");
        if (own && parts.role.value !== "typed") {
            parts.role.dataset.was = parts.role.value;
            parts.role.value = "typed";
        } else if (!own && parts.role.value === "typed") {
            parts.role.value = parts.role.dataset.was || box.dataset.autoRole || "keep";
        }
        markOwn(parts, own);
    }

    function roleChanged(role) {
        const parts = rowParts(role);
        if (!parts || !parts.box) { return; }
        if (role.value === "typed") {
            markOwn(parts, true);
            parts.box.focus();
            parts.box.select();
        } else {
            parts.box.value = parts.box.dataset.built || "";
            markOwn(parts, false);
        }
    }

    function resetName(button) {
        const parts = rowParts(button);
        if (!parts) { return; }
        parts.box.value = parts.box.dataset.built || "";
        if (parts.role && parts.role.value === "typed") {
            parts.role.value = parts.role.dataset.was || parts.box.dataset.autoRole || "keep";
        }
        markOwn(parts, false);
        tickRow(button);
    }

    // C64: tick boxes. The header box ticks all / none and shows whether every row is ticked.
    function syncPicks(editor) {
        const all = editor.querySelector(".lib-pick-all");
        const boxes = Array.from(editor.querySelectorAll(".lib-pick-one"));
        boxes.forEach(function (box) { box.closest("tr").classList.toggle("lib-unpicked", !box.checked); });
        if (!all) { return; }
        const ticked = boxes.filter(function (box) { return box.checked; }).length;
        all.checked = ticked === boxes.length;
        all.indeterminate = ticked > 0 && ticked < boxes.length;
    }

    function tickRow(target) {
        const row = target.closest("tr.lib-row");
        const box = row && row.querySelector(".lib-pick-one");
        if (box && !box.checked) {
            box.checked = true;
            syncPicks(row.closest(".arm-lib-editor"));
        }
    }

    function initAll() {
        document.querySelectorAll(".arm-lib-editor").forEach(function (editor) { showTv(editor); syncPicks(editor); });
    }

    document.addEventListener("change", function (event) {
        const target = event.target;
        if (target.classList.contains("lib-kind")) { showTv(target.closest(".arm-lib-editor")); }
        if (target.classList.contains("lib-edition-choice")) { showEditionText(target); }
        if (target.classList.contains("lib-role")) { roleChanged(target); }
        if (target.classList.contains("lib-pick-all")) {
            const editor = target.closest(".arm-lib-editor");
            editor.querySelectorAll(".lib-pick-one").forEach(function (box) { box.checked = target.checked; });
            syncPicks(editor);
            return;
        }
        if (target.classList.contains("lib-pick-one")) { syncPicks(target.closest(".arm-lib-editor")); return; }
        if (target.matches(".lib-role, .lib-edition-choice, .lib-edition-text, .lib-typed")) { tickRow(target); }
    });

    document.addEventListener("input", function (event) {
        if (event.target.matches(".lib-typed")) { typedInput(event.target); }
        if (event.target.matches(".lib-typed, .lib-edition-text")) { tickRow(event.target); }
    });

    document.addEventListener("click", function (event) {
        const reset = event.target.closest(".arm-lib-editor .lib-reset");
        if (reset) { resetName(reset); return; }
        const searchBtn = event.target.closest(".lib-search");
        if (searchBtn) {
            const editor = searchBtn.closest(".arm-lib-editor");
            const box = editor.querySelector(".lib-results");
            const kind = editor.querySelector(".lib-kind").value;
            box.textContent = "Searching…";
            fetch("/library/files/search?kind=" + kind + "&q=" + encodeURIComponent(editor.querySelector(".lib-query").value))
                .then(function (r) { return r.json(); }).then(function (data) {
                    box.textContent = data.results.length ? "" : (data.error || "Nothing found.");
                    data.results.forEach(function (r) {
                        const b = document.createElement("button");
                        b.type = "button";
                        b.className = "arm-poster-card";
                        const pic = document.createElement(r.poster_url ? "img" : "div");
                        pic.className = "arm-poster-img";
                        if (r.poster_url) { pic.src = r.poster_url; pic.alt = ""; pic.loading = "lazy"; }
                        b.appendChild(pic);
                        const name = document.createElement("span");
                        name.className = "arm-poster-name";
                        name.textContent = r.title;
                        b.appendChild(name);
                        const meta = document.createElement("span");
                        meta.className = "arm-poster-meta";
                        meta.textContent = (r.year || "") + (r.imdb_id ? "" : " · no IMDb id");
                        b.appendChild(meta);
                        b.addEventListener("click", function () {
                            box.querySelectorAll(".arm-poster-card").forEach(function (c) { c.classList.remove("chosen"); });
                            b.classList.add("chosen");
                            editor.querySelector(".lib-title").value = r.title;
                            editor.querySelector(".lib-year").value = r.year;
                            editor.querySelector(".lib-imdb").value = r.imdb_id;
                        });
                        box.appendChild(b);
                    });
                }).catch(function () { box.textContent = "Search failed."; });
            return;
        }
        const confirmBtn = event.target.closest(".arm-lib-editor [data-confirm]");
        if (confirmBtn && !confirm(confirmBtn.dataset.confirm)) { event.preventDefault(); }
    });

    // On the job page, Preview swaps the editor in place instead of leaving the page
    document.addEventListener("submit", function (event) {
        const form = event.target.closest(".arm-lib-form");
        if (!form) { return; }
        const editor = form.closest(".arm-lib-editor");
        const submitter = event.submitter;
        if (!editor.dataset.back || !submitter || submitter.value !== "preview") { return; }
        event.preventDefault();
        const data = new FormData(form);
        data.set("action", "preview");
        data.set("partial", "1");
        submitter.disabled = true;
        // getAttribute: the buttons are named "action", which hides form.action
        fetch(form.getAttribute("action"), {method: "POST", body: data, credentials: "same-origin"})
            .then(function (r) {
                if (!r.ok) { throw new Error("HTTP " + r.status); }
                return r;
            })
            .then(function (r) { return r.text(); })
            .then(function (html) {
                const holder = document.createElement("div");
                holder.innerHTML = html;
                const fresh = holder.firstElementChild;
                editor.replaceWith(fresh);
                showTv(fresh);
                syncPicks(fresh);
                const preview = fresh.querySelector(".arm-lib-actions");
                if (preview) { preview.scrollIntoView({block: "nearest"}); }
            })
            .catch(function () { submitter.disabled = false; alert("Preview failed."); });
    });

    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", initAll); } else { initAll(); }
})();
