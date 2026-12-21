// TEXTS

// TEXTS comes from the page, in the language the user chose
function t(key, values = {}) {
    return (TEXTS[key] || key).replace(/\{(\w+)\}/g, (all, name) => values[name] ?? all);
}

function setLanguage(language) {
    document.cookie = `lang=${language}; path=/; max-age=31536000; samesite=lax`;
    window.location.reload();
}

const placeholders = [
    "All Eyes On Me - Bo Burnham",
    "https://open.spotify.com/track/4vfN00PlILRXy5dcXHQE9M?si=e4d9e7c044dd4a8f",
    "Lil Wayne",
    "Drive - Miley Cyrus",
    "Sofia - TMG",
    "Lightning Crashes - Live",
];

// Replace the element with the given id with the HTML the server sends back
async function replaceWith(id, url, options) {
    const response = await fetch(url, options);
    if (!response.ok) throw new Error(response.statusText);
    document.getElementById(id).outerHTML = await response.text();
}

// Each poll waits for the previous one, so slow answers never pile up
async function pollStatus() {
    const status = document.getElementById("status");
    try {
        if (!document.hidden) {
            await replaceWith("jobs-menu", "/client/status");
            const count = document.getElementById("jobs-menu").dataset.count;
            document.getElementById("overall-completed-tasks").textContent = count;
        }
        status.style.display = "none";
    } catch {
        status.style.display = "";
    }
    setTimeout(pollStatus, 2000);
}

// Remove a finished download from the queue, or all of them; running ones stay
async function removeJobs(id) {
    if (!id && !confirm(t("js.queue_clear"))) return;
    // The menu stays open while it has the focus, the clicked button goes away
    document.getElementById("jobs-menu").parentElement.focus();
    await replaceWith("jobs-menu", "/client/jobs/remove", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: id || null }),
    });
    document.getElementById("overall-completed-tasks").textContent = document.getElementById("jobs-menu").dataset.count;
}

// Refresh the queue until nothing is left to resolve or download
let shownJob = false;
async function pollDownloads() {
    try {
        await replaceWith("download-list", "/client/downloads");
        await deliverFiles();
        // Coming from the downloads menu: show the chosen download once
        if (!shownJob && location.hash) {
            shownJob = true;
            document.getElementById(location.hash.slice(1))?.scrollIntoView();
        }
    } catch {}
    if (document.getElementById("download-list").dataset.active !== "false") {
        setTimeout(pollDownloads, 1000);
    }
}

// SEARCH RESULTS

// Songs the user ticked or unticked, kept when the results are refreshed
const choices = new Map();

async function loadResults(query) {
    await replaceWith("search-list", "/client/search?" + new URLSearchParams({ q: query }));
    for (const box of document.querySelectorAll("input[name=url]")) {
        if (choices.has(box.value)) box.checked = choices.get(box.value);
    }
    updateGroups();
    if (document.getElementById("search-list").dataset.active === "true") {
        setTimeout(() => loadResults(query), 1000);
    }
}

function selectSong(box) {
    choices.set(box.value, box.checked);
    updateGroups();
}

function selectGroup(box) {
    for (const song of box.closest(".card").querySelectorAll("input[name=url]")) {
        song.checked = box.checked;
        choices.set(song.value, box.checked);
    }
    updateGroups();
}

function updateGroups() {
    for (const group of document.querySelectorAll("[data-group]")) {
        const songs = [...group.closest(".card").querySelectorAll("input[name=url]")];
        group.checked = songs.every((song) => song.checked);
        group.indeterminate = !group.checked && songs.some((song) => song.checked);
    }
    document.getElementById("selected-count").textContent = selectedSongs().size;
}

function selectedSongs() {
    const songs = new Map();
    for (const box of document.querySelectorAll("input[name=url]:checked")) songs.set(box.value, box.dataset.link);
    return songs;
}

// DOWNLOAD OPTIONS

const store = {
    get: (key, fallback) => JSON.parse(localStorage.getItem("spotdl:" + key)) ?? fallback,
    set: (key, value) => localStorage.setItem("spotdl:" + key, JSON.stringify(value)),
};

