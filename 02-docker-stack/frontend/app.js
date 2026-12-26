"use strict";

const REFRESH_MS = 2000;
const form = document.querySelector("#add");
const message = document.querySelector("#message");

const time = (value) => new Date(value).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "medium" });

async function call(path, options = {}) {
  const response = await fetch(`/api/${path}`, { signal: AbortSignal.timeout(6000), ...options });
  if (response.ok) return response.status === 204 ? null : response.json();
  const body = await response.json().catch(() => ({}));
  throw new Error(typeof body.detail === "string" ? body.detail : `Request failed (${response.status})`);
}

function show(service, up, detail) {
  const box = document.querySelector(`[data-service="${service}"]`);
  box.className = up ? "up" : "down";
  box.querySelector("dd").textContent = detail;
}

async function isUp(path) {
  try {
    return (await fetch(path, { signal: AbortSignal.timeout(3000) })).ok;
  } catch {
    return false;
  }
}

async function refreshServices() {
  try {
    const ready = await call("health/ready");
    show("proxy", true, "Running");
    show("api", true, `Running since ${time(ready.api_started_at)}`);
    show("db", true, `Running since ${time(ready.db_started_at)}`);
    return true;
  } catch {
    const [proxy, api] = await Promise.all([isUp("/healthz"), isUp("/api/health/live")]);
    show("proxy", proxy, proxy ? "Running" : "Not answering");
    show("api", api, api ? "Running" : "Not answering");
    show("db", false, api ? "Not answering" : "Unknown");
    return false;
  }
}

function row(asset) {
  const tr = document.createElement("tr");
  for (const text of [asset.title, asset.kind, time(asset.created_at)]) {
    tr.insertCell().textContent = text;
  }
  const remove = document.createElement("button");
  remove.textContent = "Delete";
  remove.setAttribute("aria-label", `Delete ${asset.title}`);
  remove.addEventListener("click", () => act(() => call(`assets/${asset.id}`, { method: "DELETE" })));
  tr.insertCell().append(remove);
  return tr;
}

let shown = "";
async function refreshAssets() {
  const assets = await call("assets");
  const latest = JSON.stringify(assets);
  if (latest === shown) return;
  shown = latest;
  document.querySelector("#total").textContent = `${assets.total} items`;
  document.querySelector("#assets").replaceChildren(...assets.items.map(row));
}

async function act(change) {
  message.textContent = "";
  try {
    await change();
    await refreshAssets();
    return true;
  } catch (error) {
    message.textContent = error.message;
    return false;
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = JSON.stringify(Object.fromEntries(new FormData(form)));
  const headers = { "Content-Type": "application/json" };
  if (await act(() => call("assets", { method: "POST", headers, body }))) form.reset();
});

async function refresh() {
  try {
    if (await refreshServices()) await refreshAssets();
  } catch {
    // A service stopped between the two calls. The next refresh shows it.
  }
  setTimeout(refresh, REFRESH_MS);
}
refresh();
