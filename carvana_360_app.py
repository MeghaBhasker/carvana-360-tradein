"""
Carvana 360° Vehicle Assessment Agent
Demo app - V0

Three-agent system:
1. Coverage Agent - validates photo/frame completeness
2. Assessment Agent - extracts damage/wear findings
3. Pricing Agent - synthesizes findings into defensible offer

Primary input: walk-around video. Fallback: individual photo uploads.

Run: streamlit run carvana_360_app.py
"""

import streamlit as st
import os
import base64
import json
import tempfile
from anthropic import Anthropic
from PIL import Image
import io
import numpy as np

# OpenCV for video frame extraction
try:
    import cv2
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

# ---------- Config ----------

st.set_page_config(
    page_title="Carvana 360° Trade-In",
    page_icon="🚗",
    layout="wide",
)

# Required angles for valid submission
REQUIRED_EXTERIOR_ANGLES = [
    "front",
    "front_driver",
    "driver_side",
    "rear_driver",
    "rear",
    "rear_passenger",
    "passenger_side",
    "front_passenger",
]
REQUIRED_INTERIOR_SHOTS = [
    "driver_seat",
    "dashboard_odometer",
    "passenger_area",
    "cargo_area",
]

# Findings taxonomy
FINDING_SEVERITY = {
    "cosmetic_minor": (0, 0.02),       # 0-2% deduction
    "cosmetic_major": (0.03, 0.08),     # 3-8% deduction
    "structural_concern": None,          # Triggers manual review
    "modification": (-0.05, 0.10),       # Can add or subtract
    "missing_damaged": (0.01, 0.04),    # 1-4% deduction
}


# ---------- Anthropic client ----------

@st.cache_resource
def get_client():
    api_key = os.environ.get("ANTHROPIC_API_KEY") or st.secrets.get("ANTHROPIC_API_KEY")
    if not api_key:
        st.error("ANTHROPIC_API_KEY not set. Add to .streamlit/secrets.toml or environment.")
        st.stop()
    return Anthropic(api_key=api_key)


def encode_image(image_bytes):
    """Convert image bytes to base64 string for Claude API."""
    return base64.standard_b64encode(image_bytes).decode("utf-8")


def image_message_block(image_bytes, media_type="image/jpeg"):
    """Build a Claude message content block for an image."""
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": media_type,
            "data": encode_image(image_bytes),
        },
    }


# ---------- Video processing ----------

def extract_frames_from_video(video_bytes, target_count=12):
    """
    Extract diverse frames from a walk-around video.

    Strategy:
    1. Sample frames at ~1fps from the video
    2. Filter out motion-blurred frames (Laplacian variance)
    3. Pick the most diverse frames spaced through the timeline

    Args:
        video_bytes: raw video file bytes
        target_count: how many frames to return

    Returns:
        dict of {frame_label: image_bytes} ordered by timestamp
    """
    if not HAS_CV2:
        st.error("OpenCV is not installed. Run: pip install opencv-python-headless")
        return {}

    # Write video to a temp file (cv2 needs a path)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".mp4") as f:
        f.write(video_bytes)
        temp_path = f.name

    try:
        cap = cv2.VideoCapture(temp_path)
        if not cap.isOpened():
            st.error("Could not open video file. Try a different format (MP4 works best).")
            return {}

        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = total_frames / fps if fps else 0

        # Sample at ~1fps
        sample_interval = max(1, int(fps))
        candidate_frames = []

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            if frame_idx % sample_interval == 0:
                # Calculate Laplacian variance as a focus measure
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                focus_score = cv2.Laplacian(gray, cv2.CV_64F).var()
                timestamp = frame_idx / fps
                candidate_frames.append({
                    "frame": frame,
                    "timestamp": timestamp,
                    "focus_score": focus_score,
                })
            frame_idx += 1

        cap.release()

        if not candidate_frames:
            st.error("No frames could be extracted from the video.")
            return {}

        # Filter out the bottom 25% by focus score (blurry frames)
        focus_scores = [c["focus_score"] for c in candidate_frames]
        if len(focus_scores) > 4:
            blur_threshold = np.percentile(focus_scores, 25)
            candidate_frames = [c for c in candidate_frames if c["focus_score"] >= blur_threshold]

        # Spread the picks evenly across the remaining timeline
        if len(candidate_frames) <= target_count:
            selected = candidate_frames
        else:
            indices = np.linspace(0, len(candidate_frames) - 1, target_count, dtype=int)
            selected = [candidate_frames[i] for i in indices]

        # Convert frames to JPEG bytes and label by timestamp
        result = {}
        for i, item in enumerate(selected):
            success, jpeg_buffer = cv2.imencode(".jpg", item["frame"], [cv2.IMWRITE_JPEG_QUALITY, 85])
            if success:
                ts = item["timestamp"]
                label = f"frame_{i+1:02d}_at_{ts:.1f}s"
                result[label] = jpeg_buffer.tobytes()

        return result

    finally:
        try:
            os.unlink(temp_path)
        except Exception:
            pass


