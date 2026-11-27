"""The collateral/natural rule of tests/score_realistic.py, on hand-made cases."""
import score_realistic as R

F = [(10, 40, "spike"), (20, -1, "timestamp_jump_forward")]


def test_a_density_flag_next_to_a_spike_in_the_same_profile_is_collateral():
    assert R.is_collateral("density_inversion", 10, 41, F)
    assert R.is_collateral("density_inversion", 10, 39, F)


def test_a_density_flag_two_levels_away_or_in_another_profile_is_natural():
    assert not R.is_collateral("density_inversion", 10, 43, F)
    assert not R.is_collateral("density_inversion", 11, 40, F)


def test_a_timestamp_flag_next_to_a_timestamp_fault_is_collateral_but_not_next_to_a_spike():
    assert R.is_collateral("timestamp_monotonic", 21, -1, F)
    assert not R.is_collateral("timestamp_monotonic", 11, -1, F)


def test_other_tests_are_never_collateral():
    assert not R.is_collateral("spike", 10, 40, F)
    assert not R.is_collateral("global_range", 20, -1, F)
