/**
 * PC tests of the wire formats: CAN payloads (can_protocol), the stream frame around them
 * (stream_frame) and a whole UART/RTT link (StreamComm -> robot_comm -> replies).
 *
 * Expected bytes marked "app" are what the ControlApp's stream_protocol.py produces for the
 * same message (see 1_ControlApp/test/test_stream_protocol.py), so both sides stay pinned.
 *
 * Build and run (from 03_SW/2_Firmware/test):
 *   cmake -S . -B build -G "MinGW Makefiles" && cmake --build build && build/protocol_tests
 */
#include "unity.h"

#include <deque>
#include <string.h>
#include <vector>

#include "can_protocol.h"
#include "robot_comm.h"
#include "stream_comm.h"
#include "stream_frame.h"

using namespace can_protocol;

void setUp()
{
	SetMotors drop;
	while (robot_comm::peekSetMotors(drop)) robot_comm::popSetMotors();
}
void tearDown() {}

static std::vector<uint8_t> frame(uint16_t id, std::vector<uint8_t> payload)
{
	uint8_t out[stream_frame::MAX_FRAME_SIZE];
	const uint8_t size = stream_frame::encode(id, payload.data(), static_cast<uint8_t>(payload.size()), out);
	return std::vector<uint8_t>(out, out + size);
}

/* ------------------------------------------------------------ CAN payloads */

void test_signals_cross_byte_boundaries()
{
	uint8_t data[8] = {0};
	setSignal(data, 3, 14, 0x2ABC);   // bits 3..16
	setSignal(data, 20, 12, 0xFFF);
	TEST_ASSERT_EQUAL_UINT64(0x2ABC, getSignal(data, 3, 14));
	TEST_ASSERT_EQUAL_UINT64(0xFFF, getSignal(data, 20, 12));
	TEST_ASSERT_EQUAL_UINT64(0, getSignal(data, 0, 3));   // neighbours untouched
	setSignal(data, 0, 64, 0x0123456789ABCDEFull);
	TEST_ASSERT_EQUAL_UINT64(0x0123456789ABCDEFull, getSignal(data, 0, 64));
	TEST_ASSERT_EQUAL_UINT8(0xEF, data[0]);   // Intel: least significant byte first
}

void test_decode_set_motors_and_negative_targets()
{
	const uint8_t data[8] = {0xE8, 0x03, 0x00, 0x00, 0x38, 0xFF, 0xFF, 0xFF};   // 1000, -200
	SetMotors msg;
	TEST_ASSERT_TRUE(decode(data, 8, msg));
	TEST_ASSERT_EQUAL_UINT32(1000, msg.motor1);
	TEST_ASSERT_EQUAL_INT32(-200, static_cast<int32_t>(msg.motor2));
	TEST_ASSERT_FALSE(decode(data, 7, msg));   // too short
}

void test_decode_set_steps_and_req_mcu()
{
	const uint8_t steps[2] = {0xD2, 0x04};
	SetSteps setSteps;
	TEST_ASSERT_TRUE(decode(steps, 2, setSteps));
	TEST_ASSERT_EQUAL_UINT16(1234, setSteps.motor1);
	TEST_ASSERT_FALSE(decode(steps, 1, setSteps));

	const uint8_t flags = 0x15;   // microsteps, lengths, queue
	ReqMcu req;
	TEST_ASSERT_TRUE(decode(&flags, 1, req));
	TEST_ASSERT_TRUE(req.microsteps);
	TEST_ASSERT_FALSE(req.curSteps);
	TEST_ASSERT_TRUE(req.lengths);
	TEST_ASSERT_FALSE(req.firmware);
	TEST_ASSERT_TRUE(req.queue);
	TEST_ASSERT_FALSE(decode(&flags, 0, req));
}

