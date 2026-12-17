/**
 * @file    robot_comm.h
 * @brief   Transport-independent handling of the MotorCAN.csv messages.
 *
 * Every link (CAN, UART, RTT) hands its received messages to handleMessage() and
 * asks nextReply() for the Config_* / Status_queue answers to send back. Received commands
 * end up in one place, so the motion code does not care which link they came from:
 *
 *   can_protocol::SetMotors target;
 *   while (planner has room && robot_comm::peekSetMotors(target)) { push; robot_comm::popSetMotors(); }
 *
 * Set_motors are kept in order (a path, not just the newest target) and each one is
 * answered with Status_queue, so the app knows how many more it may send (flow control).
 *
 * handleMessage() may be called from interrupts (CAN RX) and from the main loop.
 */
#ifndef ROBOT_COMM_H
#define ROBOT_COMM_H

#include <stdint.h>
#include "can_protocol.h"

namespace robot_comm
{

/* Values reported in Config_firmware. */
constexpr uint8_t FIRMWARE_VERSION_MAJOR = 0;
constexpr uint8_t FIRMWARE_VERSION_MINOR = 3;

/* Reply flags, one per Config_* message. Each link keeps its own mask of pending replies. */
enum ReplyFlag : uint8_t
{
	REPLY_STEPS    = 1u << 0,   ///< Config_steps
	REPLY_CUR_STEP = 1u << 1,   ///< Config_cur_step
	REPLY_LENGTHS  = 1u << 2,   ///< Config_lengths
	REPLY_FIRMWARE = 1u << 3,   ///< Config_firmware
	REPLY_QUEUE    = 1u << 4,   ///< Status_queue (also the answer to every Set_motors)
	REPLY_MOTION   = 1u << 5,   ///< Config_motion (also the answer to Set_motion)
};

/** Set_motors received but not yet taken by the motion planner. */
constexpr uint8_t SET_MOTORS_FIFO_SIZE = 8;

/**
 * Handle one received message (any ID; unknown IDs are ignored).
 * @return the ReplyFlag bits to answer with, to be OR-ed into the link's pending mask:
 *         what Req_mcu asked for, REPLY_QUEUE for Set_motors, REPLY_MOTION for Set_motion,
 *         0 for all other messages.
 */
uint8_t handleMessage(uint16_t id, const uint8_t *data, uint8_t dlc);

/**
 * Take the next reply out of @p pending and encode it.
 * @return false if @p pending is empty.
 */
bool nextReply(uint8_t &pending, uint16_t &id, uint8_t data[8], uint8_t &dlc);

/** Oldest Set_motors not taken yet. Returns false if none is waiting. */
bool peekSetMotors(can_protocol::SetMotors &out);

/** Drop the Set_motors peekSetMotors() returned, once the motion planner has it. */
void popSetMotors();

/** Set_motors waiting here (not in the planner yet). */
uint8_t waitingSetMotors();

/** Fetch the newest Set_motion. Returns false if nothing new arrived since the last call. */
bool takeSetMotion(can_protocol::SetMotion &out);

/** Fetch the newest Set_stepps. Returns false if nothing new arrived since the last call. */
bool takeSetSteps(can_protocol::SetSteps &out);

/* State reported to the app ---------------------------------------------------*/

/**
 * State of the motion queue, reported in Status_queue. @p plannerFree = free places in the
 * planner; the Set_motors still waiting here are subtracted before it is reported.
 */
void setQueueStatus(uint8_t plannerFree, uint8_t queueSize, bool moving);

/** Motion limits in effect [steps/s, steps/s^2] and whether a change waits, reported in Config_motion. */
void setMotionStatus(float maxVelocity, float acceleration, bool pending);

/** Current step counters, reported in Config_cur_step. */
void setCurrentSteps(uint16_t motor1, uint16_t motor2);

/** Microstepping as log2 of the divisor (4 = 1/16), reported in Config_steps. */
void setMicrostepping(uint8_t motor1Log2, uint8_t motor2Log2);

/** Arm lengths l1..l5 [mm], reported in Config_lengths. */
void setLengths(const uint16_t lengths[can_protocol::NUM_LENGTHS]);

/* Diagnostics -----------------------------------------------------------------*/

/** Count a dropped or malformed frame (used by the links). */
void countError();

/** Malformed messages and frames, plus replies a link failed to queue. */
uint32_t errorCount();

} // namespace robot_comm

#endif /* ROBOT_COMM_H */
