/**
 * PC tests of the motion planner (motion_planner.h) and the step generator (step_generator.h):
 * constant acceleration, max velocity, look-ahead over the queue (keep the speed towards far
 * points, slow down in time for close ones), corners, and the follower motor.
 *
 * The generator is run like the step timer interrupt does: every next() is one timer period
 * of delayUs. Times below are sums of those delays, i.e. what the motors would see.
 *
 * Build and run (from 03_SW/2_Firmware/test):
 *   cmake -S . -B build -G "MinGW Makefiles" && cmake --build build && build/planner_tests
 */
#include "unity.h"

#include <math.h>
#include <stdint.h>
#include <vector>

#include "a4988.h"
#include "motion_planner.h"
#include "motion_wrap.h"
#include "step_generator.h"

using motion::Limits;
using motion::Planner;
using motion::StepGenerator;

/* The limits of 0_Settings/settings.yaml at the time of writing; fixed here so the expected
 * times below don't change with the settings. */
constexpr float V_MAX = 3000.0f;   // steps/s
constexpr float ACCEL = 20000.0f;  // steps/s^2
constexpr float JUMP = 200.0f;     // steps/s
const Limits LIMITS = {V_MAX, ACCEL, JUMP};

/* Delays are whole microseconds, rounded up: 333.3 us -> 334 us = 2994 steps/s at V_MAX. */
constexpr double CRUISE = 1e6 / 334.0;

/** What the motors did during a run. */
struct Trace
{
	std::vector<uint32_t> delayUs;   // per leading step: time since the step before
	std::vector<uint8_t> mask;       // which motors stepped
	std::vector<uint8_t> forward;
	int32_t position[2] = {0, 0};

	size_t steps() const { return delayUs.size(); }
	double timeS(size_t from = 0, size_t to = SIZE_MAX) const
	{
		double sum = 0.0;
		for (size_t i = from; i < delayUs.size() && i < to; i++) sum += delayUs[i];
		return sum * 1e-6;
	}
	/** Average speed of the leading motor over step i [steps/s]. */
	double speed(size_t i) const { return 1e6 / delayUs[i]; }
	double maxSpeed() const
	{
		double top = 0.0;
		for (size_t i = 0; i < steps(); i++) top = speed(i) > top ? speed(i) : top;
		return top;
	}
	double minSpeed(size_t from, size_t to) const
	{
		double low = 1e30;
		for (size_t i = from; i < to && i < steps(); i++) low = speed(i) < low ? speed(i) : low;
		return low;
	}
};

/** Run the generator until it is idle or @p maxSteps steps were made. */
static void run(StepGenerator &generator, Trace &trace, size_t maxSteps = 1000000)
{
	while (trace.steps() < maxSteps)
	{
		const StepGenerator::Step step = generator.next();
		if (step.stepMask == 0) return;   // idle
		trace.delayUs.push_back(step.delayUs);
		trace.mask.push_back(step.stepMask);
		trace.forward.push_back(step.forwardMask);
		for (uint8_t axis = 0; axis < 2; axis++)
		{
			if (step.stepMask & (1u << axis)) trace.position[axis] += (step.forwardMask & (1u << axis)) ? 1 : -1;
		}
	}
}

static void push(Planner &planner, int32_t left, int32_t right)
{
	const int32_t target[2] = {left, right};
	TEST_ASSERT_TRUE(planner.push(target));
}

static void startAt(Planner &planner, int32_t left, int32_t right)
{
	const int32_t position[2] = {left, right};
	planner.reset(position);
}

/** Times [s] of a trapezoid / triangle from rest to rest over @p length steps. */
static double restToRestTime(double length)
{
	const double rampSteps = V_MAX * V_MAX / (2.0 * ACCEL);   // 225
	if (length >= 2.0 * rampSteps) return length / V_MAX + V_MAX / ACCEL;
	return 2.0 * sqrt(length / ACCEL);
}

void setUp() {}
void tearDown() {}

/* ------------------------------------------------------------ one move */

void test_long_move_ramps_up_cruises_at_max_velocity_and_ramps_down()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 6000, 0);
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(6000, trace.position[0]);
	TEST_ASSERT_EQUAL_INT32(0, trace.position[1]);
	// 225 steps up (0.15 s), 5550 at 3000 steps/s, 225 down: 2.15 s
	TEST_ASSERT_DOUBLE_WITHIN(0.002 * 2.15, restToRestTime(6000), trace.timeS());
	TEST_ASSERT_TRUE(trace.maxSpeed() <= V_MAX);
	TEST_ASSERT_TRUE(trace.minSpeed(230, 5770) >= CRUISE);   // cruising
}