void test_encoders_match_the_app_and_clamp()
{
	uint8_t data[8];
	TEST_ASSERT_EQUAL_UINT8(1, encode(ConfigSteps{4, 4}, data));
	TEST_ASSERT_EQUAL_HEX8(0x24, data[0]);
	TEST_ASSERT_EQUAL_UINT8(1, encode(ConfigSteps{9, 0}, data));
	TEST_ASSERT_EQUAL_HEX8(0x04, data[0]);   // 9 -> clamped to 4

	TEST_ASSERT_EQUAL_UINT8(4, encode(ConfigCurStep{11995, 20000}, data));
	TEST_ASSERT_EQUAL_UINT64(11995, getSignal(data, 0, 14));
	TEST_ASSERT_EQUAL_UINT64(CUR_STEP_MAX, getSignal(data, 14, 14));   // 20000 doesn't fit 14 bits

	TEST_ASSERT_EQUAL_UINT8(8, encode(ConfigLengths{{100, 100, 100, 100, 50}}, data));
	const uint8_t lengths[8] = {0x64, 0x40, 0x06, 0x64, 0x40, 0x06, 0x32, 0x00};   // app: FW_REPLIES
	TEST_ASSERT_EQUAL_UINT8_ARRAY(lengths, data, 8);

	TEST_ASSERT_EQUAL_UINT8(2, encode(ConfigFirmware{0, 2}, data));
	TEST_ASSERT_EQUAL_UINT8(2, data[1]);
}

/* ------------------------------------------------------------ stream frame */

void test_crc8_check_value()
{
	const char *check = "123456789";
	TEST_ASSERT_EQUAL_HEX8(0xF4, stream_frame::crc8(reinterpret_cast<const uint8_t *>(check), 9));
}

void test_encode_matches_the_app()
{
	const std::vector<uint8_t> setMotors = {0xA5, 0x0A, 0x00, 0x08, 0xE8, 0x03, 0x00, 0x00,
	                                        0x38, 0xFF, 0xFF, 0xFF, 0xE2};   // app
	TEST_ASSERT_TRUE(frame(ID_SET_MOTORS, {0xE8, 0x03, 0x00, 0x00, 0x38, 0xFF, 0xFF, 0xFF}) == setMotors);
	const std::vector<uint8_t> reqQueue = {0xA5, 0x32, 0x00, 0x01, 0x10, 0xE0};   // app
	TEST_ASSERT_TRUE(frame(ID_REQ_MCU, {0x10}) == reqQueue);
}

static int feedAll(stream_frame::Decoder &decoder, const std::vector<uint8_t> &bytes)
{
	int frames = 0;
	for (uint8_t byte : bytes) frames += decoder.feed(byte) ? 1 : 0;
	return frames;
}

void test_decoder_skips_garbage_and_bad_frames()
{
	stream_frame::Decoder decoder;
	std::vector<uint8_t> bytes = {0x00, 0x13, 0x37};   // noise before the frame
	std::vector<uint8_t> bad = frame(ID_SET_MOTORS, {1, 2, 3, 4, 5, 6, 7, 8});
	bad.back() ^= 0xFF;                                  // wrong CRC
	const std::vector<uint8_t> good = frame(ID_SET_STEPS, {0xD2, 0x04});
	bytes.insert(bytes.end(), bad.begin(), bad.end());
	bytes.insert(bytes.end(), good.begin(), good.end());

	TEST_ASSERT_EQUAL_INT(1, feedAll(decoder, bytes));
	TEST_ASSERT_EQUAL_UINT16(ID_SET_STEPS, decoder.id());
	TEST_ASSERT_EQUAL_UINT8(2, decoder.dlc());
	TEST_ASSERT_EQUAL_UINT8(0xD2, decoder.payload()[0]);
	TEST_ASSERT_EQUAL_UINT32(1, decoder.errors());
}

void test_decoder_rejects_a_length_over_8()
{
	stream_frame::Decoder decoder;
	TEST_ASSERT_EQUAL_INT(0, feedAll(decoder, {0xA5, 0x0A, 0x00, 0x09}));
	TEST_ASSERT_EQUAL_UINT32(1, decoder.errors());
	TEST_ASSERT_EQUAL_INT(1, feedAll(decoder, frame(ID_REQ_MCU, {0x01})));   // and recovers
}

void test_decoder_takes_a_frame_in_pieces_and_empty_payloads()
{
	stream_frame::Decoder decoder;
	const std::vector<uint8_t> bytes = frame(ID_SET_MOTORS, {1, 2, 3, 4, 5, 6, 7, 8});
	for (size_t i = 0; i + 1 < bytes.size(); i++) TEST_ASSERT_FALSE(decoder.feed(bytes[i]));
	TEST_ASSERT_TRUE(decoder.feed(bytes.back()));
	TEST_ASSERT_EQUAL_INT(1, feedAll(decoder, frame(0x7FF, {})));
	TEST_ASSERT_EQUAL_UINT16(0x7FF, decoder.id());
	TEST_ASSERT_EQUAL_UINT8(0, decoder.dlc());
}

