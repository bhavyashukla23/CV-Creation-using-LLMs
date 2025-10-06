# app.py
import os
import json
import requests
import streamlit as st
from typing import Optional
from streamlit.errors import StreamlitSecretNotFoundError
from docx import Document
from io import BytesIO
import datetime
import time

st.set_page_config(page_title="AI CV Generator (Azure OpenAI)", layout="centered")
st.title("AI-Powered CV Generator — Azure OpenAI")

# ---------- CONFIG ----------
# default max tokens and temperature; tune if needed
MAX_TOKENS = 700
TEMPERATURE = 0.2
# ----------------------------------------

# ---------- Helpers to get secrets ----------
def get_secret(key: str) -> Optional[str]:
    """Try to read key from st.secrets then environment variables."""
    try:
        if key in st.secrets:
            return st.secrets[key]
    except StreamlitSecretNotFoundError:
        pass
    except Exception:
        pass
    return os.getenv(key)

def require_secret(key: str) -> str:
    v = get_secret(key)
    if not v:
        st.error(f"Missing required secret/environment variable: {key}")
        st.info("Set it in .streamlit/secrets.toml or as an environment variable and restart the app.")
        st.stop()
    return v

# ---------- Azure configuration ----------
# Expecting full chat/completions URL including api-version query param:
# e.g. https://<your-resource>.openai.azure.com/openai/deployments/<deployment-id>/chat/completions?api-version=2025-01-01-preview
AZURE_API_URL = get_secret("AZURE_API_URL")
AZURE_API_KEY = get_secret("AZURE_API_KEY")

# If not provided, allow developer to paste interactively (dev convenience)
if not AZURE_API_URL or not AZURE_API_KEY:
    st.warning("Azure configuration not found in secrets/env.")
    st.info("Provide your Azure API URL and API key below (development only).")
    AZURE_API_URL = st.text_input("Azure API URL (full chat/completions URL)", value=AZURE_API_URL or "")
    AZURE_API_KEY = st.text_input("Azure API Key", value=AZURE_API_KEY or "", type="password")

if not AZURE_API_URL or not AZURE_API_KEY:
    st.error("Azure credentials are required to run this app. Provide AZURE_API_URL and AZURE_API_KEY and reload.")
    st.stop()

st.success("Azure credentials loaded (not shown).")
# st.caption(AZURE_API_URL)

# ---------- Azure call with retry ----------
def call_azure_chat(api_url: str, api_key: str, messages: list, max_tokens: int = MAX_TOKENS, temperature: float = TEMPERATURE, retries: int = 2, backoff: float = 1.0) -> Optional[str]:
    headers_api_key = {"Content-Type": "application/json", "api-key": api_key}
    headers_bearer = {"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"}
    payload = {
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }

    last_err = None
    for attempt in range(retries + 1):
        try:
            # Try api-key header first (common for Azure); if it fails, try Bearer header.
            resp = requests.post(api_url, headers=headers_api_key, json=payload, timeout=60)
            if resp.status_code == 401 or resp.status_code == 403:
                # try Bearer fallback
                resp = requests.post(api_url, headers=headers_bearer, json=payload, timeout=60)

            if resp.status_code == 200:
                data = resp.json()
                # Extract message content safely
                if "choices" in data and len(data["choices"]) > 0:
                    choice = data["choices"][0]
                    # Typical path: choice["message"]["content"]
                    if isinstance(choice, dict):
                        if "message" in choice and isinstance(choice["message"], dict):
                            content = choice["message"].get("content")
                            if content:
                                return content.strip()
                        # fallback checks
                        if "text" in choice:
                            return choice["text"].strip()
                # if shape unexpected, return JSON string for debugging
                return json.dumps(data, indent=2)
            else:
                # decode possible json error
                try:
                    err = resp.json()
                    last_err = f"HTTP {resp.status_code}: {err}"
                except Exception:
                    last_err = f"HTTP {resp.status_code}: {resp.text}"
                # If rate limit or server error, maybe retry
                if resp.status_code in (429, 500, 502, 503, 504):
                    st.warning(f"Transient error ({resp.status_code}), retrying... attempt {attempt+1}/{retries}")
                    time.sleep(backoff * (attempt + 1))
                    continue
                # Permanent error — break
                break
        except requests.RequestException as e:
            last_err = str(e)
            st.warning(f"Request failed: {e}. Retrying... attempt {attempt+1}/{retries}")
            time.sleep(backoff * (attempt + 1))
            continue

    # After retries, show the last error
    if last_err:
        st.error(f"Azure request error: {last_err}")
    else:
        st.error("Azure request failed for unknown reasons.")
    return None

