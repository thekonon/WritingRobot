/**
 * @file    motion_planner.h
 * @brief   Queue of moves with look-ahead, so both motors run with constant acceleration
 *          and don't stop at every point the ControlApp sends.
 *
 * Every Set_motors becomes a Block: the steps each motor has to make to reach the new
 * target from the previous one. Both motors start and finish a block together (the one with
 * more steps leads, the other follows in proportion, see step_generator.h).
 *
 * Speeds are speeds of the *leading* motor of a block [steps/s]; the other motor is slower
 * by its share of the steps, so the limits hold for both motors.
 *
 * For every block the planner keeps exitSpeed: how fast the block may end, so that
 *   - the speed jump of each motor at the corner to the next block stays <= maxSpeedJump,
 *   - every later block can still brake in time with the set deceleration,
 *   - the newest block ends at 0 (the robot can always stop when no more points come).
 * The step generator brakes, cruises or accelerates per step to meet these speeds, so a far
 * next point keeps the speed up and a close one makes the motors slow down in time.
 *
 * Threads: push(), reset() and freeSlots() run in the main loop; front() and pop() in the
 * step timer interrupt. A new block only ever raises exit speeds, so the interrupt may read
 * them at any time while push() updates them, without a lock.
 *
 * No HAL dependency: tested on the PC (test/test_planner.cpp).
 */
#ifndef MOTION_PLANNER_H
#define MOTION_PLANNER_H

#include <stdint.h>
#include "settings.h"

namespace motion
{

constexpr uint8_t NUM_AXES = 2;   ///< 0 = left motor (Motor_1), 1 = right motor (Motor_2)

/** Limits of each motor, in microsteps. */
struct Limits
{
	float maxVelocity;    ///< [steps/s]
	float acceleration;   ///< [steps/s^2], also used for braking
	float maxSpeedJump;   ///< [steps/s] a motor's speed may change at once at a corner
};

/** One move: the steps of both motors from the previous target to the next one. */
struct Block
{
	int32_t steps[NUM_AXES];   ///< signed: + = forward
	uint32_t length;           ///< steps of the leading motor = max |steps|
	float maxEntrySpeed;       ///< corner limit to the block before [steps/s of the leader]
	volatile float exitSpeed;  ///< how fast this block may end [steps/s of the leader]
	volatile uint32_t exitSq16;   ///< (4 exitSpeed)^2: the same for the step interrupt (integer maths)
};

/**
 * The limits in the integer units of the step interrupt: speeds as 4v (quarter steps/s), squared.
 * The Cortex-M3 divides integers in hardware but has no FPU, so the per-step maths is integer.
 */
struct StepConstants
{
	uint32_t accelSq16;   ///< (4v)^2 gained or lost per step: 16 x 2a
	uint32_t maxSq16;     ///< (4 maxVelocity)^2
	uint32_t longestStepUs;   ///< 2 / sqrt(a), rounded up: a single step from rest to rest [us]
};

/** (4 v)^2, clamped to 32 bits. */
uint32_t speedToSq16(float speed);

class Planner
{
public:
	static constexpr uint32_t CAPACITY = settings::MOTION_QUEUE_SIZE;   ///< 0_Settings: motion.queue_size
	static constexpr float MAX_VELOCITY_LIMIT = 16000.0f;   ///< (4v)^2 must fit 32 bits [steps/s]

	explicit Planner(const Limits &limits);

	/** Set the limits (maxVelocity is capped at MAX_VELOCITY_LIMIT). Only while the queue is empty;
	 *  at runtime use requestLimits(). */
	void setLimits(const Limits &limits);

	/**
	 * Change the limits at runtime (ControlApp: Set_motion). Higher limits and a lower max
	 * velocity apply at once, also while moving (the queued moves are replanned; a lower speed
	 * is reached with the set deceleration). A lower acceleration or speed jump would break the
	 * braking already planned, so it waits: no new moves are taken (freeSlots() = 0) until the
	 * queue has run empty - which always ends at rest - and update() applies it.
	 * @return false for invalid limits (not positive); nothing changes then.
	 */
	bool requestLimits(const Limits &limits);

	/** Main loop: applies limits that requestLimits() had to hold back, once the queue is empty. */
	void update();

	/** True while requested limits wait for the queue to run empty. */
	bool limitsPending() const { return m_limitsPending; }

	/** The limits that will apply: the pending ones, or else the current ones. */
	const Limits &requestedLimits() const { return m_limitsPending ? m_pendingLimits : m_limits; }
	const Limits &limits() const { return m_limits; }
	const StepConstants &stepConstants() const { return m_constants; }

	/** Forget all moves and set where the motors are now. Only while nothing runs. */
	void reset(const int32_t position[NUM_AXES]);

	/**
	 * Add a move to the absolute @p target [steps]. A target equal to the last one adds
	 * nothing but is accepted. @return false if the queue is full or new limits are pending
	 * (nothing added).
	 */
	bool push(const int32_t target[NUM_AXES]);

	/** Shift the reference of the last target, e.g. after the step counter was overwritten. */
	void shiftPosition(uint8_t axis, int32_t delta);

	/** Where the motors will be after the last queued move [steps]. */
	int32_t lastTarget(uint8_t axis) const { return m_lastTarget[axis]; }

	uint32_t count() const { return m_tail - m_head; }
	uint32_t freeSlots() const { return m_limitsPending ? 0u : CAPACITY - count(); }
	bool empty() const { return m_tail == m_head; }

	/* Step timer interrupt side ------------------------------------------------------*/

	/** Oldest block (being executed), or nullptr. */
	Block *front();

	/** Drop the oldest block once all its steps are made. */
	void pop();

private:
	void planBackward(bool full = false);
	void replanAll();
	float cornerSpeed(const Block &previous, const Block &next) const;

	Limits m_limits;
	Limits m_pendingLimits;
	bool m_limitsPending;
	StepConstants m_constants;
	Block m_blocks[CAPACITY];
	volatile uint32_t m_head;   // written by the interrupt only
	volatile uint32_t m_tail;   // written by the main loop only
	int32_t m_lastTarget[NUM_AXES];
};

} // namespace motion

#endif /* MOTION_PLANNER_H */
