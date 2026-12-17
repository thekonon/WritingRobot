/**
 * @file    motion_wrap.h
 * @brief   Shortest way to a target angle, across 0 and below it.
 *
 * The ControlApp sends arm angles wrapped to one turn: 0 .. stepsPerTurn-1 steps
 * (it keeps angles in [0, 2*pi)). Taken literally, an arm at step 5 asked for 9595
 * (= -5, with 9600 steps per turn) would turn almost a full revolution backwards.
 * nearestTarget() instead picks the absolute target that means the same angle and is
 * closest to where the motor is heading, so it moves -10 steps to -5. The motor's own
 * step counter is not wrapped: it can go below 0 and past one turn.
 *
 * No HAL dependency: tested on the PC (test/test_motion.cpp).
 */
#ifndef MOTION_WRAP_H
#define MOTION_WRAP_H

#include <stdint.h>

namespace motion
{

/**
 * @param reference      where the motor is or is heading (its current target) [steps]
 * @param wrappedTarget  requested angle in steps; any value, taken modulo stepsPerTurn
 * @param stepsPerTurn   steps for one full arm turn (> 0)
 * @return the absolute target equal to wrappedTarget modulo stepsPerTurn and nearest to
 *         @p reference: the move is in (-stepsPerTurn/2, +stepsPerTurn/2]. Exactly half a
 *         turn goes forward.
 */
int32_t nearestTarget(int32_t reference, int32_t wrappedTarget, int32_t stepsPerTurn);

} // namespace motion

#endif /* MOTION_WRAP_H */