// The folder chosen with the browser, it can't be sent to the server
let pickedFolder = null;

async function loadOptions() {
    await replaceWith("download-options", "/client/options");
    if (!window.showDirectoryPicker) document.querySelector("[data-mode=picker]").remove();
    writeOptions(store.get("last", {}));
    // Other devices can only download with the browser
    const modes = document.querySelectorAll("input[name=mode]");
    if (modes.length === 1) modes[0].checked = true;
    pickedFolder = window.showDirectoryPicker ? await folderStore("readonly", (s) => s.get("last")) : null;
    if (pickedFolder) document.getElementById("picker-name").textContent = pickedFolder.name;
    refreshPresets();
    showDestination();
    showOptionSection("destination");
    document.getElementById("download-options").addEventListener("change", saveOptions);
}

// Changed options are kept for the next download, secrets are not
function saveOptions() {
    if (document.getElementById("playlist-folder")) return; // the folder of a playlist update is not kept
    store.set("last", withoutSecrets(readOptions()));
}

// The options show one section at a time, picked in the side menu
function showOptionSection(name) {
    for (const section of document.querySelectorAll("[data-section]")) section.hidden = section.dataset.section !== name;
    for (const link of document.querySelectorAll("[data-section-link]"))
        link.classList.toggle("menu-active", link.dataset.sectionLink === name);
}

function optionFields() {
    return document.querySelectorAll("#download-options [data-kind]");
}

function readOptions() {
    const settings = {};
    for (const field of optionFields()) {
        const kind = field.dataset.kind;
        if (kind === "list") {
            settings[field.name] ??= [];
            if (field.checked) settings[field.name].push(field.value);
        } else if (kind === "bool") {
            const flag = JSON.parse(field.dataset.const);
            settings[field.name] = field.checked ? flag : !flag;
        } else if (kind === "csv") {
            const items = field.value.split(",").map((item) => item.trim()).filter(Boolean);
            settings[field.name] = items.length ? items : null;
        } else if (kind === "int") {
            settings[field.name] = field.value === "" ? null : Number(field.value);
        } else {
            settings[field.name] = field.value === "" ? null : field.value;
        }
    }
    const mode = document.querySelector("input[name=mode]:checked")?.value ?? null;
    const destination = { mode, subfolder: document.getElementById("subfolder").checked };
    if (mode === "folder") destination.path = document.getElementById("folder-path").value;
    return { settings, destination };
}

function writeOptions({ settings = {}, destination = {} }) {
    for (const field of optionFields()) {
        if (!(field.name in settings)) continue;
        const value = settings[field.name];
        const kind = field.dataset.kind;
        if (kind === "list") field.checked = (value ?? []).includes(field.value);
        else if (kind === "bool") field.checked = value === JSON.parse(field.dataset.const);
        else if (kind === "csv") field.value = (value ?? []).join(", ");
        else field.value = value ?? "";
    }
    for (const mode of document.querySelectorAll("input[name=mode]")) mode.checked = mode.value === destination.mode;
    document.getElementById("subfolder").checked = !!destination.subfolder;
    const path = document.getElementById("folder-path");
    if (path && destination.path) path.value = destination.path;
}

function showDestination() {
    const mode = document.querySelector("input[name=mode]:checked")?.value;
    document.getElementById("picker-box").hidden = mode !== "picker";
    const folderBox = document.getElementById("folder-box");
    if (folderBox) {
        folderBox.hidden = mode !== "folder";
        if (mode === "folder") browseFolder(document.getElementById("folder-path").value);
    }
}

function refreshPresets() {
    const select = document.getElementById("preset-select");
    select.replaceChildren(new Option(t("js.presets"), ""));
    for (const name of Object.keys(store.get("presets", {}))) select.add(new Option(name, name));
}

// Secrets typed in the options are sent with the download, never kept in the browser
function withoutSecrets({ settings, destination }) {
    const kept = { ...settings };
    for (const field of document.querySelectorAll("#download-options [data-secret]")) delete kept[field.name];
    return { settings: kept, destination };
}