def render_video_upload():
    """Hero path: video upload with extracted frames preview."""
    st.subheader("2. Walk around your car and upload the video")
    st.caption(
        "Record a 30 to 60 second video walking around your car. Hold the phone steady and make sure all sides are visible. "
        "The system will extract the most useful frames automatically."
    )

    uploaded_video = st.file_uploader(
        "Upload video (MP4 works best, 30-60 seconds recommended)",
        type=["mp4", "mov", "avi", "m4v"],
        key="video_upload",
    )

    if uploaded_video is None:
        return {}

    video_bytes = uploaded_video.getvalue()
    st.video(video_bytes)

    with st.spinner("Extracting frames from your video..."):
        frames = extract_frames_from_video(video_bytes, target_count=12)

    if not frames:
        return {}

    st.success(f"✓ Extracted {len(frames)} frames from your video")

    with st.expander("See the frames the system selected"):
        cols = st.columns(4)
        for i, (label, frame_bytes) in enumerate(frames.items()):
            with cols[i % 4]:
                st.image(frame_bytes, caption=label.replace("_", " "), use_container_width=True)

    return frames


# ---------- Agents ----------

def coverage_agent(photos, is_video_derived=False):
    """
    Coverage Agent: validates photo/frame completeness and quality.

    Args:
        photos: dict of {label: image_bytes}
        is_video_derived: True if input came from video frame extraction

    Returns:
        dict with coverage status, missing angles, quality issues, retake list
    """
    client = get_client()

    # Build content with all photos and their stated angles
    content = []
    for angle, img_bytes in photos.items():
        if is_video_derived:
            content.append({"type": "text", "text": f"Video frame: {angle}"})
        else:
            content.append({"type": "text", "text": f"Photo labeled: {angle}"})
        content.append(image_message_block(img_bytes))

    if is_video_derived:
        coverage_prompt = f"""You are the Coverage Agent for a Carvana trade-in flow.

The customer uploaded a walk-around video of their car. The system extracted {len(photos)} frames sampled across the timeline.

Your job: check that the frames together cover the car well enough to assess it.

Look for:
1. All exterior sides visible across the frames (front, both sides, rear)
2. At least one clear shot of each side
3. Whether interior is shown at all (interior may be missing if customer only filmed exterior - that's OK for now, flag it)
4. Frame quality: are most frames in focus and well-lit?
5. Coverage gaps: is any side of the car missing entirely?

Return JSON with this exact structure:
{{
  "coverage_status": "complete" or "incomplete",
  "missing_angles": [list of sides/areas not visible across all frames],
  "quality_issues": [
    {{"frame": "frame_label", "issue": "description"}}
  ],
  "retake_required": [list of suggestions if customer should re-record],
  "interior_captured": true or false,
  "summary": "one sentence assessment of the video coverage"
}}

Output only the JSON, no other text."""
    else:
        coverage_prompt = f"""You are the Coverage Agent for a Carvana trade-in flow.

Your job: validate that the customer has uploaded sufficient, usable photos to make a trade-in offer.

Required exterior angles: {', '.join(REQUIRED_EXTERIOR_ANGLES)}
Required interior shots: {', '.join(REQUIRED_INTERIOR_SHOTS)}

For each photo:
1. Confirm the angle matches the label (e.g., a 'front' photo actually shows the front)
2. Check lighting (not too dark, not blown out)
3. Check distance (whole panel visible, not zoomed in or far away)
4. Check focus (not motion-blurred)

Return JSON with this exact structure:
{{
  "coverage_status": "complete" or "incomplete",
  "missing_angles": [list of required angles not present],
  "quality_issues": [
    {{"angle": "angle_name", "issue": "description of problem"}}
  ],
  "retake_required": [list of angles to retake],
  "summary": "one sentence assessment"
}}

Output only the JSON, no other text."""

    content.append({"type": "text", "text": coverage_prompt})

    response = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=1500,
        messages=[{"role": "user", "content": content}],
    )

    text = response.content[0].text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
        return json.loads(text)


