"""minimum_detectable_effect: the textbook multiples, a simulated power check and input rules."""

from __future__ import annotations

import numpy as np
import pytest

from sabermetricspy.evaluation import PairedBootstrapResult


def _result(std_err: float) -> PairedBootstrapResult:
    return PairedBootstrapResult(
        loss="mse",
        loss_a=0.0,
        loss_b=0.0,
        difference=0.0,
        std_err=std_err,
        ci_lower=0.0,
        ci_upper=0.0,
        confidence_level=0.95,
        n_obs=10,
        n_clusters=5,
        n_resamples=2,
        seed=0,
        draws=(0.0, 0.0),
    )


def test_default_multiple_is_the_textbook_2_8() -> None:
    assert _result(1.0).minimum_detectable_effect() == pytest.approx(2.8016, abs=1e-4)
    assert _result(0.5).minimum_detectable_effect() == pytest.approx(1.4008, abs=1e-4)


@pytest.mark.parametrize(("alpha", "power"), [(0.05, 0.8), (0.05, 0.9), (0.1, 0.8)])
def test_an_effect_of_that_size_is_detected_at_the_stated_power(alpha: float, power: float) -> None:
    from scipy.stats import norm

    se = 0.3
    effect = _result(se).minimum_detectable_effect(alpha=alpha, power=power)
    estimates = np.random.default_rng(1).normal(effect, se, 400_000)
    detected = np.mean(np.abs(estimates / se) > norm.ppf(1 - alpha / 2))
    assert detected == pytest.approx(power, abs=0.003)


@pytest.mark.parametrize(
    "kwargs", [{"alpha": 0.0}, {"alpha": 1.0}, {"power": 1.0}, {"power": 0.01}]
)
def test_invalid_settings_raise(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        _result(1.0).minimum_detectable_effect(**kwargs)
