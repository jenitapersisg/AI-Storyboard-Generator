const fileInput = document.getElementById("files");
const fileList = document.getElementById("fileList");
const generateBtn = document.getElementById("generateBtn");
const saveBtn = document.getElementById("saveBtn");
const downloadBtn = document.getElementById("downloadBtn");
const loadSavedBtn = document.getElementById("loadSavedBtn");
const generationStatus = document.getElementById("generationStatus");
const output = document.getElementById("storyboardOutput");
const savedStoryboards = document.getElementById("savedStoryboards");
const downloadDialog = document.getElementById("downloadDialog");
const downloadForm = document.getElementById("downloadForm");
const downloadFormat = document.getElementById("downloadFormat");
const cancelDownloadBtn = document.getElementById("cancelDownloadBtn");
const confirmDownloadBtn = document.getElementById("confirmDownloadBtn");

const allowedExtensions = [".pdf", ".docx", ".txt", ".md"];
let currentStoryboard = null;
let isGenerating = false;

function escapeHTML(text) {
    return String(text).replace(/[&<>"']/g, character => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
    })[character]);
}

function renderInlineMarkdown(text) {
    let html = escapeHTML(text);
    html = html.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/\*(.*?)\*/g, "<em>$1</em>");
    html = html.replace(/`(.*?)`/g, "<code>$1</code>");
    return html;
}

function renderMarkdown(markdown) {
    const lines = String(markdown || "").split("\n");
    let html = '<div class="markdown-content">';
    let listType = null;

    function closeList() {
        if (listType) {
            html += `</${listType}>`;
            listType = null;
        }
    }

    for (const rawLine of lines) {
        const line = rawLine.trimEnd();
        if (!line.trim()) {
            closeList();
            continue;
        }
        if (/^---\s*$/.test(line)) {
            closeList(); html += "<hr>"; continue;
        }
        if (/^### /.test(line)) {
            closeList(); html += `<h3>${renderInlineMarkdown(line.slice(4))}</h3>`; continue;
        }
        if (/^## /.test(line)) {
            closeList(); html += `<h2>${renderInlineMarkdown(line.slice(3))}</h2>`; continue;
        }
        if (/^# /.test(line)) {
            closeList(); html += `<h1>${renderInlineMarkdown(line.slice(2))}</h1>`; continue;
        }
        if (/^> /.test(line)) {
            closeList(); html += `<blockquote>${renderInlineMarkdown(line.slice(2))}</blockquote>`; continue;
        }
        const ordered = line.match(/^\s*\d+\.\s+(.*)$/);
        const unordered = line.match(/^\s*[-*]\s+(.*)$/);
        if (ordered || unordered) {
            const type = ordered ? "ol" : "ul";
            if (listType !== type) { closeList(); html += `<${type}>`; listType = type; }
            html += `<li>${renderInlineMarkdown((ordered || unordered)[1])}</li>`;
            continue;
        }
        closeList();
        html += `<p>${renderInlineMarkdown(line)}</p>`;
    }
    closeList();
    html += "</div>";
    return html;
}

function displayStoryboard(storyboard) {
    currentStoryboard = storyboard;
    output.innerHTML = renderMarkdown(storyboard.content || "");
    saveBtn.disabled = false;
    downloadBtn.disabled = false;
    saveBtn.textContent = storyboard.id ? "Update Saved Storyboard" : "Save Storyboard";
}

function updateFileList() {
    fileList.innerHTML = "";
    const files = Array.from(fileInput.files || []);
    if (!files.length) return;
    files.forEach(file => {
        const item = document.createElement("li");
        const size = file.size >= 1024 * 1024
            ? `${(file.size / (1024 * 1024)).toFixed(2)} MB`
            : `${(file.size / 1024).toFixed(1)} KB`;
        item.textContent = `${file.name} (${size})`;
        fileList.appendChild(item);
    });
}

fileInput.addEventListener("change", updateFileList);

