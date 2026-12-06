# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
"""Prove dei gesti del touchpad: sequenze di quadri sintetici (y cresce verso il basso)."""

import math

from grillo import gestures
from grillo.gestures import Gestures


def new():
    emitted = []
    return Gestures(emitted.append), emitted


def two_fingers(angle_degrees, center=(0.5, 0.5), radius=0.15):
    a = math.radians(angle_degrees)
    cx, cy = center
    return {1: (cx - radius * math.cos(a), cy - radius * math.sin(a)),
            2: (cx + radius * math.cos(a), cy + radius * math.sin(a))}


def rotate(g, since, a, t0=0.0, step=1.0, dt=0.01):
    """Ruota in piccoli passi da `da` a `a` gradi; restituisce il tempo raggiunto."""
    t = t0
    n = max(1, int(abs(a - since) / step))
    for i in range(n + 1):
        g.frame(two_fingers(since + (a - since) * i / n), t)
        t += dt
    return t


def one_finger(g, p0, p1, t0=0.0, duration=0.5, frames=20):
    for i in range(frames + 1):
        f = i / frames
        g.frame({1: (p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f)},
                 t0 + duration * f)
    g.frame({}, t0 + duration + 0.01)


def tap(g, t0, pos=(0.5, 0.5), duration=0.1):
    g.frame({1: pos}, t0)
    g.frame({1: pos}, t0 + duration / 2)
    g.frame({}, t0 + duration)


def test_two_finger_rotation_90_degrees_clockwise_makes_three_steps():
    g, e = new()
    t = rotate(g, 0, 90)
    g.frame({}, t)
    assert e == ["gira+"] * 3


def test_counterclockwise_rotation_makes_negative_steps():
    g, e = new()
    t = rotate(g, 0, -65)
    g.frame({}, t)
    assert e == ["gira-"] * 2


def test_rotation_crosses_the_180_degree_jump():
    g, e = new()
    t = rotate(g, 160, 250)
    g.frame({}, t)
    assert e == ["gira+"] * 3


def test_the_steps_are_emitted_during_the_gesture():
    g, e = new()
    rotate(g, 0, 65)
    assert e == ["gira+"] * 2


def test_two_fingers_scrolling_together_do_not_rotate():
    g, e = new()
    t = 0.0
    for i in range(41):
        y = 0.2 + 0.6 * i / 40
        g.frame({1: (0.4, y), 2: (0.6, y)}, t)
        t += 0.01
    g.frame({}, t)
    assert e == []


def test_two_fingers_scrolling_sideways_do_not_rotate():
    g, e = new()
    t = 0.0
    for i in range(41):
        x = 0.1 + 0.6 * i / 40
        g.frame({1: (x, 0.4), 2: (x, 0.6)}, t)
        t += 0.01
    g.frame({}, t)
    assert e == []


def test_slow_rotation_below_threshold_does_nothing():
    g, e = new()
    t = rotate(g, 0, 20)
    g.frame({}, t)
    assert e == []
    assert gestures.STEP_DEGREES > 20


def test_slow_rotation_does_not_become_a_tap_or_a_scroll():
    g, e = new()
    t = rotate(g, 0, 20, dt=0.05)
    g.frame({}, t)
    g.timestamp(t + 5)
    assert e == []


def test_one_finger_up_and_down():
    g, e = new()
    one_finger(g, (0.5, 0.7), (0.5, 0.3))
    assert e == ["su"]
    one_finger(g, (0.5, 0.3), (0.5, 0.7), t0=2.0)
    assert e == ["su", "giu"]


def test_one_finger_right_and_left():
    g, e = new()
    one_finger(g, (0.2, 0.5), (0.7, 0.5))
    one_finger(g, (0.7, 0.5), (0.2, 0.5), t0=2.0)
    assert e == ["destra", "sinistra"]


def test_short_scroll_does_not_emit():
    g, e = new()
    one_finger(g, (0.5, 0.5), (0.5, 0.5 - gestures.SCROLL_MIN / 2))
    g.timestamp(10)
    assert e == []


def test_diagonal_scroll_the_dominant_axis_wins():
    g, e = new()
    one_finger(g, (0.3, 0.7), (0.5, 0.2))
    assert e == ["su"]


def test_two_parallel_fingers_do_not_become_one_finger_scroll():
    g, e = new()
    t = 0.0
    for i in range(21):
        y = 0.7 - 0.4 * i / 20
        g.frame({1: (0.4, y), 2: (0.6, y)}, t)
        t += 0.01
    # si solleva prima un dito, l'altro resta da solo
    for i in range(10):
        g.frame({1: (0.4, 0.3 - 0.02 * i)}, t)
        t += 0.01
    g.frame({}, t)
    assert e == []


def test_double_tap():
    g, e = new()
    tap(g, 0.0)
    assert e == []
    tap(g, 0.2)
    assert e == ["doppio_tocco"]


