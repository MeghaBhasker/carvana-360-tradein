# 360° Vehicle Assessment Agent for Trade-Ins
## A Product Proposal for Carvana

**Author:** Megha Bhasker
**Status:** Draft v0.1 — Demo and PRD in progress

---

## TL;DR

When customers trade in a car to Carvana today, they fill out a form with light photos and get an instant offer. That offer changes after the car arrives for inspection, often downward. This is the #2 driver of trade-in cancellations and a top BBB complaint pattern.

This proposal: a guided 360° capture flow on mobile that uses computer vision and structured AI reasoning to produce an offer that **contractually holds** once the car arrives, as long as the in-person inspection matches the photos. We move from "instant offer" to "no-surprise offer."

The system uses three AI agents (Coverage, Assessment, Pricing) and outputs a Buyer's Brief that travels with the order, so Carvana's inspection team starts from a structured assessment rather than re-grading from scratch.

---

## The Problem

### Documented pain

Carvana's trade-in flow today is fast but fragile. Customers report three patterns repeatedly:

- **Final offers drop after inspection.** The instant offer is non-binding. When the car arrives, Carvana inspectors find issues the original photos didn't capture, and the offer is revised down. Customers feel deceived even when the new offer is fair.
- **Offer disputes drive cancellations.** When the offer drops, sellers either accept under protest, walk away, or escalate to support. All three are bad outcomes.
- **Inspectors re-grade from scratch.** The inspection team doesn't see what the customer saw or what the original offer was based on. They start fresh, which is slower and produces inconsistent results.

### Why this is a Carvana problem specifically

- Trade-ins are how Carvana sources a meaningful share of inventory. Losing sellers is losing supply.
- Carvana operates at scale where 1% improvement in offer-stickiness compounds into millions in inventory cost.
- Carvana's brand promise is "modern, transparent, no haggling." Offer revisions break that promise even when they're legitimate.

---

## Who This Is For

**Primary user:** A car owner selling their car to Carvana. Often a current Carvana buyer trading up. Time-sensitive, mobile-first, low patience for paperwork.

**Secondary user:** Carvana's in-person inspection team. Today they re-grade every car. Tomorrow they confirm or escalate from a structured pre-assessment.

**Tertiary user:** Carvana operations leadership. They own the trade-in cancellation rate, the inspection cycle time, and the offer dispute volume.

---

## Goals and Non-Goals

### Goals
1. Produce a trade-in offer that the customer trusts and Carvana can defend
2. Cut offer disputes by giving both parties the same evidence base
3. Reduce inspection re-grading time by pre-populating the assessment
4. Catch coverage gaps (missing or unusable photos) before the customer leaves the flow

### Non-Goals
1. **Full 3D reconstruction.** V0 extracts frames from uploaded video. V1 explores continuous on-device video processing. V2 explores LiDAR point cloud. We are not solving photogrammetry today.
2. **Mechanical assessment from photos.** Photos can show body condition, wear, modifications, missing parts. They cannot reliably detect engine, transmission, or suspension issues. Those stay in the in-person inspection.
3. **Adversarial detection at expert level.** A user determined to hide damage can game any system. Our goal is honest customers getting fair offers, not adversarial detection.
4. **Real-time guidance with on-device models.** V0 runs analysis after upload, not during capture. V1 explores on-device guidance.

---

## The Solution: Three-Agent System

### Architecture overview

```
User uploads 8-12 photos in guided sequence
            ↓
    [Coverage Agent]
    Checks all angles present, lighting usable
            ↓
    [Assessment Agent]
    Per-photo analysis: damage, wear, mods, missing parts
    Outputs structured findings per panel
            ↓
    [Pricing Agent]
    Synthesizes findings + market data into offer
    Outputs offer range with confidence band
            ↓
    Buyer's Brief generated
    Contract terms locked
```

### Agent 1: Coverage Agent

**Purpose:** Gate the flow. Don't let bad inputs through.

**Inputs:** All uploaded photos
**Outputs:**
- Coverage matrix: which required angles are present
- Quality flags: lighting too dark, too far, motion blur
- Re-capture requests: specific photos to retake

**Decision logic:**
- 8 exterior angles required (front, front-driver, driver, rear-driver, rear, rear-passenger, passenger, front-passenger)
- 4 interior shots required (driver seat, passenger area, dashboard with odometer, cargo area)
- If <80% coverage usable: block submission, return list of retakes

**Why this matters:** Without this gate, the rest of the system gets garbage. This is also the agent that prevents adversarial photo cropping.

### Agent 2: Assessment Agent

**Purpose:** Extract structured findings from each photo.

**Inputs:** Each usable photo, plus the car's stated make/model/year/mileage
**Outputs per photo:**
- Panel coverage (which body panels visible)
- Findings: damage type, severity, location
- Anomalies: aftermarket parts, missing trim, paint mismatch

