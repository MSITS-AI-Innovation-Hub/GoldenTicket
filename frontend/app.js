/**
 * MDA Helpdesk Frontend — Application Logic
 *
 * This file handles:
 *   1. Sending the user's question to the backend via POST request
 *   2. Displaying the response (answer, sources — NO confidence scores)
 *   3. Managing the session_id for conversation continuity
 *   4. Showing an inline form to collect name/email when escalation is needed
 *   5. Calling the /escalate endpoint to create tickets with user contact info
 *   6. Character count and input validation
 *   7. Health check (shows green dot if backend is alive)
 */

// ── Configuration ────────────────────────────────────────────────────
const API_BASE = "http://localhost:8000";
const CHAT_ENDPOINT = `${API_BASE}/api/v1/chat/query`;
const ESCALATE_ENDPOINT = `${API_BASE}/api/v1/chat/escalate`;
const HEALTH_ENDPOINT = `${API_BASE}/health`;

// ── State ────────────────────────────────────────────────────────────
let sessionId = null;   // Will be set by the backend on first response
let isLoading = false;  // Prevents sending while waiting for response
let currentCitations = []; // Stores citations from the latest response

// ── DOM Elements ─────────────────────────────────────────────────────
const chatForm = document.getElementById("chatForm");
const queryInput = document.getElementById("queryInput");
const sendBtn = document.getElementById("sendBtn");
const charCount = document.getElementById("charCount");
const messagesContainer = document.getElementById("messagesContainer");
const welcomeMessage = document.getElementById("welcomeMessage");
const sessionBadge = document.getElementById("sessionBadge");
const newChatBtn = document.getElementById("newChatBtn");
const apiStatus = document.getElementById("apiStatus");
const statusDot = document.querySelector(".status-dot");

// Modal Elements
const citationModal = document.getElementById("citationModal");
const modalTitle = document.getElementById("modalTitle");
const modalText = document.getElementById("modalText");
const modalClose = document.getElementById("modalClose");

// ── Modal Handling ───────────────────────────────────────────────────
if (modalClose) {
    modalClose.addEventListener("click", () => {
        citationModal.classList.remove("active");
    });
}

if (citationModal) {
    citationModal.addEventListener("click", (e) => {
        if (e.target === citationModal) {
            citationModal.classList.remove("active");
        }
    });
}

window.showCitation = async function(index) {
    if (!citationModal || !modalTitle || !modalText) return;
    
    const citation = currentCitations[index];
    if (!citation) return;

    const { source, snippet } = citation;
    modalTitle.textContent = `Source: ${source}`;
    modalText.innerHTML = "Loading full document... <span class='status-dot' style='background: var(--warning);'></span>";
    citationModal.classList.add("active");

    // Extract only the filename from the source path
    const filename = source.split('/').pop();
    
    try {
        const response = await fetch(`${API_BASE}/api/v1/chat/document/${encodeURIComponent(filename)}`);
        if (!response.ok) throw new Error("Failed to fetch document");
        
        const data = await response.json();
        const fullText = data.content;

        // Clean the snippet to get reliable search tokens
        const tokens = snippet.trim()
            .replace(/[^\w\s]/g, ' ')
            .split(/\s+/)
            .filter(t => t.length >= 3);
            
        if (tokens.length === 0) {
            tokens.push(...snippet.trim().split(/\s+/).filter(t => t.length > 0));
        }

        const escapedTokens = tokens.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
        
        let match = null;
        // Optimized attempts: avoid overly broad gap patterns that cause backtracking
        const attempts = [
            { count: 10, gap: '[\\s\\W]+' },
            { count: 6,  gap: '[\\s\\W]+' },
            { count: 4,  gap: '[\\s\\S]{0,100}?' } // Limited gap for safety
        ];

        for (const attempt of attempts) {
            if (tokens.length < attempt.count) continue;
            try {
                const pattern = escapedTokens.slice(0, attempt.count).join(attempt.gap);
                const regex = new RegExp(pattern, 'i');
                const m = fullText.match(regex);
                if (m) {
                    match = m;
                    break;
                }
            } catch (e) { continue; }
        }
        
        if (match) {
            const before = fullText.substring(0, match.index);
            const matchedText = match[0];
            const after = fullText.substring(match.index + matchedText.length);
                
            modalText.innerHTML = escapeHtml(before) + 
                "<mark id='highlighted-snippet'>" + escapeHtml(matchedText) + "</mark>" + 
                escapeHtml(after);
                
            setTimeout(() => {
                const mark = document.getElementById('highlighted-snippet');
                if (mark) mark.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }, 100);
        } else {
            modalText.textContent = fullText;
            const notice = document.createElement("div");
            notice.className = "notice warning";
            notice.textContent = "⚠️ Could not auto-highlight snippet due to text formatting differences.";
            modalText.prepend(notice);
        }
    } catch (error) {
        console.error("Error fetching document:", error);
        modalText.textContent = `Could not load full document locally. Showing the snippet instead:\n\n${snippet}`;
    }
};