def assessment_agent(photos, car_details):
    """
    Assessment Agent: extracts structured findings from each photo.

    Args:
        photos: dict of {angle_name: image_bytes}
        car_details: dict with year, make, model, mileage, trim

    Returns:
        dict with per-panel findings, anomalies list, summary
    """
    client = get_client()

    content = []
    for angle, img_bytes in photos.items():
        content.append({"type": "text", "text": f"Photo: {angle}"})
        content.append(image_message_block(img_bytes))

    content.append({
        "type": "text",
        "text": f"""You are the Assessment Agent for a Carvana trade-in flow.

Car details:
- {car_details.get('year', 'unknown')} {car_details.get('make', '')} {car_details.get('model', '')} {car_details.get('trim', '')}
- {car_details.get('mileage', 'unknown')} miles

Your job: extract structured findings from each photo.

For each finding, categorize by:
- type: cosmetic_minor, cosmetic_major, structural_concern, modification, missing_damaged
- location: which panel/area (e.g., driver_side_rear_door)
- severity: 1-5 (1 = barely visible, 5 = obvious major issue)
- description: 1 sentence

Be honest but not pedantic. Normal wear for the car's age and mileage is not a finding.

Return JSON with this exact structure:
{{
  "findings": [
    {{
      "type": "cosmetic_minor",
      "location": "rear_bumper",
      "severity": 2,
      "description": "1-inch scuff on lower right corner"
    }}
  ],
  "anomalies": [
    {{
      "type": "modification",
      "description": "Aftermarket wheels"
    }}
  ],
  "overall_condition": "excellent" | "good" | "fair" | "poor",
  "summary": "2-sentence honest assessment of the car's condition"
}}

Output only the JSON, no other text."""
    })

    response = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=2500,
        messages=[{"role": "user", "content": content}],
    )

    text = response.content[0].text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
        return json.loads(text)


def pricing_agent(assessment, car_details):
    """
    Pricing Agent: synthesizes findings into a defensible offer.

    Args:
        assessment: output from Assessment Agent
        car_details: dict with year, make, model, mileage, trim

    Returns:
        dict with base offer, adjustments, final range, confidence band
    """
    client = get_client()

    prompt = f"""You are the Pricing Agent for a Carvana trade-in flow.

Car details:
- {car_details.get('year', 'unknown')} {car_details.get('make', '')} {car_details.get('model', '')} {car_details.get('trim', '')}
- {car_details.get('mileage', 'unknown')} miles
- Owner's zip: {car_details.get('zip', '85001')}

Assessment findings:
{json.dumps(assessment, indent=2)}

Your job: produce a defensible trade-in offer.

Pricing rubric (apply transparently):
- Base offer: estimate clean market value for this year/make/model/mileage. Use your knowledge of used car prices.
- Cosmetic minor: 0-2% deduction each, max 4% total
- Cosmetic major: 3-8% deduction each
- Structural concern: flag for manual review (no instant offer)
- Modifications: judgement call (-5% to +10%)
- Missing/damaged parts: 1-4% deduction each

Output JSON with this structure:
{{
  "base_offer": number,
  "base_offer_reasoning": "1 sentence on how you arrived at clean market value",
  "adjustments": [
    {{
      "finding": "description of finding being adjusted",
      "deduction_pct": number (negative for additions),
      "dollar_impact": number,
      "reasoning": "1 sentence"
    }}
  ],
  "final_offer_low": number,
  "final_offer_high": number,
  "confidence": "high" | "medium" | "low",
  "confidence_reasoning": "1 sentence on what drives the confidence band width",
  "manual_review_triggered": true | false,
  "summary": "2-sentence customer-facing explanation"
}}

If manual_review_triggered is true, set final_offer_low and final_offer_high to null.

Output only the JSON, no other text."""

    response = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
    )

    text = response.content[0].text
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        if "```json" in text:
            text = text.split("```json")[1].split("```")[0].strip()
        elif "```" in text:
            text = text.split("```")[1].split("```")[0].strip()
        return json.loads(text)


