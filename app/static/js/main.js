"use strict";
const button = document.querySelector("#refresh-status");
if (button) {
    async function check(url, target) {
        target.className = "status";
        target.textContent = "Checking…";
        try {
            const response = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(5000) });
            if (!response.ok) throw new Error("Unavailable");
            const body = await response.json();
            if (body.status !== "ok") throw new Error("Unavailable");
            target.textContent = "Connected";
            target.classList.add("ok");
        } catch {
            target.textContent = "Unavailable";
            target.classList.add("bad");
        }
    }
    async function refresh() {
        button.disabled = true;
        await Promise.all([
            check(button.dataset.health, document.querySelector("#app-status")),
            check(button.dataset.ready, document.querySelector("#db-status"))
        ]);
        button.disabled = false;
    }
    button.addEventListener("click", refresh);
    refresh();
}
