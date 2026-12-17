/**
 * @file    robot_comm.cpp
 * @brief   Transport-independent handling of the MotorCAN.csv messages (see robot_comm.h).
 */
#include "robot_comm.h"
#include "irq_lock.h"
#include "settings.h"

using namespace can_protocol;

namespace robot_comm
{

namespace
{

/* Set_motors in the order received (a ring; the main loop moves them to the planner). */
SetMotors s_setMotors[SET_MOTORS_FIFO_SIZE];
volatile uint8_t s_setMotorsHead = 0;   // next to take
volatile uint8_t s_setMotorsCount = 0;
volatile uint16_t s_setMotorsReceived = 0;   // all of them, also dropped ones (Status_queue)

/* Set_stepps, Set_motion: newest wins. */
SetSteps s_setSteps = {0};
SetMotion s_setMotion = {0, 0};
volatile bool s_hasSetMotion = false;
ConfigMotion s_motion = {static_cast<uint16_t>(settings::MOTION_MAX_VELOCITY),
                         static_cast<uint32_t>(settings::MOTION_ACCELERATION), false};
volatile bool s_hasSetSteps = false;

/* State reported to the app. Defaults from 0_Settings/settings.yaml. */
ConfigSteps s_microstepping = {settings::MOTOR_MICROSTEPPING_LOG2, settings::MOTOR_MICROSTEPPING_LOG2};
ConfigCurStep s_curStep = {0, 0};
ConfigLengths s_lengths = {{settings::ROBOT_LENGTHS_MM[0], settings::ROBOT_LENGTHS_MM[1],
                            settings::ROBOT_LENGTHS_MM[2], settings::ROBOT_LENGTHS_MM[3],
                            settings::ROBOT_LENGTHS_MM[4]}};
uint8_t s_plannerFree = 0;
uint8_t s_queueSize = 0;
bool s_moving = false;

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
			// Counted even when dropped: the app's flow control compares it with what it sent
			s_setMotorsReceived = static_cast<uint16_t>(s_setMotorsReceived + 1u);
			if (s_setMotorsCount < SET_MOTORS_FIFO_SIZE)
			{
				const uint8_t slot = static_cast<uint8_t>((s_setMotorsHead + s_setMotorsCount) % SET_MOTORS_FIFO_SIZE);
				s_setMotors[slot] = msg;
				s_setMotorsCount = static_cast<uint8_t>(s_setMotorsCount + 1u);
			}
			else
			{
				ok = false;   // the app sent more than Status_queue allowed
			}
			replies = REPLY_QUEUE;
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

	case ID_SET_MOTION:
	{
		SetMotion msg;
		ok = decode(data, dlc, msg);
		if (ok)
		{
			IrqLock lock;
			s_setMotion = msg;
			s_hasSetMotion = true;
			replies = REPLY_MOTION;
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
			                               (req.firmware   ? REPLY_FIRMWARE : 0) |
			                               (req.queue      ? REPLY_QUEUE : 0) |
			                               (req.motion     ? REPLY_MOTION : 0));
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
	else if (pending & REPLY_QUEUE)
	{
		pending &= static_cast<uint8_t>(~REPLY_QUEUE);
		id = ID_STATUS_QUEUE;
		const uint8_t waiting = s_setMotorsCount;
		StatusQueue status;
		status.freeSlots = s_plannerFree > waiting ? static_cast<uint8_t>(s_plannerFree - waiting) : 0;
		status.queueSize = s_queueSize;
		status.received = s_setMotorsReceived;
		status.moving = s_moving;
		dlc = encode(status, data);
	}
	else if (pending & REPLY_MOTION)
	{
		pending &= static_cast<uint8_t>(~REPLY_MOTION);
		id = ID_CONFIG_MOTION;
		dlc = encode(s_motion, data);
	}
	else
	{
		pending = 0;   // drop unknown bits
		return false;
	}
	return true;
}

bool peekSetMotors(SetMotors &out)
{
	IrqLock lock;
	if (s_setMotorsCount == 0) return false;
	out = s_setMotors[s_setMotorsHead];
	return true;
}

void popSetMotors()
{
	IrqLock lock;
	if (s_setMotorsCount == 0) return;
	s_setMotorsHead = static_cast<uint8_t>((s_setMotorsHead + 1u) % SET_MOTORS_FIFO_SIZE);
	s_setMotorsCount = static_cast<uint8_t>(s_setMotorsCount - 1u);
}

uint8_t waitingSetMotors()
{
	return s_setMotorsCount;
}

bool takeSetMotion(SetMotion &out)
{
	IrqLock lock;
	if (!s_hasSetMotion) return false;
	out = s_setMotion;
	s_hasSetMotion = false;
	return true;
}

void setMotionStatus(float maxVelocity, float acceleration, bool pending)
{
	IrqLock lock;
	s_motion.maxVelocity = maxVelocity >= 65535.0f ? 65535u : static_cast<uint16_t>(maxVelocity + 0.5f);
	s_motion.acceleration = acceleration >= 16777215.0f ? 16777215u : static_cast<uint32_t>(acceleration + 0.5f);
	s_motion.pending = pending;
}

void setQueueStatus(uint8_t plannerFree, uint8_t queueSize, bool moving)
{
	IrqLock lock;
	s_plannerFree = plannerFree;
	s_queueSize = queueSize;
	s_moving = moving;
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