def generate_contract(pricing, car_details, photo_count):
    """Generate the no-surprise contract."""
    if pricing.get("manual_review_triggered"):
        return None

    offer_mid = (pricing["final_offer_low"] + pricing["final_offer_high"]) / 2
    return f"""## No-Surprise Trade-In Offer

**Vehicle:** {car_details.get('year')} {car_details.get('make')} {car_details.get('model')} ({car_details.get('mileage')} miles)

**Your locked offer range:** ${pricing['final_offer_low']:,.0f} — ${pricing['final_offer_high']:,.0f}

**Based on:** {photo_count} photos you submitted today

**The promise:**
- If the in-person inspection matches your photos, your offer is locked at ${offer_mid:,.0f}
- If the inspector finds new damage not visible in your photos, the offer may adjust by up to 5%
- If the inspector finds significant undisclosed damage, we will show you what we found and you can accept the revised offer or cancel with zero fees

**Your photos become part of this contract.** They are the evidence both you and Carvana can point to.

Confidence: {pricing.get('confidence', 'medium')} — {pricing.get('confidence_reasoning', '')}
"""


# ---------- UI ----------

def render_header():
    st.title("🚗 Carvana 360° Trade-In Assessment")
    st.caption(
        "A proposal for Carvana. Three AI agents (Coverage, Assessment, Pricing) "
        "produce a trade-in offer that contractually holds when the car arrives for inspection."
    )


def render_sidebar():
    with st.sidebar:
        st.markdown("### How it works")
        st.markdown("""
1. **Capture** 8 exterior + 4 interior photos in guided sequence
2. **Coverage Agent** checks angles and quality
3. **Assessment Agent** identifies damage, wear, modifications
4. **Pricing Agent** produces offer with confidence band
5. **No-Surprise Contract** locks the offer to your evidence
        """)
        st.markdown("---")
        st.markdown("### Why this matters")
        st.markdown("""
Today, Carvana's instant offer is non-binding. The offer drops after inspection.
This drives the #2 BBB complaint pattern and trade-in cancellations.

This product moves Carvana from **"instant offer that might change"**
to **"no-surprise offer locked to evidence."**
        """)
        st.markdown("---")
        st.markdown("### Demo notes")
        st.markdown(
            "V0 uses photo upload as a proxy for guided video capture. "
            "V1 adds mobile-native capture with real-time guidance. "
            "V2 explores LiDAR point cloud on supported phones."
        )


def render_car_details_form():
    st.subheader("1. Your car")
    col1, col2, col3 = st.columns(3)
    with col1:
        year = st.number_input("Year", min_value=1990, max_value=2026, value=2020)
        make = st.text_input("Make", value="Honda")
    with col2:
        model = st.text_input("Model", value="Civic")
        trim = st.text_input("Trim", value="EX")
    with col3:
        mileage = st.number_input("Mileage", min_value=0, max_value=300000, value=45000, step=1000)
        zip_code = st.text_input("Zip code", value="85001", max_chars=5)

    return {
        "year": year,
        "make": make,
        "model": model,
        "trim": trim,
        "mileage": mileage,
        "zip": zip_code,
    }


