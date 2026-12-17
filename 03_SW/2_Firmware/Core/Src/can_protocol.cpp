/**
 * @file    can_protocol.cpp
 * @brief   Encode/decode of the Writing Robot CAN messages (see can_protocol.h).
 */
#include "can_protocol.h"

#include <string.h>

namespace can_protocol
{

namespace
{

/* Bytes needed to hold bits 0 .. (endBit - 1). */
constexpr uint8_t bytesFor(uint8_t endBit)
{
	return static_cast<uint8_t>((endBit + 7u) / 8u);
}

/* Minimum DLC of each message: highest (start bit + length) in the CSV. */
constexpr uint8_t DLC_SET_MOTORS      = bytesFor(32 + 32);       // 8
constexpr uint8_t DLC_SET_STEPS       = bytesFor(0 + 14);        // 2
constexpr uint8_t DLC_REQ_MCU         = bytesFor(5 + 1);         // 1
constexpr uint8_t DLC_SET_MOTION      = bytesFor(16 + 24);       // 5
constexpr uint8_t DLC_CONFIG_MOTION   = bytesFor(40 + 1);        // 6
constexpr uint8_t DLC_CONFIG_STEPS    = bytesFor(3 + 3);         // 1
constexpr uint8_t DLC_CONFIG_CUR_STEP = bytesFor(14 + 14);       // 4
constexpr uint8_t DLC_CONFIG_LENGTHS  = bytesFor(48 + 12);       // 8
constexpr uint8_t DLC_CONFIG_FIRMWARE = bytesFor(8 + 8);         // 2
constexpr uint8_t DLC_STATUS_QUEUE    = bytesFor(32 + 1);        // 5

uint64_t load(const uint8_t data[8])
{
	uint64_t raw = 0;
	for (uint8_t i = 0; i < 8; i++)
	{
		raw |= static_cast<uint64_t>(data[i]) << (8u * i);
	}
	return raw;
}

void store(uint8_t data[8], uint64_t raw)
{
	for (uint8_t i = 0; i < 8; i++)
	{
		data[i] = static_cast<uint8_t>(raw >> (8u * i));
	}
}

uint64_t maskFor(uint8_t length)
{
	return (length >= 64) ? ~0ull : ((1ull << length) - 1ull);
}

/* Copy a received frame into a zero-padded 8-byte buffer. */
void copyFrame(const uint8_t *data, uint8_t dlc, uint8_t out[8])
{
	memset(out, 0, 8);
	memcpy(out, data, (dlc > 8) ? 8 : dlc);
}

template <typename T>
T clampTo(T value, T max)
{
	return (value > max) ? max : value;
}

} // namespace

/* Generic signal access ------------------------------------------------------*/

uint64_t getSignal(const uint8_t data[8], uint8_t startBit, uint8_t length)
{
	return (load(data) >> startBit) & maskFor(length);
}

void setSignal(uint8_t data[8], uint8_t startBit, uint8_t length, uint64_t value)
{
	const uint64_t mask = maskFor(length);
	uint64_t raw = load(data);
	raw &= ~(mask << startBit);
	raw |= (value & mask) << startBit;
	store(data, raw);
}

/* Decoders -------------------------------------------------------------------*/

bool decode(const uint8_t *data, uint8_t dlc, SetMotors &out)
{
	if (dlc < DLC_SET_MOTORS) return false;
	uint8_t buf[8];
	copyFrame(data, dlc, buf);
	out.motor1 = static_cast<uint32_t>(getSignal(buf, 0, 32));
	out.motor2 = static_cast<uint32_t>(getSignal(buf, 32, 32));
	return true;
}

bool decode(const uint8_t *data, uint8_t dlc, SetSteps &out)
{
	if (dlc < DLC_SET_STEPS) return false;
	uint8_t buf[8];
	copyFrame(data, dlc, buf);
	out.motor1 = static_cast<uint16_t>(getSignal(buf, 0, 14));
	return true;
}

bool decode(const uint8_t *data, uint8_t dlc, ReqMcu &out)
{
	if (dlc < DLC_REQ_MCU) return false;
	uint8_t buf[8];
	copyFrame(data, dlc, buf);
	out.microsteps = getSignal(buf, 0, 1) != 0;
	out.curSteps   = getSignal(buf, 1, 1) != 0;
	out.lengths    = getSignal(buf, 2, 1) != 0;
	out.firmware   = getSignal(buf, 3, 1) != 0;
	out.queue      = getSignal(buf, 4, 1) != 0;
	out.motion     = getSignal(buf, 5, 1) != 0;
	return true;
}

bool decode(const uint8_t *data, uint8_t dlc, SetMotion &out)
{
	if (dlc < DLC_SET_MOTION) return false;
	uint8_t buf[8];
	copyFrame(data, dlc, buf);
	out.maxVelocity = static_cast<uint16_t>(getSignal(buf, 0, 16));
	out.acceleration = static_cast<uint32_t>(getSignal(buf, 16, 24));
	return true;
}

/* Encoders -------------------------------------------------------------------*/

uint8_t encode(const ConfigSteps &msg, uint8_t data[8])
{
	memset(data, 0, 8);
	setSignal(data, 0, 3, clampTo(msg.microsteppingM1, MICROSTEPPING_MAX));
	setSignal(data, 3, 3, clampTo(msg.microsteppingM2, MICROSTEPPING_MAX));
	return DLC_CONFIG_STEPS;
}

uint8_t encode(const ConfigCurStep &msg, uint8_t data[8])
{
	memset(data, 0, 8);
	setSignal(data, 0, 14, clampTo(msg.motor1, CUR_STEP_MAX));
	setSignal(data, 14, 14, clampTo(msg.motor2, CUR_STEP_MAX));
	return DLC_CONFIG_CUR_STEP;
}

uint8_t encode(const ConfigLengths &msg, uint8_t data[8])
{
	memset(data, 0, 8);
	for (uint8_t i = 0; i < NUM_LENGTHS; i++)
	{
		setSignal(data, static_cast<uint8_t>(12u * i), 12, clampTo(msg.length[i], LENGTH_MAX));
	}
	return DLC_CONFIG_LENGTHS;
}

uint8_t encode(const ConfigFirmware &msg, uint8_t data[8])
{
	memset(data, 0, 8);
	setSignal(data, 0, 8, msg.major);
	setSignal(data, 8, 8, msg.minor);
	return DLC_CONFIG_FIRMWARE;
}

uint8_t encode(const StatusQueue &msg, uint8_t data[8])
{
	memset(data, 0, 8);
	setSignal(data, 0, 8, msg.freeSlots);
	setSignal(data, 8, 8, msg.queueSize);
	setSignal(data, 16, 16, msg.received);
	setSignal(data, 32, 1, msg.moving ? 1u : 0u);
	return DLC_STATUS_QUEUE;
}

uint8_t encode(const ConfigMotion &msg, uint8_t data[8])
{
	memset(data, 0, 8);
	setSignal(data, 0, 16, msg.maxVelocity);
	setSignal(data, 16, 24, clampTo(msg.acceleration, ACCELERATION_MAX));
	setSignal(data, 40, 1, msg.pending ? 1u : 0u);
	return DLC_CONFIG_MOTION;
}

} // namespace can_protocol
