/**
 * @file    motion_planner.cpp
 * @brief   Queue of moves with look-ahead (see motion_planner.h).
 */
#include "motion_planner.h"

#include <atomic>
#include <math.h>

namespace motion
{

static_assert((Planner::CAPACITY & (Planner::CAPACITY - 1)) == 0, "queue size must be a power of 2");

namespace
{

constexpr uint32_t INDEX_MASK = Planner::CAPACITY - 1;

inline uint32_t absSteps(int32_t steps)
{
	return steps < 0 ? static_cast<uint32_t>(-static_cast<int64_t>(steps)) : static_cast<uint32_t>(steps);
}

inline float minf(float a, float b) { return a < b ? a : b; }
inline float absf(float a) { return a < 0.0f ? -a : a; }

/* The compiler must not move the block's fields past the index update that publishes it. */
inline void publishBarrier() { std::atomic_signal_fence(std::memory_order_seq_cst); }

} // namespace

uint32_t speedToSq16(float speed)
{
	const float square = 16.0f * speed * speed;
	return square >= 4294967040.0f ? 0xFFFFFFFFu : static_cast<uint32_t>(square);
}

Planner::Planner(const Limits &limits)
	: m_limits(), m_constants(), m_blocks{}, m_head(0), m_tail(0), m_lastTarget{0, 0}
{
	setLimits(limits);
}

void Planner::setLimits(const Limits &limits)
{
	m_limits = limits;
	if (m_limits.maxVelocity > MAX_VELOCITY_LIMIT) m_limits.maxVelocity = MAX_VELOCITY_LIMIT;
	m_constants.accelSq16 = static_cast<uint32_t>(32.0f * m_limits.acceleration + 0.5f);
	m_constants.maxSq16 = speedToSq16(m_limits.maxVelocity);
	const float longest = ceilf(2.0e6f / sqrtf(m_limits.acceleration));
	m_constants.longestStepUs = longest > 65535.0f ? 65535u : static_cast<uint32_t>(longest);
}

void Planner::reset(const int32_t position[NUM_AXES])
{
	m_tail = m_head;
	for (uint8_t axis = 0; axis < NUM_AXES; axis++)
	{
		m_lastTarget[axis] = position[axis];
	}
}

bool Planner::push(const int32_t target[NUM_AXES])
{
	if (count() >= CAPACITY) return false;

	const uint32_t tail = m_tail;
	Block &block = m_blocks[tail & INDEX_MASK];
	uint32_t length = 0;
	for (uint8_t axis = 0; axis < NUM_AXES; axis++)
	{
		block.steps[axis] = target[axis] - m_lastTarget[axis];
		const uint32_t steps = absSteps(block.steps[axis]);
		if (steps > length) length = steps;
	}
	if (length == 0) return true;   // already there (or heading there): nothing to queue

	block.length = length;
	block.exitSpeed = 0.0f;   // the newest block always ends at rest
	block.exitSq16 = 0;
	// After an empty queue the motors start from rest, so the corner limit is irrelevant
	block.maxEntrySpeed = empty() ? 0.0f : cornerSpeed(m_blocks[(tail - 1) & INDEX_MASK], block);

	publishBarrier();
	m_tail = tail + 1;   // now the step interrupt may start it
	for (uint8_t axis = 0; axis < NUM_AXES; axis++)
	{
		m_lastTarget[axis] = target[axis];
	}

	planBackward();
	return true;
}

void Planner::shiftPosition(uint8_t axis, int32_t delta)
{
	if (axis < NUM_AXES) m_lastTarget[axis] += delta;
}

Block *Planner::front()
{
	return empty() ? nullptr : &m_blocks[m_head & INDEX_MASK];
}

void Planner::pop()
{
	if (!empty()) m_head = m_head + 1;
}

/**
 * From the newest block back to the oldest: each block may end only as fast as
 *   - the corner to the next block allows (next.maxEntrySpeed), and
 *   - the next block can still brake from, to its own exit speed (v^2 = v_exit^2 + 2 a s).
 * A new block only raises these speeds, so the walk stops where nothing changes any more.
 */
void Planner::planBackward()
{
	const uint32_t head = m_head;   // the interrupt may pop meanwhile; a stale block is harmless
	const uint32_t newest = m_tail - 1;
	const float twoA = 2.0f * m_limits.acceleration;

	float next = 0.0f;   // exit speed of the block being visited
	uint32_t index = m_tail;
	while (index != head)
	{
		index--;
		Block &block = m_blocks[index & INDEX_MASK];
		if (index != newest && block.exitSpeed == next) break;   // the rest is up to date
		block.exitSq16 = speedToSq16(next);   // only rises, like exitSpeed
		block.exitSpeed = next;
		const float brakeFrom = sqrtf(next * next + twoA * static_cast<float>(block.length));
		next = minf(block.maxEntrySpeed, brakeFrom);   // = exit speed of the block before
	}
}

/**
 * Fastest leading-motor speed at the corner between two blocks. Motor k runs at
 * v * steps[k] / length in a block, so passing the corner at v changes its speed by
 * v * |u_prev[k] - u_next[k]|. That must stay within maxSpeedJump for both motors.
 * Straight on (same direction and ratio): no limit but maxVelocity.
 */
float Planner::cornerSpeed(const Block &previous, const Block &next) const
{
	float worst = 0.0f;
	for (uint8_t axis = 0; axis < NUM_AXES; axis++)
	{
		const float before = static_cast<float>(previous.steps[axis]) / static_cast<float>(previous.length);
		const float after = static_cast<float>(next.steps[axis]) / static_cast<float>(next.length);
		const float change = absf(before - after);
		if (change > worst) worst = change;
	}
	float speed = m_limits.maxVelocity;
	if (worst * speed > m_limits.maxSpeedJump) speed = m_limits.maxSpeedJump / worst;
	return speed;
}

} // namespace motion