function savePreset() {
    const name = prompt(t("js.preset_name"));
    if (!name) return;
    const presets = store.get("presets", {});
    presets[name] = withoutSecrets(readOptions());
    store.set("presets", presets);
    refreshPresets();
    document.getElementById("preset-select").value = name;
}

function loadPreset(name) {
    const preset = store.get("presets", {})[name];
    if (preset) {
        writeOptions(preset);
        showDestination();
    }
}

function deletePreset() {
    const select = document.getElementById("preset-select");
    const presets = store.get("presets", {});
    if (!select.value || !confirm(t("js.delete_preset", { name: select.value }))) return;
    delete presets[select.value];
    store.set("presets", presets);
    refreshPresets();
}

async function resetOptions() {
    localStorage.removeItem("spotdl:last");
    await loadOptions();
}

// SAVE TO A FOLDER

async function browseFolder(path) {
    const response = await fetch("/client/folders?" + new URLSearchParams({ path }));
    if (!response.ok) return;
    const folder = await response.json();
    document.getElementById("folder-path").value = folder.path;
    saveOptions();
    const list = document.getElementById("folder-list");
    const button = (label, target) => {
        const element = document.createElement("button");
        element.type = "button";
        element.className = "btn btn-xs";
        element.textContent = label;
        element.onclick = () => browseFolder(target);
        return element;
    };
    list.replaceChildren(
        ...folder.drives.map((drive) => button(drive, drive)),
        ...(folder.parent ? [button("..", folder.parent)] : []),
        ...folder.folders.map((name) => button(name, folder.path.replace(/[\\/]$/, "") + "/" + name)),
    );
}

// The computer's own folder window, opened by the server on the same computer
async function pickServerFolder() {
    const response = await fetch("/client/folders/pick", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: document.getElementById("folder-path").value }),
    });
    const answer = await response.json();
    if (!response.ok) alert(answer.detail);
    else if (answer.path) browseFolder(answer.path);
}

async function createFolder() {
    const name = document.getElementById("new-folder");
    const response = await fetch("/client/folders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path: document.getElementById("folder-path").value, name: name.value }),
    });
    if (response.ok) {
        name.value = "";
        browseFolder((await response.json()).path);
    } else {
        alert((await response.json()).detail);
    }
}

async function pickFolder() {
    try {
        pickedFolder = await showDirectoryPicker({ mode: "readwrite" });
        document.getElementById("picker-name").textContent = pickedFolder.name;
    } catch {}
}

// Folders chosen with the browser are kept in IndexedDB, the downloads page saves the files there
function folderStore(mode, action) {
    return new Promise((resolve, reject) => {
        const open = indexedDB.open("spotdl", 1);
        open.onupgradeneeded = () => open.result.createObjectStore("folders");
        open.onerror = () => reject(open.error);
        open.onsuccess = () => {
            const request = action(open.result.transaction("folders", mode).objectStore("folders"));
            request.onsuccess = () => resolve(request.result);
            request.onerror = () => reject(request.error);
        };
    });
}

// CONFIRM AND START

function downloadRequest() {
    const songs = selectedSongs();
    const { settings, destination } = readOptions();
    if (songs.size === 1 && !destination.mode) destination.mode = "browser";
    return { links: [...new Set(songs.values())], urls: [...songs.keys()], settings, destination };
}

