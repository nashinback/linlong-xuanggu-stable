"""Juece 穿越与绿转红+饱和度筛选。"""

from screener.juece_cross_events import (
    green_to_red_sat_hit,
    juece_cross_on_last_bar,
    juece_cross_labels,
    mid_green_to_red_on_last_bar,
    sat_appeared_on_last_bar,
    scan_decision_from_juece_cross,
    scan_emit_hit,
)


def test_juece_cross_b_on_last_bar():
    cross = juece_cross_on_last_bar(35.0, 37.0)
    assert cross["B"] is True
    assert cross["A"] is False
    assert cross["S"] is False


def test_juece_cross_s_on_last_bar():
    cross = juece_cross_on_last_bar(57.0, 55.0)
    assert cross["S"] is True
    assert cross["B"] is False


def test_juece_cross_a_and_c():
    cross_a = juece_cross_on_last_bar(43.0, 45.0)
    assert cross_a["A"] is True
    cross_c = juece_cross_on_last_bar(72.0, 70.0)
    assert cross_c["C"] is True


def test_green_to_red_and_sat():
    assert mid_green_to_red_on_last_bar(-0.1, 0.2) is True
    assert mid_green_to_red_on_last_bar(0.1, 0.2) is False
    assert sat_appeared_on_last_bar(0.0, 1.0) is True
    assert sat_appeared_on_last_bar(1.0, 1.0) is False
    # 默认专项：绿转红 + 末根 sat hot（不要求 0→1）
    assert green_to_red_sat_hit(green_to_red=True, sat_hot=True, sat_appeared=False) is True
    assert green_to_red_sat_hit(
        green_to_red=True, sat_hot=True, sat_appeared=False, require_sat_appear=True
    ) is False
    # 严格：须 sat 0→1
    assert green_to_red_sat_hit(
        green_to_red=True, sat_hot=True, sat_appeared=True, require_sat_appear=True
    ) is True


def test_scan_emit_modes():
    cross = {"B": True, "A": False, "S": False, "C": False}
    assert scan_emit_hit(
        intersect_with_indicators=True,
        scan_mode="default",
        juece_cross=cross,
        green_to_red_sat_hit_flag=False,
        tri_buy_hit=False,
        tri_sell_hit=False,
    )
    assert scan_emit_hit(
        intersect_with_indicators=True,
        scan_mode="green_to_red_sat",
        juece_cross=cross,
        green_to_red_sat_hit_flag=True,
        tri_buy_hit=False,
        tri_sell_hit=False,
    )
    assert not scan_emit_hit(
        intersect_with_indicators=True,
        scan_mode="green_to_red_sat",
        juece_cross=cross,
        green_to_red_sat_hit_flag=False,
        tri_buy_hit=False,
        tri_sell_hit=False,
    )
    assert scan_emit_hit(
        intersect_with_indicators=True,
        scan_mode="default",
        juece_cross={"B": False, "A": False, "S": False, "C": False},
        green_to_red_sat_hit_flag=True,
        tri_buy_hit=False,
        tri_sell_hit=False,
    )
    assert scan_emit_hit(
        intersect_with_indicators=True,
        scan_mode="mid_green_detach",
        juece_cross={"B": False, "A": False, "S": False, "C": False},
        green_to_red_sat_hit_flag=False,
        mid_green_detach_hit_flag=True,
        tri_buy_hit=False,
        tri_sell_hit=False,
    )
    assert scan_emit_hit(
        intersect_with_indicators=True,
        scan_mode="mid_red_detach",
        juece_cross={"B": False, "A": False, "S": False, "C": False},
        green_to_red_sat_hit_flag=False,
        mid_green_detach_hit_flag=False,
        mid_red_detach_upper_hit_flag=True,
        tri_buy_hit=False,
        tri_sell_hit=False,
    )
    assert not scan_emit_hit(
        intersect_with_indicators=True,
        scan_mode="mid_red_detach",
        juece_cross={"B": True, "A": False, "S": False, "C": False},
        green_to_red_sat_hit_flag=False,
        mid_green_detach_hit_flag=False,
        mid_red_detach_upper_hit_flag=False,
        tri_buy_hit=False,
        tri_sell_hit=False,
    )


def test_labels_and_decision():
    cross = {"B": True, "A": True, "S": False, "C": False}
    assert "买入B" in juece_cross_labels(cross)
    assert scan_decision_from_juece_cross(cross) == "buy"


def test_scan_decision_priority_clear_over_sell():
    cross = {"B": False, "A": False, "S": True, "C": True}
    assert scan_decision_from_juece_cross(cross) == "clear"