void test_acceleration_is_constant()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 6000, 0);
	Trace trace;
	run(generator, trace);

	// With constant acceleration a, step k is reached at t = sqrt(2 k / a)...
	for (size_t k = 1; k <= 225; k++)
	{
		const double expected = sqrt(2.0 * k / ACCEL);
		TEST_ASSERT_DOUBLE_WITHIN(0.002 * expected + 20e-6, expected, trace.timeS(0, k));
	}
	// ...and braking is the mirror image: the last k steps take sqrt(2 k / a)
	const size_t n = trace.steps();
	for (size_t k = 1; k <= 225; k++)
	{
		const double expected = sqrt(2.0 * k / ACCEL);
		TEST_ASSERT_DOUBLE_WITHIN(0.002 * expected + 20e-6, expected, trace.timeS(n - k));
	}
}

void test_short_move_never_reaches_max_velocity()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 100, 0);
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(100, trace.position[0]);
	// Triangle: accelerate 50 steps, brake 50: 2 sqrt(100 / a) = 141 ms, peak sqrt(a 100) = 1414 steps/s
	TEST_ASSERT_DOUBLE_WITHIN(0.002 * 0.1414, restToRestTime(100), trace.timeS());
	TEST_ASSERT_DOUBLE_WITHIN(30.0, sqrt(ACCEL * 100.0), trace.maxSpeed());
}

void test_single_step_and_backwards()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, -1, 0);
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(-1, trace.position[0]);
	TEST_ASSERT_EQUAL_UINT32(1, trace.steps());
	TEST_ASSERT_EQUAL_UINT8(0, trace.forward[0] & 1u);
	// Half a step up, half down: 2 / sqrt(a) = 14.1 ms
	TEST_ASSERT_UINT32_WITHIN(2, 14142, trace.delayUs[0]);
}

void test_idle_generator_waits_for_work()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	const StepGenerator::Step step = generator.next();
	TEST_ASSERT_EQUAL_UINT8(0, step.stepMask);
	TEST_ASSERT_EQUAL_UINT32(StepGenerator::IDLE_DELAY_US, step.delayUs);
	TEST_ASSERT_FALSE(generator.isMoving());
}

/* ------------------------------------------------------------ look-ahead */

void test_far_points_in_a_line_keep_full_speed_between_them()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	for (int32_t i = 1; i <= 10; i++) push(planner, 600 * i, 300 * i);
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(6000, trace.position[0]);
	TEST_ASSERT_EQUAL_INT32(3000, trace.position[1]);
	// Exactly as fast as one move of 6000: no slowing down at the 9 points in between
	TEST_ASSERT_DOUBLE_WITHIN(0.002 * 2.15, restToRestTime(6000), trace.timeS());
	TEST_ASSERT_TRUE(trace.minSpeed(230, 5770) >= CRUISE);
}

void test_close_points_at_the_end_make_it_slow_down_in_time()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	// 20 points 10 steps apart: the motor must start braking 10 points before the last one
	for (int32_t i = 1; i <= 20; i++) push(planner, 10 * i, 0);
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(200, trace.position[0]);
	// Same as one move of 200 steps: up to 2000 steps/s and back to rest, 0.2 s
	TEST_ASSERT_DOUBLE_WITHIN(0.002 * 0.2, restToRestTime(200), trace.timeS());
	TEST_ASSERT_DOUBLE_WITHIN(40.0, sqrt(ACCEL * 200.0), trace.maxSpeed());
	TEST_ASSERT_TRUE(trace.speed(trace.steps() - 1) < 300.0);   // last step: nearly stopped
}

