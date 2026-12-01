/**
 * Frontend Controller for AI Storyboard Generator.
 *
 * Manages:
 * - Checking local Ollama connection status
 * - Submitting project inputs to Flask (/api/generate)
 * - Rendering the 8 structured storyboard cards
 * - Inline section editing and single-section AI regeneration
 * - Saving, loading, filtering, and deleting storyboards in SQLite
 * - Downloading storyboards as Markdown (.md), Plain Text (.txt), or JSON (.json)
 */

(function () {
    "use strict";

    const SECTIONS_META = Array.isArray(window.STORYBOARD_SECTIONS)
        ? window.STORYBOARD_SECTIONS
        : [];

    // Central application state
    const state = {
        currentStoryboard: null, // { id, title, description, domain, requirements, sections }
        savedStoryboards: [],
        hasUnsavedChanges: false,
        isGenerating: false,
        regeneratingKey: null,
        editingKey: null,
    };

    // DOM Elements
    const dom = {
        sidebar: document.getElementById("sidebar"),
        sidebarBackdrop: document.getElementById("sidebarBackdrop"),
        openSidebarBtn: document.getElementById("openSidebarBtn"),
        closeSidebarBtn: document.getElementById("closeSidebarBtn"),
        newStoryboardBtn: document.getElementById("newStoryboardBtn"),
        historySearchInput: document.getElementById("historySearchInput"),
        savedStoryboardsList: document.getElementById("savedStoryboardsList"),
        savedCountBadge: document.getElementById("savedCountBadge"),

        ollamaStatusCard: document.getElementById("ollamaStatusCard"),
        ollamaStatusLabel: document.getElementById("ollamaStatusLabel"),
        ollamaStatusDetail: document.getElementById("ollamaStatusDetail"),
        refreshStatusBtn: document.getElementById("refreshStatusBtn"),

        workspaceTitle: document.getElementById("workspaceTitle"),
        saveStateBadge: document.getElementById("saveStateBadge"),
        activeDomainBadge: document.getElementById("activeDomainBadge"),
        outputActionsToolbar: document.getElementById("outputActionsToolbar"),
        saveStoryboardBtn: document.getElementById("saveStoryboardBtn"),
        downloadMenuBtn: document.getElementById("downloadMenuBtn"),
        downloadDropdown: document.getElementById("downloadDropdown"),

        errorBanner: document.getElementById("errorBanner"),
        errorBannerMessage: document.getElementById("errorBannerMessage"),
        dismissErrorBtn: document.getElementById("dismissErrorBtn"),

        toggleBriefBtn: document.getElementById("toggleBriefBtn"),
        storyboardForm: document.getElementById("storyboardForm"),
        projectTitle: document.getElementById("projectTitle"),
        projectDomain: document.getElementById("projectDomain"),
        projectDescription: document.getElementById("projectDescription"),
        projectRequirements: document.getElementById("projectRequirements"),
        clearFormBtn: document.getElementById("clearFormBtn"),
        generateBtn: document.getElementById("generateBtn"),
        generateBtnText: document.getElementById("generateBtnText"),

        loadingSection: document.getElementById("loadingSection"),
        emptyStateSection: document.getElementById("emptyStateSection"),
        storyboardOutputSection: document.getElementById("storyboardOutputSection"),
        storyboardGrid: document.getElementById("storyboardGrid"),
        toastContainer: document.getElementById("toastContainer"),
    };

    // =========================================================================
    // Helper Utilities
    // =========================================================================

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text ?? "";
        return div.innerHTML;
    }

    function showToast(message, type = "success") {
        const toast = document.createElement("div");
        toast.className = `toast toast-${type}`;
        toast.textContent = message;
        dom.toastContainer.appendChild(toast);
        setTimeout(() => {
            toast.remove();
        }, 3500);
    }

    function showError(message) {
        dom.errorBannerMessage.textContent = message;
        dom.errorBanner.classList.remove("hidden");
    }

    function hideError() {
        dom.errorBanner.classList.add("hidden");
        dom.errorBannerMessage.textContent = "";
    }

    async function fetchJson(url, options = {}) {
        const response = await fetch(url, {
            headers: { "Content-Type": "application/json" },
            ...options,
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
            throw new Error(data.error || `Request failed with status ${response.status}`);
        }
        return data;
    }

    /**
     * Format plain text / simple markdown bullets into safe, structured HTML
     * (paragraphs, unordered lists, and ordered lists).
     */
    function formatSectionContent(rawText) {
        const lines = String(rawText || "").split(/\r?\n/);
        const htmlParts = [];
        let listType = null; // "ul" or "ol"

        const closeList = () => {
            if (listType) {
                htmlParts.push(`</${listType}>`);
                listType = null;
            }
        };

        for (const rawLine of lines) {
            const line = rawLine.trim();
            if (!line) {
                closeList();
                continue;
            }

            const bulletMatch = line.match(/^[-*•]\s+(.*)$/);
            const numberMatch = line.match(/^\d+[.)]\s+(.*)$/);

            if (bulletMatch) {
                if (listType !== "ul") {
                    closeList();
                    listType = "ul";
                    htmlParts.push("<ul>");
                }
                htmlParts.push(`<li>${formatInlineBold(bulletMatch[1])}</li>`);
            } else if (numberMatch) {
                if (listType !== "ol") {
                    closeList();
                    listType = "ol";
                    htmlParts.push("<ol>");
                }
                htmlParts.push(`<li>${formatInlineBold(numberMatch[1])}</li>`);
            } else {
                closeList();
                htmlParts.push(`<p>${formatInlineBold(line)}</p>`);
            }
        }

        closeList();
        return htmlParts.join("") || "<p><em>No content yet.</em></p>";
    }

    function formatInlineBold(text) {
        // Escape HTML first, then safely allow **bold** markers
        const escaped = escapeHtml(text);
        return escaped.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    }

    // =========================================================================
    // Mobile Sidebar Drawer Controls
    // =========================================================================

    function setSidebarOpen(isOpen) {
        dom.sidebar.classList.toggle("open", isOpen);
        dom.sidebarBackdrop.classList.toggle("open", isOpen);
    }

    // =========================================================================
    // Ollama Status Check
    // =========================================================================

    async function refreshOllamaStatus() {
        dom.ollamaStatusCard.className = "status-card status-checking";
        dom.ollamaStatusLabel.textContent = "Checking Ollama...";
        dom.ollamaStatusDetail.textContent = "Verifying local API connection";

        try {
            const data = await fetchJson("/api/health");
            const ollama = data.ollama || {};

            if (ollama.connected && ollama.model_available) {
                dom.ollamaStatusCard.className = "status-card status-online";
                dom.ollamaStatusLabel.textContent = `Ollama Ready (${ollama.model})`;
                dom.ollamaStatusDetail.textContent = "Local AI engine connected";
            } else if (ollama.connected) {
                dom.ollamaStatusCard.className = "status-card status-warning";
                dom.ollamaStatusLabel.textContent = "Model Not Found";
                dom.ollamaStatusDetail.textContent = ollama.message;
            } else {
                dom.ollamaStatusCard.className = "status-card status-offline";
                dom.ollamaStatusLabel.textContent = "Ollama Offline";
                dom.ollamaStatusDetail.textContent = ollama.message;
            }
        } catch (err) {
            dom.ollamaStatusCard.className = "status-card status-offline";
            dom.ollamaStatusLabel.textContent = "Backend Unreachable";
            dom.ollamaStatusDetail.textContent = err.message;
        }
    }

    // =========================================================================
    // Sidebar Saved Storyboards Management
    // =========================================================================

    async function loadSavedStoryboards() {
        try {
            const data = await fetchJson("/api/storyboards");
            state.savedStoryboards = data.storyboards || [];
            renderSavedStoryboards();
        } catch (err) {
            showToast(`Failed to load saved storyboards: ${err.message}`, "error");
        }
    }

    function renderSavedStoryboards() {
        const query = dom.historySearchInput.value.trim().toLowerCase();
        const filtered = state.savedStoryboards.filter((item) => {
            if (!query) return true;
            return (
                item.title.toLowerCase().includes(query) ||
                item.domain.toLowerCase().includes(query)
            );
        });

        dom.savedCountBadge.textContent = String(state.savedStoryboards.length);
        dom.savedStoryboardsList.innerHTML = "";

        if (filtered.length === 0) {
            const empty = document.createElement("div");
            empty.className = "empty-history";
            empty.textContent = state.savedStoryboards.length === 0
                ? "No saved storyboards yet."
                : "No matching storyboards found.";
            dom.savedStoryboardsList.appendChild(empty);
            return;
        }

        const activeId = state.currentStoryboard ? state.currentStoryboard.id : null;

        for (const item of filtered) {
            const row = document.createElement("div");
            row.className = `saved-item${item.id === activeId ? " active" : ""}`;
            row.setAttribute("role", "button");
            row.setAttribute("tabindex", "0");

            const shortDate = item.updated_at ? item.updated_at.slice(0, 10) : "";
            row.innerHTML = `
                <div class="saved-item-info">
                    <div class="saved-item-title">${escapeHtml(item.title)}</div>
                    <div class="saved-item-meta">
                        <span class="saved-item-domain">${escapeHtml(item.domain)}</span>
                        <span>${escapeHtml(shortDate)}</span>
                    </div>
                </div>
                <button class="saved-item-delete" type="button" title="Delete storyboard" aria-label="Delete ${escapeHtml(item.title)}">&times;</button>
            `;

            row.addEventListener("click", (event) => {
                if (event.target.closest(".saved-item-delete")) return;
                openSavedStoryboard(item.id);
                setSidebarOpen(false);
            });

            row.addEventListener("keydown", (event) => {
                if (event.key === "Enter" || event.key === " ") {
                    event.preventDefault();
                    openSavedStoryboard(item.id);
                    setSidebarOpen(false);
                }
            });

            const deleteBtn = row.querySelector(".saved-item-delete");
            deleteBtn.addEventListener("click", (event) => {
                event.stopPropagation();
                handleDeleteStoryboard(item.id, item.title);
            });

            dom.savedStoryboardsList.appendChild(row);
        }
    }

    async function openSavedStoryboard(id) {
        hideError();
        try {
            const data = await fetchJson(`/api/storyboards/${id}`);
            state.currentStoryboard = data.storyboard;
            state.hasUnsavedChanges = false;
            state.editingKey = null;

            populateFormFromStoryboard(state.currentStoryboard);
            renderWorkspace();
            renderSavedStoryboards();
        } catch (err) {
            showError(err.message);
        }
    }

    async function handleDeleteStoryboard(id, title) {
        const confirmed = window.confirm(`Delete saved storyboard "${title}"?`);
        if (!confirmed) return;

        try {
            await fetchJson(`/api/storyboards/${id}`, { method: "DELETE" });
            if (state.currentStoryboard && state.currentStoryboard.id === id) {
                state.currentStoryboard.id = null;
                state.hasUnsavedChanges = true;
            }
            await loadSavedStoryboards();
            renderWorkspace();
            showToast("Storyboard deleted.");
        } catch (err) {
            showToast(err.message, "error");
        }
    }

    // =========================================================================
    // Workspace Rendering & State Sync
    // =========================================================================

    function populateFormFromStoryboard(sb) {
        dom.projectTitle.value = sb.title || "";
        dom.projectDomain.value = sb.domain || "";
        dom.projectDescription.value = sb.description || "";
        dom.projectRequirements.value = sb.requirements || "";
    }

    function readFormInputs() {
        return {
            title: dom.projectTitle.value.trim(),
            domain: dom.projectDomain.value.trim(),
            description: dom.projectDescription.value.trim(),
            requirements: dom.projectRequirements.value.trim(),
        };
    }

    function updateTopbar() {
        const sb = state.currentStoryboard;

        if (!sb) {
            dom.workspaceTitle.textContent = "Create a Project Storyboard";
            dom.saveStateBadge.className = "badge badge-neutral";
            dom.saveStateBadge.textContent = "Draft";
            dom.activeDomainBadge.classList.add("hidden");
            dom.outputActionsToolbar.classList.add("hidden");
            return;
        }

        dom.workspaceTitle.textContent = sb.title;
        dom.activeDomainBadge.textContent = sb.domain;
        dom.activeDomainBadge.classList.remove("hidden");
        dom.outputActionsToolbar.classList.remove("hidden");

        if (sb.id && !state.hasUnsavedChanges) {
            dom.saveStateBadge.className = "badge badge-success";
            dom.saveStateBadge.textContent = "Saved";
            dom.saveStoryboardBtn.textContent = "Saved";
        } else if (sb.id && state.hasUnsavedChanges) {
            dom.saveStateBadge.className = "badge badge-warning";
            dom.saveStateBadge.textContent = "Unsaved Changes";
            dom.saveStoryboardBtn.textContent = "Update Storyboard";
        } else {
            dom.saveStateBadge.className = "badge badge-warning";
            dom.saveStateBadge.textContent = "Not Saved Yet";
            dom.saveStoryboardBtn.textContent = "Save Storyboard";
        }
    }

    function renderWorkspace() {
        updateTopbar();

        if (state.isGenerating) {
            dom.loadingSection.classList.remove("hidden");
            dom.emptyStateSection.classList.add("hidden");
            dom.storyboardOutputSection.classList.add("hidden");
            return;
        }

        dom.loadingSection.classList.add("hidden");

        if (!state.currentStoryboard) {
            dom.emptyStateSection.classList.remove("hidden");
            dom.storyboardOutputSection.classList.add("hidden");
            return;
        }

        dom.emptyStateSection.classList.add("hidden");
        dom.storyboardOutputSection.classList.remove("hidden");
        renderStoryboardCards();
    }

    function renderStoryboardCards() {
        const sb = state.currentStoryboard;
        dom.storyboardGrid.innerHTML = "";

        SECTIONS_META.forEach((section, index) => {
            const key = section.key;
            const content = (sb.sections && sb.sections[key]) || "";
            const isEditing = state.editingKey === key;
            const isRegenerating = state.regeneratingKey === key;

            const card = document.createElement("article");
            card.className = "storyboard-card";
            card.dataset.sectionKey = key;

            card.innerHTML = `
                <div class="card-header">
                    <div class="card-title-group">
                        <span class="card-index">${index + 1}</span>
                        <h4 class="card-title">${escapeHtml(section.label)}</h4>
                    </div>
                    <div class="card-actions">
                        <button class="card-action-btn edit-btn" type="button" ${isRegenerating ? "disabled" : ""}>
                            ${isEditing ? "Editing..." : "Edit"}
                        </button>
                        <button class="card-action-btn regen-toggle-btn" type="button" ${isRegenerating ? "disabled" : ""}>
                            Regenerate
                        </button>
                    </div>
                </div>
                <div class="regen-bar hidden">
                    <input
                        class="regen-instruction-input"
                        type="text"
                        placeholder="Optional instruction (e.g., make it concise, add security details)..."
                    >
                    <div class="regen-bar-actions">
                        <button class="btn btn-ghost btn-sm regen-cancel-btn" type="button">Cancel</button>
                        <button class="btn btn-primary btn-sm regen-confirm-btn" type="button">Regenerate Section</button>
                    </div>
                </div>
            `;

            if (isEditing) {
                const editorDiv = document.createElement("div");
                editorDiv.className = "card-editor";
                editorDiv.innerHTML = `
                    <textarea class="card-editor-textarea" aria-label="Edit ${escapeHtml(section.label)}"></textarea>
                    <div class="card-editor-actions">
                        <button class="btn btn-ghost btn-sm cancel-edit-btn" type="button">Cancel</button>
                        <button class="btn btn-primary btn-sm save-edit-btn" type="button">Apply Edit</button>
                    </div>
                `;
                const textarea = editorDiv.querySelector(".card-editor-textarea");
                textarea.value = content;

                editorDiv.querySelector(".cancel-edit-btn").addEventListener("click", () => {
                    state.editingKey = null;
                    renderStoryboardCards();
                });

                editorDiv.querySelector(".save-edit-btn").addEventListener("click", () => {
                    const updatedText = textarea.value.trim();
                    if (!updatedText) {
                        showToast("Section content cannot be empty.", "error");
                        return;
                    }
                    state.currentStoryboard.sections[key] = updatedText;
                    state.hasUnsavedChanges = true;
                    state.editingKey = null;
                    updateTopbar();
                    renderStoryboardCards();
                    showToast(`${section.label} updated.`);
                });

                card.appendChild(editorDiv);
            } else {
                const bodyDiv = document.createElement("div");
                bodyDiv.className = "card-body";
                bodyDiv.innerHTML = formatSectionContent(content);
                card.appendChild(bodyDiv);
            }

            // Loading overlay when regenerating a single card
            if (isRegenerating) {
                const overlay = document.createElement("div");
                overlay.className = "card-loading-overlay";
                overlay.innerHTML = `
                    <span class="spinner-sm" aria-hidden="true"></span>
                    <span>Regenerating ${escapeHtml(section.label)}...</span>
                `;
                card.appendChild(overlay);
            }

            // Wire Edit button
            card.querySelector(".edit-btn").addEventListener("click", () => {
                state.editingKey = isEditing ? null : key;
                renderStoryboardCards();
            });

            // Wire Regenerate bar toggle and actions
            const regenBar = card.querySelector(".regen-bar");
            const regenInput = card.querySelector(".regen-instruction-input");

            card.querySelector(".regen-toggle-btn").addEventListener("click", () => {
                regenBar.classList.toggle("hidden");
                if (!regenBar.classList.contains("hidden")) {
                    regenInput.focus();
                }
            });

            card.querySelector(".regen-cancel-btn").addEventListener("click", () => {
                regenBar.classList.add("hidden");
            });

            card.querySelector(".regen-confirm-btn").addEventListener("click", () => {
                handleRegenerateSection(key, regenInput.value.trim());
            });

            dom.storyboardGrid.appendChild(card);
        });
    }

    // =========================================================================
    // AI Storyboard Generation & Section Regeneration
    // =========================================================================

    async function handleGenerateSubmit(event) {
        event.preventDefault();
        hideError();

        const inputs = readFormInputs();
        if (!inputs.title || !inputs.domain || !inputs.description || !inputs.requirements) {
            showError("Please fill in all four project brief fields before generating.");
            return;
        }

        state.isGenerating = true;
        state.editingKey = null;
        dom.generateBtn.disabled = true;
        dom.generateBtnText.textContent = "Generating...";
        renderWorkspace();

        try {
            const data = await fetchJson("/api/generate", {
                method: "POST",
                body: JSON.stringify(inputs),
            });

            state.currentStoryboard = data.storyboard;
            state.hasUnsavedChanges = true;
            showToast("Storyboard generated successfully!");
        } catch (err) {
            showError(err.message);
        } finally {
            state.isGenerating = false;
            dom.generateBtn.disabled = false;
            dom.generateBtnText.textContent = "Generate Storyboard";
            renderWorkspace();
        }
    }

    async function handleRegenerateSection(sectionKey, instruction) {
        if (!state.currentStoryboard || state.regeneratingKey) return;
        hideError();

        // Sync latest form edits if the user tweaked title/description/etc.
        const formInputs = readFormInputs();
        const payload = {
            title: formInputs.title || state.currentStoryboard.title,
            domain: formInputs.domain || state.currentStoryboard.domain,
            description: formInputs.description || state.currentStoryboard.description,
            requirements: formInputs.requirements || state.currentStoryboard.requirements,
            section_key: sectionKey,
            current_sections: state.currentStoryboard.sections,
            instruction: instruction || "",
        };

        state.regeneratingKey = sectionKey;
        renderStoryboardCards();

        try {
            const data = await fetchJson("/api/regenerate-section", {
                method: "POST",
                body: JSON.stringify(payload),
            });

            state.currentStoryboard.sections[sectionKey] = data.content;
            state.hasUnsavedChanges = true;
            updateTopbar();
            showToast(`${data.label} regenerated!`);
        } catch (err) {
            showError(err.message);
        } finally {
            state.regeneratingKey = null;
            renderStoryboardCards();
        }
    }

    // =========================================================================
    // Save & Download Storyboards
    // =========================================================================

    async function handleSaveStoryboard() {
        if (!state.currentStoryboard) return;
        hideError();

        const formInputs = readFormInputs();
        const payload = {
            title: formInputs.title || state.currentStoryboard.title,
            domain: formInputs.domain || state.currentStoryboard.domain,
            description: formInputs.description || state.currentStoryboard.description,
            requirements: formInputs.requirements || state.currentStoryboard.requirements,
            sections: state.currentStoryboard.sections,
        };

        dom.saveStoryboardBtn.disabled = true;
        try {
            let data;
            if (state.currentStoryboard.id) {
                data = await fetchJson(`/api/storyboards/${state.currentStoryboard.id}`, {
                    method: "PUT",
                    body: JSON.stringify(payload),
                });
                showToast("Storyboard updated in SQLite!");
            } else {
                data = await fetchJson("/api/storyboards", {
                    method: "POST",
                    body: JSON.stringify(payload),
                });
                showToast("Storyboard saved to SQLite!");
            }

            state.currentStoryboard = data.storyboard;
            state.hasUnsavedChanges = false;
            updateTopbar();
            await loadSavedStoryboards();
        } catch (err) {
            showError(err.message);
        } finally {
            dom.saveStoryboardBtn.disabled = false;
        }
    }

    function buildDownloadContent(format) {
        const sb = state.currentStoryboard;
        if (!sb) return { content: "", mime: "text/plain", ext: "txt" };

        if (format === "json") {
            return {
                content: JSON.stringify(sb, null, 2),
                mime: "application/json;charset=utf-8",
                ext: "json",
            };
        }

        if (format === "txt") {
            const lines = [
                sb.title.toUpperCase(),
                "=".repeat(sb.title.length),
                `Domain: ${sb.domain}`,
                "",
                `Description:\n${sb.description}`,
                "",
                `Requirements:\n${sb.requirements}`,
                "",
            ];
            for (const sec of SECTIONS_META) {
                lines.push(`${sec.label.toUpperCase()}`);
                lines.push("-".repeat(sec.label.length));
                lines.push((sb.sections && sb.sections[sec.key]) || "N/A");
                lines.push("");
            }
            return {
                content: lines.join("\n"),
                mime: "text/plain;charset=utf-8",
                ext: "txt",
            };
        }

        // Default: Markdown (.md)
        const mdLines = [
            `# ${sb.title}`,
            "",
            `**Domain:** ${sb.domain}`,
            "",
            "## Project Brief",
            `**Description:** ${sb.description}`,
            "",
            `**Requirements:** ${sb.requirements}`,
            "",
            "---",
            "",
        ];
        for (const sec of SECTIONS_META) {
            mdLines.push(`## ${sec.label}`);
            mdLines.push("");
            mdLines.push((sb.sections && sb.sections[sec.key]) || "_No content provided._");
            mdLines.push("");
        }
        return {
            content: mdLines.join("\n"),
            mime: "text/markdown;charset=utf-8",
            ext: "md",
        };
    }

    function handleDownload(format) {
        if (!state.currentStoryboard) return;
        const { content, mime, ext } = buildDownloadContent(format);
        const slug = (state.currentStoryboard.title || "storyboard")
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, "_")
            .replace(/^_+|_+$/g, "") || "storyboard";

        const blob = new Blob([content], { type: mime });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${slug}_storyboard.${ext}`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);

        dom.downloadDropdown.classList.add("hidden");
        showToast(`Downloaded ${slug}_storyboard.${ext}`);
    }

    function resetWorkspace() {
        hideError();
        state.currentStoryboard = null;
        state.hasUnsavedChanges = false;
        state.editingKey = null;
        state.regeneratingKey = null;
        dom.storyboardForm.reset();
        dom.storyboardForm.classList.remove("hidden");
        dom.toggleBriefBtn.textContent = "Collapse";
        renderWorkspace();
        renderSavedStoryboards();
    }

    // =========================================================================
    // Event Bindings & Initialization
    // =========================================================================

    function bindEvents() {
        dom.openSidebarBtn.addEventListener("click", () => setSidebarOpen(true));
        dom.closeSidebarBtn.addEventListener("click", () => setSidebarOpen(false));
        dom.sidebarBackdrop.addEventListener("click", () => setSidebarOpen(false));

        dom.newStoryboardBtn.addEventListener("click", () => {
            resetWorkspace();
            setSidebarOpen(false);
            dom.projectTitle.focus();
        });

        dom.clearFormBtn.addEventListener("click", () => {
            dom.storyboardForm.reset();
            hideError();
        });

        dom.toggleBriefBtn.addEventListener("click", () => {
            const collapsed = dom.storyboardForm.classList.toggle("hidden");
            dom.toggleBriefBtn.textContent = collapsed ? "Expand" : "Collapse";
        });

        dom.historySearchInput.addEventListener("input", renderSavedStoryboards);
        dom.refreshStatusBtn.addEventListener("click", refreshOllamaStatus);
        dom.dismissErrorBtn.addEventListener("click", hideError);

        dom.storyboardForm.addEventListener("submit", handleGenerateSubmit);
        dom.saveStoryboardBtn.addEventListener("click", handleSaveStoryboard);

        // Track changes if user edits project brief after generating/loading
        [
            dom.projectTitle,
            dom.projectDomain,
            dom.projectDescription,
            dom.projectRequirements,
        ].forEach((inputEl) => {
            inputEl.addEventListener("input", () => {
                if (state.currentStoryboard) {
                    state.hasUnsavedChanges = true;
                    updateTopbar();
                }
            });
        });

        // Download dropdown toggle
        dom.downloadMenuBtn.addEventListener("click", (event) => {
            event.stopPropagation();
            const isHidden = dom.downloadDropdown.classList.toggle("hidden");
            dom.downloadMenuBtn.setAttribute("aria-expanded", String(!isHidden));
        });

        dom.downloadDropdown.querySelectorAll(".dropdown-item").forEach((btn) => {
            btn.addEventListener("click", () => {
                handleDownload(btn.dataset.format);
            });
        });

        document.addEventListener("click", (event) => {
            if (!event.target.closest(".dropdown")) {
                dom.downloadDropdown.classList.add("hidden");
                dom.downloadMenuBtn.setAttribute("aria-expanded", "false");
            }
        });
    }

    function init() {
        bindEvents();
        refreshOllamaStatus();
        loadSavedStoryboards();
        renderWorkspace();
    }

    document.addEventListener("DOMContentLoaded", init);
})();