**Findings taxonomy:**
- **Cosmetic — minor:** scratches under 2 inches, light wear, scuffs
- **Cosmetic — major:** dents, cracks, paint damage over 2 inches
- **Structural concern:** panel gap, alignment issue, visible body work
- **Modification:** aftermarket wheels, body kit, window tint
- **Missing/damaged:** mirror, trim, badge, light housing

**Why structured:** Pricing Agent needs to apply rules. "There's some damage" is not actionable. "Driver-side rear door: cosmetic-major, 6-inch dent, severity 3/5" is.

### Agent 3: Pricing Agent

**Purpose:** Translate findings into a defensible offer.

**Inputs:** Assessment findings + car details + market data (mocked for v0, real KBB/Manheim API in v1)
**Outputs:**
- Base offer (clean market value for this car)
- Adjustment line items (each finding's dollar impact)
- Final offer range with confidence band
- Comparison: "Carvana's instant offer would have been X, ours is Y"

**Rubric (transparent, in the PRD):**
- Cosmetic minor: 0-2% deduction each, max 4% total
- Cosmetic major: 3-8% deduction each
- Structural concern: triggers manual review, no instant offer
- Modifications: model-specific (some add value, most subtract)

**Why a range, not a number:** Confidence bands are honest. A car with clean photos and clear angles gets a tight range ($14,200-$14,500). A car with one borderline shot gets a wider range ($13,800-$14,500).

---

## The "No-Surprise Contract"

This is the feature that makes the product worth building.

After the offer, the system generates a contract:

> Based on the photos you submitted, your offer is **$14,300**.
>
> When the car arrives, our inspector will verify it matches your submission:
> - **If the inspection matches:** your offer is locked.
> - **If the inspector finds new damage not visible in your photos:** the offer may be adjusted by up to 5%.
> - **If the inspector finds significant undisclosed damage:** we will contact you with a revised offer, and you can accept or cancel without penalty.
>
> Photo submissions become part of the contract.

This solves the actual problem: customers don't fear offers changing. They fear feeling deceived. A contract that ties the offer to evidence the customer can see eliminates the feeling of being bait-and-switched.

---

## Internal Hand-Off: The Buyer's Brief

The same assessment that produces the offer becomes a document for the inspection team:

- Pre-populated finding list with photo evidence
- Areas flagged for inspector attention (low-confidence calls from the AI)
- Comparison view: what was photographed vs. what arrived

**Inspector cycle time impact:** Today inspectors document everything from scratch. With the Brief, they confirm or escalate. Estimated time savings: 30-40% per car. (This is a hypothesis to validate, not a claim.)

---

## Success Metrics

**Customer-facing:**
- Offer-stickiness rate: % of initial offers that hold within 1% after inspection (target: from baseline + 15 points)
- Trade-in completion rate: % of accepted offers that complete the transaction
- NPS on trade-in flow

**Operational:**
- Inspection cycle time per car
- Offer dispute volume (support tickets tagged "trade-in offer")
- Trade-in cancellation rate

**System health:**
- Coverage Agent gate rate (% blocked, target 20-30%, too low = bad gate, too high = bad UX)
- Pricing Agent confidence band width (narrower over time as model learns)

---

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Photos taken in poor lighting reduce assessment accuracy | Coverage gate flags and blocks | Real-time capture guidance in v1 |
| Adversarial users hide damage at angle | False high offers, financial loss | Coverage gate requires multiple angles per panel; no-surprise contract limits adjustment to 5% |
| Assessment Agent over-flags minor wear | Customer frustration, lower offers | Severity thresholds tuned with real data; v0 uses conservative thresholds |
| Pricing Agent misprices niche vehicles | Bad offers on luxury, classic, rare cars | Trigger manual review for vehicles outside training distribution |
| Customers don't trust an AI-generated offer | Low adoption | "No-surprise contract" is the trust mechanism; we lead with that, not the AI |
| Inspector overrides destroy data feedback loop | Model never improves | Every override captured with reason; weekly review for Pricing Agent calibration |

---

## Roadmap

**V0 (this demo):** Web app, **video upload (primary) or photo upload (fallback)**, server-side frame extraction with diversity sampling, three-agent analysis, structured offer with confidence band, generated contract, Buyer's Brief preview. Goal: prove the concept end-to-end with a real customer video.

**V1 (3 months in production):** Mobile native capture flow with guided overlay. Real KBB/Manheim integration. Inspector hand-off in production. A/B test against current trade-in flow on 5% of traffic.

**V2 (12 months):** On-device real-time guidance. LiDAR point cloud capture on supported phones. Damage detection model trained on Carvana's inspection data.

---

## Open Questions for Carvana Stakeholders

1. What's the current offer-revision rate? (Helps size the opportunity.)
2. What's the inspection team's appetite for AI-assisted workflow? (Adoption is everything.)
3. Are there regulatory constraints on contractually-locked offers in any state?
4. Is there an existing photo dataset from past trade-ins we can train on?

---

*This document grows with the build. See [carvana_360_app.py](./carvana_360_app.py) for the demo.*
