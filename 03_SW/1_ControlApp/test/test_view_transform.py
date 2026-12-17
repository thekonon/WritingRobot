import pytest

from src.gui.canvas.transform import MAX_SCALE, MIN_SCALE, ViewTransform, nice_step


def test_roundtrip_and_y_axis_points_up():
    view = ViewTransform(800, 600, scale=2.0, center_x=10, center_y=20)
    assert view.to_screen(10, 20) == (400, 300)
    assert view.to_screen(10, 30)[1] < 300  # larger y is higher on screen
    sx, sy = view.to_screen(-33.3, 77.7)
    assert view.to_world(sx, sy) == pytest.approx((-33.3, 77.7))


def test_zoom_keeps_point_under_cursor():
    view = ViewTransform(800, 600, scale=2.0)
    before = view.to_world(123, 456)
    view.zoom_at(123, 456, 3.0)
    assert view.scale == 6.0
    assert view.to_world(123, 456) == pytest.approx(before)


def test_zoom_is_clamped():
    view = ViewTransform(800, 600)
    view.zoom_at(0, 0, 1e9)
    assert view.scale == MAX_SCALE
    view.zoom_at(0, 0, 1e-9)
    assert view.scale == MIN_SCALE


def test_pan_moves_content_with_the_mouse():
    view = ViewTransform(800, 600, scale=2.0)
    world = view.to_world(100, 100)
    view.pan(40, -20)
    assert view.to_screen(*world) == pytest.approx((140, 80))


def test_fit_shows_whole_rectangle():
    view = ViewTransform(800, 600)
    view.fit(-150, -200, 200, 200, margin_px=40)
    x0, y0, x1, y1 = view.world_rect()
    assert x0 <= -150 and y0 <= -200 and x1 >= 200 and y1 >= 200
    assert view.to_screen(25, 0) == pytest.approx((400, 300))


@pytest.mark.parametrize(
    "raw, expected", [(0.7, 1), (1, 1), (1.3, 2), (2.5, 5), (7, 10), (13, 20), (0.031, 0.05)]
)
def test_nice_step(raw, expected):
    assert nice_step(raw) == pytest.approx(expected)


def test_nice_step_needs_a_positive_value():
    with pytest.raises(ValueError):
        nice_step(0)
