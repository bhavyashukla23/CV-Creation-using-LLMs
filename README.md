# AI CV Generator — Azure OpenAI + Streamlit

## Setup
1. Clone this project.
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
3. Create .streamlit/secrets.toml with:
    ```bash
    AZURE_API_URL = "https://<your-resource>.cognitiveservices.azure.com/openai/deployments/gpt-4o-mini/chat/completions?api-version=2025-01-01-preview"
    AZURE_API_KEY = "your_api_key_here"
4. Run:
    ```bash
    streamlit run app.py