void test_planned_exit_speeds()
{
	Planner planner(LIMITS);
	push(planner, 1000, 0);
	push(planner, 2000, 0);
	push(planner, 2010, 0);

	motion::Block *first = planner.front();
	TEST_ASSERT_NOT_NULL(first);
	// Straight on, and the 10-step block can stop from sqrt(2 a 10) = 632 steps/s:
	// the middle block may end at 632, the first one at full speed, the newest at rest
	TEST_ASSERT_DOUBLE_WITHIN(0.5, V_MAX, first->exitSpeed);
	planner.pop();
	TEST_ASSERT_DOUBLE_WITHIN(0.5, sqrt(2.0 * ACCEL * 10.0), planner.front()->exitSpeed);
	planner.pop();
	TEST_ASSERT_EQUAL_FLOAT(0.0f, planner.front()->exitSpeed);
}

void test_point_added_while_braking_speeds_up_again()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 3000, 0);
	Trace trace;
	run(generator, trace, 2900);   // braking for the end of the queue started at 2775

	const double braking = trace.speed(trace.steps() - 1);
	TEST_ASSERT_TRUE(braking < V_MAX * 0.8);

	push(planner, 6000, 0);       // the app sends the next point late
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(6000, trace.position[0]);
	// It never stopped and went back up to full speed
	TEST_ASSERT_TRUE(trace.minSpeed(300, 5700) >= braking * 0.99);
	TEST_ASSERT_TRUE(trace.minSpeed(3300, 5700) >= CRUISE);
}

/* ------------------------------------------------------------ corners */

void test_reversal_slows_down_to_half_the_speed_jump()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 3000, 0);
	push(planner, 0, 0);   // back: the motor's speed changes by 2 v at the turn
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(0, trace.position[0]);
	TEST_ASSERT_EQUAL_UINT32(6000, trace.steps());
	TEST_ASSERT_EQUAL_UINT8(1, trace.forward[2999] & 1u);
	TEST_ASSERT_EQUAL_UINT8(0, trace.forward[3000] & 1u);
	// At the turn: v <= JUMP / 2 = 100 steps/s on both sides (so the speed jumps by <= 200)
	const double atTurn = sqrt(100.0 * 100.0 + 2.0 * ACCEL);   // one step away from the turn
	TEST_ASSERT_TRUE(trace.speed(2999) <= (atTurn + 100.0) / 2.0 * 1.01);
	TEST_ASSERT_TRUE(trace.speed(3000) <= (atTurn + 100.0) / 2.0 * 1.01);
}

void test_right_angle_corner_is_limited_by_the_speed_jump()
{
	Planner planner(LIMITS);
	push(planner, 3000, 0);
	push(planner, 3000, 3000);   // left motor stops, right one starts: both jump by v
	TEST_ASSERT_DOUBLE_WITHIN(0.5, JUMP, planner.front()->exitSpeed);
}

void test_gentle_bend_keeps_most_of_the_speed()
{
	Planner planner(LIMITS);
	push(planner, 1000, 1000);
	push(planner, 2000, 1950);   // the right motor slows from v to 0.95 v: a jump of 0.05 v
	// 0.05 v <= 200  ->  v <= 4000, so max velocity is the limit
	TEST_ASSERT_DOUBLE_WITHIN(0.5, V_MAX, planner.front()->exitSpeed);
}

void test_follower_motor_steps_in_proportion_and_both_arrive_together()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 1000, -400);
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(1000, trace.position[0]);
	TEST_ASSERT_EQUAL_INT32(-400, trace.position[1]);
	TEST_ASSERT_EQUAL_UINT32(1000, trace.steps());   // the leading motor steps every time
	size_t followerSteps = 0, gap = 0, longestGap = 0;
	for (size_t i = 0; i < trace.steps(); i++)
	{
		TEST_ASSERT_TRUE(trace.mask[i] & 1u);
		if (trace.mask[i] & 2u)
		{
			followerSteps++;
			TEST_ASSERT_EQUAL_UINT8(0, trace.forward[i] & 2u);
			gap = 0;
		}
		else if (++gap > longestGap)
		{
			longestGap = gap;
		}
	}
	TEST_ASSERT_EQUAL_UINT32(400, followerSteps);
	TEST_ASSERT_TRUE(longestGap <= 2);   // 2 of 5 leading steps: evenly spread
}

/* ------------------------------------------------------------ the queue */