// ── Health Check ─────────────────────────────────────────────────────
async function checkHealth() {
    try {
        const res = await fetch(HEALTH_ENDPOINT);
        if (res.ok) {
            apiStatus.textContent = "Online";
            statusDot.classList.add("online");
            statusDot.classList.remove("offline");
        } else {
            throw new Error();
        }
    } catch {
        apiStatus.textContent = "Offline";
        statusDot.classList.add("offline");
        statusDot.classList.remove("online");
    }
}

// Run health check on load and every 30 seconds
checkHealth();
setInterval(checkHealth, 30000);

// ── Input Handling ───────────────────────────────────────────────────

// Auto-resize textarea as user types
queryInput.addEventListener("input", () => {
    // Update character count
    charCount.textContent = queryInput.value.length;

    // Enable/disable send button
    sendBtn.disabled = queryInput.value.trim().length === 0;

    // Auto-resize height
    queryInput.style.height = "auto";
    queryInput.style.height = Math.min(queryInput.scrollHeight, 120) + "px";
});

// Submit on Enter (Shift+Enter for new line)
queryInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        if (!sendBtn.disabled && !isLoading) {
            chatForm.dispatchEvent(new Event("submit"));
        }
    }
});

// ── Form Submission ──────────────────────────────────────────────────
chatForm.addEventListener("submit", async (e) => {
    e.preventDefault();

    const query = queryInput.value.trim();
    if (!query || isLoading) return;

    // Hide welcome message on first send
    if (welcomeMessage) {
        welcomeMessage.style.display = "none";
    }

    // Show user's message
    addMessage("user", query);

    // Clear input
    queryInput.value = "";
    charCount.textContent = "0";
    queryInput.style.height = "auto";
    sendBtn.disabled = true;

    // Show loading indicator
    const loadingEl = addLoadingIndicator();
    isLoading = true;

    try {
        // Build the request payload
        const payload = {
            query: query,
            user_id: "test-user",
        };

        // Include session_id if we have one (for conversation continuity)
        if (sessionId) {
            payload.session_id = sessionId;
        }

        // Send POST request to the backend
        const response = await fetch(CHAT_ENDPOINT, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload),
        });

        if (!response.ok) {
            // Try to get the error detail from the backend's JSON response
            let detail = `Server error: ${response.status}`;
            try {
                const errData = await response.json();
                if (errData.detail) detail = errData.detail;
            } catch { /* ignore JSON parse errors */ }
            throw new Error(detail);
        }

        const data = await response.json();

        // Save the session_id for future requests
        if (data.session_id) {
            sessionId = data.session_id;
            sessionBadge.textContent = `Session: ${sessionId.slice(0, 8)}...`;
        }

        // Remove loading indicator and show the response
        loadingEl.remove();
        addAssistantMessage(data);

    } catch (err) {
        loadingEl.remove();
        addMessage("assistant", `⚠️ Error: ${err.message}. Make sure the backend is running on port 8000.`);
    } finally {
        isLoading = false;
    }
});

// ── New Chat Button ──────────────────────────────────────────────────
newChatBtn.addEventListener("click", () => {
    sessionId = null;
    sessionBadge.textContent = "No active session";
    messagesContainer.innerHTML = "";

    // Re-create welcome message
    messagesContainer.innerHTML = `
        <div class="welcome-message" id="welcomeMessage">
            <div class="welcome-icon">💬</div>
            <h2>How can I help you today?</h2>
            <p>Ask me anything about MDA IT — VPN, passwords, printers, email, and more.</p>
            <div class="suggestion-chips">
                <button class="chip" onclick="useSuggestion('How do I reset my password?')">🔑 Reset password</button>
                <button class="chip" onclick="useSuggestion('How do I connect to the VPN?')">🌐 VPN setup</button>
                <button class="chip" onclick="useSuggestion('My Outlook is not working')">📧 Email issues</button>
                <button class="chip" onclick="useSuggestion('How do I add a printer?')">🖨️ Printer setup</button>
            </div>
        </div>
    `;
});

// ── Suggestion Chips ─────────────────────────────────────────────────
function useSuggestion(text) {
    queryInput.value = text;
    charCount.textContent = text.length;
    sendBtn.disabled = false;
    queryInput.focus();
}

// ── Message Rendering ────────────────────────────────────────────────

function addMessage(role, text) {
    const avatar = role === "user" ? "👤" : "🤖";
    const div = document.createElement("div");
    div.className = `message ${role}`;
    div.innerHTML = `
        <div class="message-avatar">${avatar}</div>
        <div class="message-content">
            <div class="message-bubble">${escapeHtml(text)}</div>
        </div>
    `;
    messagesContainer.appendChild(div);
    scrollToBottom();
    return div;
}

