/**
 * PC tests of the motion logic around step 0: motion::nearestTarget() (motion_wrap.h)
 * and the real A4988 driver class stepping below 0.
 *
 * Build and run (from 03_SW/2_Firmware/test):
 *   cmake -S . -B build -G "MinGW Makefiles" && cmake --build build && build/motion_tests
 */
#include "unity.h"

#include "a4988.h"
#include "motion_wrap.h"

using motion::nearestTarget;

constexpr int32_t TURN = 200 * 16 * 3;   // 9600 steps per turn (any size works; the robot now has 12000)

void setUp() {}
void tearDown() {}

/* ------------------------------------------------------------ nearestTarget */

void test_at_5_request_for_9595_goes_below_0_to_minus_5()
{
	// 9595 is the same angle as -5: move -10 steps, not +9590
	TEST_ASSERT_EQUAL_INT32(-5, nearestTarget(5, 9595, TURN));
}

void test_at_0_one_step_back_is_minus_1()
{
	TEST_ASSERT_EQUAL_INT32(-1, nearestTarget(0, TURN - 1, TURN));
}

void test_keeps_going_down_below_0()
{
	TEST_ASSERT_EQUAL_INT32(-10, nearestTarget(-5, 9590, TURN));
	TEST_ASSERT_EQUAL_INT32(-4800 + 1, nearestTarget(-4000, 4801, TURN));
}

void test_comes_back_up_across_0()
{
	TEST_ASSERT_EQUAL_INT32(10, nearestTarget(-5, 10, TURN));
	TEST_ASSERT_EQUAL_INT32(0, nearestTarget(-1, 0, TURN));
}

void test_crosses_a_full_turn_upwards()
{
	TEST_ASSERT_EQUAL_INT32(TURN + 3, nearestTarget(TURN - 2, 3, TURN));
}

void test_works_several_turns_below_0()
{
	TEST_ASSERT_EQUAL_INT32(-TURN - 5, nearestTarget(-TURN + 5, 9595, TURN));
	TEST_ASSERT_EQUAL_INT32(-3 * TURN, nearestTarget(-3 * TURN, 0, TURN));
}

void test_same_angle_does_not_move()
{
	TEST_ASSERT_EQUAL_INT32(5, nearestTarget(5, 5, TURN));
	TEST_ASSERT_EQUAL_INT32(-5, nearestTarget(-5, 9595, TURN));
}

void test_ordinary_moves_are_unchanged()
{
	TEST_ASSERT_EQUAL_INT32(1234, nearestTarget(1000, 1234, TURN));
	TEST_ASSERT_EQUAL_INT32(900, nearestTarget(1000, 900, TURN));
}

void test_half_a_turn_goes_forward_just_past_it_goes_back()
{
	TEST_ASSERT_EQUAL_INT32(4800, nearestTarget(0, 4800, TURN));
	TEST_ASSERT_EQUAL_INT32(4801 - TURN, nearestTarget(0, 4801, TURN));   // -4799
	TEST_ASSERT_EQUAL_INT32(4799, nearestTarget(0, 4799, TURN));
}

void test_requests_outside_one_turn_are_taken_modulo()
{
	TEST_ASSERT_EQUAL_INT32(5, nearestTarget(0, TURN + 5, TURN));
	TEST_ASSERT_EQUAL_INT32(-5, nearestTarget(0, -5, TURN));
	TEST_ASSERT_EQUAL_INT32(-5, nearestTarget(0, -5 - 7 * TURN, TURN));
}

void test_far_references_do_not_overflow()
{
	// 2'000'000'000 = 208333 turns + 3200 steps: the nearest angle 0 is 3200 steps back
	TEST_ASSERT_EQUAL_INT32(1999996800, nearestTarget(2000000000, 0, TURN));
	TEST_ASSERT_EQUAL_INT32(-1999996800, nearestTarget(-2000000000, 0, TURN));
}

void test_no_turn_size_means_no_wrapping()
{
	TEST_ASSERT_EQUAL_INT32(9595, nearestTarget(5, 9595, 0));
}