void test_queue_full_and_free_slots()
{
	Planner planner(LIMITS);
	TEST_ASSERT_EQUAL_UINT32(Planner::CAPACITY, planner.freeSlots());
	for (int32_t i = 1; i <= static_cast<int32_t>(Planner::CAPACITY); i++) push(planner, i, 0);
	TEST_ASSERT_EQUAL_UINT32(0, planner.freeSlots());
	const int32_t more[2] = {1000, 0};
	TEST_ASSERT_FALSE(planner.push(more));
	TEST_ASSERT_EQUAL_INT32(static_cast<int32_t>(Planner::CAPACITY), planner.lastTarget(0));

	planner.pop();
	TEST_ASSERT_EQUAL_UINT32(1, planner.freeSlots());
}

void test_point_equal_to_the_last_one_adds_nothing()
{
	Planner planner(LIMITS);
	startAt(planner, 5, 7);
	push(planner, 5, 7);
	TEST_ASSERT_TRUE(planner.empty());
}

void test_limits_hold_on_a_random_path()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	uint32_t seed = 12345;
	auto random = [&seed](int32_t range) {
		seed = seed * 1103515245u + 12345u;
		return static_cast<int32_t>((seed >> 8) % (2u * range + 1u)) - range;
	};
	int32_t left = 0, right = 0;
	Trace trace;
	for (int i = 0; i < 300; i++)
	{
		// Keep the queue topped up, as the app does with Status_queue
		left += random(400);
		right += random(400);
		const int32_t target[2] = {left, right};
		while (!planner.push(target)) run(generator, trace, trace.steps() + 50);
	}
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(left, trace.position[0]);
	TEST_ASSERT_EQUAL_INT32(right, trace.position[1]);
	TEST_ASSERT_TRUE(trace.maxSpeed() <= V_MAX);
	TEST_ASSERT_TRUE(trace.speed(trace.steps() - 1) < 300.0);   // ends at rest
}

/* ------------------------------------------------------------ with the A4988 and the wrap */

void test_motors_at_5_steps_go_below_0_through_the_planner()
{
	constexpr int32_t TURN = 12000;   // 200 x 16 x 3.75
	GPIO_TypeDef port;
	A4988 left(&port, 1u << 0, &port, 1u << 1);
	A4988 right(&port, 1u << 2, &port, 1u << 3);
	left.setSteps(5);
	right.setSteps(5);

	Planner planner(LIMITS);
	StepGenerator generator(planner);
	startAt(planner, 5, 5);
	// The app sends -5 as 11995 (wrapped to one turn); the firmware takes the short way
	const int32_t target[2] = {motion::nearestTarget(planner.lastTarget(0), TURN - 5, TURN),
	                           motion::nearestTarget(planner.lastTarget(1), 20, TURN)};
	TEST_ASSERT_TRUE(planner.push(target));

	// What the step interrupt in main.cpp does
	StepGenerator::Step pending = {0, 0, 0};
	for (int i = 0; i < 100; i++)
	{
		if (pending.stepMask & 1u) left.beginStep();
		if (pending.stepMask & 2u) right.beginStep();
		pending = generator.next();
		left.endStep();
		right.endStep();
		if (pending.stepMask & 1u) left.setDirection(pending.forwardMask & 1u);
		if (pending.stepMask & 2u) right.setDirection(pending.forwardMask & 2u);
	}

	TEST_ASSERT_EQUAL_INT32(-5, left.getSteps());
	TEST_ASSERT_EQUAL_INT32(20, right.getSteps());
	TEST_ASSERT_EQUAL_UINT32(0, port.ODR & (1u << 1));   // left DIR low = backward
	TEST_ASSERT_EQUAL_UINT32(0, port.ODR & ((1u << 0) | (1u << 2)));   // STEP pins low again
}

/* ------------------------------------------------------------ integer limits (step interrupt maths) */

void test_max_velocity_is_capped_where_the_integer_maths_ends()
{
	Planner planner({50000.0f, 200000.0f, 200.0f});
	TEST_ASSERT_EQUAL_FLOAT(Planner::MAX_VELOCITY_LIMIT, planner.limits().maxVelocity);
	StepGenerator generator(planner);
	push(planner, 100000, 0);
	Trace trace;
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(100000, trace.position[0]);
	TEST_ASSERT_TRUE(trace.maxSpeed() <= Planner::MAX_VELOCITY_LIMIT);
	TEST_ASSERT_TRUE(trace.minSpeed(1000, 99000) >= 1e6 / 63.0);   // 62.5 us rounded up
}