def render_photo_upload():
    st.subheader("2. Capture your car")
    st.caption(
        "Upload one photo per angle. In production, this is a guided mobile flow with overlays. "
        "For this demo, upload photos in the labeled positions below."
    )

    photos = {}

    st.markdown("**Exterior (8 angles)**")
    cols = st.columns(4)
    for i, angle in enumerate(REQUIRED_EXTERIOR_ANGLES):
        with cols[i % 4]:
            uploaded = st.file_uploader(
                angle.replace("_", " ").title(),
                type=["jpg", "jpeg", "png"],
                key=f"ext_{angle}",
            )
            if uploaded:
                photos[angle] = uploaded.getvalue()
                st.image(uploaded, use_container_width=True)

    st.markdown("**Interior (4 shots)**")
    cols = st.columns(4)
    for i, angle in enumerate(REQUIRED_INTERIOR_SHOTS):
        with cols[i]:
            uploaded = st.file_uploader(
                angle.replace("_", " ").title(),
                type=["jpg", "jpeg", "png"],
                key=f"int_{angle}",
            )
            if uploaded:
                photos[angle] = uploaded.getvalue()
                st.image(uploaded, use_container_width=True)

    return photos


def render_coverage_results(coverage):
    st.subheader("Step 1: Coverage check")

    if coverage["coverage_status"] == "complete":
        st.success(f"✓ {coverage['summary']}")
    else:
        st.error(f"✗ {coverage['summary']}")
        if coverage.get("missing_angles"):
            st.warning(f"**Missing:** {', '.join(coverage['missing_angles'])}")
        if coverage.get("quality_issues"):
            st.warning("**Quality issues:**")
            for issue in coverage["quality_issues"]:
                # Handle both photo (angle) and video (frame) keys
                location = issue.get("angle") or issue.get("frame") or "unknown"
                st.write(f"- {location}: {issue['issue']}")
        if coverage.get("retake_required"):
            st.info(f"**Suggestions:** {', '.join(coverage['retake_required'])}")

    # Video-specific: note if interior was captured
    if "interior_captured" in coverage:
        if coverage["interior_captured"]:
            st.caption("✓ Interior captured in video")
        else:
            st.caption("ℹ️ Interior not captured. In production, we'd ask you to re-record with interior included. For demo, we proceed.")


def render_assessment_results(assessment):
    st.subheader("Step 2: Assessment findings")

    condition = assessment.get("overall_condition", "unknown")
    condition_color = {
        "excellent": "🟢",
        "good": "🟢",
        "fair": "🟡",
        "poor": "🔴",
    }.get(condition, "⚪")

    st.markdown(f"**Overall condition:** {condition_color} {condition.title()}")
    st.markdown(f"_{assessment.get('summary', '')}_")

    findings = assessment.get("findings", [])
    if findings:
        st.markdown(f"**{len(findings)} finding(s):**")
        for f in findings:
            severity = f.get("severity", 0)
            severity_label = "•" * severity + "·" * (5 - severity)
            type_label = f.get("type", "").replace("_", " ").title()
            st.markdown(
                f"- **{f.get('location', 'unknown').replace('_', ' ').title()}** "
                f"({type_label}, {severity_label}): {f.get('description', '')}"
            )
    else:
        st.markdown("_No findings. Clean condition for the mileage._")

    anomalies = assessment.get("anomalies", [])
    if anomalies:
        st.markdown("**Anomalies / modifications:**")
        for a in anomalies:
            st.markdown(f"- {a.get('description', '')}")


def render_pricing_results(pricing):
    st.subheader("Step 3: Your offer")

    if pricing.get("manual_review_triggered"):
        st.warning(
            "**Manual review required.** This car has findings that need a human inspector "
            "to evaluate. We don't generate an instant offer in this case. A Carvana team "
            "member will contact you within 24 hours."
        )
        return

    col1, col2 = st.columns([2, 1])
    with col1:
        st.metric(
            "Your offer range",
            f"${pricing['final_offer_low']:,.0f} — ${pricing['final_offer_high']:,.0f}",
        )
        st.caption(pricing.get("summary", ""))

    with col2:
        confidence = pricing.get("confidence", "medium")
        confidence_color = {"high": "🟢", "medium": "🟡", "low": "🔴"}.get(confidence, "⚪")
        st.metric("Confidence", f"{confidence_color} {confidence.title()}")
        st.caption(pricing.get("confidence_reasoning", ""))

    with st.expander("Show pricing breakdown"):
        st.markdown(f"**Base offer:** ${pricing['base_offer']:,.0f}")
        st.caption(pricing.get("base_offer_reasoning", ""))
        st.markdown("**Adjustments:**")
        for adj in pricing.get("adjustments", []):
            sign = "+" if adj.get("dollar_impact", 0) < 0 else "-"
            st.markdown(
                f"- {sign}${abs(adj.get('dollar_impact', 0)):,.0f} "
                f"({adj.get('finding', '')}) — {adj.get('reasoning', '')}"
            )