# ---------- Prompt builder ----------
def build_prompt(name: str, email: str, phone: str, skills: str, experience: str, education: str) -> str:
    p = f"""
You are an expert CV/resume writer. Create a professional, concise, and ATS-friendly CV in plain text.
Use clear section headings: Profile (1-2 lines), Skills (bullet list), Experience (reverse-chronological, bullets for achievements), Education.
Quantify achievements where possible. Keep the CV suitable for copy-paste into Word or Google Docs.

Candidate details:
Name: {name}
Email: {email}
Phone: {phone}
Skills (comma-separated): {skills}
Work Experience: {experience}
Education: {education}

Produce a polished CV with those details. Omit empty sections gracefully.
"""
    return p.strip()

# ---------- Helper to export DOCX ----------
def docx_from_text(name: str, text: str) -> bytes:
    doc = Document()
    doc.add_heading(f"{name} — Curriculum Vitae", level=1)
    for line in text.splitlines():
        if line.strip().startswith("-") or line.strip().startswith("•"):
            # bullet
            doc.add_paragraph(line.strip().lstrip("-• ").strip(), style="List Bullet")
        elif line.strip() == "":
            doc.add_paragraph("")
        else:
            # normal paragraph
            doc.add_paragraph(line)
    bio = BytesIO()
    doc.save(bio)
    bio.seek(0)
    return bio.read()

# ---------- Streamlit UI ----------
st.subheader("Candidate Details")
with st.form("cv_form"):
    name = st.text_input("Full Name", value="")
    email = st.text_input("Email", value="")
    phone = st.text_input("Phone", value="")
    skills = st.text_area("Skills (comma-separated)", value="", help="e.g. Python, Machine Learning, SQL")
    experience = st.text_area(
        "Work Experience (company — role — years — responsibilities & achievements)", 
        value="", 
        help="Example: TechCorp — Software Engineer (2021-2024): Built X; improved Y by 30%..."
    )
    education = st.text_area("Education (degree, institution, year)", value="", help="Example: B.Tech Computer Science, NIT, 2021")
    submitted = st.form_submit_button("Generate CV")

if submitted:
    if not name.strip():
        st.warning("Please enter the candidate's name.")
    else:
        with st.spinner("Generating CV from Azure..."):
            prompt_text = build_prompt(name, email, phone, skills, experience, education)
            messages = [
                {"role": "system", "content": "You are an expert CV writer."},
                {"role": "user", "content": prompt_text}
            ]
            generated = call_azure_chat(AZURE_API_URL, AZURE_API_KEY, messages, max_tokens=MAX_TOKENS, temperature=TEMPERATURE)

        if generated:
            st.subheader("Generated CV")
            st.code(generated, language="text")

            # Download as .txt
            st.download_button(
                label="Download CV as .txt",
                data=generated,
                file_name=f"{name.replace(' ','_')}_CV.txt",
                mime="text/plain"
            )

            # Download as .docx
            try:
                docx_bytes = docx_from_text(name, generated)
                st.download_button(
                    label="Download CV as .docx",
                    data=docx_bytes,
                    file_name=f"{name.replace(' ','_')}_CV.docx",
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                )
            except Exception as e:
                st.warning(f"Could not generate .docx: {e}")

            # Show metadata section
            st.markdown("---")
            st.markdown("**Metadata**")
            st.write({
                "model_backend": "Azure OpenAI (deployment)",
                "api_url_preview": AZURE_API_URL[:120] + ("..." if len(AZURE_API_URL) > 120 else ""),
                "generated_at": datetime.datetime.utcnow().isoformat() + "Z"
            })
        else:
            st.error("Generation failed. See messages above for details.")