void test_very_long_move_does_not_overflow()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 3000000, -1500000);   // 250 arm turns: brake room 640000 x 3e6 needs 64 bits
	Trace trace;
	run(generator, trace, 10000000);

	TEST_ASSERT_EQUAL_INT32(3000000, trace.position[0]);
	TEST_ASSERT_EQUAL_INT32(-1500000, trace.position[1]);
	TEST_ASSERT_DOUBLE_WITHIN(0.003 * 1000.15, restToRestTime(3000000), trace.timeS());
}

void test_speed_is_reported_while_cruising()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 2000, 0);
	Trace trace;
	run(generator, trace, 1000);
	TEST_ASSERT_TRUE(generator.isMoving());
	TEST_ASSERT_FLOAT_WITHIN(1.0f, V_MAX, generator.speed());
	run(generator, trace);
	generator.next();   // idle again
	TEST_ASSERT_FALSE(generator.isMoving());
	TEST_ASSERT_EQUAL_FLOAT(0.0f, generator.speed());
}

void test_integer_exit_speed_follows_the_planned_one()
{
	Planner planner(LIMITS);
	push(planner, 1000, 0);
	push(planner, 2000, 0);
	push(planner, 2010, 0);
	for (int i = 0; i < 3; i++)
	{
		const motion::Block *block = planner.front();
		const double expected = 16.0 * block->exitSpeed * block->exitSpeed;
		TEST_ASSERT_DOUBLE_WITHIN(expected * 1e-6 + 1.0, expected, static_cast<double>(block->exitSq16));
		planner.pop();
	}
	TEST_ASSERT_EQUAL_UINT32(motion::speedToSq16(V_MAX), 16u * 3000u * 3000u);
	TEST_ASSERT_EQUAL_UINT32(0xFFFFFFFFu, motion::speedToSq16(1e6f));   // clamped, no overflow
}

void test_gentle_acceleration_and_long_single_steps()
{
	// a = 100 steps/s^2: one step from rest to rest takes 2 / sqrt(100) = 0.2 s
	Planner planner({3000.0f, 100.0f, 200.0f});
	StepGenerator generator(planner);
	push(planner, 1, 0);
	Trace trace;
	run(generator, trace);
	TEST_ASSERT_EQUAL_UINT32(1, trace.steps());
	TEST_ASSERT_EQUAL_UINT32(StepGenerator::MAX_DELAY_US, trace.delayUs[0]);   // 200 ms > 16-bit timer
}

void test_reset_forgets_queued_moves()
{
	Planner planner(LIMITS);
	push(planner, 100, 100);
	push(planner, 200, 300);
	startAt(planner, -7, 9);
	TEST_ASSERT_TRUE(planner.empty());
	TEST_ASSERT_EQUAL_INT32(-7, planner.lastTarget(0));
	TEST_ASSERT_EQUAL_INT32(9, planner.lastTarget(1));
	planner.shiftPosition(0, 10);
	push(planner, 3, 9);   // from -7 + 10 = 3: nothing to do
	TEST_ASSERT_TRUE(planner.empty());
}

void test_inverted_motor_steps_with_dir_high_for_backward()
{
	GPIO_TypeDef port;
	A4988 motor(&port, 1u << 0, &port, 1u << 1, true);   // mirrored motor
	motor.setDirection(false);
	TEST_ASSERT_EQUAL_UINT32(1u << 1, port.ODR & (1u << 1));   // DIR high = backward when inverted
	motor.beginStep();
	TEST_ASSERT_EQUAL_UINT32(1u << 0, port.ODR & (1u << 0));   // STEP high
	TEST_ASSERT_EQUAL_INT32(-1, motor.getSteps());
	motor.endStep();
	TEST_ASSERT_EQUAL_UINT32(0, port.ODR & (1u << 0));
}

/* ------------------------------------------------------------ limits changed at runtime (Set_motion) */

void test_new_limits_apply_at_once_when_idle()
{
	Planner planner(LIMITS);
	TEST_ASSERT_TRUE(planner.requestLimits({1000.0f, 5000.0f, 100.0f}));
	TEST_ASSERT_FALSE(planner.limitsPending());
	TEST_ASSERT_EQUAL_FLOAT(1000.0f, planner.limits().maxVelocity);
	TEST_ASSERT_EQUAL_UINT32(32u * 5000u, planner.stepConstants().accelSq16);

	StepGenerator generator(planner);
	push(planner, 3000, 0);
	Trace trace;
	run(generator, trace);
	// 1000 steps/s, 5000 steps/s^2: 3000 / 1000 + 1000 / 5000 = 3.2 s
	TEST_ASSERT_DOUBLE_WITHIN(0.005 * 3.2, 3.2 - sqrt(2.0 / 5000.0), trace.timeS() - trace.delayUs[0] * 1e-6);
	TEST_ASSERT_TRUE(trace.maxSpeed() <= 1000.0);
}

