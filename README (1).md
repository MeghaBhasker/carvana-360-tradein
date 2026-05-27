# Carvana 360° Trade-In Assessment — Demo Setup

This is a working demo of a 360° vehicle assessment agent for Carvana trade-ins.

## What it does

1. Accepts a walk-around video of a car (or individual photos as fallback)
2. Extracts diverse frames from the video automatically
3. Runs three AI agents:
   - **Coverage Agent** checks the frames cover the car adequately
   - **Assessment Agent** identifies damage, wear, modifications
   - **Pricing Agent** produces a defensible offer with confidence band
4. Generates a "no-surprise contract" that locks the offer to the submitted evidence
5. Produces a Buyer's Brief for Carvana's inspection team

## Setup

### 1. Files you should have

- `carvana_360_app.py` (the Streamlit app)
- `requirements.txt`
- `Carvana_360_PRD.md` (product proposal)

### 2. Install dependencies

```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Set your Anthropic API key

Option A — environment variable:
```bash
export ANTHROPIC_API_KEY="sk-ant-..."
```

Option B — Streamlit secrets file:
```bash
mkdir -p .streamlit
echo 'ANTHROPIC_API_KEY = "sk-ant-..."' > .streamlit/secrets.toml
```

### 4. Run

```bash
streamlit run carvana_360_app.py
```

Then open the URL Streamlit prints (usually http://localhost:8501).

## Recording your test video

For best results:
- 30 to 60 seconds long
- Walk around the car clockwise, starting at the front
- Hold the phone steady at chest height
- Make sure each side has at least 3-5 seconds of clear view
- Optional: open the door and capture the interior (dashboard, seats)

MP4 format works best.

## Deployment to Streamlit Cloud

To share a live demo URL:

1. Push the code to a GitHub repository
2. Go to https://share.streamlit.io
3. Connect your repo
4. Set ANTHROPIC_API_KEY in the app secrets
5. Deploy

## Architecture

```
User uploads video (or photos)
            v
    Frame extraction (OpenCV)
    - Sample at ~1fps
    - Filter blurry frames
    - Pick 12 diverse frames
            v
    Coverage Agent (Claude vision)
            v
    Assessment Agent (Claude vision)
            v
    Pricing Agent (Claude reasoning)
            v
    No-Surprise Contract + Buyer's Brief
```

## What's mocked vs. real

**Real:**
- All three AI agents using Claude API
- Video frame extraction with quality filtering
- Structured JSON outputs flowing between agents
- The full user flow end-to-end

**Mocked for demo:**
- Market pricing data (Pricing Agent uses Claude's general knowledge; production would use KBB or Manheim API)
- The inspector hand-off (we show the Buyer's Brief but it doesn't go anywhere)
- No actual contract signing or order placement

## Files

- `carvana_360_app.py` — the Streamlit app
- `Carvana_360_PRD.md` — full product proposal
- `requirements.txt` — Python dependencies
- `README.md` — this file
