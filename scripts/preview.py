"""Offline evidence check for one shot. No upload, render or authorization."""
import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def money(x):
    if type(x) not in (str, int, float, Decimal):
        raise ValueError("unknown amount")
    x = Decimal(str(x))
    if not x.is_finite() or x < 0:
        raise ValueError("invalid amount")
    return x


def matching(a, b):
    # A numeric zero must not stand in for explicit audio=False.
    return (isinstance(a, dict) and a == b and type(a.get("audio")) is bool
            and type(a.get("count")) is int and type(a.get("seconds")) is not bool
            and all(type(a[k]) is type(b[k]) for k in a))


def trial(t, image_hash):
    """Assess one proposed request using operator-transcribed facts only."""
    if t.get("previous") not in ("none", "settled"):
        return "CHECK_PREVIOUS"
    used, limit = t.get("attempts"), t.get("limit")
    if type(used) != int or type(limit) != int or used < 0 or limit < 1:
        return "UNKNOWN_ATTEMPTS"
    if used >= limit:
        return "ATTEMPTS_EXHAUSTED"
    if (used == 0) != (t["previous"] == "none"):
        return "CHECK_PREVIOUS"
    spec = t.get("request")
    if not isinstance(spec, dict) or not all(nonempty(spec.get(k)) for k in
            ("channel", "model", "resolution", "currency", "instructions_sha256")):
        return "CHECK_SCOPE"
    if (spec.get("image_sha256") != image_hash or type(spec.get("seconds")) not in (int, float, Decimal)
            or not 0 < spec["seconds"] < float("inf") or type(spec.get("audio")) != bool
            or type(spec.get("count")) != int or spec["count"] != 1
            or len(spec["instructions_sha256"]) != 64
            or any(x not in "0123456789abcdef" for x in spec["instructions_sha256"])):
        return "CHECK_SCOPE"
    if (not nonempty(t.get("approval_record")) or not matching(t.get("approved_request"), spec)
            or t.get("approved_limit") != limit or type(t.get("approved_limit")) != int
            or t.get("approved_cap") != t.get("cap") or type(t.get("approved_cap")) is bool
            or t.get("upload_allowed") is not True or t.get("generation_allowed") is not True):
        return "CHECK_PERMISSION"
    if t.get("account_ready") is not True:
        return "CHECK_ACCOUNT"
    if t.get("recharge_needed") is not False:
        return "CHECK_RECHARGE"
    q = t.get("quote") or {}
    if (not nonempty(q.get("source")) or not matching(q.get("request"), spec)
            or q.get("verified_now") is not True or q.get("kind") != "account_upper_bound"):
        return "CHECK_PRICE"
    if any(x is None for x in (q.get("total"), t.get("spent"), t.get("cap"))):
        return "CHECK_PRICE"
    total = money(q["total"])
    if not total and q.get("free_confirmed") is not True:
        return "CHECK_PRICE"
    if total + money(t["spent"]) > money(t["cap"]):
        return "OVER_CAP"
    return "TRIAL_REVIEW_ONLY"


def review(doc, root):
    def outcome(status):
        return dict(shot=doc["shot"], version=doc["version"], status=status,
                    dispatch=False, batch=False, final_approval=False)

    if not all(nonempty(doc.get(k)) for k in ("shot", "version", "target")):
        raise ValueError("shot, version and target required")
    for stage, fields in [("look", ("proportion", "material_light", "space", "identity")),
                          ("motion", ("cause_effect", "continuity", "timing", "real_motion"))]:
        item = doc.get(stage)
        if not item:
            if stage == "motion" and "trial" in doc and "motion" not in doc:
                t = doc["trial"]
                state = trial(t, doc["look"]["sha256"])
                if state == "TRIAL_REVIEW_ONLY" and digest(root / t["instructions_file"]) != t["request"]["instructions_sha256"]:
                    return outcome("CHECK_SCOPE")
                if state == "TRIAL_REVIEW_ONLY":
                    from model_plan import SPECS, compare_request, plan
                    if "model_plan" in doc:
                        state = compare_request(doc, plan(doc)) or state
                    elif t["request"]["model"] in SPECS:
                        state = "CHECK_MODEL_PLAN"
                return outcome(state)
            return outcome("NEED_" + stage.upper())
        if not nonempty(item.get("file")) or not nonempty(item.get("observation")):
            return outcome("NEED_" + stage.upper())
        path = root / item["file"]
        if not path.is_file() or digest(path) != item.get("sha256"):
            return outcome("RECHECK_" + stage.upper())
        if stage == "motion":
            if item.get("look_sha256") != doc["look"]["sha256"]:
                return outcome("RECHECK_LOOK")
            qc = json.loads((root / item["qc"]).read_text())
            if (item["sha256"] == item["look_sha256"] or qc.get("sha256") != item["sha256"]
                    or qc.get("format_match") is not True or qc.get("frames", 0) < 2
                    or (qc.get("review_zero_based_frames") and item.get("flags_reviewed") is not True)):
                return outcome("RECHECK_MEDIA")
        if any(item.get(k) is False for k in fields):
            return outcome("REWORK_" + stage.upper())
        if not all(item.get(k) is True for k in fields):
            return outcome("NEED_" + stage.upper())
    if item.get("coverage") not in ("continuous", "every_frame"):
        return outcome("SAMPLED_ONLY")
    return outcome("SHOT_REVIEWED")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("record", type=Path)
    args = cli.parse_args()
    try:
        result = review(json.loads(args.record.read_text(), parse_float=Decimal), args.record.parent)
    except (OSError, KeyError, TypeError, ValueError, ArithmeticError, AttributeError) as e:
        cli.error(str(e))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["status"] == "SHOT_REVIEWED" else 3)