function confirmDownload() {
    const request = downloadRequest();
    const { settings, destination } = request;
    const count = request.urls.length;
    const titles = [...document.querySelectorAll("[data-group]")]
        .filter((group) => group.checked || group.indeterminate)
        .map((group) => group.closest("label").querySelector(".card-title").textContent);
    const subfolder = destination.subfolder ? " / " + t("js.subfolder") : "";
    const where = {
        browser: t(count > 1 ? "js.browser_zip" : "js.browser_file"),
        picker: pickedFolder ? pickedFolder.name + subfolder : null,
        folder: destination.path ? destination.path + subfolder : null,
    }[destination.mode];
    const error =
        (!count && t("js.no_songs")) ||
        (!destination.mode && t("js.no_mode")) ||
        (!where && t("js.no_folder")) ||
        "";

    const summary = document.getElementById("confirm-summary");
    summary.replaceChildren(
        ...[
            [t("js.summary_songs"), count],
            [t("js.summary_from"), titles.join(", ")],
            [t("js.summary_format"), `${settings.format} (${settings.bitrate})`],
            [t("js.summary_audio"), settings.audio_providers.join(", ")],
            [t("js.summary_lyrics"), settings.lyrics_providers.join(", ")],
            [t("js.summary_where"), where ?? "-"],
        ].map(([label, value]) => {
            const item = document.createElement("li");
            item.innerHTML = "<b></b> ";
            item.firstChild.textContent = label + ":";
            item.append(String(value));
            return item;
        }),
    );
    document.getElementById("confirm-error").textContent = error;
    document.getElementById("confirm-button").disabled = !!error;
    confirm_modal.showModal();
}

async function startDownload() {
    const request = downloadRequest();
    const cookies = document.getElementById("cookies-file").files[0];
    if (cookies) request.cookies = await cookies.text();
    const response = await fetch("/client/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(request),
    });
    if (!response.ok) {
        document.getElementById("confirm-error").textContent = (await response.json()).detail;
        return;
    }
    const job = await response.json();
    addToHistory();
    store.set("last", withoutSecrets(request));
    if (request.destination.mode === "picker") {
        await folderStore("readwrite", (s) => s.put(pickedFolder, job));
        await folderStore("readwrite", (s) => s.put(pickedFolder, "last"));
    }
    window.location = "/downloads";
}

// HISTORY, kept in this browser only: one entry per album, playlist or search

function addToHistory() {
    const date = new Date().toISOString();
    const entries = new Map();
    for (const box of document.querySelectorAll("input[name=url]:checked")) {
        const link = box.dataset.link;
        const label = box.closest("label");
        const song = {
            url: box.value,
            name: label.querySelector(".font-semibold").firstChild.textContent.trim(),
            artists: label.querySelector(".text-sm")?.textContent.trim() ?? "",
        };
        if (!entries.has(link)) {
            // A song found by a text search has no album or playlist of its own
            const group = box.closest(".card-body").querySelector(".card-title").textContent.trim();
            entries.set(link, { date, link, title: link === song.url ? song.name : group, songs: [] });
        }
        entries.get(link).songs.push(song);
    }
    // ponytail: capped at 500 entries, localStorage holds a few MB
    store.set("history", [...entries.values(), ...store.get("history", [])].slice(0, 500));
}

// Downloading again goes through the search, to pick the songs and options
const searchLink = (link) => "/search?" + new URLSearchParams({ q: link });

function showHistory() {
    const history = store.get("history", []);
    const list = document.getElementById("history-list");
    list.replaceChildren();
    document.getElementById("history-empty").hidden = history.length > 0;
    history.forEach((entry, index) => {
        const card = document.getElementById("history-entry").content.cloneNode(true);
        card.querySelector("[data-title]").textContent = entry.title;
        card.querySelector("[data-date]").textContent = new Date(entry.date).toLocaleString();
        card.querySelector("[data-count]").textContent = t("js.songs", { count: entry.songs.length });
        card.querySelector("[data-again]").href = searchLink(entry.link);
        card.querySelector("[data-remove]").onclick = () => {
            history.splice(index, 1);
            store.set("history", history);
            showHistory();
        };
        for (const song of entry.songs) {
            const item = document.getElementById("history-song").content.cloneNode(true);
            item.querySelector("[data-name]").textContent = song.name;
            item.querySelector("[data-artists]").textContent = song.artists;
            item.querySelector("[data-again]").href = searchLink(song.url);
            card.querySelector("[data-songs]").append(item);
        }
        list.append(card);
    });
}

function clearHistory() {
    if (!confirm(t("js.history_clear"))) return;
    localStorage.removeItem("spotdl:history");
    showHistory();
}

