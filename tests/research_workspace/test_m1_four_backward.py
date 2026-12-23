"""Check fixed exit transfer and ensure date cohorts are kept apart."""

from yoyo.research_workspace.spike_goal import m1_four_backward as z


def test_transfer_is_fixed_before_later_year():
    q, previous = z.config()
    assert q["dates"][-1] == "2025-12-01"
    assert set(z.NAMES).isdisjoint(z.f.HALVES)
    assert q["plans"]["locked"]["common"] == {key: [0.1, "stop", 1] for key in "ABCD"}
    for tag, plans in q["plans"].items():
        for mode, plan in plans.items():
            assert plan == previous["lock"][tag]["plans"][mode]
            assert set(plan) == set("ABCD")
            for share, protect, extension in plan.values():
                assert (
                    share in q["fractions"]
                    and protect in q["protect"]
                    and extension in q["extensions"]
                )
