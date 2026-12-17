/**
 * @file    robot_comm.cpp
 * @brief   Transport-independent handling of the MotorCAN.csv messages (see robot_comm.h).
 */
#include "robot_comm.h"
#include "irq_lock.h"

using namespace can_protocol;

namespace robot_comm
{

namespace
{

/* Commands received (newest wins). */
SetMotors s_setMotors = {0, 0};
volatile bool s_hasSetMotors = false;
SetSteps s_setSteps = {0};
volatile bool s_hasSetSteps = false;

/* State reported to the app. Defaults: MS1..MS3 high (1/16), lengths as in config.yaml. */
ConfigSteps s_microstepping = {4, 4};
ConfigCurStep s_curStep = {0, 0};
ConfigLengths s_lengths = {{100, 100, 100, 100, 50}};

volatile uint32_t s_errors = 0;

} // namespace

uint8_t handleMessage(uint16_t id, const uint8_t *data, uint8_t dlc)
{
	bool ok = true;
	uint8_t replies = 0;

	switch (id)
	{
	case ID_SET_MOTORS:
	{
		SetMotors msg;
		ok = decode(data, dlc, msg);
		if (ok)
		{
			IrqLock lock;
			s_setMotors = msg;
			s_hasSetMotors = true;
		}
		break;
	}

	case ID_SET_STEPS:
	{
		SetSteps msg;
		ok = decode(data, dlc, msg);
		if (ok)
		{
			IrqLock lock;
			s_setSteps = msg;
			s_hasSetSteps = true;
		}
		break;
	}

	case ID_REQ_MCU:
	{
		ReqMcu req;
		ok = decode(data, dlc, req);
		if (ok)
		{
			replies = static_cast<uint8_t>((req.microsteps ? REPLY_STEPS : 0) |
			                               (req.curSteps   ? REPLY_CUR_STEP : 0) |
			                               (req.lengths    ? REPLY_LENGTHS : 0) |
			                               (req.firmware   ? REPLY_FIRMWARE : 0));
		}
		break;
	}

	default:
		break;   // not for us (e.g. another node's message on a shared bus)
	}

	if (!ok) countError();
	return replies;
}

bool nextReply(uint8_t &pending, uint16_t &id, uint8_t data[8], uint8_t &dlc)
{
	IrqLock lock;   // consistent snapshot of the reported state

	if (pending & REPLY_STEPS)
	{
		pending &= static_cast<uint8_t>(~REPLY_STEPS);
		id = ID_CONFIG_STEPS;
		dlc = encode(s_microstepping, data);
	}
	else if (pending & REPLY_CUR_STEP)
	{
		pending &= static_cast<uint8_t>(~REPLY_CUR_STEP);
		id = ID_CONFIG_CUR_STEP;
		dlc = encode(s_curStep, data);
	}
	else if (pending & REPLY_LENGTHS)
	{
		pending &= static_cast<uint8_t>(~REPLY_LENGTHS);
		id = ID_CONFIG_LENGTHS;
		dlc = encode(s_lengths, data);
	}
	else if (pending & REPLY_FIRMWARE)
	{
		pending &= static_cast<uint8_t>(~REPLY_FIRMWARE);
		id = ID_CONFIG_FIRMWARE;
		dlc = encode(ConfigFirmware{FIRMWARE_VERSION_MAJOR, FIRMWARE_VERSION_MINOR}, data);
	}
	else
	{
		pending = 0;   // drop unknown bits
		return false;
	}
	return true;
}

bool takeSetMotors(SetMotors &out)
{
	IrqLock lock;
	if (!s_hasSetMotors) return false;
	out = s_setMotors;
	s_hasSetMotors = false;
	return true;
}

bool takeSetSteps(SetSteps &out)
{
	IrqLock lock;
	if (!s_hasSetSteps) return false;
	out = s_setSteps;
	s_hasSetSteps = false;
	return true;
}

void setCurrentSteps(uint16_t motor1, uint16_t motor2)
{
	IrqLock lock;
	s_curStep.motor1 = motor1;
	s_curStep.motor2 = motor2;
}

void setMicrostepping(uint8_t motor1Log2, uint8_t motor2Log2)
{
	IrqLock lock;
	s_microstepping.microsteppingM1 = motor1Log2;
	s_microstepping.microsteppingM2 = motor2Log2;
}

void setLengths(const uint16_t lengths[NUM_LENGTHS])
{
	IrqLock lock;
	for (uint8_t i = 0; i < NUM_LENGTHS; i++)
	{
		s_lengths.length[i] = lengths[i];
	}
}

void countError()
{
	IrqLock lock;
	s_errors = s_errors + 1;
}

uint32_t errorCount()
{
	return s_errors;
}

} // namespace robot_comm
