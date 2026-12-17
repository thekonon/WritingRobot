/**
 * @file    motion_wrap.cpp
 * @brief   Shortest way to a target angle, across 0 and below it (see motion_wrap.h).
 */
#include "motion_wrap.h"

namespace motion
{

int32_t nearestTarget(int32_t reference, int32_t wrappedTarget, int32_t stepsPerTurn)
{
	if (stepsPerTurn <= 0) return wrappedTarget;   // no wrapping defined: take it literally

	const int64_t turn = stepsPerTurn;

	/* Move from the reference's angle to the target's angle, in [0, turn). 64-bit, so
	 * references far from 0 can't overflow. */
	int64_t delta = (static_cast<int64_t>(wrappedTarget) - reference) % turn;
	if (delta < 0) delta += turn;

	/* Take the shorter way: (-turn/2, +turn/2]. */
	if (2 * delta > turn) delta -= turn;

	return static_cast<int32_t>(reference + delta);
}

} // namespace motion