function addAssistantMessage(data) {
    const div = document.createElement("div");
    div.className = "message assistant";

    // Build sources list
    let sourceTags = "";
    if (data.citations && data.citations.length > 0) {
        // Store citations globally so showCitation can access them by index
        currentCitations = data.citations;
        sourceTags = data.citations.map((c, i) => {
            return `<button class="meta-tag source" onclick="showCitation(${i})">📄 ${escapeHtml(c.source)}</button>`;
        }).join("");
    } else {
        // Fallback to legacy sources array
        sourceTags = (data.sources || [])
            .map(s => `<span class="meta-tag source">📄 ${escapeHtml(s)}</span>`)
            .join("");
    }

    // Build the meta section — NO confidence score shown to users
    const metaHtml = sourceTags
        ? `<div class="message-meta">${sourceTags}</div>`
        : "";

    div.innerHTML = `
        <div class="message-avatar">🤖</div>
        <div class="message-content">
            <div class="message-bubble">${formatAnswer(data.answer)}</div>
            ${metaHtml}
        </div>
    `;

    messagesContainer.appendChild(div);

    // If the backend says it needs user info for escalation,
    // show the escalation form right below the message
    if (data.needs_user_info) {
        const formDiv = createEscalationForm(data);
        div.querySelector(".message-content").appendChild(formDiv);
    }

    scrollToBottom();
}

/**
 * Creates an inline escalation form to collect user name and email.
 * This appears when the backend returns needs_user_info=true.
 */
function createEscalationForm(data) {
    const formDiv = document.createElement("div");
    formDiv.className = "escalation-form";
    formDiv.innerHTML = `
        <h4>📋 Create Support Ticket</h4>
        <div class="form-group">
            <label for="escalateName">Your Name</label>
            <input type="text" id="escalateName" placeholder="e.g. John Doe" required>
        </div>
        <div class="form-group">
            <label for="escalateEmail">Your Email</label>
            <input type="email" id="escalateEmail" placeholder="e.g. john.doe@ms.gov" required>
        </div>
        <button class="submit-btn" id="escalateSubmitBtn">Submit Ticket</button>
    `;

    // Handle form submission
    const submitBtn = formDiv.querySelector("#escalateSubmitBtn");
    submitBtn.addEventListener("click", async () => {
        const name = formDiv.querySelector("#escalateName").value.trim();
        const email = formDiv.querySelector("#escalateEmail").value.trim();

        // Basic validation
        if (!name) {
            formDiv.querySelector("#escalateName").focus();
            return;
        }
        if (!email || !email.includes("@")) {
            formDiv.querySelector("#escalateEmail").focus();
            return;
        }

        // Disable form while submitting
        submitBtn.disabled = true;
        submitBtn.textContent = "Creating ticket...";

        try {
            const response = await fetch(ESCALATE_ENDPOINT, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    query: data.answer,  // The original context
                    session_id: sessionId,
                    user_id: "test-user", // Match the user_id from the query payload
                    user_name: name,
                    user_email: email,
                }),
            });

            if (!response.ok) {
                throw new Error(`Server error: ${response.status}`);
            }

            const result = await response.json();

            // Replace the form with a success confirmation
            formDiv.outerHTML = `
                <div class="ticket-confirmation">
                    <p>✅ Your support ticket <span class="ticket-id">${escapeHtml(result.ticket_id)}</span> has been created.</p>
                    <p>A member of the IT team will reach out to you at <strong>${escapeHtml(result.user_email)}</strong>. Typical response time is within 4 business hours.</p>
                </div>
            `;

        } catch (err) {
            submitBtn.disabled = false;
            submitBtn.textContent = "Submit Ticket";
            // Show error below the button
            let errorEl = formDiv.querySelector(".form-error");
            if (!errorEl) {
                errorEl = document.createElement("p");
                errorEl.className = "form-error";
                errorEl.style.color = "var(--danger)";
                errorEl.style.fontSize = "12px";
                errorEl.style.marginTop = "8px";
                formDiv.appendChild(errorEl);
            }
            errorEl.textContent = `Failed to create ticket: ${err.message}`;
        }

        scrollToBottom();
    });

    return formDiv;
}

function addLoadingIndicator() {
    const div = document.createElement("div");
    div.className = "message assistant";
    div.innerHTML = `
        <div class="message-avatar">🤖</div>
        <div class="message-content">
            <div class="message-bubble">
                <div class="loading-dots">
                    <span></span><span></span><span></span>
                </div>
            </div>
        </div>
    `;
    messagesContainer.appendChild(div);
    scrollToBottom();
    return div;
}

// ── Utilities ────────────────────────────────────────────────────────

function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text;
    return div.innerHTML;
}

function formatAnswer(text) {
    // Render Markdown if available
    if (typeof marked !== 'undefined' && typeof DOMPurify !== 'undefined') {
        // Configure marked to use GitHub Flavored Markdown
        marked.setOptions({
            gfm: true,
            breaks: true
        });
        const rawHtml = marked.parse(text);
        // Sanitize the HTML and wrap in our markdown-body class
        return `<div class="markdown-body">${DOMPurify.sanitize(rawHtml)}</div>`;
    }
    
    // Fallback: Convert \n to <br> for line breaks
    return escapeHtml(text).replace(/\n/g, "<br>");
}

function scrollToBottom() {
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}
