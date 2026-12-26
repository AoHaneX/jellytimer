from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from jellytimer.ui.seascape import Seascape, SeascapeAnimator, SeascapeConfig, ray_state
from jellytimer.ui.theme import backdrop


def test_rays_stay_within_their_limits_and_never_jump():
    config = SeascapeConfig()
    low, high = config.ray_opacity
    previous = ray_state(config, 0.0)
    for step in range(1, 12000):  # twenty minutes in tenths of a second
        t = step * 0.1
        opacity, drift = ray_state(config, t)
        assert low - 1e-9 <= opacity <= high + 1e-9 and abs(drift) <= config.ray_drift_px + 1e-9
        assert abs(opacity - previous[0]) < 0.05 and abs(drift - previous[1]) < 0.1  # slow: no blinking
        previous = (opacity, drift)


def test_scene_paints_both_layers_at_any_size(qapp):
    scene = Seascape(backdrop)
    assert scene.available and not scene.picture("sunrays.webp").isNull()
    for size in ((360, 480), (400, 700), (500, 1000), (700, 800)):
        image = QImage(*size, QImage.Format.Format_ARGB32)
        painter = QPainter(image)
        scene.paint(painter, *size, t=3.0)
        painter.end()
        assert image.pixelColor(size[0] // 2, size[1] // 2).alpha() == 255
        assert scene.rays_rect(*size).height() <= size[1]


def test_a_missing_picture_does_not_break_the_scene(qapp):
    scene = Seascape(lambda _name: QPixmap())
    assert not scene.available
    image = QImage(200, 300, QImage.Format.Format_ARGB32)
    painter = QPainter(image)
    scene.paint(painter, 200, 300, None)
    painter.end()


def test_animation_runs_only_while_visible_and_enabled(qapp):
    window, enabled = QWidget(), [True]
    animator = SeascapeAnimator(window, Seascape(backdrop), lambda: enabled[0])
    assert not animator.running  # not shown yet
    window.show()
    assert animator.running
    window.hide()
    assert not animator.running  # in the tray: nothing runs
    window.show()
    window.showMinimized()
    assert not animator.running
    window.showNormal()
    assert animator.running
    enabled[0] = False
    animator.refresh()
    assert not animator.running
    window.close()
