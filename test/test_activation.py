from sofia.activation import SpaceActivation


def test_activation_occurs_after_hold_duration():
    activated = []
    progress = []
    activation = SpaceActivation(0.01, lambda: activated.append(True), progress.append)
    activation._running = True

    activation._hold({"value": True}, {"value": False})

    assert activated == [True]
    assert progress[-1] == 1.0


def test_releasing_before_threshold_cancels_activation():
    activated = []
    progress = []
    activation = SpaceActivation(1, lambda: activated.append(True), progress.append)
    activation._running = True

    activation._hold({"value": False}, {"value": False})

    assert activated == []
    assert progress == []


def test_pressing_space_again_deactivates():
    deactivated = []
    activation = SpaceActivation(1, lambda: None, on_deactivate=lambda: deactivated.append(True))
    activation._activated = True

    activation._handle_space_press()

    assert deactivated == [True]
    assert activation._activated is False
    activation._handle_space_release()


def test_programmatic_deactivation_clears_active_state():
    deactivated = []
    activation = SpaceActivation(1, lambda: None, on_deactivate=lambda: deactivated.append(True))
    activation._activated = True

    assert activation.deactivate() is True
    assert activation._activated is False
    assert deactivated == [True]


def test_second_space_press_uses_manual_finalize_callback():
    finalized = []
    activation = SpaceActivation(
        1,
        lambda: None,
        on_manual_finalize=lambda: finalized.append(True),
    )
    activation._activated = True

    activation._handle_space_press()

    assert finalized == [True]
    assert activation._activated is False


def test_reset_allows_next_capture_after_silence():
    activation = SpaceActivation(1, lambda: None)
    activation._activated = True

    activation.reset()

    assert activation._activated is False
