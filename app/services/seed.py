import re
GROUPS = {
    "胸": "臥推 (槓鈴)|臥推 (啞鈴)|上斜臥推 (槓鈴)|蝴蝶機夾胸 (機器)|雙槓撐體 (輔助)",
    "背": "槓鈴划船 (槓鈴)|引體向上 (輔助)|滑輪下拉|划船 (機器)|坐姿划船 (滑輪)|分動式划船 (機器)|背部伸展 (機器)",
    "肩": "側平舉 (機器)|側平舉 (啞鈴)|機械軍事肩推|肩推 (機器)|肩推 (槓鈴)|反向飛鳥 (機器)|反向飛鳥 (啞鈴)|反向飛鳥 (滑輪)",
    "手臂": "二頭彎舉 (機器)|二頭彎舉 (槓鈴)|二頭彎舉 (啞鈴)|單手二頭彎舉（機械）|三頭肌下壓 (滑輪)|三頭肌伸展 (機器)",
    "股四頭": "深蹲 (槓鈴)|哈克深蹲 (機器)|站立哈克深蹲（機器）|腿伸展|分腿蹲 (啞鈴)",
    "腿後": "硬舉 (槓鈴)|俯臥腿彎舉 (機器)|坐姿雙腿彎舉 (機器)|坐姿腿部彎舉機",
    "臀": "臀推 (槓鈴)|腿部外展", "核心": "捲腹 (自重)|提膝",
}
MUSCLES = [*GROUPS, "其他"]
EQUIPMENT = ["槓鈴", "啞鈴", "機器", "滑輪", "自重", "輔助", "其他"]

def defaults(name):
    match = re.search(r"[（(]([^）)]+)[）)]", name)
    equipment = match.group(1).replace("機械", "機器") if match else ("滑輪" if "滑輪" in name else "機器" if any(x in name for x in ("機械", "機", "腿伸展", "腿部外展")) else "其他")
    kind = "assisted" if equipment == "輔助" else "bodyweight_reps" if name in ("捲腹 (自重)", "提膝") else "weight_reps"
    return {"muscle_group": next((k for k,v in GROUPS.items() if name in v.split("|")), "其他"),
            "equipment": "自重" if kind == "bodyweight_reps" else equipment if equipment in EQUIPMENT else "其他", "kind": kind}
