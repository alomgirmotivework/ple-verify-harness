"""Domain playbook detection/injection tests (pure, no task data)."""

from engtools.playbooks import detect_domains, playbook_note


def test_mechanical_detected():
    text = ("Size the shaft and gear pair for the given torque; check "
            "bearing life, fatigue, and deflection.")
    assert detect_domains(text) == ["mechanical"]
    assert "MECHANICAL" in playbook_note(text)


def test_electrical_detected():
    text = ("Select the transformer and breaker for this three-phase "
            "load; verify cable sizing, voltage drop, and earthing.")
    assert detect_domains(text) == ["electrical"]
    assert "ELECTRICAL" in playbook_note(text)


def test_weak_instruction_gets_no_playbook():
    assert detect_domains("Write a short report about the motor.") == []
    assert playbook_note("Write a short report.") == ""
    assert detect_domains("") == []
    assert playbook_note("") == ""


def test_repeated_word_does_not_trigger():
    assert detect_domains("shaft shaft shaft shaft") == []


def test_at_most_two_and_deterministic():
    text = ("shaft gear torque bearing voltage current circuit breaker "
            "beam column slab foundation pump turbine enthalpy reynolds")
    first = detect_domains(text)
    assert len(first) == 2
    assert first == detect_domains(text)


def test_note_states_values_come_from_task():
    note = playbook_note(
        "Check the beam, column, slab, and foundation for settlement.")
    assert "values from" in note
    assert len(note) < 4000  # fits a 16K local context beside protocol
