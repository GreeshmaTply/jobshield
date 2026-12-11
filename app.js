const jobForm = document.getElementById("jobForm");
const analyzeBtn = document.getElementById("analyzeBtn");
const resultSection = document.getElementById("resultSection");
const trustScoreEl = document.getElementById("trustScore");
const riskBadgeEl = document.getElementById("riskBadge");
const scoreFillEl = document.getElementById("scoreFill");
const flagsListEl = document.getElementById("flagsList");

const API_URL = "/api/analyze";

jobForm.addEventListener("submit", async (e) => {
    e.preventDefault();

    const url = document.getElementById("jobUrl").value.trim();
    const contact = document.getElementById("recruiterEmail").value.trim();
    const description = document.getElementById("jobDesc").value.trim();

    if (!description) {
        alert("Please paste a job description or message to analyze.");
        return;
    }

    // Show loading state
    analyzeBtn.disabled = true;
    analyzeBtn.textContent = "Analyzing with AI & Domain Check...";

    try {
        const response = await fetch(API_URL, {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({ url, contact, description }),
        });

        if (!response.ok) {
            throw new Error(`Server error: ${response.status}`);
        }

        const data = await response.json();
        renderResults(data.trust_score, data.verdict, data.flags);
    } catch (error) {
        alert(
            error.message.startsWith("Server error:")
                ? `Analysis failed (${error.message}). Please try again.`
                : "Could not connect to the backend server. Make sure uvicorn is running on port 8000."
        );
        console.error(error);
    } finally {
        analyzeBtn.disabled = false;
        analyzeBtn.textContent = "Analyze Job Posting";
    }
});

function renderResults(score, verdict, flags) {
    const safeScore = Math.max(0, Math.min(100, Number(score) || 0));
    resultSection.classList.remove("hidden");
    trustScoreEl.textContent = `${safeScore} / 100`;
    scoreFillEl.style.width = `${safeScore}%`;

    riskBadgeEl.className = "badge";
    riskBadgeEl.textContent = verdict || "Suspicious";

    if (safeScore >= 75) {
        riskBadgeEl.classList.add("badge-safe");
        scoreFillEl.style.backgroundColor = "var(--safe)";
    } else if (safeScore >= 45) {
        riskBadgeEl.classList.add("badge-warn");
        scoreFillEl.style.backgroundColor = "var(--warn)";
    } else {
        riskBadgeEl.classList.add("badge-danger");
        scoreFillEl.style.backgroundColor = "var(--danger)";
    }

    flagsListEl.textContent = "";
    const validTypes = new Set(["safe", "warn", "danger"]);
    const safeFlags = Array.isArray(flags) ? flags : [];
    for (const f of safeFlags) {
        const li = document.createElement("li");
        const flagType = validTypes.has(f?.type) ? f.type : "warn";
        li.className = `flag-${flagType}`;
        li.textContent = String(f?.text ?? "");
        flagsListEl.appendChild(li);
    }
}