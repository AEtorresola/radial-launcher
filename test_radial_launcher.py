import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


class TestDirectionAngles:
    def test_cardinal_directions(self):
        from radial_launcher import DIRECTION_ANGLES

        assert DIRECTION_ANGLES["h"] == 180
        assert DIRECTION_ANGLES["j"] == 270
        assert DIRECTION_ANGLES["k"] == 90
        assert DIRECTION_ANGLES["l"] == 0

    def test_diagonal_directions(self):
        from radial_launcher import DIRECTION_ANGLES

        assert DIRECTION_ANGLES["kh"] == 135
        assert DIRECTION_ANGLES["kl"] == 45
        assert DIRECTION_ANGLES["jh"] == 225
        assert DIRECTION_ANGLES["jl"] == 315


class TestKeyState:
    def test_empty_initially(self):
        from radial_launcher import KeyState

        state = KeyState()
        assert state.is_all_released()
        assert state.get_combo() is None

    def test_press_single_key(self):
        from radial_launcher import KeyState

        state = KeyState()
        state.press("k")
        assert state.get_combo() == "k"
        assert not state.is_all_released()

    def test_release_clears_key(self):
        from radial_launcher import KeyState

        state = KeyState()
        state.press("k")
        state.release("k")
        assert state.is_all_released()

    def test_two_key_combo(self):
        from radial_launcher import KeyState

        state = KeyState()
        state.press("k")
        state.press("h")
        assert state.get_combo() == "kh"

    def test_conflict_h_l(self):
        from radial_launcher import KeyState

        state = KeyState()
        state.press("h")
        state.press("l")
        assert state.conflict_detected is True

    def test_conflict_j_k(self):
        from radial_launcher import KeyState

        state = KeyState()
        state.press("j")
        state.press("k")
        assert state.conflict_detected is True

    def test_reset_clears_state(self):
        from radial_launcher import KeyState

        state = KeyState()
        state.press("k")
        state.reset()
        assert state.is_all_released()
        assert state.conflict_detected is False


class TestDefaultConfig:
    def test_default_has_items(self):
        from radial_launcher import DEFAULT_CONFIG

        assert "items" in DEFAULT_CONFIG
        assert len(DEFAULT_CONFIG["items"]) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
