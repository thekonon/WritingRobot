/**
 * PC tests of the flow control in robot_comm: Set_motors are kept in order, every one is
 * answered with Status_queue, and Status_queue tells the app how many more it may send.
 *
 * Build and run (from 03_SW/2_Firmware/test):
 *   cmake -S . -B build -G "MinGW Makefiles" && cmake --build build && build/comm_tests
 */
#include "unity.h"

#include <string.h>

#include "can_protocol.h"
#include "robot_comm.h"

using namespace can_protocol;
using namespace robot_comm;

static uint8_t sendSetMotors(uint32_t left, uint32_t right)
{
	uint8_t data[8];
	memset(data, 0, sizeof data);
	setSignal(data, 0, 32, left);
	setSignal(data, 32, 32, right);
	return handleMessage(ID_SET_MOTORS, data, 8);
}

struct Status
{
	uint8_t freeSlots, queueSize;
	uint16_t received;
	bool moving;
	uint8_t dlc;
};

static Status readStatus()
{
	uint8_t pending = REPLY_QUEUE, data[8], dlc = 0;
	uint16_t id = 0;
	TEST_ASSERT_TRUE(nextReply(pending, id, data, dlc));
	TEST_ASSERT_EQUAL_UINT16(ID_STATUS_QUEUE, id);
	TEST_ASSERT_EQUAL_UINT8(0, pending);
	return Status{static_cast<uint8_t>(getSignal(data, 0, 8)), static_cast<uint8_t>(getSignal(data, 8, 8)),
	              static_cast<uint16_t>(getSignal(data, 16, 16)), getSignal(data, 32, 1) != 0, dlc};
}

void setUp()
{
	SetMotors drop;
	while (peekSetMotors(drop)) popSetMotors();   // robot_comm keeps its state between tests
}
void tearDown() {}

void test_set_motors_are_kept_in_order()
{
	sendSetMotors(1, 10);
	sendSetMotors(2, 20);
	sendSetMotors(3, 30);
	TEST_ASSERT_EQUAL_UINT8(3, waitingSetMotors());

	SetMotors out;
	for (uint32_t i = 1; i <= 3; i++)
	{
		TEST_ASSERT_TRUE(peekSetMotors(out));
		TEST_ASSERT_EQUAL_UINT32(i, out.motor1);
		TEST_ASSERT_EQUAL_UINT32(10 * i, out.motor2);
		popSetMotors();
	}
	TEST_ASSERT_FALSE(peekSetMotors(out));
}

void test_every_set_motors_is_answered_with_status_queue()
{
	TEST_ASSERT_EQUAL_UINT8(REPLY_QUEUE, sendSetMotors(5, 5));
}

void test_req_mcu_bit_4_asks_for_status_queue()
{
	const uint8_t queueOnly = 1u << 4;
	TEST_ASSERT_EQUAL_UINT8(REPLY_QUEUE, handleMessage(ID_REQ_MCU, &queueOnly, 1));
	const uint8_t all = 0x1F;
	TEST_ASSERT_EQUAL_UINT8(REPLY_STEPS | REPLY_CUR_STEP | REPLY_LENGTHS | REPLY_FIRMWARE | REPLY_QUEUE,
	                        handleMessage(ID_REQ_MCU, &all, 1));
}

void test_status_queue_subtracts_the_messages_still_waiting()
{
	setQueueStatus(32, 32, true);
	const uint16_t before = readStatus().received;
	sendSetMotors(1, 1);
	sendSetMotors(2, 2);

	const Status status = readStatus();
	TEST_ASSERT_EQUAL_UINT8(30, status.freeSlots);   // 2 not in the planner yet
	TEST_ASSERT_EQUAL_UINT8(32, status.queueSize);
	TEST_ASSERT_EQUAL_UINT16(static_cast<uint16_t>(before + 2), status.received);
	TEST_ASSERT_TRUE(status.moving);
	TEST_ASSERT_EQUAL_UINT8(5, status.dlc);

	// The main loop moves one into the planner
	popSetMotors();
	setQueueStatus(31, 32, false);
	TEST_ASSERT_EQUAL_UINT8(30, readStatus().freeSlots);
	TEST_ASSERT_FALSE(readStatus().moving);
}

void test_too_many_set_motors_are_dropped_but_counted()
{
	setQueueStatus(2, 32, false);
	const uint32_t errors = errorCount();
	const uint16_t before = readStatus().received;
	for (uint8_t i = 0; i < SET_MOTORS_FIFO_SIZE + 2; i++) sendSetMotors(i, i);

	TEST_ASSERT_EQUAL_UINT8(SET_MOTORS_FIFO_SIZE, waitingSetMotors());
	TEST_ASSERT_EQUAL_UINT32(errors + 2, errorCount());
	const Status status = readStatus();
	TEST_ASSERT_EQUAL_UINT16(static_cast<uint16_t>(before + SET_MOTORS_FIFO_SIZE + 2), status.received);
	TEST_ASSERT_EQUAL_UINT8(0, status.freeSlots);   // never below 0
}

void test_status_queue_bit_layout()
{
	uint8_t data[8];
	const uint8_t dlc = encode(StatusQueue{7, 32, 0xBEEF, true}, data);
	TEST_ASSERT_EQUAL_UINT8(5, dlc);
	const uint8_t expected[5] = {7, 32, 0xEF, 0xBE, 1};
	TEST_ASSERT_EQUAL_UINT8_ARRAY(expected, data, 5);
}

int main()
{
	UNITY_BEGIN();
	RUN_TEST(test_set_motors_are_kept_in_order);
	RUN_TEST(test_every_set_motors_is_answered_with_status_queue);
	RUN_TEST(test_req_mcu_bit_4_asks_for_status_queue);
	RUN_TEST(test_status_queue_subtracts_the_messages_still_waiting);
	RUN_TEST(test_too_many_set_motors_are_dropped_but_counted);
	RUN_TEST(test_status_queue_bit_layout);
	return UNITY_END();
}
