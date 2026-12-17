/**
 * @file    step_generator.h
 * @brief   Turns the planner's blocks into step pulses with a variable timer period.
 *
 * The step timer interrupt asks next() for the next step: which motors step, their
 * direction, and how long after the previous step it is due. The timer period is then set
 * to that delay, so the pulse rate follows the speed exactly instead of a fixed grid.
 *
 * Per step of the leading motor the generator decides, from the current speed v, the steps
 * left in the block and the block's exit speed (in integers, see StepConstants: 4v and (4v)^2,
 * so the interrupt needs no software floating point; one hardware divide per step):
 *   accelerate   if it can still brake to the exit speed afterwards,
 *   cruise       at max velocity (or if accelerating would overshoot the braking point),
 *   brake        otherwise (constant deceleration to the exit speed).
 * With constant acceleration a over one step: v'^2 = v^2 +- 2a, and the step takes exactly
 * 2 / (v + v') seconds. Because the decision is made per step, a block the ControlApp adds
 * while the motors are already braking for the end of the queue lets them speed up again.
 *
 * The follower motor steps in proportion (Bresenham), so both motors end the block together.
 *
 * No HAL dependency: tested on the PC (test/test_planner.cpp).
 */
#ifndef STEP_GENERATOR_H
#define STEP_GENERATOR_H

#include <stdint.h>
#include "motion_planner.h"

namespace motion
{

class StepGenerator
{
public:
	struct Step
	{
		uint8_t stepMask;      ///< bit k: motor k makes a step
		uint8_t forwardMask;   ///< bit k: motor k turns forward (only meaningful with its step bit)
		uint32_t delayUs;      ///< time from the previous step to this one [us]
	};

	static constexpr uint32_t IDLE_DELAY_US = 1000;   ///< how often an idle timer looks for work
	static constexpr uint32_t MIN_DELAY_US = 50;      ///< interrupt load limit (20 kHz)
	static constexpr uint32_t MAX_DELAY_US = 65535;   ///< 16-bit timer at 1 MHz

	explicit StepGenerator(Planner &planner);

	/** Plan the next step. stepMask = 0 and delayUs = IDLE_DELAY_US when there is nothing to do. */
	Step next();

	/** True while a block is being executed. */
	bool isMoving() const { return m_moving; }

	/** Current speed of the leading motor [steps/s]. */
	float speed() const { return 0.25f * static_cast<float>(m_speed4); }

private:
	bool startBlock();

	Planner &m_planner;
	Block *m_block;
	uint32_t m_done;                 // leading steps made in m_block
	int32_t m_error[NUM_AXES];       // Bresenham error per motor
	uint32_t m_speedSq16;            // (4v)^2 of the leading motor after the last step, exact
	uint32_t m_speed4;               // 4v = floor(sqrt(m_speedSq16))
	volatile bool m_moving;
};

} // namespace motion

#endif /* STEP_GENERATOR_H */
