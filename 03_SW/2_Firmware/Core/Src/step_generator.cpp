/**
 * @file    step_generator.cpp
 * @brief   Step pulses with constant acceleration from the planner's blocks (see step_generator.h).
 *
 * Integer maths only (the Cortex-M3 has a hardware divider but no FPU; the float version took
 * up to 56 us per step on the board). Speeds are kept as s = 4v [quarter steps/s] and
 * q = s^2 = (4v)^2, which stays exact: constant acceleration adds 16 x 2a to q per step.
 */
#include "step_generator.h"

namespace motion
{

namespace
{

constexpr uint32_t US_TIMES_8 = 8000000u;   // 2 / (v + v') s = 8e6 / (4v + 4v') us

/**
 * floor(sqrt(n)) by Newton's method from @p guess (the previous speed): the speed changes
 * little per step, so this takes one or two hardware divides.
 */
uint32_t sqrtNear(uint32_t n, uint32_t guess)
{
	if (n == 0) return 0;
	uint32_t x = guess != 0 ? guess : 1;
	// One Newton step from any x > 0 lands at or above sqrt(n); from there it falls monotonically
	x = x / 2u + (n / x) / 2u + 1u;
	for (;;)
	{
		const uint32_t y = (x + n / x) / 2u;
		if (y >= x) return x;
		x = y;
	}
}

} // namespace

StepGenerator::StepGenerator(Planner &planner)
	: m_planner(planner), m_block(nullptr), m_done(0), m_error{0, 0}, m_speedSq16(0), m_speed4(0),
	  m_moving(false)
{
}

bool StepGenerator::startBlock()
{
	m_block = m_planner.front();
	if (m_block == nullptr)
	{
		m_speedSq16 = 0;   // the last block ended at rest
		m_speed4 = 0;
		m_moving = false;
		return false;
	}
	m_done = 0;
	for (uint8_t axis = 0; axis < NUM_AXES; axis++)
	{
		m_error[axis] = static_cast<int32_t>(m_block->length / 2u);
	}
	m_moving = true;
	return true;
}

StepGenerator::Step StepGenerator::next()
{
	if (m_block == nullptr && !startBlock())
	{
		return Step{0, 0, IDLE_DELAY_US};
	}

	const Block &block = *m_block;
	const StepConstants &k = m_planner.stepConstants();
	const uint32_t exitSq = block.exitSq16;   // may rise while we run (the app added a block)
	// Room to brake after this step: q - exit^2 must stay <= 16 x 2a x (steps left)
	const uint64_t brakeRoom = static_cast<uint64_t>(k.accelSq16) * (block.length - m_done - 1u);

	const uint32_t q = m_speedSq16;
	uint32_t faster = q + k.accelSq16;
	if (faster < q || faster > k.maxSq16) faster = k.maxSq16;   // also on overflow

	uint32_t nextSq;
	if (q < k.maxSq16 && (faster <= exitSq || faster - exitSq <= brakeRoom))
	{
		nextSq = faster;                                    // accelerate
	}
	else if (q <= exitSq || q - exitSq <= brakeRoom)
	{
		nextSq = q;                                         // cruise
		if (q > k.maxSq16)                                  // max velocity was lowered: brake to it
		{
			nextSq = q - k.maxSq16 > k.accelSq16 ? q - k.accelSq16 : k.maxSq16;
		}
	}
	else
	{
		nextSq = q > k.accelSq16 ? q - k.accelSq16 : 0u;    // brake
		if (nextSq < exitSq) nextSq = exitSq;
	}
	const uint32_t nextSpeed4 = nextSq == q ? m_speed4 : sqrtNear(nextSq, m_speed4);

	// Constant acceleration over one step: it takes 2 / (v + v'). A single step from rest to
	// rest (v = v' = 0) takes 2 / sqrt(a): half accelerating, half braking.
	// Whole microseconds, rounded up: never faster than planned (at 3000 steps/s 333.3 -> 334 us)
	const uint32_t sum = m_speed4 + nextSpeed4;   // 4v + 4v'
	uint32_t delay = sum == 0 ? k.longestStepUs : (US_TIMES_8 + sum - 1u) / sum;
	if (delay > k.longestStepUs) delay = k.longestStepUs;
	if (delay > MAX_DELAY_US) delay = MAX_DELAY_US;
	if (delay < MIN_DELAY_US) delay = MIN_DELAY_US;
	m_speedSq16 = nextSq;
	m_speed4 = nextSpeed4;

	Step step{0, 0, delay};
	const int32_t length = static_cast<int32_t>(block.length);
	for (uint8_t axis = 0; axis < NUM_AXES; axis++)
	{
		const int32_t steps = block.steps[axis];
		m_error[axis] -= steps < 0 ? -steps : steps;
		if (m_error[axis] < 0)
		{
			m_error[axis] += length;
			step.stepMask |= static_cast<uint8_t>(1u << axis);
		}
		if (steps > 0) step.forwardMask |= static_cast<uint8_t>(1u << axis);
	}

	m_done++;
	if (m_done >= block.length)
	{
		m_planner.pop();
		m_block = nullptr;   // the next call continues with the next block at this speed
	}
	return step;
}

} // namespace motion