void test_reported_angle_stays_within_one_turn()
{
	// main.cpp reports the counters in Config_cur_step (14 bits) as 0 .. TURN-1
	const int32_t mid = TURN / 2 - 1;
	TEST_ASSERT_EQUAL_INT32(9595, nearestTarget(mid, -5, TURN));
	TEST_ASSERT_EQUAL_INT32(0, nearestTarget(mid, -TURN, TURN));
	TEST_ASSERT_EQUAL_INT32(TURN - 1, nearestTarget(mid, -1, TURN));
	TEST_ASSERT_EQUAL_INT32(3, nearestTarget(mid, TURN + 3, TURN));
}

/* ------------------------------------------------------------ A4988 below 0 */

struct Motor
{
	GPIO_TypeDef stepPort, dirPort;
	A4988 driver{&stepPort, 1u << 1, &dirPort, 1u << 0};
	int pulses = 0;
	bool stepWasHigh = false;

	/* Run the step timer and count rising STEP edges. */
	void run(int ticks)
	{
		for (int i = 0; i < ticks; i++)
		{
			driver.tick();
			const bool high = stepPort.ODR & (1u << 1);
			if (high && !stepWasHigh) pulses++;
			stepWasHigh = high;
		}
	}

	/* What applyCommands() in main.cpp does with a Set_motors value. */
	void request(int32_t wrappedTarget)
	{
		driver.moveTo(nearestTarget(driver.getTarget(), wrappedTarget, TURN));
	}
};

void test_motor_at_5_steps_down_to_minus_5_in_10_steps()
{
	Motor m;
	m.driver.setSteps(5);
	m.request(9595);
	m.run(1000);
	TEST_ASSERT_EQUAL_INT(-5, m.driver.getSteps());
	TEST_ASSERT_EQUAL_INT(10, m.pulses);                      // not 9590
	TEST_ASSERT_FALSE(m.driver.getDirection());                // went backwards
	TEST_ASSERT_EQUAL_UINT32(0, m.dirPort.ODR & 1u);           // DIR pin low = backwards
	TEST_ASSERT_FALSE(m.driver.isBusy());
}

void test_motor_follows_a_sweep_back_and_forth_across_0()
{
	Motor m;   // starts at 0
	// The app sweeps the angle down through 0 and back up, wrapped to one turn
	for (int32_t step = 1; step <= 20; step++)
	{
		m.request((TURN - step) % TURN);   // -1 .. -20
		m.run(5);
	}
	m.run(200);
	TEST_ASSERT_EQUAL_INT(-20, m.driver.getSteps());
	for (int32_t angle = -19; angle <= 20; angle++)
	{
		m.request((angle + TURN) % TURN);
		m.run(5);
	}
	m.run(200);
	TEST_ASSERT_EQUAL_INT(20, m.driver.getSteps());
	TEST_ASSERT_EQUAL_INT(60, m.pulses);   // 20 down + 40 up: never the long way round
}

void test_new_request_while_moving_uses_the_target_not_the_position()
{
	Motor m;
	m.driver.setSteps(5);
	m.request(9595);   // heading for -5
	m.run(3);          // still near 4
	m.request(9590);   // -10: nearest to the target -5, so -10 (not 9590)
	m.run(1000);
	TEST_ASSERT_EQUAL_INT(-10, m.driver.getSteps());
	TEST_ASSERT_EQUAL_INT(15, m.pulses);
}

int main()
{
	UNITY_BEGIN();
	RUN_TEST(test_at_5_request_for_9595_goes_below_0_to_minus_5);
	RUN_TEST(test_at_0_one_step_back_is_minus_1);
	RUN_TEST(test_keeps_going_down_below_0);
	RUN_TEST(test_comes_back_up_across_0);
	RUN_TEST(test_crosses_a_full_turn_upwards);
	RUN_TEST(test_works_several_turns_below_0);
	RUN_TEST(test_same_angle_does_not_move);
	RUN_TEST(test_ordinary_moves_are_unchanged);
	RUN_TEST(test_half_a_turn_goes_forward_just_past_it_goes_back);
	RUN_TEST(test_requests_outside_one_turn_are_taken_modulo);
	RUN_TEST(test_far_references_do_not_overflow);
	RUN_TEST(test_no_turn_size_means_no_wrapping);
	RUN_TEST(test_reported_angle_stays_within_one_turn);
	RUN_TEST(test_motor_at_5_steps_down_to_minus_5_in_10_steps);
	RUN_TEST(test_motor_follows_a_sweep_back_and_forth_across_0);
	RUN_TEST(test_new_request_while_moving_uses_the_target_not_the_position);
	return UNITY_END();
}