generateBtn.addEventListener("click", async () => {
    const files = Array.from(fileInput.files || []);
    generationStatus.textContent = "";
    if (!files.length) {
        generationStatus.textContent = "Please select at least one document.";
        return;
    }
    const invalidFile = files.find(file => !allowedExtensions.some(ext => file.name.toLowerCase().endsWith(ext)));
    if (invalidFile) {
        generationStatus.textContent = `Unsupported file: ${invalidFile.name}. Use PDF, DOCX, TXT, or MD.`;
        return;
    }
    const totalSize = files.reduce((sum, file) => sum + file.size, 0);
    if (totalSize > 100 * 1024 * 1024) {
        generationStatus.textContent = "The combined file size exceeds 100 MB.";
        return;
    }

    const formData = new FormData();
    files.forEach(file => formData.append("files", file));
    isGenerating = true;
    generateBtn.disabled = true;
    generateBtn.textContent = "Generating...";
    saveBtn.disabled = true;
    downloadBtn.disabled = true;
    generationStatus.textContent = "Reading every document and generating the storyboard in content segments. Larger files may take longer; please keep this page open.";

    try {
        const startResponse = await fetch("/api/generate", { method: "POST", body: formData });
        const startData = await startResponse.json().catch(() => ({}));
        if (!startResponse.ok) throw new Error(startData.error || `Generation could not start (${startResponse.status}).`);

        const jobId = startData.job_id;
        if (!jobId) throw new Error("The server did not return a generation job ID.");

        let jobData;
        while (true) {
            await new Promise(resolve => setTimeout(resolve, 1500));
            const statusResponse = await fetch(`/api/generation/${jobId}`);
            jobData = await statusResponse.json().catch(() => ({}));
            if (!statusResponse.ok) throw new Error(jobData.error || "Could not check generation progress.");
            generationStatus.textContent = `${jobData.message || "Generating..."} ${jobData.progress ?? 0}%`;
            if (jobData.status === "completed") break;
            if (jobData.status === "failed") throw new Error(jobData.error || "Storyboard generation failed.");
        }

        displayStoryboard(jobData.storyboard);
        const count = (jobData.storyboard.source_names || []).length;
        generationStatus.textContent = `Storyboard generated from ${count} document(s). It contains variable-length learning screens, a summary, and CYU screens at the end. Save it to keep it in Previous Storyboards.`;
    } catch (error) {
        generationStatus.textContent = error.message;
    } finally {
        isGenerating = false;
        generateBtn.disabled = false;
        generateBtn.textContent = "Generate Storyboard";
    }
});

saveBtn.addEventListener("click", async () => {
    if (!currentStoryboard || isGenerating) return;
    saveBtn.disabled = true;
    const isUpdate = Boolean(currentStoryboard.id);
    saveBtn.textContent = isUpdate ? "Updating..." : "Saving...";
    const payload = {
        title: currentStoryboard.title,
        description: currentStoryboard.description || "",
        domain: currentStoryboard.domain || "",
        requirements: currentStoryboard.requirements || "",
        content: currentStoryboard.content || ""
    };
    try {
        const url = isUpdate ? `/api/storyboards/${currentStoryboard.id}` : "/api/storyboards";
        const response = await fetch(url, {
            method: isUpdate ? "PUT" : "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "Could not save storyboard.");
        currentStoryboard.id = data.id || currentStoryboard.id;
        generationStatus.textContent = isUpdate ? "Storyboard updated successfully." : "Storyboard saved successfully.";
        saveBtn.textContent = "Update Saved Storyboard";
        await loadSavedStoryboards();
    } catch (error) {
        generationStatus.textContent = error.message;
        saveBtn.textContent = isUpdate ? "Update Saved Storyboard" : "Save Storyboard";
    } finally {
        saveBtn.disabled = false;
    }
});

downloadBtn.addEventListener("click", () => {
    if (!currentStoryboard) return;
    if (typeof downloadDialog.showModal === "function") downloadDialog.showModal();
    else generationStatus.textContent = "Your browser does not support the download format dialog.";
});

cancelDownloadBtn.addEventListener("click", () => downloadDialog.close());

downloadForm.addEventListener("submit", async event => {
    event.preventDefault();
    if (!currentStoryboard) return;
    confirmDownloadBtn.disabled = true;
    confirmDownloadBtn.textContent = "Preparing...";
    try {
        const response = await fetch("/api/download", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                title: currentStoryboard.title || "Storyboard",
                content: currentStoryboard.content || "",
                format: downloadFormat.value
            })
        });
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            throw new Error(errorData.error || "Could not create the download file.");
        }
        const blob = await response.blob();
        const extension = downloadFormat.value;
        const safeTitle = (currentStoryboard.title || "storyboard").replace(/[\\/:*?"<>|]/g, "_");
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${safeTitle}.${extension}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
        downloadDialog.close();
        generationStatus.textContent = `Storyboard downloaded as ${extension.toUpperCase()}.`;
    } catch (error) {
        generationStatus.textContent = error.message;
    } finally {
        confirmDownloadBtn.disabled = false;
        confirmDownloadBtn.textContent = "Download File";
    }
});