/* ------------------------------------------------------------ a whole link */

class FakeStream : public ByteStream
{
public:
	std::deque<uint8_t> rx;
	std::vector<uint8_t> tx;
	uint32_t space = 256;

	void receive(const std::vector<uint8_t> &bytes) { rx.insert(rx.end(), bytes.begin(), bytes.end()); }
	int read() override
	{
		if (rx.empty()) return -1;
		const uint8_t byte = rx.front();
		rx.pop_front();
		return byte;
	}
	uint32_t writeSpace() const override { return space; }
	void write(const uint8_t *data, uint32_t length) override
	{
		tx.insert(tx.end(), data, data + length);
		space -= length;
	}
};

void test_link_queues_set_motors_and_answers_with_the_queue_status()
{
	FakeStream stream;
	StreamComm link(stream);
	robot_comm::setQueueStatus(32, 32, false);
	stream.receive(frame(ID_SET_MOTORS, {0xE8, 0x03, 0x00, 0x00, 0x38, 0xFF, 0xFF, 0xFF}));
	link.process();

	SetMotors received;
	TEST_ASSERT_TRUE(robot_comm::peekSetMotors(received));
	TEST_ASSERT_EQUAL_UINT32(1000, received.motor1);
	TEST_ASSERT_EQUAL_UINT32(1, link.framesReceived());
	// Status_queue: 31 free (one waits for the planner), size 32, received 1, not moving (app bytes)
	const std::vector<uint8_t> status = {0xA5, 0x68, 0x00, 0x05, 0x1F, 0x20, 0x01, 0x00, 0x00, 0x00};
	TEST_ASSERT_TRUE(stream.tx == status);
}

void test_link_answers_req_mcu_in_flag_order()
{
	FakeStream stream;
	StreamComm link(stream);
	stream.receive(frame(ID_REQ_MCU, {0x0A}));   // cur_steps + firmware
	link.process();

	stream_frame::Decoder decoder;
	std::vector<uint16_t> ids;
	for (uint8_t byte : stream.tx)
	{
		if (decoder.feed(byte)) ids.push_back(decoder.id());
	}
	TEST_ASSERT_EQUAL_UINT32(2, ids.size());
	TEST_ASSERT_EQUAL_UINT16(ID_CONFIG_CUR_STEP, ids[0]);
	TEST_ASSERT_EQUAL_UINT16(ID_CONFIG_FIRMWARE, ids[1]);
	const std::vector<uint8_t> firmware = {0xA5, 0x67, 0x00, 0x02, 0x00, 0x03, 0x5A};   // app: 0.3
	TEST_ASSERT_TRUE(std::vector<uint8_t>(stream.tx.end() - 7, stream.tx.end()) == firmware);
}

void test_link_holds_replies_while_the_transmit_buffer_is_full()
{
	FakeStream stream;
	StreamComm link(stream);
	stream.space = 5;   // less than one frame
	stream.receive(frame(ID_REQ_MCU, {0x08}));
	link.process();
	TEST_ASSERT_TRUE(stream.tx.empty());
	stream.space = 64;
	link.process();   // nothing new received, the reply goes out now
	TEST_ASSERT_EQUAL_UINT32(7, stream.tx.size());
}

void test_link_counts_bad_frames_and_short_messages()
{
	FakeStream stream;
	StreamComm link(stream);
	const uint32_t errors = robot_comm::errorCount();
	std::vector<uint8_t> bad = frame(ID_SET_MOTORS, {1, 2, 3, 4, 5, 6, 7, 8});
	bad.back() ^= 0x01;
	stream.receive(bad);
	stream.receive(frame(ID_SET_MOTORS, {1, 2, 3}));   // valid frame, but Set_motors needs 8 bytes
	stream.receive(frame(999, {1}));                   // someone else's message: ignored
	link.process();

	TEST_ASSERT_EQUAL_UINT32(1, link.frameErrors());
	TEST_ASSERT_EQUAL_UINT32(2, link.framesReceived());
	TEST_ASSERT_EQUAL_UINT32(errors + 1, robot_comm::errorCount());
	TEST_ASSERT_EQUAL_UINT8(0, robot_comm::waitingSetMotors());
	TEST_ASSERT_TRUE(stream.tx.empty());
}