def test_single_tap_alone_does_not_emit():
    g, e = new()
    tap(g, 0.0)
    assert g.deadline() is not None
    g.timestamp(1.0)
    assert e == []
    assert g.deadline() is None


def test_two_taps_too_far_apart_are_not_double():
    g, e = new()
    tap(g, 0.0)
    tap(g, 0.1 + gestures.DOUBLE_TAP_S + 0.2)
    assert e == []


def test_expired_tap_with_time_and_then_another_does_not_make_a_double():
    g, e = new()
    tap(g, 0.0)
    g.timestamp(g.deadline() + 0.001)
    tap(g, 0.3)
    assert e == []


def test_third_tap_after_double_does_not_make_another_double():
    g, e = new()
    tap(g, 0.0)
    tap(g, 0.2)
    tap(g, 0.4)
    assert e == ["doppio_tocco"]


def test_scroll_between_two_taps_cancels_the_double():
    g, e = new()
    tap(g, 0.0)
    one_finger(g, (0.5, 0.7), (0.5, 0.3), t0=0.15, duration=0.1)
    tap(g, 0.3)
    assert "doppio_tocco" not in e


def test_a_tap_never_emits_a_scroll():
    g, e = new()
    tap(g, 0.0)
    g.timestamp(5.0)
    assert e == []


def test_two_finger_tap():
    g, e = new()
    g.frame({1: (0.4, 0.5), 2: (0.6, 0.5)}, 0.0)
    g.frame({1: (0.4, 0.5), 2: (0.6, 0.5)}, 0.05)
    g.frame({}, 0.1)
    assert e == ["tocco_due"]


def test_long_two_finger_tap_does_not_count():
    g, e = new()
    g.frame({1: (0.4, 0.5), 2: (0.6, 0.5)}, 0.0)
    g.frame({1: (0.4, 0.5), 2: (0.6, 0.5)}, 1.0)
    g.frame({}, 1.1)
    assert e == []


def test_three_fingers_are_ignored_until_lifting():
    g, e = new()
    g.frame({1: (0.3, 0.5), 2: (0.5, 0.5)}, 0.0)
    t = 0.01
    for i in range(60):
        a = math.radians(i * 3)
        g.frame({1: (0.3, 0.5), 2: (0.5 + 0.1 * math.cos(a), 0.5 + 0.1 * math.sin(a)),
                  3: (0.7, 0.5)}, t)
        t += 0.01
    g.frame({1: (0.3, 0.5), 2: (0.5, 0.5)}, t)
    g.frame({1: (0.3, 0.2)}, t + 0.01)
    g.frame({}, t + 0.02)
    assert e == []


def test_after_three_fingers_the_next_touch_works():
    g, e = new()
    g.frame({1: (0.3, 0.5), 2: (0.5, 0.5), 3: (0.7, 0.5)}, 0.0)
    g.frame({}, 0.1)
    g.frame({1: (0.4, 0.5), 2: (0.6, 0.5)}, 1.0)
    g.frame({}, 1.1)
    assert e == ["tocco_due"]


def test_rotation_and_scroll_do_not_come_from_the_same_touch():
    g, e = new()
    t = rotate(g, 0, 70)
    # un dito si solleva, l'altro scorre in su
    for i in range(20):
        g.frame({1: (0.5, 0.7 - 0.02 * i)}, t)
        t += 0.01
    g.frame({}, t)
    assert e == ["gira+"] * 2


def test_after_the_rotation_a_new_touch_restarts_from_zero():
    g, e = new()
    t = rotate(g, 0, 40)
    g.frame({}, t)
    t = rotate(g, 0, 20, t0=t + 1)
    g.frame({}, t)
    assert e == ["gira+"]


def test_no_finger_does_nothing():
    g, e = new()
    g.frame({}, 0.0)
    g.timestamp(1.0)
    assert e == []
    assert g.deadline() is None


def test_short_tap_that_has_rotated_is_not_also_a_second_tap():
    # Due dita vicine che girano svelte: un passo del rotore, poi il sollevamento non zittisce la voce.
    g, e = new()
    t = 0.0
    for i in range(36):
        g.frame(two_fingers(i, radius=0.02), t)
        t += 0.005
    g.frame({}, t)
    assert e == ["gira+"]


def test_tap_without_frames_for_too_long_closes_itself():
    # Il quadro vuoto si è perso: il tocco si chiude e il prossimo riparte da capo.
    g, e = new()
    g.frame({1: (0.5, 0.8)}, 0.0)
    g.frame({1: (0.5, 0.3)}, 0.2)
    assert g.deadline() == 0.2 + gestures.NO_FRAMES_S   # il lettore si sveglia per chiuderlo
    g.timestamp(0.2 + gestures.NO_FRAMES_S / 2)
    assert e == []
    g.timestamp(0.2 + gestures.NO_FRAMES_S + 0.01)
    assert e == ["su"]
    tap(g, 5.0)
    tap(g, 5.2)
    assert e == ["su", "doppio_tocco"]