async function loadSavedStoryboards() {
    savedStoryboards.innerHTML = '<p class="muted">Loading saved storyboards...</p>';
    try {
        const response = await fetch("/api/storyboards");
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not load saved storyboards.");
        const storyboards = data.storyboards || [];
        savedStoryboards.innerHTML = "";
        if (!storyboards.length) {
            savedStoryboards.innerHTML = '<p class="muted">No saved storyboards yet.</p>';
            return;
        }
        storyboards.forEach(storyboard => {
            const item = document.createElement("article");
            item.className = "saved-item";
            const details = document.createElement("div");
            details.className = "saved-details";
            const title = document.createElement("h3");
            title.textContent = storyboard.title;
            const date = document.createElement("p");
            date.className = "muted saved-date";
            date.textContent = storyboard.updated_at ? `Last updated: ${new Date(storyboard.updated_at).toLocaleString()}` : "Saved storyboard";
            details.append(title, date);

            const actions = document.createElement("div");
            actions.className = "saved-actions";
            const viewButton = document.createElement("button");
            viewButton.type = "button";
            viewButton.textContent = "View";
            viewButton.addEventListener("click", () => viewSavedStoryboard(storyboard.id));
            const deleteButton = document.createElement("button");
            deleteButton.type = "button";
            deleteButton.textContent = "Delete";
            deleteButton.className = "delete-button";
            deleteButton.addEventListener("click", () => removeSavedStoryboard(storyboard.id, storyboard.title));
            actions.append(viewButton, deleteButton);
            item.append(details, actions);
            savedStoryboards.appendChild(item);
        });
    } catch (error) {
        savedStoryboards.textContent = error.message;
    }
}

async function viewSavedStoryboard(id) {
    try {
        const response = await fetch(`/api/storyboards/${id}`);
        const data = await response.json();
        if (!response.ok) throw new Error(data.error || "Could not open storyboard.");
        displayStoryboard(data.storyboard);
        generationStatus.textContent = "Saved storyboard loaded. You can download it or update its saved record.";
        output.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (error) {
        generationStatus.textContent = error.message;
    }
}

async function removeSavedStoryboard(id, title) {
    if (!window.confirm(`Delete “${title}”? This cannot be undone.`)) return;
    try {
        const response = await fetch(`/api/storyboards/${id}`, { method: "DELETE" });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.error || "Could not delete storyboard.");
        if (currentStoryboard && currentStoryboard.id === id) {
            currentStoryboard = null;
            output.innerHTML = '<div class="empty-state"><h3>No storyboard selected.</h3><p>Generate a new storyboard or view another saved one.</p></div>';
            saveBtn.disabled = true;
            downloadBtn.disabled = true;
            saveBtn.textContent = "Save Storyboard";
        }
        generationStatus.textContent = "Storyboard deleted.";
        await loadSavedStoryboards();
    } catch (error) {
        generationStatus.textContent = error.message;
    }
}

loadSavedBtn.addEventListener("click", loadSavedStoryboards);

async function checkServerStatus() {
    try {
        const response = await fetch("/api/health");
        const data = await response.json();
        if (data.ollama.connected && data.ollama.model_available) {
            generationStatus.textContent = `Ollama is connected and ${data.ollama.model} is ready.`;
        } else if (data.ollama.connected) {
            generationStatus.textContent = `Ollama is running, but ${data.ollama.model} is not installed. Run: ollama pull ${data.ollama.model}`;
        } else {
            generationStatus.textContent = "Ollama is not connected. Start Ollama before generating a storyboard.";
        }
    } catch {
        generationStatus.textContent = "Could not connect to the application server.";
    }
}

saveBtn.disabled = true;
downloadBtn.disabled = true;
loadSavedStoryboards();
checkServerStatus();