void test_set_motion_is_taken_and_answered_with_config_motion()
{
	FakeStream stream;
	StreamComm link(stream);
	robot_comm::setMotionStatus(3000.0f, 20000.0f, true);
	// app bytes: Set_motion 1500 steps/s, 50000 steps/s^2
	stream.receive({0xA5, 0x14, 0x00, 0x05, 0xDC, 0x05, 0x50, 0xC3, 0x00, 0xB5});
	link.process();

	SetMotion motion;
	TEST_ASSERT_TRUE(robot_comm::takeSetMotion(motion));
	TEST_ASSERT_EQUAL_UINT16(1500, motion.maxVelocity);
	TEST_ASSERT_EQUAL_UINT32(50000, motion.acceleration);
	TEST_ASSERT_FALSE(robot_comm::takeSetMotion(motion));
	// Config_motion 3000, 20000, pending (app bytes)
	const std::vector<uint8_t> reply = {0xA5, 0x69, 0x00, 0x06, 0xB8, 0x0B, 0x20, 0x4E, 0x00, 0x01, 0xB9};
	TEST_ASSERT_TRUE(stream.tx == reply);
}

void test_motion_messages_decode_and_clamp()
{
	const uint8_t flags = 1u << 5;
	ReqMcu req;
	TEST_ASSERT_TRUE(decode(&flags, 1, req));
	TEST_ASSERT_TRUE(req.motion);
	TEST_ASSERT_FALSE(req.queue);

	const uint8_t shortFrame[4] = {1, 2, 3, 4};
	SetMotion motion;
	TEST_ASSERT_FALSE(decode(shortFrame, 4, motion));   // needs 5 bytes

	uint8_t data[8];
	TEST_ASSERT_EQUAL_UINT8(6, encode(ConfigMotion{16000, 0x2000000u, false}, data));
	TEST_ASSERT_EQUAL_UINT64(16000, getSignal(data, 0, 16));
	TEST_ASSERT_EQUAL_UINT64(ACCELERATION_MAX, getSignal(data, 16, 24));   // clamped to 24 bits
	TEST_ASSERT_EQUAL_UINT64(0, getSignal(data, 40, 1));
	robot_comm::setMotionStatus(1e6f, 1e9f, false);   // reported values are clamped, not wrapped
	uint8_t pending = robot_comm::REPLY_MOTION, dlc = 0;
	uint16_t id = 0;
	TEST_ASSERT_TRUE(robot_comm::nextReply(pending, id, data, dlc));
	TEST_ASSERT_EQUAL_UINT64(65535, getSignal(data, 0, 16));
	TEST_ASSERT_EQUAL_UINT64(ACCELERATION_MAX, getSignal(data, 16, 24));
}

void test_set_steps_is_taken_once()
{
	FakeStream stream;
	StreamComm link(stream);
	stream.receive(frame(ID_SET_STEPS, {0xD2, 0x04}));
	link.process();
	SetSteps steps;
	TEST_ASSERT_TRUE(robot_comm::takeSetSteps(steps));
	TEST_ASSERT_EQUAL_UINT16(1234, steps.motor1);
	TEST_ASSERT_FALSE(robot_comm::takeSetSteps(steps));
}

int main()
{
	UNITY_BEGIN();
	RUN_TEST(test_signals_cross_byte_boundaries);
	RUN_TEST(test_decode_set_motors_and_negative_targets);
	RUN_TEST(test_decode_set_steps_and_req_mcu);
	RUN_TEST(test_encoders_match_the_app_and_clamp);
	RUN_TEST(test_crc8_check_value);
	RUN_TEST(test_encode_matches_the_app);
	RUN_TEST(test_decoder_skips_garbage_and_bad_frames);
	RUN_TEST(test_decoder_rejects_a_length_over_8);
	RUN_TEST(test_decoder_takes_a_frame_in_pieces_and_empty_payloads);
	RUN_TEST(test_link_queues_set_motors_and_answers_with_the_queue_status);
	RUN_TEST(test_link_answers_req_mcu_in_flag_order);
	RUN_TEST(test_link_holds_replies_while_the_transmit_buffer_is_full);
	RUN_TEST(test_link_counts_bad_frames_and_short_messages);
	RUN_TEST(test_set_motion_is_taken_and_answered_with_config_motion);
	RUN_TEST(test_motion_messages_decode_and_clamp);
	RUN_TEST(test_set_steps_is_taken_once);
	return UNITY_END();
}