void test_invalid_limits_are_refused()
{
	Planner planner(LIMITS);
	TEST_ASSERT_FALSE(planner.requestLimits({0.0f, 20000.0f, 200.0f}));
	TEST_ASSERT_FALSE(planner.requestLimits({3000.0f, -1.0f, 200.0f}));
	TEST_ASSERT_EQUAL_FLOAT(V_MAX, planner.limits().maxVelocity);
	TEST_ASSERT_EQUAL_FLOAT(ACCEL, planner.limits().acceleration);
}

void test_higher_limits_apply_while_moving_and_raise_the_plan()
{
	Planner planner(LIMITS);
	push(planner, 1000, 0);
	push(planner, 2000, 0);
	push(planner, 2010, 0);
	TEST_ASSERT_TRUE(planner.requestLimits({4000.0f, 2.0f * ACCEL, JUMP}));
	TEST_ASSERT_FALSE(planner.limitsPending());
	TEST_ASSERT_EQUAL_UINT32(Planner::CAPACITY - 3, planner.freeSlots());
	planner.pop();
	// The middle block may now end at sqrt(2 x 40000 x 10) = 894 instead of 632 steps/s
	TEST_ASSERT_DOUBLE_WITHIN(0.5, sqrt(2.0 * 2.0 * ACCEL * 10.0), planner.front()->exitSpeed);
}

void test_lower_acceleration_waits_until_the_queue_ran_empty()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 3000, 0);
	TEST_ASSERT_TRUE(planner.requestLimits({V_MAX, ACCEL / 4.0f, JUMP}));
	TEST_ASSERT_TRUE(planner.limitsPending());
	TEST_ASSERT_EQUAL_FLOAT(ACCEL / 4.0f, planner.requestedLimits().acceleration);
	TEST_ASSERT_EQUAL_UINT32(0, planner.freeSlots());   // the app is told to wait
	const int32_t more[2] = {6000, 0};
	TEST_ASSERT_FALSE(planner.push(more));

	Trace first;
	run(generator, first);   // the queued move still runs with the old limits, to rest
	TEST_ASSERT_DOUBLE_WITHIN(0.002 * 1.15, restToRestTime(3000), first.timeS());
	TEST_ASSERT_EQUAL_FLOAT(ACCEL, planner.limits().acceleration);

	planner.update();   // main loop: queue empty -> apply
	TEST_ASSERT_FALSE(planner.limitsPending());
	TEST_ASSERT_EQUAL_FLOAT(ACCEL / 4.0f, planner.limits().acceleration);
	TEST_ASSERT_EQUAL_UINT32(Planner::CAPACITY, planner.freeSlots());

	push(planner, 6000, 0);
	Trace second;
	run(generator, second);
	// 3000 / 3000 + 3000 / 5000 = 1.6 s with the new acceleration
	TEST_ASSERT_DOUBLE_WITHIN(0.005 * 1.6, 1.6, second.timeS());
}

void test_update_without_a_pending_change_does_nothing()
{
	Planner planner(LIMITS);
	push(planner, 100, 0);
	planner.update();
	TEST_ASSERT_EQUAL_UINT32(1, planner.count());
	TEST_ASSERT_EQUAL_FLOAT(V_MAX, planner.limits().maxVelocity);
}

void test_newer_request_replaces_a_pending_one()
{
	Planner planner(LIMITS);
	push(planner, 100, 0);
	planner.requestLimits({V_MAX, 1000.0f, JUMP});
	planner.requestLimits({V_MAX, 2000.0f, JUMP});
	TEST_ASSERT_EQUAL_FLOAT(2000.0f, planner.requestedLimits().acceleration);
	planner.requestLimits({V_MAX, ACCEL, JUMP});   // back to the current ones: nothing to wait for
	TEST_ASSERT_FALSE(planner.limitsPending());
}

