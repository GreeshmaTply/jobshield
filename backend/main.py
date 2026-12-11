import os
import json
from datetime import datetime, timezone
from urllib.parse import urlparse
import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv
from google import genai
from google.genai import types

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.dirname(BACKEND_DIR)

# Load backend/.env first, then fallback to project root .env
load_dotenv(os.path.join(BACKEND_DIR, ".env"), override=True)
load_dotenv(os.path.join(BASE_DIR, ".env"))

app = FastAPI(title="JobShield API")

# Allow frontend to talk to backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize Gemini client (Vertex AI express mode for AQ. API key)
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError("GEMINI_API_KEY is not set in backend/.env or .env")
client = genai.Client(vertexai=True, api_key=api_key)


class JobRequest(BaseModel):
    url: str = ""
    contact: str = ""
    description: str


async def check_domain_age(url: str) -> dict:
    """Checks domain registration date using the free RDAP protocol."""
    cleaned_url = url.strip()
    if not cleaned_url:
        return {"checked": False, "age_days": None, "note": "No company URL provided."}

    try:
        if not cleaned_url.lower().startswith(("http://", "https://")):
            cleaned_url = f"https://{cleaned_url}"
        parsed = urlparse(cleaned_url)
        domain = (parsed.hostname or "").removeprefix("www.")
        if not domain:
            return {"checked": False, "age_days": None, "note": "Invalid URL format."}

        async with httpx.AsyncClient(timeout=6.0) as http:
            resp = await http.get(f"https://rdap.org/domain/{domain}")
            if resp.status_code != 200:
                return {"checked": False, "age_days": None, "note": f"Could not verify domain age for {domain}."}

            data = resp.json()
            for event in data.get("events", []):
                if event.get("eventAction") == "registration":
                    reg_date_str = event.get("eventDate")
                    if not reg_date_str:
                        continue
                    reg_date = datetime.fromisoformat(reg_date_str.replace("Z", "+00:00"))
                    if reg_date.tzinfo is None:
                        reg_date = reg_date.replace(tzinfo=timezone.utc)
                    age_days = (datetime.now(timezone.utc) - reg_date).days
                    return {
                        "checked": True,
                        "domain": domain,
                        "age_days": age_days,
                        "note": f"Domain '{domain}' was registered {age_days} days ago."
                    }
    except Exception:
        pass

    return {"checked": False, "age_days": None, "note": "Domain age lookup timed out or unavailable."}


@app.post("/api/analyze")
async def analyze_job(job: JobRequest):
    domain_info = await check_domain_age(job.url)

    prompt = f"""
    You are a cybersecurity and recruitment fraud analyst protecting job seekers in India.
    Analyze the following job posting details and return a JSON response.

    Job URL: {job.url or "Not provided"}
    Domain Age Check: {domain_info['note']}
    Recruiter Contact: {job.contact or "Not provided"}
    Job Description:
    {job.description}

    Evaluate for scam indicators:
    - Registration/security/laptop/training fees
    - Personal email domains (@gmail.com, etc.) instead of corporate domains
    - Newly registered domains (under 90 days is high risk)
    - WhatsApp/Telegram-only interview processes
    - Unrealistic pay for minimal work ("earn 5000 daily", "typing job")
    - Impersonation of well-known MNCs

    Respond strictly in JSON matching this schema:
    {{
      "trust_score": <integer from 0 to 100, where 0 is definite scam and 100 is completely safe>,
      "verdict": "<Low Risk | Suspicious | High Scam Risk>",
      "flags": [
        {{"type": "<danger | warn | safe>", "text": "<clear 1-sentence explanation>"}}
      ]
    }}
    """

    try:
        response = await client.aio.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
            ),
        )
        raw_result = json.loads(response.text or "{}")
        score = max(0, min(100, int(raw_result.get("trust_score", 50))))
        verdict = raw_result.get("verdict")
        if verdict not in {"Low Risk", "Suspicious", "High Scam Risk"}:
            verdict = "Low Risk" if score >= 75 else ("Suspicious" if score >= 45 else "High Scam Risk")

        valid_types = {"danger", "warn", "safe"}
        raw_flags = raw_result.get("flags", [])
        flags = [
            {
                "type": f.get("type") if f.get("type") in valid_types else "warn",
                "text": str(f.get("text", "")),
            }
            for f in raw_flags
            if isinstance(f, dict) and f.get("text")
        ]

        return {"trust_score": score, "verdict": verdict, "flags": flags}
    except Exception as e:
        fallback_flags = [{"type": "warn", "text": f"AI analysis encountered an error: {str(e)}"}]
        if job.url.strip():
            fallback_flags.append({"type": "warn", "text": domain_info["note"]})
        return {
            "trust_score": 50,
            "verdict": "Suspicious",
            "flags": fallback_flags,
        }


@app.get("/")
async def serve_index():
    return FileResponse(os.path.join(BASE_DIR, "index.html"))


@app.get("/style.css")
async def serve_css():
    return FileResponse(os.path.join(BASE_DIR, "style.css"))


@app.get("/app.js")
async def serve_js():
    return FileResponse(os.path.join(BASE_DIR, "app.js"))
