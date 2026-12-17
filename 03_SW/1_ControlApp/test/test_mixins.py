"""Legacy helpers in src/mechanics/mixins.py (Robot itself uses only law_of_cosine_angle and atan2)."""

import math

import pytest

from src.mechanics.mixins import RobotCalculationMixin as M


def test_atan2_is_in_0_to_2pi():
    assert M.atan2(-1, 0) == pytest.approx(1.5 * math.pi)
    with pytest.raises(ValueError):
        M.atan2(0, 0)


def test_point_in_both_circles():
    assert M.check_if_point_is_in_both_circles((25, 100), r1=200, r2=200, l5=50)
    assert not M.check_if_point_is_in_both_circles((25, 300), r1=200, r2=200, l5=50)


def test_find_circle_intersections_returns_the_upper_point():
    assert M.find_circle_intersections(0, 0, 5, 6, 0, 5) == pytest.approx((3, 4))
    assert M.find_circle_intersections(6, 0, 5, 0, 0, 5) == pytest.approx((3, 4))


@pytest.mark.parametrize(
    "circles",
    [
        (0, 0, 1, 10, 0, 1),  # too far apart
        (0, 0, 10, 1, 0, 1),  # one inside the other
        (0, 0, 5, 0, 0, 5),  # the same circle
    ],
)
def test_find_circle_intersections_without_solution(circles):
    with pytest.raises(ValueError):
        M.find_circle_intersections(*circles)