// UPDATE A PLAYLIST

// The folder browser of the options goes on the page, the other places to save are hidden
async function loadPlaylistPage() {
    await loadOptions();
    const folderMode = document.querySelector("input[name=mode][value=folder]");
    folderMode.checked = true;
    document.querySelector("[data-section-link=destination]").parentElement.remove();
    showOptionSection("sources");
    const box = document.getElementById("folder-box");
    document.getElementById("playlist-folder").append(box);
    box.hidden = false;
    browseFolder(document.getElementById("folder-path").value);
}

async function postJSON(url, body) {
    const response = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
    });
    document.getElementById("playlist-error").textContent = response.ok ? "" : (await response.json()).detail;
    return response.ok ? response : null;
}

async function checkPlaylist() {
    const { settings, destination } = readOptions();
    const button = document.getElementById("check-button");
    const result = document.getElementById("playlist-check");
    button.disabled = true;
    result.innerHTML = '<span class="loading loading-spinner m-4"></span>';
    const response = await postJSON("/client/playlist/check", {
        path: destination.path,
        link: document.getElementById("playlist-link").value,
        settings,
    });
    result.innerHTML = response ? await response.text() : "";
    button.disabled = false;
}

async function updatePlaylist(id) {
    const { settings } = readOptions();
    const request = { id, settings, delete: !!document.getElementById("delete-extra")?.checked };
    const cookies = document.getElementById("cookies-file").files[0];
    if (cookies) request.cookies = await cookies.text();
    const response = await postJSON("/client/playlist/update", request);
    if (!response) return;
    if (await response.json()) {
        window.location = "/downloads";
        return;
    }
    // Nothing was missing, the m3u file was written right away
    const done = document.createElement("div");
    done.className = "alert alert-success m-2";
    done.textContent = t("js.playlist_updated");
    document.getElementById("playlist-check").replaceChildren(done);
}

// DELIVER FINISHED FILES

async function deliverFiles() {
    for (const job of document.querySelectorAll("[data-job]")) {
        if (job.dataset.mode === "picker") await saveToPicked(job, false);
        const fetched = "fetched:" + job.dataset.job;
        if (job.dataset.mode === "browser" && job.dataset.done === "true" && !sessionStorage.getItem(fetched)) {
            sessionStorage.setItem(fetched, "1");
            job.querySelector("[data-fetch]")?.click();
        }
    }
}

// Writing to the folder needs the user's permission, asked again after a reload
async function saveToPicked(job, clicked) {
    const folder = await folderStore("readonly", (s) => s.get(job.dataset.job));
    const button = job.querySelector("[data-save]");
    if (!folder || !button) return;
    let permission = await folder.queryPermission({ mode: "readwrite" });
    if (permission !== "granted" && clicked) permission = await folder.requestPermission({ mode: "readwrite" });
    button.hidden = permission === "granted";
    if (permission !== "granted") return;

    let target = folder;
    if (job.dataset.subfolder === "true") target = await folder.getDirectoryHandle(job.dataset.dir, { create: true });
    for (const file of job.querySelectorAll("[data-file]")) {
        const saved = `saved:${job.dataset.job}:${file.dataset.file}`;
        if (sessionStorage.getItem(saved)) continue;
        sessionStorage.setItem(saved, "1");
        try {
            const parts = file.dataset.file.split("/");
            let directory = target;
            for (const part of parts.slice(0, -1)) directory = await directory.getDirectoryHandle(part, { create: true });
            const handle = await directory.getFileHandle(parts.at(-1), { create: true });
            const response = await fetch(file.href);
            await response.body.pipeTo(await handle.createWritable());
        } catch {
            sessionStorage.removeItem(saved);
        }
    }
}

window.addEventListener("DOMContentLoaded", () => {
    let index = 0;
    setInterval(() => {
        index = (index + 1) % placeholders.length;
        document.getElementById("search-input").placeholder = placeholders[index];
    }, 5000);

    pollStatus();
});