def render_contract(contract_text):
    st.subheader("Step 4: Your no-surprise contract")
    st.markdown(contract_text)


def render_buyer_brief(coverage, assessment, pricing, car_details):
    with st.expander("📋 Internal: Buyer's Brief (what the inspector sees)"):
        st.markdown(f"### {car_details.get('year')} {car_details.get('make')} {car_details.get('model')} {car_details.get('trim')}")
        st.markdown(f"**Mileage:** {car_details.get('mileage')}")
        st.markdown("---")
        st.markdown(f"**Pre-assessment overall:** {assessment.get('overall_condition', 'unknown').title()}")
        st.markdown(f"**Coverage:** {coverage.get('coverage_status', 'unknown').title()}")

        if not pricing.get("manual_review_triggered"):
            st.markdown(
                f"**Offer range issued:** ${pricing['final_offer_low']:,.0f} — ${pricing['final_offer_high']:,.0f}"
            )

        st.markdown("**Findings to verify:**")
        for f in assessment.get("findings", []):
            st.markdown(
                f"- {f.get('location', '').replace('_', ' ').title()}: "
                f"{f.get('description', '')} (severity {f.get('severity', '?')}/5)"
            )

        if assessment.get("anomalies"):
            st.markdown("**Note:**")
            for a in assessment["anomalies"]:
                st.markdown(f"- {a.get('description', '')}")


# ---------- Main flow ----------

def main():
    render_header()
    render_sidebar()

    car_details = render_car_details_form()

    st.markdown("---")
    input_mode = st.radio(
        "How do you want to capture your car?",
        ["📹 Walk-around video (recommended)", "📸 Individual photos (fallback)"],
        horizontal=True,
        help="Video is faster and captures more. Photos are for users with slow connections or pre-existing photos.",
    )

    is_video = input_mode.startswith("📹")

    if is_video:
        photos = render_video_upload()
    else:
        photos = render_photo_upload()

    st.markdown("---")

    min_count = 4 if is_video else 4  # accept partial in demo
    if st.button("Run 360° assessment", type="primary", disabled=len(photos) < min_count):
        if not is_video and len(photos) < len(REQUIRED_EXTERIOR_ANGLES) + len(REQUIRED_INTERIOR_SHOTS):
            st.warning(
                f"You've uploaded {len(photos)} photos. "
                f"Full assessment requires {len(REQUIRED_EXTERIOR_ANGLES) + len(REQUIRED_INTERIOR_SHOTS)}. "
                "Running partial assessment for demo purposes."
            )

        # Agent 1: Coverage
        with st.spinner("Running Coverage Agent..."):
            coverage = coverage_agent(photos, is_video_derived=is_video)
        render_coverage_results(coverage)

        if coverage["coverage_status"] != "complete":
            st.info("In production, the flow would stop here and ask the customer to re-record or retake. For this demo, we continue to show the full pipeline.")

        st.markdown("---")

        # Agent 2: Assessment
        with st.spinner("Running Assessment Agent..."):
            assessment = assessment_agent(photos, car_details)
        render_assessment_results(assessment)

        st.markdown("---")

        # Agent 3: Pricing
        with st.spinner("Running Pricing Agent..."):
            pricing = pricing_agent(assessment, car_details)
        render_pricing_results(pricing)

        st.markdown("---")

        # Contract
        contract = generate_contract(pricing, car_details, len(photos))
        if contract:
            render_contract(contract)
            st.markdown("---")

        # Buyer's Brief
        render_buyer_brief(coverage, assessment, pricing, car_details)


if __name__ == "__main__":
    main()