void test_lower_max_velocity_slows_down_smoothly_while_moving()
{
	Planner planner(LIMITS);
	StepGenerator generator(planner);
	push(planner, 6000, 0);
	Trace trace;
	run(generator, trace, 1000);   // cruising at 3000
	TEST_ASSERT_TRUE(planner.requestLimits({1500.0f, ACCEL, JUMP}));
	TEST_ASSERT_FALSE(planner.limitsPending());   // applies at once
	run(generator, trace);

	TEST_ASSERT_EQUAL_INT32(6000, trace.position[0]);
	// Braking from 3000 to 1500 at a: (3000^2 - 1500^2) / 2a = 169 steps, no faster than before
	for (size_t i = 1000; i < 1169; i++) TEST_ASSERT_TRUE(trace.speed(i) <= trace.speed(i - 1) + 1.0);
	TEST_ASSERT_TRUE(trace.speed(1100) > 1600.0);   // gradually, not at once
	TEST_ASSERT_TRUE(trace.minSpeed(1200, 5800) >= 1495.0);
	TEST_ASSERT_TRUE(trace.maxSpeed() <= V_MAX);
	double top = 0;
	for (size_t i = 1200; i < trace.steps(); i++) top = trace.speed(i) > top ? trace.speed(i) : top;
	TEST_ASSERT_TRUE(top <= 1500.0);
}

void test_higher_max_velocity_speeds_up_while_moving()
{
	Planner planner({1500.0f, ACCEL, JUMP});
	StepGenerator generator(planner);
	push(planner, 6000, 0);
	Trace trace;
	run(generator, trace, 500);
	TEST_ASSERT_TRUE(planner.requestLimits(LIMITS));
	run(generator, trace);
	TEST_ASSERT_TRUE(trace.minSpeed(1000, 5000) >= CRUISE);   // went up to the new 3000
}

int main()
{
	UNITY_BEGIN();
	RUN_TEST(test_long_move_ramps_up_cruises_at_max_velocity_and_ramps_down);
	RUN_TEST(test_acceleration_is_constant);
	RUN_TEST(test_short_move_never_reaches_max_velocity);
	RUN_TEST(test_single_step_and_backwards);
	RUN_TEST(test_idle_generator_waits_for_work);
	RUN_TEST(test_far_points_in_a_line_keep_full_speed_between_them);
	RUN_TEST(test_close_points_at_the_end_make_it_slow_down_in_time);
	RUN_TEST(test_planned_exit_speeds);
	RUN_TEST(test_point_added_while_braking_speeds_up_again);
	RUN_TEST(test_reversal_slows_down_to_half_the_speed_jump);
	RUN_TEST(test_right_angle_corner_is_limited_by_the_speed_jump);
	RUN_TEST(test_gentle_bend_keeps_most_of_the_speed);
	RUN_TEST(test_follower_motor_steps_in_proportion_and_both_arrive_together);
	RUN_TEST(test_queue_full_and_free_slots);
	RUN_TEST(test_point_equal_to_the_last_one_adds_nothing);
	RUN_TEST(test_limits_hold_on_a_random_path);
	RUN_TEST(test_motors_at_5_steps_go_below_0_through_the_planner);
	RUN_TEST(test_max_velocity_is_capped_where_the_integer_maths_ends);
	RUN_TEST(test_very_long_move_does_not_overflow);
	RUN_TEST(test_speed_is_reported_while_cruising);
	RUN_TEST(test_integer_exit_speed_follows_the_planned_one);
	RUN_TEST(test_gentle_acceleration_and_long_single_steps);
	RUN_TEST(test_reset_forgets_queued_moves);
	RUN_TEST(test_inverted_motor_steps_with_dir_high_for_backward);
	RUN_TEST(test_new_limits_apply_at_once_when_idle);
	RUN_TEST(test_invalid_limits_are_refused);
	RUN_TEST(test_higher_limits_apply_while_moving_and_raise_the_plan);
	RUN_TEST(test_lower_acceleration_waits_until_the_queue_ran_empty);
	RUN_TEST(test_update_without_a_pending_change_does_nothing);
	RUN_TEST(test_newer_request_replaces_a_pending_one);
	RUN_TEST(test_lower_max_velocity_slows_down_smoothly_while_moving);
	RUN_TEST(test_higher_max_velocity_speeds_up_while_moving);
	return UNITY_END();
}
