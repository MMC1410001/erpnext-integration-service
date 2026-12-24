from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import os, requests
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv
import google.generativeai as genai
import json
import re

load_dotenv()

API_KEY = os.getenv("API_KEY")
API_SECRET = os.getenv("API_SECRET")
ERP_URL = os.getenv("ERP_URL")  # e.g., "https://api.example.com"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel("gemini-1.5-pro")

if not all([API_KEY, API_SECRET, ERP_URL, GEMINI_API_KEY]):
    raise RuntimeError("Missing API_KEY, API_SECRET, GEMINI_API_KEY or ERP_URL in env")

auth = (API_KEY, API_SECRET)
app = FastAPI(title="ERP Lead & Note Creator")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*", "https://api.example.com/"],  # <-- Allow all origins
    allow_credentials=True,
    allow_methods=["*"],   # <-- Allow all HTTP methods
    allow_headers=["*"],   # <-- Allow all headers
)

# class LeadCreateRequest(BaseModel):
#     first_name: str = Field("Manan", example="Manan")
#     status: str = Field("Open", example="Open")
#     note: str = Field(..., example="Call ended. Summary…")
#     last_name: str | None = Field(None, example="Shah")

# class LeadResponse(BaseModel):
#     lead_name: str
#     note_name: str

class NoteOnlyRequest(BaseModel):
    note: str = Field(..., example="Hi, I’m Manan. I’m exploring options. Will get back soon.")

class LeadResponse(BaseModel):
    lead_name: str
    note_name: str

def extract_json_block(text: str) -> str:
    match = re.search(r"```json\s*(\{[\s\S]*?\})\s*```", text)
    if not match:
        raise ValueError("No JSON block found.")
    return match.group(1)

@app.post("/create-lead/", response_model=LeadResponse)
def create_lead(req: NoteOnlyRequest):
    prompt = f"""
You are an AI assistant. Extract structured data from the note below.

Note:
\"\"\"{req.note}\"\"\"

Return a JSON object with these fields:
- "first_name": First name of the person, or "Unknown" if not present
- "last_name": Last name, or "" if not clearly mentioned
- "status": "Interested" if the person seems interested, otherwise "Open"
- 'mobile_no": Mobile number if mentioned, else empty string
- "summary": Short, clear summary of the note, keep it max 50 words


Respond only with a JSON object. No explanation.
"""

    try:
        response = model.generate_content(prompt)
        output_text = response.candidates[0].content.parts[0].text.strip()
        print(f"LLM Output: {output_text}")
        # Ensure it's valid JSON

        json_text= extract_json_block(output_text)
        parsed = json.loads(json_text)

        first_name = parsed.get("first_name", "Unknown")
        last_name = parsed.get("last_name", "")
        status = parsed.get("status", "Open")
        mobile_no = parsed.get("mobile_no", "")
        summary = parsed.get("summary", req.note)

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM parsing failed: {str(e)}")

    # Create Lead
    lead_payload = {
        "first_name": first_name,
        "status": status,
        "last_name": last_name,
        "mobile_no": mobile_no,
    }

    resp1 = requests.post(f"{ERP_URL}/api/resource/Lead", auth=auth, json=lead_payload)
    if not resp1.ok:
        raise HTTPException(status_code=502, detail=f"Lead creation failed: {resp1.text}")
    lead_name = resp1.json()["data"]["name"]

    # Create CRM Note with summary
    note_payload = {
        "doctype": "CRM Note",
        "parent": lead_name,
        "parenttype": "Lead",
        "parentfield": "notes",
        "note": summary
    }

    resp2 = requests.post(f"{ERP_URL}/api/resource/CRM Note", auth=auth, json=note_payload)
    if not resp2.ok:
        raise HTTPException(status_code=502, detail=f"CRM Note creation failed: {resp2.text}")
    note_name = resp2.json()["data"]["name"]
    lead_name = str(lead_name)
    note_name = str(note_name)

    return LeadResponse(lead_name=lead_name, note_name=note_name)
# @app.post("/create-lead/", response_model=LeadResponse)
# def create_lead(req: LeadCreateRequest):

    # lead_payload = {"first_name": req.first_name, "status": req.status}
    # if req.last_name:
    #     lead_payload["last_name"] = req.last_name

    # resp1 = requests.post(f"{ERP_URL}/api/resource/Lead", auth=auth, json=lead_payload)
    # if not resp1.ok:
    #     raise HTTPException(status_code=502, detail=f"Lead creation failed: {resp1.text}")
    # lead_name = resp1.json()["data"]["name"]


    # note_payload = {
    #     "doctype": "CRM Note",
    #     "parent": lead_name,
    #     "parenttype": "Lead",
    #     "parentfield": "notes",
    #     "note": req.note
    # }
    # resp2 = requests.post(f"{ERP_URL}/api/resource/CRM Note", auth=auth, json=note_payload)
    # if not resp2.ok:
    #     raise HTTPException(status_code=502, detail=f"CRM Note creation failed: {resp2.text}")
    # note_raw = resp2.json()["data"]["name"]

    # # ✅ Ensure output matches Pydantic model
    # return LeadResponse(lead_name=str(lead_name), note_name=str(note_raw))

