"""Offline shot recommendation only. No dispatch, provider or billing calls."""
import argparse
import json
from pathlib import Path

LOCKS = ("precise_action", "continuity", "reuse")
GATES = ("variable", "separable", "protected", "matched_ab", "clear_gain", "budget_ok")


def recommend(shot):
    """Explicit lock decisions are required. Unconfirmed gates stay closed."""
    if not isinstance(shot, dict) or not isinstance(shot.get("id"), str) or not shot["id"].strip():
        raise ValueError("missing shot id")
    unknown = set(shot) - {"id", *LOCKS, *GATES}
    if unknown or any(type(shot.get(k)) is not bool for k in LOCKS) or any(
        type(shot[k]) is not bool for k in GATES if k in shot
    ):
        raise ValueError("check field names and boolean shot constraints")

    def result(route, reason):
        return dict(id=shot["id"], production_route=route, reason=reason, dispatch=False,
                    stage='previsualization' if route == 'Blender' else 'candidate',
                    batch=False, review='scripts/preview.py')

    if shot.get("matched_ab") and shot.get("clear_gain") is False and any(shot[k] for k in LOCKS):
        return result("Blender", "同版对照未证明明显增益，保留本地版")
    if not shot.get("budget_ok"):
        return result("Blender", "费用未核或超限，先在本地预演")
    if any(shot[k] for k in LOCKS):
        if not (shot.get("separable") and shot.get("protected")):
            return result("Blender", "精确动作、场地连续性或复用资产须受控")
        if shot.get("matched_ab") and shot.get("clear_gain"):
            return result("混合", "只合成经同版对照证明有明显增益的独立层")
        return result("Blender", "缺同版对照或增益不明确，保留本地版")
    if shot.get("variable"):
        return result("专业视频生成", "独立镜头允许变化，无精度和复用约束")
    return result("Blender", "未明确可容许变化，先在本地预演")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("shot", type=Path)
    print(json.dumps(recommend(json.loads(cli.parse_args().shot.read_text())), ensure_ascii=False))
